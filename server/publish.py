#!/usr/bin/env python3
"""Publish metadata, cover, and downloadable package."""

from __future__ import annotations

import shutil
import subprocess
import zipfile
import os
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import workspace
except ImportError:  # running from server/ directly
    import workspace  # type: ignore


def _ffprobe() -> str:
    return shutil.which(os.environ.get("EASEL_FFPROBE", "ffprobe")) or os.environ.get("EASEL_FFPROBE", "ffprobe")


def _duration(path: Path) -> float:
    try:
        result = subprocess.run(
            [
                _ffprobe(), "-v", "error", "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", str(path),
            ],
            capture_output=True, text=True, timeout=60,
        )
        return float((result.stdout or "").strip())
    except Exception:
        return 0.0


def _normalise_tags(value) -> list[str]:
    if isinstance(value, str):
        return [item.strip().lstrip("#") for item in value.replace("，", ",").split(",") if item.strip()]
    if isinstance(value, list):
        return [str(item).strip().lstrip("#") for item in value if str(item).strip()]
    return []


def _copy_cover(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def build_pack(project: dict, template: dict, metadata: dict | None = None) -> dict:
    root = workspace.project_dir(project["id"])
    video = root / "output" / "final.mp4"
    if not video.exists():
        raise FileNotFoundError("找不到 output/final.mp4，请先完成渲染")
    metadata = metadata or {}
    title = str(metadata.get("title") or project.get("name") or "未命名项目").strip()
    description = str(
        metadata.get("description")
        or template.get("description")
        or "由 Easel Motion Studio 生成的视频。"
    ).strip()
    tags = _normalise_tags(metadata.get("tags"))
    if not tags:
        tags = [template.get("name", "视频"), "Easel Motion"]

    cover = root / "publish" / "cover.png"
    if not cover.exists() or cover.stat().st_size == 0:
        cover.unlink(missing_ok=True)
        try:
            try:
                from . import visuals
            except ImportError:
                import visuals  # type: ignore
            # Generate a clean typographic cover. Scene cards already contain their
            # own captions, so using one as the base double-prints text and crops it.
            visuals.build_cover({**project, "name": title}, template, None, lambda *_: None)
        except Exception:
            pass
    if not cover.exists() or cover.stat().st_size == 0:
        cover.unlink(missing_ok=True)
        source = root / "scenes" / "opening.png"
        if not source.exists():
            scenes = sorted((root / "scenes").glob("*.png"))
            source = scenes[0] if scenes else None
        if source and source.exists() and source.stat().st_size > 0:
            try:
                _copy_cover(source, cover)
            except Exception:
                pass
    if not cover.exists() or cover.stat().st_size == 0:
        raise FileNotFoundError("封面生成失败：缺少 scenes/opening.png 或分镜图")

    duration = float((workspace.read_json(root / "timeline.json", {}) or {}).get("duration") or _duration(video))
    data = {
        "title": title,
        "description": description,
        "tags": tags,
        "template": template.get("name", project.get("template_name", "")),
        "template_id": template.get("id", project.get("template_id", "")),
        "duration": duration,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "video": "output/final.mp4",
        "cover": "publish/cover.png",
        "include_video": bool(metadata.get("include_video")),
    }
    workspace.write_json(root / "publish" / "metadata.json", data)
    hashtags = " ".join(f"#{tag}" for tag in tags)
    copy_text = (
        f"# {title}\n\n"
        f"{description}\n\n"
        f"{hashtags}\n\n"
        "## 发布清单\n\n"
        "- [ ] 抖音：9:16 / 3:4 安全区\n"
        "- [ ] 快手：16:9 与 3:4 封面\n"
        "- [ ] 视频号：标题与话题\n"
        "- [ ] B 站：分区、标签、简介\n"
    )
    copy_file = root / "publish" / "copy.md"
    copy_file.write_text(copy_text, encoding="utf-8")

    include_video = bool(data["include_video"])
    pack = root / "publish" / "publish_pack.zip"
    temp_pack = root / "publish" / "publish_pack.tmp.zip"
    try:
        with zipfile.ZipFile(temp_pack, "w", zipfile.ZIP_DEFLATED) as archive:
            if include_video:
                archive.write(video, "final.mp4", compress_type=zipfile.ZIP_STORED)
            archive.write(cover, "cover.png", compress_type=zipfile.ZIP_STORED)
            archive.write(root / "publish" / "metadata.json", "metadata.json")
            archive.write(copy_file, "copy.md")
        with zipfile.ZipFile(temp_pack) as archive:
            if archive.testzip() is not None:
                raise RuntimeError("发布包校验失败：zip 内容损坏")
        os.replace(temp_pack, pack)
    except Exception:
        temp_pack.unlink(missing_ok=True)
        raise

    files = ["cover.png", "metadata.json", "copy.md"]
    if include_video:
        files.insert(0, "final.mp4")
    return {
        "metadata": data,
        "zip_path": str(pack),
        "files": files,
    }


RELEASE_FILE = "release.json"
DEFAULT_CHANNELS = ("抖音", "快手", "视频号", "B站")


def normalize_channels(value) -> list[str]:
    if isinstance(value, str):
        items = [part.strip() for part in value.replace("，", ",").split(",")]
    elif isinstance(value, list):
        items = [str(item).strip() for item in value]
    else:
        items = []
    channels = [item for item in items if item][:8]
    return channels or list(DEFAULT_CHANNELS[:1])


def release(project: dict, channels=None, note: str = "") -> dict:
    """人工确认发布：只在成片与发布包都就绪时写入发布记录。"""
    root = workspace.project_dir(project["id"])
    video = root / "output" / "final.mp4"
    if not video.exists():
        raise FileNotFoundError("找不到 output/final.mp4，先生成成片")
    pack = root / "publish" / "publish_pack.zip"
    if not pack.exists() or pack.stat().st_size == 0:
        raise FileNotFoundError("找不到 publish/publish_pack.zip，先生成发布包")
    try:
        with zipfile.ZipFile(pack) as archive:
            if archive.testzip() is not None:
                raise zipfile.BadZipFile("zip 内容损坏")
    except (zipfile.BadZipFile, OSError) as error:
        raise FileNotFoundError(f"发布包损坏，请重新生成：{error}") from error
    metadata = workspace.read_json(root / "publish" / "metadata.json", {}) or {}
    record = {
        "released_at": datetime.now(timezone.utc).isoformat(),
        "title": metadata.get("title") or project.get("name", ""),
        "duration": float(metadata.get("duration") or _duration(video)),
        "channels": normalize_channels(channels),
        "note": str(note or "").strip()[:200],
        "operator": "manual",
        "video": "output/final.mp4",
        "pack": "publish/publish_pack.zip",
    }
    workspace.write_json(root / "publish" / RELEASE_FILE, record)
    return record


def read_release(project_id: str) -> dict | None:
    return workspace.read_json(workspace.project_dir(project_id) / "publish" / RELEASE_FILE, None)


def revoke(project_id: str) -> bool:
    path = workspace.project_dir(project_id) / "publish" / RELEASE_FILE
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed
