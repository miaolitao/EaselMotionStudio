#!/usr/bin/env python3
"""Narration synthesis with local-provider fallbacks.

The studio must stay usable before every model is installed.  The active
provider is tried first; if it is unavailable we fall back to the operating
system voice, then to timed silence so downstream rendering can still run.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

try:
    from . import paths
except ImportError:  # running from server/ directly
    import paths  # type: ignore

try:
    from .segments import estimate_duration
    from .workspace import ensure_project, get_project_settings, media_url, project_dir, read_json, write_json
except ImportError:
    from segments import estimate_duration
    from workspace import ensure_project, get_project_settings, media_url, project_dir, read_json, write_json

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
SAMPLE_RATE = 48000
GAP_SECONDS = 0.25
DEFAULT_VOICE = "Tingting"


class AudioError(RuntimeError):
    pass


def synthesize(project: dict, segments: list[dict], config: dict, log) -> dict:
    """Create per-segment WAV files and a joined voice-over track."""
    if not segments:
        raise AudioError("文稿为空，无法生成旁白")

    root = ensure_project(project, segments)
    audio_dir = root / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    settings = get_project_settings(project["id"])
    gap = max(0.0, float(settings.get("pause_ms") or 0) / 1000)
    tts_config = (config or {}).get("providers", {}).get("tts", {})
    active = tts_config.get("active", "system_tts")

    attempts: list[tuple[str, dict]] = []
    active_config = tts_config.get(active) if isinstance(tts_config.get(active), dict) else {}
    if active_config.get("type") == "comfyui" or active == "local_cosyvoice3":
        attempts.append(("comfyui", active_config))
    if active == "cloud_tts" or active_config.get("type") == "api":
        attempts.append(("cloud_tts", active_config))
    if active == "edge_tts":
        attempts.append(("edge_tts", active_config))
    attempts.append(("system_tts", tts_config.get("system_tts", {}) or {}))
    if active != "edge_tts":
        attempts.append(("edge_tts", tts_config.get("edge_tts", {}) or {}))
    attempts.append(("silence", {}))

    last_error = ""
    seen: set[str] = set()
    for kind, provider_config in attempts:
        if kind in seen:
            continue
        seen.add(kind)
        provider_config = _apply_project_settings(
            kind, provider_config, settings, apply_voice=_same_engine(kind, active)
        )
        try:
            _emit(log, f"尝试旁白引擎：{kind}", 8)
            if kind == "comfyui":
                manifest = _comfyui_tts(project, segments, provider_config, audio_dir, log, gap)
            elif kind == "cloud_tts":
                manifest = _openai_tts(segments, provider_config, audio_dir, log, gap)
            elif kind == "edge_tts":
                manifest = _edge_tts(segments, provider_config, audio_dir, log, gap)
            elif kind == "system_tts":
                manifest = _system_tts(segments, provider_config, audio_dir, log, gap)
            else:
                manifest = _silence_tts(segments, audio_dir, log, gap)
            manifest["fallback"] = kind != active
            manifest["requested_provider"] = active
            manifest["message"] = _provider_message(kind, active, manifest)
            manifest["settings"] = settings
            manifest["gap"] = gap
            write_json(audio_dir / "manifest.json", manifest)
            _emit(log, manifest["message"], 100)
            return manifest
        except Exception as error:  # provider failures must not kill the step
            last_error = f"{kind}: {error}"
            _emit(log, f"{kind} 不可用，切换下一个引擎（{error}）", 10)

    raise AudioError(f"所有旁白引擎均不可用：{last_error}")


def synthesize_to(text: str, config: dict, output: Path, log=None, settings: dict | None = None) -> dict:
    """Synthesize one short clip without touching the project audio manifest.

    Used by the sleep-story opening topic.  Silence is deliberately excluded:
    an empty topic would break the fixed 0-8s opening structure.
    """
    work = output.parent / "_tts_work"
    work.mkdir(parents=True, exist_ok=True)
    segments = [{"id": "one", "index": 1, "text": str(text or "").strip()}]
    if not segments[0]["text"]:
        raise AudioError("报题文本为空")
    settings = settings or {}
    tts_config = (config or {}).get("providers", {}).get("tts", {})
    active = tts_config.get("active", "system_tts")
    active_config = tts_config.get(active) if isinstance(tts_config.get(active), dict) else {}
    attempts: list[tuple[str, dict]] = []
    if active_config.get("type") == "comfyui" or active == "local_cosyvoice3":
        attempts.append(("comfyui", active_config))
    if active == "cloud_tts" or active_config.get("type") == "api":
        attempts.append(("cloud_tts", active_config))
    if active == "edge_tts":
        attempts.append(("edge_tts", active_config))
    attempts.append(("system_tts", tts_config.get("system_tts", {}) or {}))
    if active != "edge_tts":
        attempts.append(("edge_tts", tts_config.get("edge_tts", {}) or {}))

    last_error = ""
    seen: set[str] = set()
    for kind, provider_config in attempts:
        if kind in seen:
            continue
        seen.add(kind)
        provider_config = _apply_project_settings(
            kind, provider_config, settings, apply_voice=_same_engine(kind, active)
        )
        try:
            _emit(log, f"报题旁白引擎：{kind}", 8)
            if kind == "comfyui":
                _comfyui_tts({"id": "opening"}, segments, provider_config, work, log, 0)
            elif kind == "cloud_tts":
                _openai_tts(segments, provider_config, work, log, 0)
            elif kind == "edge_tts":
                _edge_tts(segments, provider_config, work, log, 0)
            else:
                _system_tts(segments, provider_config, work, log, 0)
            source = work / "one.wav"
            if not source.exists() or source.stat().st_size == 0:
                raise AudioError("引擎未产出音频")
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, output)
            duration = _probe_duration(output)
            if duration < 0.3:
                raise AudioError(f"报题音频过短（{duration}s），疑似音色不兼容")
            return {"provider": kind, "path": str(output.resolve()), "duration": duration}
        except Exception as error:  # try the next provider
            last_error = f"{kind}: {error}"
            _emit(log, f"报题 {kind} 不可用（{error}）", 10)
    raise AudioError(f"报题合成失败：{last_error}")


# 音色试听的示例文案：够短（合成快），又覆盖起收两端的语气。
PREVIEW_TEXT = "你好，这是当前音色的试听。选好了声音，今晚的故事就可以开始了。"

# 项目页音色下拉的四个引擎 -> 内部合成通道；试听只走选中的引擎。
PREVIEW_ENGINES = {
    "system_tts": "system_tts",
    "local_cosyvoice3": "comfyui",
    "edge_tts": "edge_tts",
    "cloud_tts": "cloud_tts",
}


def narration_entries(project: dict, segments: list[dict]) -> list[dict]:
    """旁白分段试听数据：文本、音频 URL、时长、文案是否已过时（stale）。

    stale = 磁盘上的 sXX.txt 侧账与当前文稿该段不一致，说明改过词还没重录。
    """
    root = project_dir(project["id"])
    audio_dir = root / "audio"
    entries = []
    for segment in segments:
        seg_id = segment["id"]
        wav = audio_dir / f"{seg_id}.wav"
        txt = audio_dir / f"{seg_id}.txt"
        text = str(segment.get("text") or "")
        entry = {
            "id": seg_id,
            "index": segment.get("index"),
            "text": text,
            "audio_url": None,
            "duration": None,
            "stale": False,
        }
        if txt.is_file():
            entry["stale"] = txt.read_text(encoding="utf-8").strip() != text.strip()
        if wav.is_file() and wav.stat().st_size > 0:
            relative = wav.relative_to(root)
            entry["audio_url"] = f"{media_url(project['id'], relative)}?v={int(wav.stat().st_mtime)}"
            try:
                entry["duration"] = round(_probe_duration(wav), 2)
            except Exception:  # noqa: BLE001 - 时长只是展示信息
                entry["duration"] = None
        entries.append(entry)
    return entries


def resynthesize_segment(project: dict, segments: list[dict], segment_id: str, config: dict, log=None) -> dict:
    """单段重录：用项目当前引擎与音色重新合成一段旁白，覆盖 audio/sXX.wav。

    与试听一致不静默回退引擎——用户听到的一直是当前配置的声音；
    失败直接抛 AudioError，旧的 sXX.txt 侧账也一并清掉，保证 stale 标记准确。
    """
    root = ensure_project(project, segments)
    audio_dir = root / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    segment = next((item for item in segments if item["id"] == segment_id), None)
    if not segment:
        raise AudioError(f"分段 {segment_id} 不存在")
    text = str(segment.get("text") or "").strip()
    if not text:
        raise AudioError("该段文本为空，请先在文稿里补充内容")

    tts_config = (config or {}).get("providers", {}).get("tts", {})
    active = tts_config.get("active", "system_tts")
    active_config = tts_config.get(active) if isinstance(tts_config.get(active), dict) else {}
    if active_config.get("type") == "comfyui" or active == "local_cosyvoice3":
        kind = "comfyui"
    elif active == "cloud_tts" or active_config.get("type") == "api":
        kind = "cloud_tts"
    elif active == "edge_tts":
        kind = "edge_tts"
    elif active == "system_tts":
        kind = "system_tts"
    else:
        raise AudioError(f"当前配音引擎「{active}」不支持单段重录，请重跑整个旁白步骤")

    settings = get_project_settings(project["id"])
    merged = _apply_project_settings(kind, active_config, settings)
    # 旧音频与旧侧账先清掉：重录失败时 stale 标记会让面板提示重新生成。
    target = audio_dir / f"{segment_id}.wav"
    target.unlink(missing_ok=True)
    (audio_dir / f"{segment_id}.txt").unlink(missing_ok=True)

    segs = [dict(segment, text=text)]
    _emit(log, f"单段重录 {segment_id}（引擎 {kind}）", 20)
    if kind == "comfyui":
        # 每次重录换一个 seed：固定 seed 会复现同一次错读（CosyVoice3 首词读错与
        # 文本+seed 组合相关），换 seed 才能重出正确读法。
        _comfyui_tts(project, segs, merged, audio_dir, log, 0, seed_salt=uuid.uuid4().hex[:8])
    elif kind == "cloud_tts":
        _openai_tts(segs, merged, audio_dir, log, 0)
    elif kind == "edge_tts":
        _edge_tts(segs, merged, audio_dir, log, 0)
    else:
        _system_tts(segs, merged, audio_dir, log, 0)
    if not target.is_file() or target.stat().st_size == 0:
        raise AudioError(f"{segment_id} 重录失败：引擎没有产出音频")
    (audio_dir / f"{segment_id}.txt").write_text(text + "\n", encoding="utf-8")
    duration = _probe_duration(target)
    _emit(log, f"{segment_id} 重录完成（{duration:.1f}s）", 100)
    return {"id": segment_id, "duration": round(duration, 2), "path": str(target.resolve())}


def preview_voice(engine: str, config: dict, voice: str = "", rate=None, text: str = "", log=None) -> dict:
    """Synthesize one short audition clip with the requested engine only.

    Deliberately no engine fallback here: the user is auditioning a specific
    voice, so silently switching to another engine would mislead the ear test.
    """
    kind = PREVIEW_ENGINES.get(engine)
    if not kind:
        raise AudioError(f"该引擎不支持试听：{engine}")
    content = str(text or "").strip() or PREVIEW_TEXT
    settings = {"voice": str(voice or "").strip()}
    if rate is not None and str(rate).strip():
        settings["rate"] = str(rate).strip()
    tts_config = (config or {}).get("providers", {}).get("tts", {})
    engine_config = tts_config.get(engine) if isinstance(tts_config.get(engine), dict) else {}
    merged = _apply_project_settings(kind, engine_config, settings)
    # say 命令对无效音色会静默退回默认音色——试听里这等于骗人，先校验音色真的存在。
    if kind == "system_tts" and str(merged.get("voice") or "").strip():
        try:
            from .providers import check_system_voice
        except ImportError:
            from providers import check_system_voice
        ok, message = check_system_voice(merged)
        if not ok:
            raise AudioError(f"系统语音没有「{merged.get('voice')}」这个音色：{message}")
    work = paths.USER_ROOT / "data" / "tts_preview"
    work.mkdir(parents=True, exist_ok=True)

    def _synth(seg_id: str) -> Path:
        segs = [{"id": seg_id, "index": 1, "text": content}]
        if kind == "comfyui":
            _comfyui_tts({"id": "preview"}, segs, merged, work, log, 0)
        elif kind == "cloud_tts":
            _openai_tts(segs, merged, work, log, 0)
        elif kind == "edge_tts":
            _edge_tts(segs, merged, work, log, 0)
        else:
            _system_tts(segs, merged, work, log, 0)
        return work / f"{seg_id}.wav"

    source = _synth("preview")
    # CosyVoice 的残留是随机的：发现「长静默后响到结尾」的孤立尾段就换种子重录。
    # 重录是完整重新合成，不存在误剪内容的问题；试听场景宁可多等几秒。
    if kind == "comfyui" and _has_orphan_tail(source, min_gap_s=0.3):
        _emit(log, "试听尾部有残留杂音，换随机种子重录一次")
        retry = _synth("preview-r1")
        if retry.exists() and retry.stat().st_size > 0 and not _has_orphan_tail(retry, min_gap_s=0.3):
            source = retry
    canonical = work / "preview.wav"
    if source != canonical:
        shutil.copyfile(source, canonical)
    if not canonical.exists() or canonical.stat().st_size == 0:
        raise AudioError("引擎未产出音频")
    duration = _probe_duration(canonical)
    if duration < 0.3:
        raise AudioError(f"试听音频过短（{duration}s），疑似音色不兼容")
    return {
        "provider": kind,
        "voice": str(merged.get("voice") or ""),
        "duration": duration,
        "path": str(canonical.resolve()),
    }


def _provider_message(kind: str, active: str, manifest: dict) -> str:
    labels = {
        "comfyui": "CosyVoice3 / ComfyUI",
        "local_cosyvoice3": "CosyVoice3 / ComfyUI",
        "system_tts": "系统语音",
        "cloud_tts": "OpenAI TTS",
        "edge_tts": "Edge TTS",
        "silence": "静音占位",
    }
    label = labels.get(kind, kind)
    # comfyui / local_cosyvoice3 是同一引擎的内部名，不能因为字符串不同就报“回退”。
    if kind == active or labels.get(active) == label:
        return f"{label} 已生成 {len(manifest['segments'])} 段旁白"
    return f"{labels.get(active, active)} 不可用，已回退到{label}，生成 {len(manifest['segments'])} 段旁白"


def _same_engine(kind: str, active: str) -> bool:
    """comfyui 与 local_cosyvoice3 是同一引擎的两个名字。"""
    if kind == active:
        return True
    return kind in ("comfyui", "local_cosyvoice3") and active in ("comfyui", "local_cosyvoice3")


def _apply_project_settings(kind: str, config: dict, settings: dict, apply_voice: bool = True) -> dict:
    """Overlay project-level voice/rate over the selected provider defaults.

    音色是引擎专属的（\"Tingting\" 只对系统语音成立）；回退到别的引擎时不能把
    项目里给主引擎选的音色硬塞过去，否则 OpenAI/Edge 会直接 400 再静默回退。
    """
    merged = copy.deepcopy(config or {})
    voice = str(settings.get("voice") or "").strip()
    if voice and apply_voice:
        merged["voice"] = voice
    rate = int(settings.get("rate") or 0)
    if rate > 0:
        merged["rate"] = rate
        if kind == "comfyui":
            merged["speed"] = max(0.5, min(2.0, rate / 170))
        elif kind == "cloud_tts":
            merged["speed"] = max(0.25, min(4.0, rate / 170))
    return merged


def _emit(log, message: str, progress: int | None = None) -> None:
    if not callable(log):
        return
    if progress is None:
        log(message)
        return
    try:
        log(message, progress)
    except TypeError:
        log(message)


def _run(command: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        tail = detail[-1] if detail else "unknown error"
        raise AudioError(f"{Path(command[0]).name} failed: {tail}")
    return result


def _ffmpeg() -> str:
    return shutil.which(os.environ.get("EASEL_FFMPEG", "ffmpeg")) or os.environ.get("EASEL_FFMPEG", "ffmpeg")


def _ffprobe() -> str:
    return shutil.which(os.environ.get("EASEL_FFPROBE", "ffprobe")) or os.environ.get("EASEL_FFPROBE", "ffprobe")


def _probe_duration(path: Path) -> float:
    result = subprocess.run(
        [
            _ffprobe(), "-v", "error", "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    try:
        return round(float(result.stdout.strip()), 3)
    except (TypeError, ValueError):
        return 0.0


# 语音头尾常带合成残留杂音（CosyVoice 尾部尤其明显）：去头尾低电平噪声，
# 尾部再加 80ms 渐隐防"哒"声。链式说明：
#   1. 正向 silenceremove 剪掉开头 -40dB 以下的静音/噪声（保留 50ms 起始缓冲）；
#   2. areverse 后再剪一次 = 剪掉结尾的低电平残留（保留 150ms），
#      顺手 afade=t=in 0.08s，反转回来就是尾部渐隐；
#   3. areverse 恢复正向。
_CLEAN_FILTER = (
    "silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.05,"
    "areverse,"
    "silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.15,"
    "afade=t=in:d=0.08,"
    "areverse"
)


def _normalize_wav(source: Path, target: Path, trim_tail: bool = False) -> None:
    """归一化到 48k 单声道；只有 CosyVoice 才需要额外的尾部残留裁剪。

    尾部裁剪按「低零交叉率 = 人声、高零交叉率 = 高频残留」判定。系统语音
    （macOS say / Tingting）的擦音与齿音零交叉率本来就高，整套算法会把
    正常尾音当成残留剪掉：实测 s01「…的一生」6.05s 被剪到 1.83s，
    s08 3.8s 被剪到 1.4s，直接触发 sleep-story 的 TTS 时长 QC。
    因此默认关闭，只在 ComfyUI/CosyVoice 这条链路上显式开启。
    """
    _run([
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-af", _CLEAN_FILTER,
        "-ar", str(SAMPLE_RATE), "-ac", "1",
        "-c:a", "pcm_s16le", str(target),
    ])
    if trim_tail:
        _trim_tail_noise(target)


# 尾部垃圾音清理参数：CosyVoice 常在说完后爆一段高电平残留（实测峰值可达 96%）。
# 实测特征（温情读书/王立群）：语音零交叉率约 1.8-2.1kHz、高频能量比约 0.14-0.18；
# 残留约 3.1-3.6kHz、高频比约 0.40-0.45 —— 残留是高频啸叫，用「电平 + 零交叉率」
# 双条件即可与语音区分。语音里的擦音（"s" 等高频音）靠邻近语音窗口救援。
_TAIL_WINDOW_S = 0.025      # 分析窗口 25ms
_TAIL_RMS_QUIET = 0.02      # 窗口 RMS 低于全幅 2% 视为静默
_TAIL_ZCR_SPLIT = 2600.0    # 语音（约 1.8-2.1k）与高频残留（约 3.1-3.6k）的零交叉率分界
_TAIL_RESCUE_WIN = 8        # 高频响窗距语音窗口 200ms 内视为擦音，保留
_TAIL_MIN_QUIET_S = 0.10    # 残留前的静默下限（语音字间停顿一般 ≤0.08s）
_TAIL_KEEP_S = 0.15         # 剪裁点后保留的呼吸空间
_TAIL_FADE_S = 0.08         # 尾部渐隐
_TAIL_MIN_KEEP_RATIO = 0.5  # 保护：剪完剩下的不足 50% 视为误判，放弃裁剪
# 实测短句（17 字）被裁到只剩原时长 34%，正常语音当成残留剪掉，触发 TTS QC。
# 长段落实际剪裁后通常保留 90% 以上，真正的残留清理（剪掉约 45%）不受影响。


def _trim_tail_noise(path: Path) -> None:
    """剪掉语音结束后的高频残留（CosyVoice 尾部啸叫），只剪真正的残留。

    判据与 :func:`_has_orphan_tail` 同源：**长静默之后**爆出一段**高频**响声、
    一直延续到文件末尾。三个条件缺一不可：

    1. 末尾有 ≥0.4s 的连续响声（短促的擦音不算）；
    2. 这段响声之前有 ≥0.2s 的静默（正常收尾是渐弱，不会有长静默再接一整段）；
    3. 这段响声的平均零交叉率 ≥ 2600Hz（啸叫）；如果是语音型残留，交给
       ``_has_orphan_tail`` 换种子重录，**不在波形上剪**。

    旧实现把「最后一个低零交叉窗口」当语音终点，中文清辅音音节（向、权、事、
    风）零交叉率本来就高，整句收尾会被判成残留：实测 s04 5.86s 剪到 3.15s、
    s02 8.86s 剪到 6.08s，听感就是「话没说完」。
    """
    import array
    import wave

    loaded = _wav_levels(path)
    if loaded is None:
        return
    rate, levels, zcrs = loaded
    count = len(levels)
    if count < int(1.5 / _TAIL_WINDOW_S):
        return  # 不足 1.5 秒，不动

    loud = [level > 0.04 for level in levels]
    last_loud = max((i for i, flag in enumerate(loud) if flag), default=None)
    if last_loud is None:
        return
    if (count - 1 - last_loud) > int(0.3 / _TAIL_WINDOW_S):
        return  # 末尾是较长的渐弱静默，正常收尾

    # 末尾连续响段（允许 ≤2 窗口小间断），以及它前面的静默长度
    run_start = last_loud
    gap = 0
    index = last_loud
    while index >= 0:
        if loud[index]:
            run_start = index
            gap = 0
        else:
            gap += 1
            if gap > 2:
                break
        index -= 1
    if last_loud - run_start + 1 < int(0.4 / _TAIL_WINDOW_S):
        return  # 最后一段太短，属正常尾音

    quiet_before = 0
    index = run_start - 1
    while index >= 0 and not loud[index]:
        quiet_before += 1
        index -= 1
    if quiet_before < int(_TAIL_MIN_QUIET_S / _TAIL_WINDOW_S):
        return  # 没有长静默分隔，这是正常语音，不能剪

    stretch = zcrs[run_start:last_loud + 1]
    if not stretch or sum(stretch) / len(stretch) < _TAIL_ZCR_SPLIT:
        return  # 语音型残留：剪波形容易误伤，交给重录处理

    try:
        with wave.open(str(path), "rb") as reader:
            channels = reader.getnchannels()
            width = reader.getsampwidth()
            raw = reader.readframes(reader.getnframes())
    except (wave.Error, EOFError, OSError):
        return
    if width != 2:
        return
    samples = array.array("h")
    samples.frombytes(raw)
    if channels > 1:
        samples = array.array("h", (
            sum(samples[index:index + channels]) // channels
            for index in range(0, len(samples), channels)
        ))
    total = len(samples)

    window = max(1, int(_TAIL_WINDOW_S * rate))
    cut = min(total, (run_start - quiet_before) * window + int(_TAIL_KEEP_S * rate))
    if cut >= total or cut < total * _TAIL_MIN_KEEP_RATIO:
        return  # 没什么可剪，或剪完剩得太少（疑似误判），保守保留

    fade = int(_TAIL_FADE_S * rate)
    fade_start = max(0, cut - fade)
    for index in range(fade_start, cut):
        factor = (cut - index) / fade
        samples[index] = int(samples[index] * factor)

    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(samples[:cut].tobytes())


def _wav_levels(path: Path) -> tuple[int, list[float], list[float]] | None:
    """读 wav 并按 25ms 窗口算 RMS / 零交叉率；读不了返回 None。"""
    import array
    import wave

    try:
        with wave.open(str(path), "rb") as reader:
            rate = reader.getframerate()
            channels = reader.getnchannels()
            if reader.getsampwidth() != 2 or rate <= 0:
                return None
            raw = reader.readframes(reader.getnframes())
    except (wave.Error, EOFError, OSError):
        return None
    samples = array.array("h")
    samples.frombytes(raw)
    if channels > 1:
        samples = array.array("h", (
            sum(samples[index:index + channels]) // channels
            for index in range(0, len(samples), channels)
        ))
    window = max(1, int(_TAIL_WINDOW_S * rate))
    levels: list[float] = []
    zcrs: list[float] = []
    for start in range(0, len(samples), window):
        chunk = samples[start:start + window]
        size = max(1, len(chunk))
        levels.append(math.sqrt(sum(s * s for s in chunk) / size) / 32768.0)
        crossings = sum(
            1 for index in range(1, len(chunk)) if (chunk[index - 1] < 0) != (chunk[index] < 0)
        )
        zcrs.append(crossings / (len(chunk) / rate) if len(chunk) > 1 else 0.0)
    return rate, levels, zcrs


def _has_orphan_tail(path: Path, min_gap_s: float = 0.5) -> bool:
    """尾部孤立响段检测：长静默之后紧跟一段响声、一直延续到文件末尾。

    CosyVoice 的随机残留（语音型，信号上无法与语音区分）几乎都长这样：
    语音结束后隔一段长静默，然后爆一段响声直到结束。正常语音收尾是
    渐弱 + 短尾静默，不会出现「长静默 + 响到结尾」的结构。
    用于决定是否换种子重录——重录是完整重新合成，不会误伤内容。
    """
    loaded = _wav_levels(path)
    if loaded is None:
        return False
    _, levels, _ = loaded
    count = len(levels)
    if count < int(1.5 / _TAIL_WINDOW_S):
        return False
    loud = [level > 0.04 for level in levels]
    last_loud = max((i for i, flag in enumerate(loud) if flag), default=None)
    if last_loud is None:
        return False
    if (count - 1 - last_loud) > int(0.3 / _TAIL_WINDOW_S):
        return False  # 末尾有较长渐弱静默，属正常收尾
    # 从最后一个响窗口向前量连续响段长度（允许 ≤2 窗口小间断）
    run_start = last_loud
    gap = 0
    index = last_loud
    while index >= 0:
        if loud[index]:
            run_start = index
            gap = 0
        else:
            gap += 1
            if gap > 2:
                break
        index -= 1
    if last_loud - run_start + 1 < int(0.4 / _TAIL_WINDOW_S):
        return False
    # 响段之前的连续静默长度
    quiet_before = 0
    index = run_start - 1
    while index >= 0 and not loud[index]:
        quiet_before += 1
        index -= 1
    return quiet_before >= int(min_gap_s / _TAIL_WINDOW_S)


_CPS_LIMIT = 5.6  # 去标点字数 / 秒；正常旁白 4.2-5.2，超过就是吞字或截断
BASE_CPS = _CPS_LIMIT  # 公开基准：项目调快语速时，门禁按这个基准等比放宽
_CPS_PUNCT = re.compile(r"[\s，。！？；：、,.!?;:…—–~～\"'“”‘’（）()《》〈〉\[\]【】]")


def speech_chars(text: str) -> int:
    """可朗读字数：去掉空白与标点，中文旁白的语速按这个数算。"""
    return len(_CPS_PUNCT.sub("", str(text or "")))


def speech_cps(path: Path, text: str) -> float:
    """一段音频的语速（字/秒）；太短或字太少时返回 0（不参与判断）。"""
    chars = speech_chars(text)
    if chars < 8:
        return 0.0
    duration = _probe_duration(path)
    if duration <= 0.1:
        return 0.0
    return chars / duration


def _segment_defect(path: Path, text: str, cps_limit: float = _CPS_LIMIT) -> str | None:
    """合成结果的自检：有问题返回原因，没问题返回 None。

    两个已知的 CosyVoice 毛病都在这里拦：尾部残留杂音（靠静默结构判定）、
    以及偶发吞字/截断——同一句话这次只出来 6 秒、下次 8.9 秒，听感是
    「话说一半就没了」。吞字没有可靠的波形特征，只能按语速兜住。
    """
    if _has_orphan_tail(path, min_gap_s=0.8):
        return "尾部有残留杂音"
    cps = speech_cps(path, text)
    if cps > cps_limit:
        return f"语速 {cps:.1f} 字/秒，疑似吞字"
    return None


def segment_defect(path: Path, text: str, cps_limit: float = _CPS_LIMIT) -> str | None:
    """公开判据：合成自检、断点复用、出片门禁共用这一套，避免三处口径漂移。"""
    return _segment_defect(path, text, cps_limit)


def cps_limit(config: dict | None = None) -> float:
    """语速上限（字/秒）：用户把语速调快时正常句也更快，阈值跟着放宽。

    ``config`` 既可以是 providers.tts 的某一档配置，也可以是整份 provider config。
    """
    speed = 1.0
    if config:
        speed = float(config.get("speed") or 1.0)
        if not config.get("speed"):
            tts = (config.get("providers") or {}).get("tts") or {}
            active = tts.get("active") or ""
            section = tts.get(active) if isinstance(tts.get(active), dict) else {}
            speed = float(section.get("speed") or 1.0)
    return _CPS_LIMIT * max(1.0, speed)


def _segment_texts(segments: list[dict], audio_dir: Path) -> list[Path]:
    paths = []
    for segment in segments:
        path = audio_dir / f"{segment['id']}.txt"
        path.write_text(segment.get("text", ""), encoding="utf-8")
        paths.append(path)
    return paths


def _collect_segments(segments: list[dict], audio_dir: Path) -> list[dict]:
    output = []
    for segment in segments:
        path = audio_dir / f"{segment['id']}.wav"
        if not path.exists() or path.stat().st_size == 0:
            raise AudioError(f"缺少音频文件：{path.name}")
        output.append({
            "id": segment["id"],
            "index": segment.get("index"),
            "text": segment.get("text", ""),
            "voice": str(segment.get("voice") or ""),
            "path": str(path.resolve()),
            "duration": _probe_duration(path),
        })
    return output


def _system_tts(segments: list[dict], config: dict, audio_dir: Path, log, gap: float = GAP_SECONDS) -> dict:
    text_paths = _segment_texts(segments, audio_dir)
    voice = str(config.get("voice") or DEFAULT_VOICE)
    speed = float(config.get("speed") or 1.0)
    rate = int(config.get("rate") or round(180 * speed))
    system = platform.system()

    if system == "Darwin":
        _run_say(segments, text_paths, audio_dir, voice, rate, log)
    elif system == "Windows":
        _run_sapi(segments, text_paths, audio_dir, voice, log)
    else:
        _run_espeak(segments, text_paths, audio_dir, rate, log)

    collected = _collect_segments(segments, audio_dir)
    voiceover = _join_segments(collected, audio_dir, gap)
    return {
        "provider": "system_tts",
        "voice": voice,
        "rate": rate,
        "segments": collected,
        "total_duration": round(sum(item["duration"] for item in collected) + gap * max(0, len(collected) - 1), 3),
        "voiceover": str(voiceover.resolve()),
    }


def _run_say(segments: list[dict], text_paths: list[Path], audio_dir: Path, voice: str, rate: int, log) -> None:
    say = shutil.which("say")
    if not say:
        raise AudioError("当前系统没有 say 命令")
    total = len(segments)
    for index, (segment, text_path) in enumerate(zip(segments, text_paths), start=1):
        aiff = audio_dir / f"{segment['id']}.aiff"
        wav = audio_dir / f"{segment['id']}.wav"
        segment_voice = str(segment.get("voice") or voice or DEFAULT_VOICE)
        command = [say, "-r", str(rate), "-o", str(aiff), "-f", str(text_path)]
        if segment_voice:
            command[1:1] = ["-v", segment_voice]
        try:
            _run(command, timeout=300)
        except AudioError:
            if segment_voice:
                _run([say, "-r", str(rate), "-o", str(aiff), "-f", str(text_path)], timeout=300)
            else:
                raise
        _normalize_wav(aiff, wav)
        aiff.unlink(missing_ok=True)
        _emit(log, f"系统语音 {index}/{total} 完成", 10 + int(index / total * 70))


def _run_sapi(segments: list[dict], text_paths: list[Path], audio_dir: Path, voice: str, log) -> None:
    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        raise AudioError("当前系统没有 PowerShell")
    script = audio_dir / "_sapi.ps1"
    script.write_text(
        "param([string]$TextFile,[string]$OutFile,[string]$Voice)\n"
        "Add-Type -AssemblyName System.Speech\n"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
        "if ($Voice) { try { $s.SelectVoice($Voice) } catch {} }\n"
        "$s.SetOutputToWaveFile($OutFile)\n"
        "$s.Speak([IO.File]::ReadAllText($TextFile,[Text.Encoding]::UTF8))\n"
        "$s.Dispose()\n",
        encoding="utf-8-sig",
    )
    total = len(segments)
    for index, (segment, text_path) in enumerate(zip(segments, text_paths), start=1):
        raw = audio_dir / f"{segment['id']}.sapi.wav"
        wav = audio_dir / f"{segment['id']}.wav"
        segment_voice = str(segment.get("voice") or voice or DEFAULT_VOICE)
        _run([
            powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
            "-TextFile", str(text_path), "-OutFile", str(raw), "-Voice", segment_voice,
        ], timeout=300)
        _normalize_wav(raw, wav)
        raw.unlink(missing_ok=True)
        _emit(log, f"系统语音 {index}/{total} 完成", 10 + int(index / total * 70))


def _run_espeak(segments: list[dict], text_paths: list[Path], audio_dir: Path, rate: int, log) -> None:
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak:
        raise AudioError("当前系统没有 espeak-ng")
    total = len(segments)
    for index, (segment, text_path) in enumerate(zip(segments, text_paths), start=1):
        raw = audio_dir / f"{segment['id']}.espeak.wav"
        wav = audio_dir / f"{segment['id']}.wav"
        _run([espeak, "-v", "zh", "-s", str(rate), "-f", str(text_path), "-w", str(raw)], timeout=300)
        _normalize_wav(raw, wav)
        raw.unlink(missing_ok=True)
        _emit(log, f"系统语音 {index}/{total} 完成", 10 + int(index / total * 70))


def _openai_tts(
    segments: list[dict],
    config: dict,
    audio_dir: Path,
    log,
    gap: float = GAP_SECONDS,
) -> dict:
    """Call the OpenAI speech endpoint with an API key from the environment."""
    import urllib.request

    api_key = _api_key(config)
    if not api_key:
        raise AudioError(f"未设置 {config.get('auth', 'env:OPENAI_API_KEY')[4:]}")
    endpoint = str(config.get("endpoint") or "https://api.openai.com/v1/audio/speech")
    model = str(config.get("model") or "tts-1")
    voice = str(config.get("voice") or "alloy")
    speed = max(0.25, min(4.0, float(config.get("speed") or 1.0)))
    total = len(segments)
    for index, segment in enumerate(segments, start=1):
        payload = json.dumps({
            "model": model,
            "voice": voice,
            "input": segment.get("text", ""),
            "response_format": "wav",
            "speed": speed,
        }).encode("utf-8")
        request = urllib.request.Request(
            endpoint,
            data=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        raw = audio_dir / f"{segment['id']}.openai.wav"
        with urllib.request.urlopen(request, timeout=180) as response:
            raw.write_bytes(response.read())
        _normalize_wav(raw, audio_dir / f"{segment['id']}.wav")
        raw.unlink(missing_ok=True)
        _emit(log, f"OpenAI TTS {index}/{total} 完成", 10 + int(index / total * 70))
    collected = _collect_segments(segments, audio_dir)
    voiceover = _join_segments(collected, audio_dir, gap)
    return {
        "provider": "cloud_tts",
        "voice": voice,
        "model": model,
        "segments": collected,
        "total_duration": round(sum(item["duration"] for item in collected) + gap * max(0, len(collected) - 1), 3),
        "voiceover": str(voiceover.resolve()),
    }


def _api_key(config: dict) -> str:
    auth = str(config.get("auth") or "env:OPENAI_API_KEY").strip()
    if auth.startswith("env:"):
        return os.environ.get(auth[4:], "").strip()
    return auth


def _edge_tts(segments: list[dict], config: dict, audio_dir: Path, log, gap: float = GAP_SECONDS) -> dict:
    executable = shutil.which("edge-tts")
    if not executable:
        raise AudioError("未安装 edge-tts CLI")
    voice = str(config.get("voice") or "zh-CN-XiaoxiaoNeural")
    text_paths = _segment_texts(segments, audio_dir)
    total = len(segments)
    for index, (segment, text_path) in enumerate(zip(segments, text_paths), start=1):
        raw = audio_dir / f"{segment['id']}.mp3"
        wav = audio_dir / f"{segment['id']}.wav"
        _run([executable, "--voice", voice, "--textfile", str(text_path), "--write-media", str(raw)], timeout=300)
        _normalize_wav(raw, wav)
        raw.unlink(missing_ok=True)
        _emit(log, f"Edge TTS {index}/{total} 完成", 10 + int(index / total * 70))
    collected = _collect_segments(segments, audio_dir)
    voiceover = _join_segments(collected, audio_dir, gap)
    return {
        "provider": "edge_tts",
        "voice": voice,
        "segments": collected,
        "total_duration": round(sum(item["duration"] for item in collected) + gap * max(0, len(collected) - 1), 3),
        "voiceover": str(voiceover.resolve()),
    }


def _silence_tts(segments: list[dict], audio_dir: Path, log, gap: float = GAP_SECONDS) -> dict:
    collected = []
    total = len(segments)
    for index, segment in enumerate(segments, start=1):
        duration = estimate_duration(segment.get("text", ""))
        path = audio_dir / f"{segment['id']}.wav"
        _run([
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono",
            "-t", str(duration), "-c:a", "pcm_s16le", str(path),
        ])
        collected.append({
            "id": segment["id"],
            "index": segment.get("index"),
            "text": segment.get("text", ""),
            "path": str(path.resolve()),
            "duration": duration,
        })
        _emit(log, f"静音占位 {index}/{total} 完成", 10 + int(index / total * 70))
    voiceover = _join_segments(collected, audio_dir, gap)
    return {
        "provider": "silence",
        "segments": collected,
        "total_duration": round(sum(item["duration"] for item in collected) + gap * max(0, len(collected) - 1), 3),
        "voiceover": str(voiceover.resolve()),
    }


def _join_segments(collected: list[dict], audio_dir: Path, gap_seconds: float = GAP_SECONDS) -> Path:
    gap = audio_dir / "_gap.wav"
    _run([
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono",
        "-t", str(max(0.01, gap_seconds)), "-c:a", "pcm_s16le", str(gap),
    ])
    lines = []
    for index, item in enumerate(collected):
        lines.append(f"file '{_concat_escape(item['path'])}'")
        if index < len(collected) - 1 and gap_seconds > 0:
            lines.append(f"file '{_concat_escape(str(gap))}'")
    list_path = audio_dir / "concat.txt"
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    target = audio_dir / "voiceover.wav"
    try:
        _run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(list_path), "-c", "copy", str(target)])
    except AudioError:
        inputs: list[str] = []
        filters: list[str] = []
        for item in collected:
            inputs.extend(["-i", item["path"]])
        gap_count = max(0, len(collected) - 1) if gap_seconds > 0 else 0
        for _ in range(gap_count):
            inputs.extend(["-i", str(gap)])
        for index in range(len(collected)):
            filters.append(f"[{index}:a]")
            if index < len(collected) - 1 and gap_seconds > 0:
                filters.append(f"[{len(collected) + index}:a]")
        count = len(collected) + gap_count
        _run([
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *inputs,
            "-filter_complex", "".join(filters) + f"concat=n={count}:v=0:a=1[out]",
            "-map", "[out]", "-c:a", "pcm_s16le", str(target),
        ])
    return target


def _concat_escape(path: str) -> str:
    return path.replace("'", "'\\''")


def _comfyui_tts(
    project: dict,
    segments: list[dict],
    config: dict,
    audio_dir: Path,
    log,
    gap: float = GAP_SECONDS,
    seed_salt: str = "",
) -> dict:
    """Run a ComfyUI TTS workflow when the user has configured one.

    Workflow convention: the JSON is an API prompt graph; any node whose
    ``inputs`` contains ``text``/``prompt`` receives the segment text.  A
    SaveAudio node's ``filename_prefix`` is set per segment.  This keeps the
    adapter useful without hard-coding one custom node graph.
    """
    import urllib.parse
    import urllib.request

    endpoint = str(config.get("endpoint") or "http://127.0.0.1:8188").rstrip("/")
    workflow_path = _workflow_path(config)
    if not workflow_path:
        raise AudioError("未配置 CosyVoice3 工作流 JSON")
    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    fingerprint = _tts_engine_fingerprint(config)
    total = len(segments)

    def _submit(seg_id: str, text: str) -> str:
        graph = _inject_workflow(
            copy.deepcopy(workflow),
            text,
            seg_id,
            voice=config.get("voice"),
            speed=config.get("speed"),
            model_version=config.get("model_version"),
            seed_salt=seed_salt,
        )
        payload = json.dumps({"prompt": graph, "client_id": f"easel-{uuid.uuid4().hex}"}).encode("utf-8")
        request = urllib.request.Request(
            f"{endpoint}/prompt",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            prompt_id = json.loads(response.read()).get("prompt_id")
        if not prompt_id:
            raise AudioError("ComfyUI 没有返回 prompt_id")
        return prompt_id

    def _download(seg_id: str, prompt_id: str) -> Path:
        output = _wait_comfyui(endpoint, prompt_id, timeout=600)
        audio_entry = _find_audio_output(output)
        if not audio_entry:
            raise AudioError("ComfyUI 工作流没有输出音频")
        query = urllib.parse.urlencode({
            "filename": audio_entry.get("filename", ""),
            "subfolder": audio_entry.get("subfolder", ""),
            "type": audio_entry.get("type", "output"),
        })
        raw = audio_dir / f"{seg_id}{Path(audio_entry.get('filename', '.wav')).suffix or '.wav'}"
        with urllib.request.urlopen(f"{endpoint}/view?{query}", timeout=120) as response:
            raw.write_bytes(response.read())
        attempt_path = audio_dir / f"{seg_id}.wav"
        _normalize_wav(raw, attempt_path, trim_tail=True)
        raw.unlink(missing_ok=True)
        return attempt_path

    # 先批量提交全部待合成段（可复用的跳过），GPU 队列保持满载；
    # 收割按顺序进行，尾部残留的内联换种子重录（重录依赖首次结果，无法预提交）。
    # 用户把语速调快时正常句也会更快，阈值跟着放宽，避免反复重录。
    limit = cps_limit(config)
    pending: list[tuple[int, dict, str]] = []
    for index, segment in enumerate(segments, start=1):
        final_path = audio_dir / f"{segment['id']}.wav"
        if _reusable_segment(audio_dir, segment["id"], segment.get("text", ""), fingerprint, limit):
            _emit(log, f"复用已有分段 {index}/{total}", 10 + int(index / total * 70))
            continue
        prompt_id = _submit(segment["id"], segment.get("text", ""))
        pending.append((index, segment, prompt_id))
        _emit(log, f"已提交队列 {index}/{total}", 10 + int(index / total * 10))
    for index, segment, prompt_id in pending:
        final_path = audio_dir / f"{segment['id']}.wav"
        text = segment.get("text", "")
        # 残留和吞字都是随机的：自检不通过就换种子完整重录一次。
        # 两把都有问题时，取语速更正常的那把（吞字的那把通常明显更快）。
        attempts: list[Path] = []
        chosen: Path | None = None
        for attempt in range(2):
            seg_id = segment["id"] if attempt == 0 else f"{segment['id']}__r{attempt}"
            if attempt == 0:
                attempt_path = _download(seg_id, prompt_id)
            else:
                attempt_path = _download(seg_id, _submit(seg_id, text))
            attempts.append(attempt_path)
            defect = _segment_defect(attempt_path, text, limit)
            if defect is None:
                chosen = attempt_path
                break
            _emit(log, f"第 {index} 段{defect}，换随机种子重录")
        if chosen is None:
            chosen = min(attempts, key=lambda item: speech_cps(item, text) or 99.0)
        if chosen != final_path:
            shutil.copyfile(chosen, final_path)
        for extra in attempts:
            if extra != final_path:
                extra.unlink(missing_ok=True)
        _record_segment_meta(audio_dir, segment["id"], text, fingerprint)
        _emit(log, f"CosyVoice3 {index}/{total} 完成", 10 + int(index / total * 70))
    collected = _collect_segments(segments, audio_dir)
    voiceover = _join_segments(collected, audio_dir, gap)
    return {
        "provider": "local_cosyvoice3",
        "workflow": str(workflow_path),
        "segments": collected,
        "total_duration": round(sum(item["duration"] for item in collected) + gap * max(0, len(collected) - 1), 3),
        "voiceover": str(voiceover.resolve()),
    }


def _tts_engine_fingerprint(config: dict) -> dict:
    """CosyVoice 输出相关的引擎参数；任一变化就不能复用旧分段。"""
    return {
        "kind": "comfyui",
        "voice": str(config.get("voice") or ""),
        "speed": round(float(config.get("speed") or 1.0), 3),
        "model_version": str(config.get("model_version") or ""),
    }


def _reusable_segment(
    audio_dir: Path, segment_id: str, text: str, fingerprint: dict, cps_limit: float = _CPS_LIMIT
) -> bool:
    """断点续跑判定：wav 还在 + 引擎指纹一致 + 文案一致 + 音频本身没毛病。

    最后一条很关键：老版本裁尾逻辑会把语音收尾剪掉（s02 只剩「到底怎么一步步」），
    这类坏分段不重录就永远修不好——重跑时会被当成「已完成」跳过。
    """
    wav = audio_dir / f"{segment_id}.wav"
    if not wav.is_file() or wav.stat().st_size == 0:
        return False
    if read_json(audio_dir / ".engine.json") != fingerprint:
        return False
    text_file = audio_dir / f"{segment_id}.txt"
    if not text_file.is_file() or text_file.read_text(encoding="utf-8") != text:
        return False
    return _segment_defect(wav, text, cps_limit) is None


def _record_segment_meta(audio_dir: Path, segment_id: str, text: str, fingerprint: dict) -> None:
    """分段合成成功后落侧账（文案 + 引擎指纹），供断点续跑判定。"""
    (audio_dir / f"{segment_id}.txt").write_text(text, encoding="utf-8")
    write_json(audio_dir / ".engine.json", fingerprint)


def _workflow_path(config: dict) -> Path | None:
    candidates = []
    if config.get("workflow_path"):
        candidates.append(Path(str(config["workflow_path"])).expanduser())
    if config.get("workflow"):
        name = str(config["workflow"])
        candidates.append(ROOT / "workflows" / (name if name.endswith(".json") else f"{name}.json"))
    for candidate in candidates:
        path = candidate if candidate.is_absolute() else ROOT / candidate
        if path.is_file():
            return path
    return None


def _inject_workflow(graph, text: str, segment_id: str, voice=None, speed=None, model_version=None, seed_salt: str = ""):
    injected = False
    seed = _segment_seed(segment_id, seed_salt)

    def walk(value):
        nonlocal injected
        if isinstance(value, dict):
            inputs = value.get("inputs")
            if isinstance(inputs, dict):
                for key in ("text", "prompt", "string"):
                    if isinstance(inputs.get(key), str):
                        inputs[key] = text
                        injected = True
                if voice:
                    for key in ("voice", "speaker", "voice_name", "speaker_preset"):
                        if key in inputs:
                            inputs[key] = str(voice)
                if speed is not None:
                    for key in ("speed", "rate"):
                        if key in inputs:
                            inputs[key] = float(speed)
                if model_version and "model_version" in inputs:
                    inputs["model_version"] = str(model_version)
                # 每段一个稳定 seed，避免整篇旁白语气一模一样
                for key in ("seed", "noise_seed"):
                    if isinstance(inputs.get(key), int):
                        inputs[key] = seed
                if str(value.get("class_type", "")).lower().startswith("saveaudio"):
                    inputs["filename_prefix"] = f"easel_{segment_id}"
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(graph)
    if not injected:
        raise AudioError("工作流里没有可注入文本的 text/prompt 输入")
    return graph


def _segment_seed(segment_id: str, salt: str = "") -> int:
    """Per-segment seed, kept inside ComfyUI's signed 32-bit range.

    无 salt 时稳定（整篇旁白语气一致）；重录传新 salt 换 seed——
    CosyVoice3 的首词错读与「文本+seed」组合相关，固定 seed 会让
    「仅重录」永远复现同一个错读，换 seed 才能跳出坏读法。
    """
    basis = f"{segment_id}:{salt}" if salt else str(segment_id)
    digest = hashlib.sha256(basis.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) & 0x7FFFFFFF


def _wait_comfyui(endpoint: str, prompt_id: str, timeout: int = 600) -> dict:
    import urllib.request

    deadline = time.time() + timeout
    while time.time() < deadline:
        with urllib.request.urlopen(f"{endpoint}/history/{prompt_id}", timeout=30) as response:
            history = json.loads(response.read())
        if prompt_id in history:
            return history[prompt_id].get("outputs", {})
        time.sleep(1.5)
    raise AudioError("ComfyUI 生成超时")


def _find_audio_output(outputs: dict) -> dict | None:
    for node_output in outputs.values():
        for key in ("audio", "files", "gifs", "images"):
            entries = node_output.get(key) if isinstance(node_output, dict) else None
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if isinstance(entry, dict) and str(entry.get("filename", "")).lower().endswith(
                    (".wav", ".mp3", ".flac", ".ogg", ".m4a")
                ):
                    return entry
    return None
