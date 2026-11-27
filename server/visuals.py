#!/usr/bin/env python3
"""Procedural scene cards, opening cards, and covers rendered with ffmpeg."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

try:
    from . import paths
except ImportError:  # running from server/ directly
    import paths  # type: ignore

try:
    from .segments import wrap_text
    from .workspace import ensure_project, project_dir
except ImportError:
    from segments import wrap_text
    from workspace import ensure_project, project_dir

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")

PALETTES = {
    "sleep-story": ("0x1c2a44", "0x080b12", "0x8fb4ff"),
    "history-narration": ("0x4a3420", "0x0c0906", "0xe0b36e"),
    "book-excerpt-rhythm": ("0x4a2c44", "0x120a10", "0xd7a6d0"),
    "short-drama": ("0x4e2029", "0x12080b", "0xe58a8a"),
    "product-promo": ("0x1d4a3b", "0x07100c", "0x7fe0b0"),
    "explainer": ("0x1f3f5c", "0x071018", "0x8fc7ff"),
    "data-visualization": ("0x2c3060", "0x080a16", "0xaab2ff"),
}


class VisualError(RuntimeError):
    pass


def build_scene_cards(project: dict, segments: list[dict], template: dict, log) -> list[dict]:
    """Generate one background card per narration segment."""
    root = ensure_project(project, segments)
    canvas = template.get("canvas", {})
    width = int(canvas.get("width") or 960)
    height = int(canvas.get("height") or 720)
    font = find_font()
    c0, c1, accent = palette_for(template.get("id", ""))
    text_dir = root / "scenes" / "_text"
    text_dir.mkdir(parents=True, exist_ok=True)

    title_file = _write_text(
        text_dir / "project_title.txt",
        _wrap_title(project.get("name", "未命名项目"), 18, 2),
    )
    template_file = _write_text(text_dir / "template_name.txt", template.get("name", ""))
    results = []
    total = len(segments)
    for index, segment in enumerate(segments, start=1):
        existing = _source_image(root, segment["id"])
        if existing:
            results.append({
                "id": segment["id"],
                "path": str(existing.resolve()),
                "width": width,
                "height": height,
                "source": "user_image",
            })
            _emit(log, f"使用已有画面 {index}/{total}：{existing.name}", 20 + int(index / total * 60))
            continue

        scene_file = _write_text(text_dir / f"{segment['id']}_scene.txt", f"SCENE {index:02d}")
        number_file = _write_text(text_dir / f"{segment['id']}_number.txt", f"{index:02d}")
        unit = min(width, height)
        filters = [
            "drawgrid=w=iw/12:h=ih/12:t=1:c=white@0.022",
            _drawtext(font, title_file, int(unit * 0.042), "white@0.88", "w*0.06", "h*0.065"),
            _drawtext(font, template_file, int(unit * 0.024), f"{accent}@0.72", "w*0.06", "h*0.065+40"),
            f"drawbox=x=iw*0.06:y=ih*0.155:w=iw*0.075:h=3:color={accent}@0.85:t=fill",
            _drawtext(font, scene_file, int(unit * 0.020), "white@0.42", "w*0.06", "h-h*0.075-text_h"),
            _drawtext(font, number_file, int(unit * 0.220), "white@0.09", "w-text_w-w*0.045", "h-text_h-h*0.055"),
        ]
        output = root / "scenes" / f"{segment['id']}.png"
        _render_gradient_png(width, height, c0, c1, filters, output)
        results.append({
            "id": segment["id"],
            "path": str(output.resolve()),
            "width": width,
            "height": height,
            "source": "procedural",
        })
        _emit(log, f"生成分镜卡 {index}/{total}", 20 + int(index / total * 60))
    return results


def build_opening_card(project: dict, template: dict, log) -> str:
    """Generate the title card used at the head of the video."""
    root = ensure_project(project)
    canvas = template.get("canvas", {})
    width = int(canvas.get("width") or 960)
    height = int(canvas.get("height") or 720)
    font = find_font()
    c0, c1, accent = palette_for(template.get("id", ""))
    text_dir = root / "scenes" / "_text"
    text_dir.mkdir(parents=True, exist_ok=True)
    title = _wrap_title(project.get("name", "未命名项目"), 11, 2)
    title_file = _write_text(text_dir / "opening_title.txt", title)
    template_file = _write_text(text_dir / "opening_template.txt", template.get("name", ""))
    brand_file = _write_text(text_dir / "opening_brand.txt", "EASEL MOTION STUDIO")
    unit = min(width, height)
    filters = [
        "drawgrid=w=iw/12:h=ih/12:t=1:c=white@0.022",
        _drawtext(font, brand_file, int(unit * 0.017), "white@0.45", "w*0.06", "h*0.07"),
        _drawtext(font, title_file, int(unit * 0.072), "white@0.95", "(w-text_w)/2", "(h-text_h)/2-18", line_spacing=int(unit * 0.018)),
        f"drawbox=x=(iw-iw*0.10)/2:y=ih*0.56:w=iw*0.10:h=3:color={accent}@0.85:t=fill",
        _drawtext(font, template_file, int(unit * 0.026), f"{accent}@0.8", "(w-text_w)/2", "h*0.60"),
    ]
    output = root / "scenes" / "opening.png"
    _render_gradient_png(width, height, c0, c1, filters, output)
    _emit(log, "生成片头卡", 80)
    return str(output.resolve())


def build_cast_card(project: dict, template: dict, character: dict, log=None) -> str:
    """Generate a labeled reference card for one drama character."""
    root = ensure_project(project)
    canvas = template.get("canvas", {})
    width = int(canvas.get("width") or 960)
    height = int(canvas.get("height") or 720)
    font = find_font()
    c0, c1, accent = palette_for(template.get("id", ""))
    text_dir = root / "cast" / "_text"
    name_file = _write_text(
        text_dir / f"{character['id']}_name.txt",
        _wrap_title(str(character.get("name") or "角色"), 10, 2),
    )
    label_file = _write_text(text_dir / f"{character['id']}_label.txt", f"CAST {int(character.get('index', 1)):02d}")
    voice_file = _write_text(text_dir / f"{character['id']}_voice.txt", str(character.get("voice") or ""))
    unit = min(width, height)
    filters = [
        "drawgrid=w=iw/12:h=ih/12:t=1:c=white@0.022",
        _drawtext(font, label_file, int(unit * 0.022), f"{accent}@0.85", "w*0.07", "h*0.08"),
        _drawtext(
            font, name_file, int(unit * 0.095), "white@0.96",
            "(w-text_w)/2", "(h-text_h)/2-20", line_spacing=int(unit * 0.02),
        ),
        f"drawbox=x=(iw-iw*0.16)/2:y=ih*0.62:w=iw*0.16:h=3:color={accent}@0.85:t=fill",
        _drawtext(font, voice_file, int(unit * 0.024), "white@0.55", "(w-text_w)/2", "h*0.68"),
    ]
    output = root / "cast" / f"{character['id']}.png"
    _render_gradient_png(width, height, c0, c1, filters, output)
    _emit(log, f"生成角色卡：{character.get('name', '角色')}", 90)
    return str(output.resolve())


def build_cover(project: dict, template: dict, source_image: str | None, log) -> str:
    """Create the 1080x1440 publish cover."""
    root = ensure_project(project)
    font = find_font()
    c0, c1, accent = palette_for(template.get("id", ""))
    text_dir = root / "publish" / "_text"
    text_dir.mkdir(parents=True, exist_ok=True)
    title_file = _write_text(text_dir / "cover_title.txt", _wrap_title(project.get("name", "未命名项目"), 9, 2))
    template_file = _write_text(text_dir / "cover_template.txt", template.get("name", ""))
    brand_file = _write_text(text_dir / "cover_brand.txt", "EASEL MOTION")

    width, height = 1080, 1440
    filters = [
        _drawtext(font, brand_file, 26, "white@0.65", "72", "64"),
        _drawtext(font, template_file, 32, f"{accent}@0.9", "72", "h-560"),
        f"drawbox=x=72:y=h-520:w=86:h=4:color={accent}@0.9:t=fill",
        _drawtext(font, title_file, 78, "white@0.97", "72", "h-455", line_spacing=22),
        _drawtext(font, _write_text(text_dir / "cover_footer.txt", "本地生成 · 发布封面"), 22, "white@0.45", "72", "h-72"),
    ]

    output = root / "publish" / "cover.png"
    source = Path(source_image).expanduser() if source_image else None
    if source and source.is_file():
        base = [
            "crop=iw:ih*0.55:0:ih*0.22",
            "scale=1080:810:force_original_aspect_ratio=increase",
            "crop=1080:810",
            "pad=1080:1440:0:0:color=0x0a0e15",
            "eq=brightness=0.10:saturation=1.25:contrast=1.02",
            "drawbox=x=0:y=780:w=1080:h=60:color=black@0.5:t=fill",
            "drawbox=x=0:y=810:w=1080:h=630:color=0x0a0e15@0.97:t=fill",
        ]
        _run_ffmpeg([
            _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(source), "-vf", ",".join(base + filters), "-frames:v", "1", str(output),
        ])
    else:
        _render_gradient_png(width, height, c0, c1, filters, output)
    _emit(log, "生成发布封面", 90)
    return str(output.resolve())


def find_font() -> str:
    candidates = [
        str(ROOT / "assets" / "fonts" / "NotoSansSC-Black.ttf"),
        str(ROOT / "assets" / "fonts" / "MaShanZheng.ttf"),
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    ]
    for candidate in candidates:
        if Path(candidate).is_file():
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
    raise VisualError("找不到可用的中文字体，请在设置中配置字体文件")


def palette_for(template_id: str) -> tuple[str, str, str]:
    return PALETTES.get(template_id, ("0x1c2a44", "0x080b12", "0x8fb4ff"))


# ---- 视频编码器选择（设置 → 本地运行时 → 视频编码器，或环境变量 EASEL_ENCODER） ---- #

_ENCODER_PROBE: dict = {"key": "", "available": False}


def _videotoolbox_available() -> bool:
    """当前 ffmpeg 是否带 h264_videotoolbox 编码器（结果按二进制缓存）。"""
    ffmpeg = shutil.which(os.environ.get("EASEL_FFMPEG", "ffmpeg")) or os.environ.get("EASEL_FFMPEG", "ffmpeg")
    key = str(ffmpeg)
    if _ENCODER_PROBE.get("key") == key:
        return _ENCODER_PROBE["available"]
    available = False
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=15,
        )
        available = "h264_videotoolbox" in (result.stdout or "")
    except Exception:  # noqa: BLE001 - 探测失败就当作没有
        available = False
    _ENCODER_PROBE["key"] = key
    _ENCODER_PROBE["available"] = available
    return available


def video_codec_args(width: int, height: int, fps: int, crf: int = 22) -> list[str]:
    """返回 ffmpeg 的视频编码参数。

    EASEL_ENCODER：``libx264``（默认）/ ``h264_videotoolbox``（Mac 硬件编码，约快 3-5 倍）
    / ``auto``（Mac 上能用就用硬件）。硬件编码器没有 CRF，用按画布估的码率；
    探测不到编码器时自动回退 libx264，渲染永远不会因为选错编码器而失败。
    """
    choice = (os.environ.get("EASEL_ENCODER") or "libx264").strip().lower()
    if choice in ("h264_videotoolbox", "auto") and _videotoolbox_available():
        bitrate = max(2_500_000, int(width * height * fps * 0.12))
        return ["-c:v", "h264_videotoolbox", "-b:v", str(bitrate)]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf)]


def _render_gradient_png(width: int, height: int, c0: str, c1: str, filters: list[str], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    source = (
        f"gradients=s={width}x{height}:c0={c0}:c1={c1}"
        f":x0=0:y0=0:x1={width}:y1={height}:d=1"
    )
    _run_ffmpeg([
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", source,
        "-frames:v", "1", "-vf", ",".join(filters), str(output),
    ])
    if not output.exists() or output.stat().st_size == 0:
        raise VisualError(f"画面生成失败：{output.name}")


def _drawtext(
    font: str,
    textfile: Path,
    size: int,
    color: str,
    x: str,
    y: str,
    line_spacing: int = 8,
) -> str:
    return (
        f"drawtext=fontfile='{_filter_path(font)}':textfile='{_filter_path(textfile)}'"
        f":fontcolor={color}:fontsize={size}:x={x}:y={y}:line_spacing={line_spacing}"
        ":shadowcolor=black@0.35:shadowx=0:shadowy=2"
    )


def _filter_path(path: str | Path) -> str:
    text = str(path).replace("\\", "/")
    text = text.replace(":", "\\:").replace("'", "\\'")
    return text


def _write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _wrap_title(text: str, max_chars: int, max_lines: int) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_chars:
        return compact
    return wrap_text(compact, max_chars, max_lines)


def _source_image(root: Path, segment_id: str) -> Path | None:
    for folder in ("images", "images/generated"):
        for suffix in IMAGE_SUFFIXES:
            path = root / folder / f"{segment_id}{suffix}"
            if path.is_file():
                return path
    return None


def _run_ffmpeg(command: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        raise VisualError(detail[-1] if detail else "ffmpeg failed")
    return result


def _ffmpeg() -> str:
    return shutil.which(os.environ.get("EASEL_FFMPEG", "ffmpeg")) or os.environ.get("EASEL_FFMPEG", "ffmpeg")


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
