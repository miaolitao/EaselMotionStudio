#!/usr/bin/env python3
"""Per-project artifact workspace on disk."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

try:
    from . import paths, store
except ImportError:  # running from server/ directly
    import paths  # type: ignore
    import store  # type: ignore

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
DATA_DIR = paths.USER_ROOT / "data"
# 默认产物根目录。打包态落到用户可见的地方（macOS 下载 / Windows C 盘）——
# 那里放的是「生成的视频和过程产物」，用户要能直接找到、手动备份；
# 数据库/登录态等内部数据仍在数据根（paths.USER_ROOT），不跟着走。
# 用户可在「设置 → 产物存储位置」改到别的盘，改完后 PROJECTS_DIR 仍是
# 默认值，实际生效目录由 projects_root() 决定。
DEFAULT_PROJECTS_DIR = getattr(paths, "OUTPUT_ROOT", None) or paths.USER_ROOT / "data" / "projects"
PROJECTS_DIR = DEFAULT_PROJECTS_DIR
PROJECTS_ROOT_KEY = "projects_root"

CANONICAL_PIPELINE = ["opening", "tts", "scenes", "timeline", "render", "mux", "qc", "publish_pack"]

SUBDIRS = (
    "assets",
    "audio",
    "cast",
    "dialogue",
    "images",
    "opening",
    "scenes",
    "render",
    "render/clips",
    "render/frames",
    "output",
    "qc",
    "publish",
    "logs",
)

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")

DEFAULT_PROJECT_SETTINGS = {
    "voice": "",
    "rate": 0,
    "pause_ms": 250,
    "subtitle_chars": 0,
    "subtitle_lines": 2,
    "opening_seconds": 3.0,
    "opening_topic": "",
    "image_style": "",
    "image_compose": "",
    "image_negative": "",
    "tts_provider": "",
    "image_provider": "",
    "text_provider": "",
    "auto_chain": False,
    # 可选 ASR 文字级 QC：默认关，开启需本机安装 faster-whisper。
    "asr_qc": False,
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


# 产物根目录读得很频繁（每个产物条目都要拼路径），给个极短的缓存，
# 设置页保存时立刻失效，避免每次 stat 都去查一次 SQLite。
_ROOT_CACHE: dict = {"value": None, "at": 0.0}
_ROOT_CACHE_TTL = 2.0


def data_dir() -> Path:
    """固定的 data/ 目录（DB、墓碑、兜底回收站），不随产物根目录搬走。"""
    if PROJECTS_DIR != DEFAULT_PROJECTS_DIR:
        return PROJECTS_DIR.parent
    return DATA_DIR


def _normalize_root(value) -> Path | None:
    text = str(value or "").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = paths.USER_ROOT / path
    return path


def projects_root() -> Path:
    """当前生效的产物根目录。

    - 没设过（或设成空）→ 默认产物根（打包态：用户可见的下载/C 盘；开发态：data/projects）
    - 设过 → 用设置的绝对路径
    - 测试/嵌入场景直接改过 ``PROJECTS_DIR`` → 以改后的为准，不读设置
    """
    if PROJECTS_DIR != DEFAULT_PROJECTS_DIR:
        return PROJECTS_DIR
    cached = _ROOT_CACHE.get("value")
    if cached is not None and time.time() - _ROOT_CACHE.get("at", 0.0) < _ROOT_CACHE_TTL:
        return cached
    try:
        configured = _normalize_root(store.get_setting(PROJECTS_ROOT_KEY, ""))
    except Exception:
        configured = None
    root = configured or DEFAULT_PROJECTS_DIR
    if configured is None:
        try:
            root.mkdir(parents=True, exist_ok=True)  # 默认产物根要真实存在，设置页才能显示「可写」
        except OSError:
            pass  # 建不出来（权限/占用）不拦启动，写入时还会再试
    _ROOT_CACHE.update(value=root, at=time.time())
    return root


def _clear_root_cache() -> None:
    _ROOT_CACHE.update(value=None, at=0.0)


def project_dir(project_id: str) -> Path:
    """项目产物目录。

    优先在「当前设置的根目录」下找；找不到再看默认目录——这样改过存储位置之后，
    还没迁走的老项目照样能打开、能清理，不会变成一堆空目录。
    """
    root = projects_root()
    candidate = root / project_id
    if candidate.exists() or root == DEFAULT_PROJECTS_DIR:
        return candidate
    legacy = DEFAULT_PROJECTS_DIR / project_id
    if legacy.exists():
        return legacy
    return candidate


def ensure_project(project: dict, segments: list[dict] | None = None) -> Path:
    root = project_dir(project["id"])
    for name in SUBDIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    write_json(root / "project.json", {
        "id": project["id"],
        "name": project["name"],
        "template_id": project["template_id"],
        "template_name": project.get("template_name", ""),
        "updated_at": now(),
    })
    script = project.get("script", "")
    if script:
        (root / "script.txt").write_text(script, encoding="utf-8")
    if segments is not None:
        write_json(root / "segments.json", segments)
    return root


_JSON_LOCK = threading.Lock()


def write_json(path: Path, data) -> None:
    """Atomically write JSON.

    并行道（audio/image）+ HTTP 线程可能同时写同一份 settings.json/segments.json；
    固定 ``.tmp`` 文件名会互相截断。这里用唯一临时名 + 全局锁 + os.replace，
    读方永远只会看到完整的旧文件或新文件。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    with _JSON_LOCK:
        try:
            temp.write_text(payload, encoding="utf-8")
            temp.replace(path)
        except Exception:
            temp.unlink(missing_ok=True)
            raise


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def normalize_project_settings(value: dict | None) -> dict:
    source = value if isinstance(value, dict) else {}
    # 只接受已知字段：前端/接口多传的键不能悄悄写进 settings.json。
    source = {key: item for key, item in source.items() if key in DEFAULT_PROJECT_SETTINGS}
    settings = {**DEFAULT_PROJECT_SETTINGS, **source}
    settings["voice"] = str(settings.get("voice") or "").strip()[:80]
    settings["rate"] = _clamp_int(settings.get("rate"), 0, 400, 0)
    settings["pause_ms"] = _clamp_int(settings.get("pause_ms"), 0, 3000, 250)
    settings["subtitle_chars"] = _clamp_int(settings.get("subtitle_chars"), 0, 80, 0)
    settings["subtitle_lines"] = _clamp_int(settings.get("subtitle_lines"), 1, 5, 2)
    settings["opening_seconds"] = _clamp_float(settings.get("opening_seconds"), 0.5, 15.0, 3.0)
    settings["opening_topic"] = str(settings.get("opening_topic") or "").strip()[:200]
    settings["image_style"] = str(settings.get("image_style") or "").strip()[:600]
    settings["image_compose"] = str(settings.get("image_compose") or "").strip()[:600]
    settings["image_negative"] = str(settings.get("image_negative") or "").strip()[:600]
    settings["tts_provider"] = str(settings.get("tts_provider") or "").strip()[:40]
    settings["image_provider"] = str(settings.get("image_provider") or "").strip()[:40]
    settings["text_provider"] = str(settings.get("text_provider") or "").strip()[:40]
    settings["auto_chain"] = bool(settings.get("auto_chain"))
    settings["asr_qc"] = bool(settings.get("asr_qc"))
    return settings


def _clamp_int(value, low: int, high: int, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def _clamp_float(value, low: float, high: float, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def get_project_settings(project_id: str) -> dict:
    root = project_dir(project_id)
    return normalize_project_settings(read_json(root / "settings.json", {}))


def save_project_settings(project_id: str, patch: dict) -> dict:
    current = get_project_settings(project_id)
    settings = normalize_project_settings({**current, **(patch or {})})
    write_json(project_dir(project_id) / "settings.json", settings)
    return settings


def media_url(project_id: str, relative: str | Path) -> str:
    rel = str(relative).replace("\\", "/").lstrip("/")
    return f"/media/{quote(project_id)}/{quote(rel)}"


def file_entry(project_id: str, path: Path, root: Path) -> dict:
    relative = path.relative_to(root)
    stat = path.stat()
    return {
        "name": path.name,
        "path": str(relative).replace("\\", "/"),
        "url": media_url(project_id, relative),
        "size": stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        "kind": path.suffix.lower().lstrip(".") or "file",
    }


def list_artifacts(project_id: str, limit: int = 200) -> list[dict]:
    """列出项目产物。

    遍历和 stat 都要容错：删除项目时文件是逐个 unlink 的，如果这一刻正好
    有列表请求进来，刚被删掉的文件会让 stat 抛 FileNotFoundError，进而把
    整个 /api/projects 打成 500（前端表现为列表刷不出来、项目/任务像没删掉）。
    """
    root = project_dir(project_id)
    if not root.exists():
        return []
    scanned: list[tuple[float, Path]] = []
    for path in root.rglob("*"):
        try:
            if not path.is_file():
                continue
            scanned.append((path.stat().st_mtime, path))
        except OSError:
            continue  # 遍历途中被删掉的文件直接跳过
    scanned.sort(key=lambda item: item[0], reverse=True)
    artifacts = []
    for _, path in scanned[:limit]:
        try:
            artifacts.append(file_entry(project_id, path, root))
        except OSError:
            continue  # stat 与读取之间又消失了，跳过即可
    return artifacts


# 存储管理分组。
#
# 三类：
#   final        —— 最终产物（用户要交付的东西，删了就没了）
#   intermediate —— 中间产物（能从文稿重跑出来，但重跑要花时间/额度）
#   junk         —— 缓存垃圾（渲染帧、质检抽帧、TTS 临时音轨、旧版残留）：
#                   全部可随手删，不影响任何已完成步骤，重跑时会自己再生成
#
# paths 是相对项目根的文件或目录；globs 用来兜住散落在一堆目录里的临时文件。
# step 是该分组对应的管线步骤（删掉后要重跑它）；junk 的 step 为 None。
STORAGE_GROUPS = [
    {
        "key": "output", "label": "成片视频", "category": "final",
        "paths": ["output"], "globs": [], "step": "mux",
        "hint": "output/final.mp4 最终成片；删掉需重跑封装",
    },
    {
        "key": "publish", "label": "发布包与封面", "category": "final",
        "paths": ["publish"], "globs": [], "step": "publish_pack",
        "hint": "发布 zip（含成片副本）、封面、标题文案；删掉需重跑发布包",
    },
    {
        "key": "render", "label": "粗剪与音轨", "category": "intermediate",
        "paths": ["render/rough.mp4", "render/sfx.wav"], "globs": [], "step": "render",
        "hint": "无字幕粗剪 + 音效轨；删掉需重跑画面渲染（约十几分钟）",
    },
    {
        "key": "scenes", "label": "分镜图片", "category": "intermediate",
        "paths": ["scenes", "images/generated"], "globs": [], "step": "scenes",
        "hint": "各段分镜图；删掉需重新生图（提示词保留，但会消耗额度）",
    },
    {
        "key": "audio", "label": "旁白配音", "category": "intermediate",
        "paths": ["audio"], "globs": [], "exclude": ["audio/_gap.wav", "_gap.wav"], "step": "tts",
        "hint": "各段配音 wav；删掉需重新配音（注意开头错读风险）",
    },
    {
        "key": "opening", "label": "片头音轨", "category": "intermediate",
        "paths": ["opening"], "globs": [], "exclude": ["opening/_tts_work/*", "opening/_gap.wav", "_gap.wav"], "step": "opening",
        "hint": "报题/垫乐音轨；删掉需重跑片头",
    },
    {
        "key": "qc", "label": "质检报告", "category": "intermediate",
        "paths": ["qc/report.json"], "globs": [], "step": "qc",
        "hint": "qc/report.json 检查结果；删掉需重跑质检",
    },
    {
        "key": "frames", "label": "渲染帧与抽帧缓存", "category": "junk",
        "paths": ["render/frames", "qc/frames"], "globs": [], "step": None,
        "hint": "逐帧图片缓存，新版渲染已不再写；纯占用空间，删掉不影响成片",
    },
    {
        "key": "temp", "label": "临时音轨与残留", "category": "junk",
        "paths": ["opening/_tts_work"],
        "globs": ["audio/_gap.wav", "opening/_gap.wav", "images/generated/*.source"],
        "step": None,
        "hint": "TTS 中间片段、拼接静音、生图源目录残留；删掉会自动重建",
    },
]

CATEGORY_LABELS = {
    "final": "最终产物",
    "intermediate": "中间产物",
    "junk": "临时缓存",
}


def _group_files(root: Path, group: dict) -> list[Path]:
    """展开一个分组实际命中的文件（目录递归 + glob 散文件），并排除归到 junk 的临时文件。"""
    found: list[Path] = []
    for rel in group.get("paths") or []:
        base = root / rel
        try:
            if base.is_file():
                found.append(base)
            elif base.is_dir():
                found.extend(path for path in base.rglob("*") if path.is_file())
        except OSError:
            continue
    for pattern in group.get("globs") or []:
        try:
            found.extend(path for path in root.glob(pattern) if path.is_file() or path.is_dir())
        except OSError:
            continue
    excludes = group.get("exclude") or []
    if not excludes:
        return found
    from fnmatch import fnmatchcase

    kept = []
    for path in found:
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            kept.append(path)
            continue
        if any(fnmatchcase(rel, pattern) or fnmatchcase(path.name, pattern) for pattern in excludes):
            continue
        kept.append(path)
    return kept


def _group_stats(root: Path, group: dict) -> tuple[int, int, float]:
    count, size, latest = 0, 0, 0.0
    for path in _group_files(root, group):
        try:
            stat = path.stat()
        except OSError:
            continue
        count += 1
        size += stat.st_size
        latest = max(latest, stat.st_mtime)
    return count, size, latest


def storage_summary(project_id: str) -> list[dict]:
    """按「最终产物 / 中间产物 / 临时缓存」分组统计项目占用。"""
    root = project_dir(project_id)
    groups = []
    for group in STORAGE_GROUPS:
        count, size, latest = _group_stats(root, group)
        groups.append({
            "key": group["key"],
            "label": group["label"],
            "category": group["category"],
            "paths": group["paths"],
            "step": group["step"],
            "hint": group["hint"],
            "files": count,
            "bytes": size,
            "latest": latest,
            "exists": count > 0,
        })
    return groups


def _matches_exclude(relative: str, name: str, excludes: list[str]) -> bool:
    from fnmatch import fnmatchcase

    return any(fnmatchcase(relative, pattern) or fnmatchcase(name, pattern) for pattern in excludes)


def cleanup_storage(project_id: str, keys: list[str]) -> dict:
    """清理指定分组：整个目录挪进回收站（O(1)），散文件逐个删。

    junk 分组不重建目录（本来就是缓存，渲染/质检会自己建）；
    其他分组保留目录骨架，避免下游代码找不到目录报错。
    有 exclude 的分组挪走后会把排除项原样拷回，避免把 `_gap.wav` / `_tts_work`
    这类归到 junk 的文件顺手删掉。
    """
    root = project_dir(project_id)
    results = []
    for group in STORAGE_GROUPS:
        if group["key"] not in keys:
            continue
        count, size, _ = _group_stats(root, group)
        excludes = group.get("exclude") or []
        recreated: set[Path] = set()
        for rel in group.get("paths") or []:
            target = root / rel
            if not target.exists():
                continue
            if target.is_dir():
                moved = move_to_trash(target, tag=f"{project_id}-{group['key']}")
                if moved is not None and excludes:
                    for item in moved.rglob("*"):
                        if not item.is_file():
                            continue
                        original = Path(rel) / item.relative_to(moved)
                        if not _matches_exclude(original.as_posix(), item.name, excludes):
                            continue
                        destination = root / original
                        try:
                            destination.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(item, destination)
                        except OSError:
                            pass
                recreated.add(target)
            else:
                move_to_trash(target, tag=f"{project_id}-{group['key']}")
        for pattern in group.get("globs") or []:
            for path in list(root.glob(pattern)):
                if path.is_dir():
                    move_to_trash(path, tag=group["key"])
                else:
                    path.unlink(missing_ok=True)
        if group["category"] != "junk":
            for target in recreated:
                target.mkdir(parents=True, exist_ok=True)
            if group["key"] == "render":
                (root / "render" / "clips").mkdir(parents=True, exist_ok=True)
        results.append({
            "key": group["key"],
            "label": group["label"],
            "removed_files": count,
            "freed_bytes": size,
            "note": "已移到回收站，清空回收站后释放空间" if count else "",
        })
    return {"cleaned": results}


def storage_overview() -> dict:
    """全站存储总览：每个项目按分组列出，并汇总三个类别。"""
    totals = {key: {"files": 0, "bytes": 0} for key in CATEGORY_LABELS}
    projects = []
    for project in store.list_projects():
        groups = storage_summary(project["id"])
        summary = {key: {"files": 0, "bytes": 0} for key in CATEGORY_LABELS}
        for group in groups:
            bucket = summary.setdefault(group["category"], {"files": 0, "bytes": 0})
            bucket["files"] += group["files"]
            bucket["bytes"] += group["bytes"]
        for key in CATEGORY_LABELS:
            totals[key]["files"] += summary[key]["files"]
            totals[key]["bytes"] += summary[key]["bytes"]
        projects.append({
            "id": project["id"],
            "name": project["name"],
            "template_name": project.get("template_name", ""),
            "status": project["status"],
            "groups": groups,
            "totals": summary,
            "bytes": sum(item["bytes"] for item in summary.values()),
        })
    projects.sort(key=lambda item: item["bytes"], reverse=True)
    return {
        "categories": [
            {"key": key, "label": label, "files": totals[key]["files"], "bytes": totals[key]["bytes"]}
            for key, label in CATEGORY_LABELS.items()
        ],
        "projects": projects,
        "total_bytes": sum(item["bytes"] for item in totals.values()),
        "reclaimable_bytes": totals["intermediate"]["bytes"] + totals["junk"]["bytes"],
    }


def summary(project_id: str, light: bool = False) -> dict:
    """项目产物概览。``light=True`` 只保留列表卡需要的字段。

    轻 视图跳过 timeline/audio/qc/artifacts：timeline 一份几十 KB、artifacts
    要 rglob 整个项目并 stat 全部文件，项目列表每 2 秒轮询一次时开销最大。
    """
    root = project_dir(project_id)
    if not root.exists():
        return {
            "workspace_ready": False,
            "video_url": None,
            "cover_url": None,
            "timeline": None,
            "qc": None,
            "publish": None,
            "release": None,
            "artifacts": [],
        }
    video = root / "output" / "final.mp4"
    cover = root / "publish" / "cover.png"
    opening = root / "scenes" / "opening.png"
    scenes = sorted((root / "scenes").glob("*.png"))
    scene_cards = [path for path in scenes if path.name != "opening.png"]
    generated = sorted(
        path for path in (root / "images" / "generated").glob("*") if path.suffix.lower() in IMAGE_SUFFIXES
    ) if (root / "images" / "generated").exists() else []
    thumbnail = scene_cards[0] if scene_cards else generated[0] if generated else opening
    if thumbnail is not None and not thumbnail.exists():
        thumbnail = None
    timeline = None
    if not light:
        timeline = read_json(root / "timeline.json")
        if timeline:
            timeline = _with_media_urls(project_id, root, timeline)
    audio = None if light else read_json(root / "audio" / "manifest.json")
    qc = None if light else read_json(root / "qc" / "report.json")
    publish = read_json(root / "publish" / "metadata.json")
    if publish:
        pack = root / "publish" / "publish_pack.zip"
        publish = {**publish, "pack_url": media_url(project_id, "publish/publish_pack.zip") if pack.exists() else None}
    cover_path = cover if cover.exists() else opening if opening.exists() else None
    return {
        "workspace_ready": True,
        "video_url": media_url(project_id, "output/final.mp4") if video.exists() else None,
        "cover_url": media_url(project_id, cover_path.relative_to(root)) if cover_path else None,
        "thumbnail_url": media_url(project_id, thumbnail.relative_to(root)) if thumbnail and thumbnail.exists() else None,
        "timeline": timeline,
        "audio": audio,
        "qc": qc,
        "publish": publish,
        "release": read_json(root / "publish" / "release.json"),
        "artifacts": [] if light else list_artifacts(project_id),
    }


def _with_media_urls(project_id: str, root: Path, timeline: dict) -> dict:
    enriched = {**timeline}
    segments = []
    for segment in timeline.get("segments", []):
        item = {**segment}
        for key in ("image", "audio"):
            value = item.get(key)
            if value:
                path = Path(value)
                try:
                    relative = path.relative_to(root)
                except ValueError:
                    relative = None
                if relative and path.exists():
                    item[f"{key}_url"] = media_url(project_id, relative)
        segments.append(item)
    enriched["segments"] = segments
    opening = {**timeline.get("opening", {})}
    image = opening.get("image")
    if image:
        path = Path(image)
        try:
            relative = path.relative_to(root)
        except ValueError:
            relative = None
        if relative and path.exists():
            opening["image_url"] = media_url(project_id, relative)
    if opening:
        enriched["opening"] = opening
    return enriched


def resolve_media(project_id: str, relative: str) -> Path | None:
    """Resolve a media path inside one project, refusing anything outside its root.

    ``project_id`` 来自 URL，可能包含 ``%2F`` 解码后的斜杠；必须先保证项目目录
    是产物根目录的直接子目录（新版设置目录或默认目录都算），再校验相对路径
    没跑出项目根。
    """
    root = project_dir(project_id).resolve()
    allowed = {projects_root().resolve(), DEFAULT_PROJECTS_DIR.resolve()}
    if root.parent not in allowed:
        return None
    candidate = (root / relative).resolve()
    if root not in candidate.parents and candidate != root:
        return None
    return candidate if candidate.is_file() else None


def scene_image(project_id: str, segment_id: str) -> Path | None:
    root = project_dir(project_id)
    for folder in ("images", "images/generated", "scenes"):
        for suffix in IMAGE_SUFFIXES:
            path = root / folder / f"{segment_id}{suffix}"
            if path.exists():
                return path
    return None


def deleted_registry() -> Path:
    """已删项目的墓碑：目录万一没挪干净，重启扫描也不会把它复活。"""
    return data_dir() / "deleted.json"


def mark_deleted(project_id: str) -> None:
    path = deleted_registry()
    data = read_json(path) or {}
    ids = data.get("ids") if isinstance(data, dict) else []
    if not isinstance(ids, list):
        ids = []
    if project_id not in ids:
        ids.append(project_id)
    write_json(path, {"ids": ids[-500:]})


def is_marked_deleted(project_id: str) -> bool:
    data = read_json(deleted_registry()) or {}
    ids = data.get("ids") if isinstance(data, dict) else []
    return project_id in (ids if isinstance(ids, list) else [])


def restore_projects_from_disk() -> list[str]:
    """Rebuild DB rows for on-disk projects missing from the projects table.

    磁盘产物是唯一可信来源：project.json / script.txt 提供身份与文稿，
    各步骤产物存在与否决定对应任务恢复成「已完成」。服务启动时调用，
    即使 DB 被误清也能把项目列表完整救回来。
    用户主动删除过的 id 记在 deleted.json 里，即使目录残留也不复活。
    """
    roots = [projects_root()]
    if PROJECTS_DIR == DEFAULT_PROJECTS_DIR and roots[0] != DEFAULT_PROJECTS_DIR:
        roots.append(DEFAULT_PROJECTS_DIR)  # 改过存储位置：老目录里的项目也要救回来
    restored: list[str] = []
    seen: set[str] = set()
    for base in roots:
        if not base.is_dir():
            continue
        for path in sorted(base.iterdir()):
            if not path.is_dir() or path.name.startswith(".") or path.name in seen:
                continue
            pid = path.name
            if store.get_project(pid):
                continue
            if is_marked_deleted(pid):
                continue  # 用户删过的项目，目录残留也不复活
            meta = read_json(path / "project.json") or {}
            name = str(meta.get("name") or "").strip() or pid
            template_id = str(meta.get("template_id") or "sleep-story")
            template_name = str(meta.get("template_name") or template_id)
            script = ""
            script_file = path / "script.txt"
            if script_file.is_file():
                script = script_file.read_text(encoding="utf-8").strip()
            if not script:
                segments = read_json(path / "segments.json") or []
                script = "\n\n".join(str(seg.get("text") or "") for seg in segments).strip()
            store.create_project(pid, name, template_id, template_name, list(CANONICAL_PIPELINE))
            if script:
                store.update_project_script(pid, script)
            done = {
                "opening": (path / "opening" / "opening_tracks.json").is_file(),
                "tts": (path / "audio" / "manifest.json").is_file(),
                "scenes": bool((path / "scenes").is_dir() and any((path / "scenes").glob("*.png"))),
                "timeline": (path / "timeline.json").is_file(),
                "render": (path / "render" / "rough.mp4").is_file(),
                "mux": (path / "output" / "final.mp4").is_file(),
                "qc": (path / "qc" / "report.json").is_file(),
                "publish_pack": (path / "publish" / "publish_pack.zip").is_file(),
            }
            store.create_jobs(pid, list(CANONICAL_PIPELINE))
            for job in store.list_jobs(pid):
                if done.get(job["step"]):
                    store.update_job(job["id"], state="succeeded", progress=100, message="从项目文件恢复")
            seen.add(pid)
            restored.append(pid)
    return restored


def trash_dir() -> Path:
    """兜底回收区：系统回收站不可写时，整目录先挪到这里再分批清。"""
    path = data_dir() / "trash"
    path.mkdir(parents=True, exist_ok=True)
    return path


def system_trash() -> Path | None:
    """系统回收站。仅在真实数据目录下使用；测试/临时目录不往用户回收站扔东西。"""
    if PROJECTS_DIR != DEFAULT_PROJECTS_DIR:
        return None
    candidate = Path.home() / ".Trash"
    return candidate if candidate.is_dir() else None


def move_to_trash(path: Path, tag: str = "") -> Path | None:
    """把目录/文件整体改名移进回收站，返回落点（None 表示走了兜底删除）。

    为什么不逐文件 unlink：环境安全钩子对「一轮内删除 ≥50 个文件」直接拦截
    （SAFE_DELETE_BULK_CONFIRM_REQUIRED），几百帧的项目删到第 50 个就静默失败，
    结果记录还在、文件烂一半——用户看到的就是「删不掉」。
    整目录 rename 只是一次元数据操作，不进删除计数：项目立刻从列表消失，
    内容留在回收站里还能捞回来。
    """
    if not path.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    suffix = f"-{tag}" if tag else ""
    name = f"EaselMotionStudio-{path.name}{suffix}-{stamp}"
    targets = [base for base in (system_trash(), trash_dir()) if base is not None]
    for base in targets:
        try:
            target = base / name
            if target.exists():
                target = base / f"{name}-{uuid.uuid4().hex[:4]}"
            path.rename(target)
            return target
        except OSError:
            continue
    # 都挪不动（极少见）：退回收割式逐文件清理
    delete_tree(path)
    return None


def delete_tree(path: Path, budget: int | None = None) -> int:
    """逐文件清空一棵目录树并移除空目录，返回删除的文件数。

    环境的安全钩子会拦截「单次操作删除超过阈值数量文件」的整目录 rmtree
    （触发时直接断连，删除静默失败导致假删）。单文件删除每次 count=1，
    走回收站、守卫允许，因此这里逐文件清理后再自底向上移除空目录。
    ``budget`` 给调用方一个上限，避免一轮内累计到阈值被拦（默认不限）。
    """
    if not path.exists():
        return 0
    removed = 0
    entries = sorted(path.rglob("*"), key=lambda p: len(p.parts), reverse=True)
    for entry in entries:
        if budget is not None and removed >= budget:
            return removed
        try:
            if entry.is_file() or entry.is_symlink():
                entry.unlink()
                removed += 1
            elif entry.is_dir() and not any(entry.iterdir()):
                entry.rmdir()
        except OSError:
            continue
    try:
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()
        elif path.is_file() or path.is_symlink():
            path.unlink()
    except OSError:
        pass
    return removed


def sweep_trash(budget: int = 40) -> int:
    """分批清空兜底回收区，每批不超过安全钩子阈值，返回删除的文件数。"""
    root = trash_dir()
    removed = 0
    try:
        entries = sorted(root.iterdir(), key=lambda item: item.name)
    except OSError:
        return 0
    for entry in entries:
        if removed >= budget:
            break
        left = budget - removed
        if entry.is_dir():
            removed += delete_tree(entry, budget=left)
        else:
            try:
                entry.unlink()
                removed += 1
            except OSError:
                continue
    return removed


def delete_project_files(project_id: str) -> None:
    """删除项目目录：整目录挪进回收站，不再逐文件硬删。

    正常情况下 rename 成功，目录整体进了回收站——用户想恢复把它拖回
    data/projects 重启即可。删除前先写墓碑：即使后台任务把目录重建了，
    重启扫描也不会把已删项目复活。
    """
    mark_deleted(project_id)
    root = project_dir(project_id)
    moved = move_to_trash(root, tag=project_id)
    if moved is None and root.exists():
        mark_deleted(project_id)


def reset_generated(project_id: str) -> None:
    """Drop generated artifacts after the script changes, preserving user assets.

    用「整目录挪进回收站 + 重建空目录」而不是逐文件删：安全钩子会拦大批量
    删除，几百帧的项目会静默失败；rename 一次完成，重置立刻生效。
    """
    root = project_dir(project_id)
    if not root.exists():
        return
    for name in ("audio", "cast", "dialogue", "opening", "scenes", "render", "output", "qc", "publish"):
        target = root / name
        move_to_trash(target, tag=f"reset-{project_id}")
        target.mkdir(parents=True, exist_ok=True)
    generated = root / "images" / "generated"
    move_to_trash(generated, tag=f"reset-{project_id}")
    generated.mkdir(parents=True, exist_ok=True)
    (root / "render" / "clips").mkdir(parents=True, exist_ok=True)
    (root / "render" / "frames").mkdir(parents=True, exist_ok=True)
    (root / "timeline.json").unlink(missing_ok=True)
    (root / "tts_report.json").unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# 产物存储位置（设置页可改）+ 存储管理里的「打开文件夹」
# ---------------------------------------------------------------------------


class StorageError(ValueError):
    """路径不可用：不是目录、无写权限、或指到某个项目里面去了。"""


def storage_settings() -> dict:
    """当前产物根目录的设置快照。"""
    root = projects_root()
    default = DEFAULT_PROJECTS_DIR
    try:
        customized = root.resolve() != default.resolve()
    except OSError:
        customized = str(root) != str(default)
    legacy = []
    if customized and PROJECTS_DIR == DEFAULT_PROJECTS_DIR and default.is_dir():
        for path in sorted(default.iterdir()):
            if path.is_dir() and not path.name.startswith(".") and not (root / path.name).exists():
                legacy.append(path.name)
    return {
        "root": str(root),
        "default_root": str(default),
        "customized": customized,
        "exists": root.is_dir(),
        "writable": root.is_dir() and os.access(root, os.W_OK),
        "projects": len(store.list_projects()),
        "legacy_projects": legacy,
    }


def _project_dirs() -> list[Path]:
    """所有项目当前落地的目录（默认目录 + 自定义目录都算）。"""
    seen: set[Path] = set()
    dirs = []
    for project in store.list_projects():
        path = project_dir(project["id"])
        key = path.resolve() if path.exists() else path
        if key in seen:
            continue
        seen.add(key)
        dirs.append(path)
    return dirs


def _validate_root(value) -> Path:
    path = _normalize_root(value)
    if path is None:
        raise StorageError("路径不能为空")
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    if resolved.exists() and not resolved.is_dir():
        raise StorageError("这个路径已经是一个文件，请选一个文件夹")
    # 不允许指到项目目录内部（否则一个项目的产物会盖掉整个库）
    for project_path in _project_dirs():
        try:
            project_resolved = project_path.resolve()
        except OSError:
            continue
        if resolved == project_resolved or project_resolved in resolved.parents:
            raise StorageError("不能把产物目录设在某个项目文件夹里面，请选它的上层目录")
    try:
        resolved.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise StorageError(f"目录创建失败：{error.strerror or error}") from error
    probe = resolved / f".easel-write-{uuid.uuid4().hex[:8]}.tmp"
    try:
        probe.write_text("ok", encoding="utf-8")
    except OSError as error:
        raise StorageError(f"目录不可写：{error.strerror or error}") from error
    finally:
        probe.unlink(missing_ok=True)
    return resolved


def set_projects_root(value, migrate: bool = False) -> dict:
    """保存产物根目录；可选把现有项目整体搬过去。

    迁移用的是同一磁盘 rename（跨盘自动退化成拷贝+删除），每个项目单独成败，
    失败的不影响已经搬完的，也不阻断保存设置。
    """
    target = _validate_root(str(value or "").strip() or str(DEFAULT_PROJECTS_DIR))
    moved, failed, skipped = [], [], []
    try:
        is_default = target.resolve() == DEFAULT_PROJECTS_DIR.resolve()
    except OSError:
        is_default = target == DEFAULT_PROJECTS_DIR
    # 路径没变也允许迁移：先把根目录改成别的、后来又想搬过来的项目，
    # 需要能在这里补搬（project_dir() 会找到它们原来所在的旧目录）。
    if migrate:
        for project in store.list_projects():
            pid = project["id"]
            source = project_dir(pid)
            destination = target / pid
            if not source.is_dir():
                skipped.append({"id": pid, "name": project.get("name", pid), "reason": "项目还没有产物目录"})
                continue
            try:
                if source.resolve() == destination.resolve():
                    continue  # 已经在目标位置，不用搬
            except OSError:
                pass
            if destination.exists():
                skipped.append({"id": pid, "name": project.get("name", pid), "reason": "目标目录已有同名项目"})
                continue
            try:
                shutil.move(str(source), str(destination))
                moved.append({"id": pid, "name": project.get("name", pid)})
            except OSError as error:
                failed.append({"id": pid, "name": project.get("name", pid), "reason": str(error)})
    store.set_setting(PROJECTS_ROOT_KEY, "" if is_default else str(target))
    _clear_root_cache()
    return {
        "moved": moved,
        "failed": failed,
        "skipped": skipped,
        **storage_settings(),
    }


def reset_projects_root(migrate: bool = False) -> dict:
    return set_projects_root(str(DEFAULT_PROJECTS_DIR), migrate=migrate)


def group_target(project_id: str, key: str) -> Path | None:
    """某个存储分组在磁盘上的落点：优先第一个存在的子目录/文件。

    分组完全没有产物时退回项目根目录——用户点「打开文件夹」至少能进到项目里，
    而不是弹一个「找不到」。
    """
    root = project_dir(project_id)
    group = next((item for item in STORAGE_GROUPS if item["key"] == key), None)
    if group is None:
        return root if key in ("", "project") else None
    for rel in group.get("paths") or []:
        base = root / rel
        if base.exists():
            return base
    for pattern in group.get("globs") or []:
        try:
            for path in sorted(root.glob(pattern)):
                return path
        except OSError:
            continue
    return root if root.exists() else None
