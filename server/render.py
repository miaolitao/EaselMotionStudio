#!/usr/bin/env python3
"""Timeline construction and ffmpeg rendering."""

from __future__ import annotations

import shutil
import subprocess
import os
from pathlib import Path

try:
    from . import paths, segments as segment_utils
    from . import sleep_story, visuals, workspace
except ImportError:  # running from server/ directly
    import paths  # type: ignore
    import segments as segment_utils  # type: ignore
    import sleep_story  # type: ignore
    import visuals  # type: ignore
    import workspace  # type: ignore

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
FPS = 24
GAP_SECONDS = 0.25


def _strip_speaker_prefix(text: str, speaker: str) -> str:
    body = str(text or "")
    speaker = str(speaker or "").strip()
    if not speaker:
        return body
    for marker in (f"{speaker}：", f"{speaker}:"):
        if body.startswith(marker):
            return body[len(marker):].lstrip()
    return body


def _concat_escape(path: str) -> str:
    """ffmpeg concat 清单的单引号转义（与 audio._concat_escape 同一约定）。"""
    return str(path).replace("'", "'\\''")


def _ffmpeg() -> str:
    return shutil.which(os.environ.get("EASEL_FFMPEG", "ffmpeg")) or os.environ.get("EASEL_FFMPEG", "ffmpeg")


def _ffprobe() -> str:
    return shutil.which(os.environ.get("EASEL_FFPROBE", "ffprobe")) or os.environ.get("EASEL_FFPROBE", "ffprobe")


def _log(log, message: str, progress: int | None = None) -> None:
    if log is None:
        return
    try:
        if progress is None:
            log(message)
        else:
            log(message, progress)
    except TypeError:
        try:
            log(message)
        except Exception:
            pass


def _run(command: list[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    if Path(command[0]).name.startswith("ffmpeg") and "-nostdin" not in command:
        command = [command[0], "-nostdin", *command[1:]]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"ffmpeg 超过 {timeout}s 无响应（可能是解码卡住或磁盘不可写）：{Path(command[-1]).name}"
        ) from None
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(detail[-1600:] or f"command failed: {command[0]}")
    return result


def _font_path() -> str | None:
    candidates = [
        str(ROOT / "assets" / "fonts" / "NotoSansSC-Black.ttf"),
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    if shutil.which("fc-match"):
        result = subprocess.run(
            ["fc-match", "-f", "%{file}", "Noto Sans CJK SC"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0 and Path(result.stdout.strip()).is_file():
            return result.stdout.strip()
    return None


def _filter_path(path: str | Path) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _subtitle_size(width: int, height: int) -> tuple[int, int, int]:
    if width >= 1800:
        return 52, 72, 30
    if width >= 1400:
        return 44, 64, 26
    if height > width:
        return 38, 56, 22
    return 34, 54, 20


def _subtitle_chars(width: int) -> int:
    if width >= 1800:
        return 26
    if width >= 1400:
        return 22
    if width >= 1000:
        return 18
    return 16


def _subtitle_chunks(
    text: str,
    width: int,
    height: int,
    max_chars: int | None = None,
    max_lines: int = 3,
) -> list[str]:
    """Split narration into readable subtitle pages (no ellipsis truncation)."""
    clean = text.strip()
    if not clean:
        return []
    max_chars = max(8, int(max_chars or _subtitle_chars(width)))
    max_lines = max(1, int(max_lines or 3))
    # Leave headroom for punctuation-based line breaks so wrap_text never
    # needs to append an ellipsis to a page.
    limit = max_chars * max_lines
    chunks = []
    while clean:
        candidates = set()
        if len(clean) <= limit:
            candidates.add(len(clean))
        for index, character in enumerate(clean[:limit]):
            if character in "，。！？；、,.!?;":
                candidates.add(index + 1)
        wrapped = ""
        consumed = 0
        for cut in sorted(candidates, reverse=True):
            fitted, used = _fit_subtitle_chunk(clean[:cut], max_chars, max_lines)
            if used == cut:
                wrapped, consumed = fitted, cut
                break
        if not consumed:
            wrapped, consumed = _fit_subtitle_chunk(clean[:limit], max_chars, max_lines)
        if not consumed:
            consumed = 1
            wrapped = clean[0]
        chunks.append(wrapped)
        clean = clean[consumed:].strip()
    return chunks


def _fit_subtitle_chunk(text: str, max_chars: int, max_lines: int) -> tuple[str, int]:
    """Find the largest prefix that wraps without truncating content."""
    candidate = text
    while candidate:
        wrapped = segment_utils.wrap_text(candidate, max_chars, max_lines)
        truncated = wrapped.endswith("…") and not text.rstrip().endswith("…")
        if not truncated:
            return wrapped, len(candidate)
        candidate = candidate[:-1].rstrip()
    return "", 0


def _resolve(root: Path, value: str | None) -> str | None:
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    return str(path)


def build_timeline(
    project: dict,
    segments: list[dict],
    audio_manifest: dict,
    template: dict,
    opening_duration: float | None = None,
    gap: float | None = None,
    settings: dict | None = None,
) -> dict:
    if not segments:
        raise ValueError("文稿为空，无法构建时间轴")
    root = workspace.project_dir(project["id"])
    settings = settings or workspace.get_project_settings(project["id"])
    sleep = template.get("id") == "sleep-story"
    if sleep:
        opening_duration = float(sleep_story.BODY_AT_S)
        # 报题口播实际可能超过 8.36s 固定片头，正文起点要让开，避免两句话叠在一起
        topic_end = sleep_story.topic_end_s(project)
        if topic_end:
            opening_duration = max(opening_duration, topic_end + 0.25)
        gap = float(sleep_story.SENTENCE_GAP)
        subtitle_chars = int(sleep_story.SUBTITLE_MAX)
    else:
        if opening_duration is None:
            opening_duration = float(settings.get("opening_seconds") or 3.0)
        if gap is None:
            gap = max(0.0, float(settings.get("pause_ms") or 0) / 1000)
        subtitle_chars = int(settings.get("subtitle_chars") or 0)
    subtitle_lines = int(settings.get("subtitle_lines") or 3)
    canvas = template.get("canvas", {})
    width = int(canvas.get("width", 960))
    height = int(canvas.get("height", 720))
    fps = int(canvas.get("fps", FPS))
    audio_segments = {
        item.get("id"): item for item in (audio_manifest or {}).get("segments", [])
    }
    opening_image = root / "scenes" / "opening.png"
    fallback_image = None
    for segment in segments:
        candidate = workspace.scene_image(project["id"], segment["id"])
        if candidate:
            fallback_image = candidate
            break
    if not opening_image.exists():
        opening_image = fallback_image
    if not opening_image:
        raise FileNotFoundError("缺少分镜图，请先运行分镜生成步骤")

    timeline_segments = []
    cues: list[list] = []
    cursor = float(opening_duration)
    for index, segment in enumerate(segments):
        audio = audio_segments.get(segment["id"], {})
        audio_path = _resolve(root, audio.get("path"))
        duration = float(audio.get("duration") or segment_utils.estimate_duration(segment.get("text", "")))
        duration = max(0.8, round(duration, 3))
        image = workspace.scene_image(project["id"], segment["id"]) or Path(opening_image)
        speaker = str(segment.get("speaker") or "").strip()
        body = _strip_speaker_prefix(segment.get("text", ""), speaker)
        subtitle_limit = subtitle_chars or None
        if speaker:
            subtitle_limit = max(8, (subtitle_limit or _subtitle_chars(width)) - len(speaker) - 2)
        subtitle_pages = _subtitle_chunks(
            body,
            width,
            height,
            subtitle_limit,
            subtitle_lines,
        )
        if speaker:
            subtitle_pages = [f"{speaker}：{page}" for page in subtitle_pages]
        start = round(cursor, 3)
        end = round(cursor + duration, 3)
        timeline_segments.append({
            "id": segment["id"],
            "index": index + 1,
            "paragraph": int(segment.get("paragraph") or 1),
            "section": str(segment.get("section") or ""),
            "text": body,
            "speaker": speaker,
            "voice": str(segment.get("voice") or ""),
            "start": start,
            "end": end,
            "duration": duration,
            "audio": audio_path,
            "image": str(image),
            "subtitle": subtitle_pages[0] if subtitle_pages else "",
            "subtitle_pages": subtitle_pages,
        })
        if sleep:
            cues.extend(sleep_story.split_cues(body, start, duration))
        cursor = end
        if index < len(segments) - 1:
            step_gap = gap
            if sleep and int(segments[index + 1].get("paragraph") or 1) != int(segment.get("paragraph") or 1):
                step_gap = float(sleep_story.SECTION_GAP)
            cursor = round(cursor + step_gap, 3)

    ending_hold = float(sleep_story.ENDING_HOLD) if sleep else 0.0
    cursor = round(cursor + ending_hold, 3)
    title = str(project.get("name") or "睡前故事")
    timeline = {
        "duration": round(cursor, 3),
        "fps": fps,
        "width": width,
        "height": height,
        "gap": gap,
        "subtitle_chars": subtitle_chars,
        "subtitle_lines": subtitle_lines,
        "opening": {
            "start": 0,
            "end": float(opening_duration),
            "image": str(opening_image),
        },
        "ending_hold": ending_hold,
        "cues": cues,
        "show_title": title if sleep else "",
        "title_l1": title[:8] if sleep else "",
        "title_l2": title[8:16] if sleep else "",
        "intro_topic": sleep_story.topic_text(project, settings) if sleep else "",
        "segments": timeline_segments,
    }
    if sleep:
        timeline["shots"] = sleep_story.build_shots(timeline)
    workspace.write_json(root / "timeline.json", timeline)
    return timeline


def _write_subtitle_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _video_filter(
    width: int,
    height: int,
    duration: float,
    subtitles: list[tuple[Path, float, float]],
    font: str | None,
    fade_in: bool = False,
    fade_out: bool = False,
) -> str:
    filters = [
        f"scale={width}:{height}:force_original_aspect_ratio=increase",
        f"crop={width}:{height}",
        "setsar=1",
    ]
    if subtitles:
        font_size, margin, padding = _subtitle_size(width, height)
        for subtitle_file, start, end in subtitles:
            if not subtitle_file.exists() or end <= start:
                continue
            parts = [
                f"fontfile='{_filter_path(font)}'" if font else "font=Sans",
                f"textfile='{_filter_path(subtitle_file)}'",
                "fontcolor=white",
                f"fontsize={font_size}",
                f"line_spacing={max(6, font_size // 3)}",
                "x=(w-text_w)/2",
                f"y=h-text_h-{margin}",
                "box=1",
                "boxcolor=0x000000@0.42",
                f"boxborderw={padding}",
                "shadowcolor=black@0.55",
                "shadowx=0",
                "shadowy=2",
                f"enable='between(t,{start:.3f},{end:.3f})'",
            ]
            filters.append("drawtext=" + ":".join(parts))
    # 淡入淡出只用于全片首尾：每个 clip 各自带 fade 会在拼接处叠出 0.6s 暗谷
    # （实测亮度 47→16→39），几十段的成片看起来就是「一直在闪黑」。
    if fade_in:
        filters.append("fade=t=in:st=0:d=0.3")
    if fade_out:
        fade_out_start = max(0.0, duration - 0.3)
        filters.append(f"fade=t=out:st={fade_out_start:.3f}:d=0.3")
    filters.append("format=yuv420p")
    return ",".join(filters)


def _make_clip(
    image: Path,
    audio: Path | None,
    output: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
    subtitles: list[tuple[Path, float, float]],
    font: str | None,
    fade_in: bool = False,
    fade_out: bool = False,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    vf = _video_filter(width, height, duration, subtitles, font, fade_in, fade_out)
    command = [
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
        "-loop", "1", "-framerate", str(fps), "-i", str(image),
    ]
    if audio and audio.exists():
        command += ["-i", str(audio), "-af", f"apad=whole_dur={duration:.3f}"]
    else:
        command += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=mono"]
    command += [
        "-t", f"{duration:.3f}",
        "-vf", vf,
        "-r", str(fps),
        *visuals.video_codec_args(width, height, fps, crf=22),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "1",
        "-movflags", "+faststart",
        str(output),
    ]
    _run(command)


def render_video(project: dict, template: dict, timeline: dict, log=None) -> str:
    root = workspace.project_dir(project["id"])
    if not timeline or not timeline.get("segments"):
        raise ValueError("时间轴为空，请先运行 timeline 步骤")
    width = int(timeline.get("width") or template.get("canvas", {}).get("width", 960))
    height = int(timeline.get("height") or template.get("canvas", {}).get("height", 720))
    fps = int(timeline.get("fps") or FPS)
    clips_dir = root / "render" / "clips"
    shutil.rmtree(clips_dir, ignore_errors=True)
    clips_dir.mkdir(parents=True, exist_ok=True)
    font = _font_path()
    opening = Path(timeline["opening"]["image"])
    if not opening.exists():
        raise FileNotFoundError(f"缺少片头图：{opening}")
    opening_clip = clips_dir / "opening.mp4"
    _log(log, "渲染片头…", 6)
    _make_clip(
        opening, None, opening_clip,
        float(timeline["opening"]["end"] - timeline["opening"]["start"]),
        width, height, fps, [], font,
        fade_in=True,  # 全片开头淡入；片头结尾不再淡出，避免与第 1 段叠出暗谷
    )
    clip_paths = [opening_clip]
    total = len(timeline["segments"])
    gap = float(timeline.get("gap") or 0)
    for index, segment in enumerate(timeline["segments"]):
        image = Path(segment["image"])
        if not image.exists():
            raise FileNotFoundError(f"缺少分镜图：{image}")
        audio = Path(segment["audio"]) if segment.get("audio") else None
        clip = clips_dir / f"{segment['id']}.mp4"
        clip_duration = float(segment["duration"]) + (gap if index < total - 1 else 0)
        chunks = segment.get("subtitle_pages") or _subtitle_chunks(
            _strip_speaker_prefix(segment.get("text", ""), segment.get("speaker", "")),
            width,
            height,
            int(timeline.get("subtitle_chars") or 0) or None,
            int(timeline.get("subtitle_lines") or 3),
        )
        subtitles = []
        if chunks:
            total_chars = sum(len(chunk.replace("\n", "")) for chunk in chunks) or 1
            cursor = 0.12
            usable = max(0.4, float(segment["duration"]) - 0.2)
            for chunk_index, chunk in enumerate(chunks, start=1):
                weight = len(chunk.replace("\n", "")) / total_chars
                chunk_end = min(float(segment["duration"]) - 0.05, cursor + usable * weight)
                subtitle_path = clips_dir / f"{segment['id']}_{chunk_index}.txt"
                _write_subtitle_file(subtitle_path, chunk)
                subtitles.append((subtitle_path, cursor, chunk_end))
                cursor = chunk_end
        _log(log, f"渲染 {segment['id']}（{index + 1}/{total}）…", 8 + int(78 * (index + 1) / total))
        _make_clip(
            image, audio, clip, clip_duration,
            width, height, fps, subtitles, font,
            fade_out=(index == total - 1),  # 只有全片最后一段保留淡出
        )
        clip_paths.append(clip)

    concat_file = root / "render" / "concat.txt"
    # concat 拼接清单里的单引号要转义（仓库路径含 "o'brien" 这类字符时会整片拼不出来）
    concat_file.write_text(
        "".join(f"file '{_concat_escape(path.as_posix())}'\n" for path in clip_paths),
        encoding="utf-8",
    )
    rough = root / "render" / "rough.mp4"
    _log(log, "拼接分镜…", 92)
    try:
        _run([
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c", "copy", "-movflags", "+faststart", str(rough),
        ])
    except RuntimeError:
        _run([
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            *visuals.video_codec_args(width, height, fps, crf=22),
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(rough),
        ])
    _log(log, "视频初稿完成", 96)
    return str(rough)


def mux_video(project: dict, template: dict, log=None) -> str:
    root = workspace.project_dir(project["id"])
    rough = root / "render" / "rough.mp4"
    if not rough.exists():
        raise FileNotFoundError("找不到 render/rough.mp4，请先运行 render 步骤")
    timeline = workspace.read_json(root / "timeline.json", {}) or {}
    width = int(timeline.get("width") or 960)
    height = int(timeline.get("height") or 720)
    fps = int(timeline.get("fps") or 24)
    output = root / "output" / "final.mp4"
    temp = root / "output" / "final.tmp.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)
    bgm = None
    for suffix in (".mp3", ".wav", ".m4a", ".aac", ".flac"):
        candidate = root / "assets" / f"bgm{suffix}"
        if candidate.exists():
            bgm = candidate
            break
    try:
        if bgm:
            _log(log, f"混入背景音乐 {bgm.name}…", 80)
            command = [
                _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(rough), "-stream_loop", "-1", "-i", str(bgm),
                "-filter_complex",
                "[1:a]volume=0.15,afade=t=in:st=0:d=1[bg];"
                "[0:a][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", str(temp),
            ]
            _run(command)
        else:
            _log(log, "封装成片…", 80)
            try:
                _run([
                    _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(rough), "-c", "copy", "-movflags", "+faststart", str(temp),
                ])
            except RuntimeError:
                _run([
                    _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(rough), *visuals.video_codec_args(width, height, fps, crf=22),
                    "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", str(temp),
                ])
        if not temp.is_file() or temp.stat().st_size == 0:
            raise RuntimeError("封装没有产出有效成片")
        os.replace(temp, output)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    _log(log, "成片已生成", 92)
    return str(output)
