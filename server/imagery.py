#!/usr/bin/env python3
"""Scene-image providers: ComfyUI workflows and OpenAI image generation."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

try:
    from . import paths, visuals, workspace
except ImportError:  # running from server/ directly
    import paths  # type: ignore
    import visuals  # type: ignore
    import workspace  # type: ignore

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


class ImageError(RuntimeError):
    pass


# prompts.json：项目目录下 images/prompts.json，{"s01": "自定义提示词", ...}
# 空字符串视为「未自定义」。用户在提示词面板编辑后持久化，所有生图引擎共用。
PROMPTS_FILE = "prompts.json"

# 默认画面配方：中文描述，沿用旧版 Easel 睡前故事的视觉骨架
# （深蓝夜空 + 金色月光 + 厚涂插画 + 古装人物 + 上三分之一留白）。
# 结构固定为三段：风格 → 画面内容（一句）→ 构图约束 → 避免出现（负面词）。
# 实测 agnes / Qwen-Image 对中文风格串的理解同样稳，改中文后出图风格与英文版一致。
DEFAULT_IMAGE_STYLE = (
    "震撼的中国水墨奇幻插画，深蓝宝石色的夜空，金色月光，色彩浓郁饱满的电影质感，"
    "细节精致，专辑封面级品质，人物面部情绪饱满，中国古代汉服人物，厚涂插画质感，"
    "非写实照片"
)
DEFAULT_IMAGE_COMPOSE = (
    "特写人像，人脸位于画面中下部，画面上三分之一留作深蓝夜空和薄云，电影感，"
    "画面里不要出现文字"
)
DEFAULT_IMAGE_NEGATIVE = (
    "文字，水印，字母，灰白，单色，泛黄，暗淡，平光，模糊，畸形，现代物品，"
    "写实照片，3D 渲染，现代服装，现代室内"
)
NEGATIVE_LABEL = "避免出现："

# 风格预设：面板上点一下把三段配方填进去（不会自动保存）。
# 自由文本看不出「现在到底是哪个风格」，所以给常见几种命名归类，
# 当前文本与某个预设完全一致时，面板就显示这个名字。
STYLE_PRESETS = [
    {
        "id": "moon-blue",
        "name": "深蓝月夜",
        "desc": "深蓝夜空 + 金色月光，旧版睡前故事的默认味",
        "style": DEFAULT_IMAGE_STYLE,
        "compose": DEFAULT_IMAGE_COMPOSE,
        "negative": DEFAULT_IMAGE_NEGATIVE,
    },
    {
        "id": "warm-candle",
        "name": "暖黄烛光",
        "desc": "暖棕夜色 + 烛火金光，更暖、更像说书",
        "style": (
            "温暖的中国水墨奇幻插画，暖棕色和琥珀色的夜色，烛火与油灯的暖黄光晕，"
            "色彩浓郁饱满的电影质感，细节精致，专辑封面级品质，人物面部情绪饱满，"
            "中国古代汉服人物，厚涂插画质感，非写实照片"
        ),
        "compose": (
            "中近景，人物位于画面中部偏下，四周留出昏暗空间和光晕，电影感，"
            "画面里不要出现文字"
        ),
        "negative": (
            "文字，水印，字母，灰白，单色，泛蓝，过曝，平光，模糊，畸形，现代物品，"
            "写实照片，3D 渲染，现代服装，现代室内"
        ),
    },
    {
        "id": "ink-grey",
        "name": "青灰水墨",
        "desc": "冷青灰 + 大量留白，更清冷的水墨淡彩",
        "style": (
            "清冷的中国水墨淡彩插画，青灰色与雾蓝色的夜色，薄雾与远山，"
            "大面积留白，墨色浓淡层次丰富，中国古代汉服人物，纸本质感，非写实照片"
        ),
        "compose": (
            "中景人物剪影，位于画面右侧三分之一，左侧与上方留出大面积空白，"
            "画面里不要出现文字"
        ),
        "negative": (
            "文字，水印，字母，鲜艳，高饱和，暖黄，模糊，畸形，现代物品，"
            "写实照片，3D 渲染，现代服装，现代室内"
        ),
    },
]
SUBJECT_LIMIT = 60  # 中文一句画面线索，约等于旧版手写英文主体句的信息量


def prompt_parts(project: dict, template: dict) -> dict:
    """当前生效的画面配方：风格 / 构图 / 负面词（项目设置 > 模板 > 内置默认）。"""
    settings = workspace.get_project_settings(project["id"])
    template = template or {}

    def pick(key: str, fallback: str) -> str:
        return (
            str(settings.get(key) or "").strip()
            or str(template.get(key) or "").strip()
            or fallback
        )

    return {
        "style": pick("image_style", DEFAULT_IMAGE_STYLE),
        "compose": pick("image_compose", DEFAULT_IMAGE_COMPOSE),
        "negative": pick("image_negative", DEFAULT_IMAGE_NEGATIVE),
    }


def template_parts(template: dict) -> dict:
    """模板自带的配方（用于面板上「恢复模板默认」）。"""
    template = template or {}
    return {
        "style": str(template.get("image_style") or "").strip() or DEFAULT_IMAGE_STYLE,
        "compose": str(template.get("image_compose") or "").strip() or DEFAULT_IMAGE_COMPOSE,
        "negative": str(template.get("image_negative") or "").strip() or DEFAULT_IMAGE_NEGATIVE,
    }


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def style_preset(style: str) -> dict:
    """当前风格文本对应的预设（没有就返回空 dict）。"""
    target = _norm(style)
    for preset in STYLE_PRESETS:
        if _norm(preset["style"]) == target:
            return preset
    return {}


def recipe_state(project: dict, template: dict) -> dict:
    """这套配方现在「是什么、从哪来」——给面板顶上那行状态用。

    sources: 每栏来自 project（本项目改过）/ template（模板自带）/ default（内置默认）。
    """
    settings = workspace.get_project_settings(project["id"]) or {}
    tpl = template_parts(template)
    parts = prompt_parts(project, template)
    sources = {}
    for key in ("style", "compose", "negative"):
        if str(settings.get(f"image_{key}") or "").strip():
            sources[key] = "project"
        elif str((template or {}).get(f"image_{key}") or "").strip():
            sources[key] = "template"
        else:
            sources[key] = "default"
    custom = any(_norm(parts[key]) != _norm(tpl[key]) for key in ("style", "compose", "negative"))
    preset = style_preset(parts["style"])
    template_name = str((template or {}).get("name") or "").strip()
    if custom:
        source_label = "本项目改过"
    elif template_name:
        source_label = f"{template_name} 模板默认"
    else:
        source_label = "内置默认"
    return {
        "custom": custom,
        "sources": sources,
        "preset": preset.get("id", ""),
        "preset_name": preset.get("name", ""),
        "style_label": preset.get("name", "") or "自定义风格",
        "source_label": source_label,
        "template_name": template_name,
    }


def load_prompt_overrides(project_id: str) -> dict:
    root = workspace.project_dir(project_id)
    data = workspace.read_json(root / "images" / PROMPTS_FILE, default={})
    if not isinstance(data, dict):
        return {}
    return {
        str(key): str(value or "").strip()
        for key, value in data.items()
        if isinstance(key, str) and str(value or "").strip()
    }


def save_prompt_overrides(project_id: str, overrides: dict, reset_ids: list[str] | None = None) -> dict:
    """保存分镜自定义词；``reset_ids`` 里的分镜显式清除覆盖，回到自动生成。"""
    cleaned = {
        str(key): str(value or "").strip()[:2000]
        for key, value in (overrides or {}).items()
        if isinstance(key, str) and str(value or "").strip()
    }
    root = workspace.project_dir(project_id)
    path = root / "images" / PROMPTS_FILE
    if reset_ids:
        current = load_prompt_overrides(project_id)
        for key in reset_ids:
            current.pop(str(key), None)
        cleaned = {**current, **cleaned}
    (root / "images").mkdir(parents=True, exist_ok=True)
    if cleaned:
        workspace.write_json(path, cleaned)
    else:
        path.unlink(missing_ok=True)
    return cleaned


def _subject_line(segment: dict) -> str:
    """从旁白里取一小段当画面内容：只描述这一镜看到的东西，不整段念稿。

    旧版是手写英文主体句；这里没做翻译，直接给中文画面线索，长度压到一句以内，
    避免长旁白把风格词权重冲淡（这是上一个版本画面跑偏的主因）。
    """
    text = re.sub(r"\s+", " ", str(segment.get("text") or "")).strip()
    if len(text) > SUBJECT_LIMIT:
        cut = text[:SUBJECT_LIMIT]
        # 先按句末标点收尾（画面描述断在半句最难看），实在没有才退到逗号
        for marks in (("。", "！", "？", "；", ";", ".", "!", "?"), ("，", ",", "、")):
            for mark in marks:
                at = cut.rfind(mark)
                if at >= SUBJECT_LIMIT * 0.55:
                    cut = cut[:at + 1]
                    break
            if len(cut) <= SUBJECT_LIMIT and cut and cut[-1] in marks:
                break
        text = cut.strip() or text[:SUBJECT_LIMIT]
    return f"画面内容：{text}" if text else ""


def build_prompt(project: dict, segment: dict, template: dict, config: dict) -> str:
    """生图提示词：分镜自定义 > 风格 / 构图 / 负面词三段式（项目 > 模板 > 默认）。

    结构与旧版 Easel 一致：风格 → 画面内容（一句） → 构图约束 → 避免出现的负面词。
    """
    overrides = load_prompt_overrides(project["id"])
    custom = overrides.get(segment["id"], "")
    if custom:
        return _with_suffix(custom, config)
    return _auto_prompt(project, segment, template, config)


def _auto_prompt(project: dict, segment: dict, template: dict, config: dict) -> str:
    """忽略分镜自定义词、只用「风格 + 画面 + 构图 + 负面词」拼出来的那一条。"""
    parts = prompt_parts(project, template)
    lines = [parts["style"], _subject_line(segment), parts["compose"]]
    if parts["negative"]:
        lines.append(f"{NEGATIVE_LABEL}{parts['negative']}")
    return _with_suffix("\n".join(line for line in lines if line), config)


def _with_suffix(prompt: str, config: dict) -> str:
    suffix = str((config or {}).get("prompt_suffix") or "").strip()
    parts = [prompt]
    if suffix:
        parts.append(suffix)
    return "\n".join(parts)[:2000]


def build_scene_prompts(project: dict, segments: list[dict], template: dict, config: dict) -> list[dict]:
    """所有分镜的提示词预览（dry-run，不生图），供提示词面板展示与编辑。

    多返回一份 ``auto_prompt``：清掉自定义词后会自动回到的那条，面板「重置」时直接回显。
    """
    overrides = load_prompt_overrides(project["id"])
    entries = []
    for segment in segments:
        entries.append({
            "id": segment["id"],
            "index": segment.get("index"),
            "text": segment.get("text", ""),
            "prompt": build_prompt(project, segment, template, config),
            "auto_prompt": _auto_prompt(project, segment, template, config),
            "custom": bool(overrides.get(segment["id"])),
        })
    return entries


def generate_scene_images(project: dict, segments: list[dict], template: dict, config: dict, log) -> list[dict]:
    """Generate model images, then let visuals record every scene card.

    Existing ``images/sNN.*`` files are always preserved.  A provider failure
    falls back to procedural cards so a project can still be rendered offline.
    """
    root = workspace.ensure_project(project, segments)
    image_config = (config or {}).get("providers", {}).get("image", {})
    active = image_config.get("active", "procedural_cards")
    provider = image_config.get(active) if isinstance(image_config.get(active), dict) else {}
    provider_type = provider.get("type", "")

    if provider_type not in ("comfyui", "api", "agnes"):
        return visuals.build_scene_cards(project, segments, template, log)

    pending = [segment for segment in segments if not _existing_image(root, segment["id"])]
    if not pending:
        return visuals.build_scene_cards(project, segments, template, log)

    try:
        if provider_type == "comfyui":
            _comfyui_images(project, pending, template, provider, root, log)
        elif provider_type == "agnes":
            _agnes_images(project, pending, template, provider, root, log)
        else:
            _openai_images(project, pending, template, provider, root, log)
    except Exception as error:  # provider failures must not block a local render
        label = {"comfyui": "ComfyUI 生图", "agnes": "agnes 生图"}.get(provider_type, "OpenAI 生图")
        _emit(log, f"{label}不可用，回退程序化分镜卡（{error}）", 20)
    return visuals.build_scene_cards(project, segments, template, log)


def regenerate_scene_image(
    project: dict,
    segment: dict,
    template: dict,
    config: dict,
    log,
    prompt: str | None = None,
) -> dict:
    """重新生成单个分镜图：删旧图 -> 当前引擎重出一张 -> 保持 scenes 卡与时间轴一致。

    只有模型生图引擎（ComfyUI / agnes / OpenAI）支持；程序化分镜卡是确定性渲染，
    重生成不会有任何变化，直接报错提示。
    带 ``prompt`` 时先把它持久化为该分镜的自定义提示词，本次及以后的重生成共用。
    """
    if prompt is not None and str(prompt).strip():
        save_prompt_overrides(project["id"], {segment["id"]: str(prompt)})
    root = workspace.ensure_project(project)
    image_config = (config or {}).get("providers", {}).get("image", {})
    active = image_config.get("active", "procedural_cards")
    provider = image_config.get(active) if isinstance(image_config.get(active), dict) else {}
    provider_type = provider.get("type", "")
    if provider_type not in ("comfyui", "api", "agnes"):
        raise ImageError("当前是程序化分镜卡（无模型参与），重新生成不会变化；请先在设置里选择模型生图引擎")

    for suffix in IMAGE_SUFFIXES:
        user_image = root / "images" / f"{segment['id']}{suffix}"
        if user_image.is_file() and user_image.stat().st_size > 0:
            raise ImageError("该分镜使用的是手动导入的图片，重新生成不会覆盖它")

    generated_dir = root / "images" / "generated"
    for suffix in IMAGE_SUFFIXES + (".source",):
        (generated_dir / f"{segment['id']}{suffix}").unlink(missing_ok=True)

    # 换一个随机 seed：同样的提示词也能出不一样的图（agnes/OpenAI 本身每次都不同）。
    seed = random.randint(1, 0x7FFFFFFF)
    if provider_type == "comfyui":
        _comfyui_images(project, [segment], template, provider, root, log, seed=seed)
    elif provider_type == "agnes":
        _agnes_images(project, [segment], template, provider, root, log)
    else:
        _openai_images(project, [segment], template, provider, root, log)

    fresh = generated_dir / f"{segment['id']}.png"
    if not fresh.is_file() or fresh.stat().st_size == 0:
        raise ImageError("重新生成失败：引擎没有产出图片")
    # 旧时间轴可能引用的是回退的程序化卡（scenes/sXX.png）；同步覆盖保证旧时间轴也吃到新图。
    card = root / "scenes" / f"{segment['id']}.png"
    if card.is_file():
        shutil.copyfile(fresh, card)
    _emit(log, f"分镜 {segment.get('index', segment['id'])} 已重新生成")
    return {"id": segment["id"], "path": str(fresh.resolve()), "seed": seed}


def _existing_image(root: Path, segment_id: str) -> Path | None:
    for folder in ("images", "images/generated"):
        for suffix in IMAGE_SUFFIXES:
            path = root / folder / f"{segment_id}{suffix}"
            if path.is_file() and path.stat().st_size > 0:
                return path
    return None


def _comfyui_images(
    project: dict,
    segments: list[dict],
    template: dict,
    config: dict,
    root: Path,
    log,
    seed: int | None = None,
) -> None:
    endpoint = str(config.get("endpoint") or "http://127.0.0.1:8188").rstrip("/")
    workflow_path = _workflow_path(config)
    if not workflow_path:
        raise ImageError("未配置 Qwen-Image 工作流 JSON")
    workflow = json.loads(workflow_path.read_text(encoding="utf-8"))
    total = len(segments)
    # 先把全部工作流批量提交进 ComfyUI 队列，再统一收割：
    # GPU 队列保持满载，消掉原来「提交→干等→再提交」的段间空档
    queued: list[tuple[int, dict, str]] = []
    for index, segment in enumerate(segments, start=1):
        prompt = build_prompt(project, segment, template, config)
        graph = _inject_workflow(
            copy.deepcopy(workflow), prompt, segment["id"],
            str(config.get("size") or ""), _model_overrides(config), seed=seed,
            negative=prompt_parts(project, template)["negative"],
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
            raise ImageError("ComfyUI 没有返回 prompt_id")
        queued.append((index, segment, prompt_id))
        _emit(log, f"已提交队列 {index}/{total}", 10 + int(index / total * 10))
    for index, segment, prompt_id in queued:
        outputs = _wait_comfyui(endpoint, prompt_id, timeout=900)
        entry = _find_image_output(outputs)
        if not entry:
            raise ImageError("ComfyUI 工作流没有输出图片")
        query = urllib.parse.urlencode({
            "filename": entry.get("filename", ""),
            "subfolder": entry.get("subfolder", ""),
            "type": entry.get("type", "output"),
        })
        generated_dir = root / "images" / "generated"
        generated_dir.mkdir(parents=True, exist_ok=True)
        # 唯一临时名：放弃等待的僵尸线程和串行重试不会互踩同一个 .source 文件
        raw = generated_dir / f"{segment['id']}.{uuid.uuid4().hex[:8]}.source"
        with urllib.request.urlopen(f"{endpoint}/view?{query}", timeout=180) as response:
            raw.write_bytes(response.read())
        _normalize_image(raw, generated_dir / f"{segment['id']}.png")
        raw.unlink(missing_ok=True)
        _emit(log, f"Qwen-Image 分镜 {index}/{total} 完成", 20 + int(index / total * 60))


def _openai_images(
    project: dict,
    segments: list[dict],
    template: dict,
    config: dict,
    root: Path,
    log,
) -> None:
    api_key = _api_key(config)
    if not api_key:
        raise ImageError("未设置 OPENAI_API_KEY")
    endpoint = str(config.get("endpoint") or "https://api.openai.com/v1/images/generations")
    model = str(config.get("model") or "gpt-image-1")
    size = _image_size(template, config)
    total = len(segments)
    generated_dir = root / "images" / "generated"
    generated_dir.mkdir(parents=True, exist_ok=True)
    workers = max(1, min(4, int(config.get("workers") or config.get("concurrency") or 2)))

    def one(segment: dict) -> None:
        payload = json.dumps({
            "model": model,
            "prompt": build_prompt(project, segment, template, config),
            "size": size,
            "n": 1,
        }).encode("utf-8")
        attempt_seed = uuid.uuid4().hex[:8]
        started_at = time.monotonic()
        for attempt in range(4):
            if time.monotonic() - started_at > _SEGMENT_SOFT_BUDGET_S:
                raise ImageError(f"{segment['id']} 生图耗时超过 {_SEGMENT_SOFT_BUDGET_S:.0f}s 预算（持续限流/挂起）")
            request = urllib.request.Request(
                endpoint,
                data=payload,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    result = json.loads(response.read())
                break
            except urllib.error.HTTPError as error:
                if error.code != 429 or attempt == 3:
                    raise
                retry_after = error.headers.get("Retry-After") if error.headers else None
                try:
                    wait = min(60.0, float(retry_after))
                except (TypeError, ValueError):
                    wait = min(45.0, 5.0 * (2 ** attempt))
                _emit(log, f"OpenAI 生图限流（429），{wait:.0f}s 后重试 {segment['id']}（第 {attempt + 1}/3 次）")
                time.sleep(wait)
        entries = result.get("data") or []
        if not entries:
            raise ImageError("OpenAI 图片接口没有返回图片")
        entry = entries[0]
        # 唯一临时名：放弃等待的僵尸线程和串行重试不会互踩同一个 .source 文件
        raw = generated_dir / f"{segment['id']}.{attempt_seed}.source"
        if entry.get("b64_json"):
            raw.write_bytes(base64.b64decode(entry["b64_json"]))
        elif entry.get("url"):
            with urllib.request.urlopen(entry["url"], timeout=180) as response:
                raw.write_bytes(response.read())
        else:
            raise ImageError("OpenAI 图片响应缺少 b64_json/url")
        _normalize_image(raw, generated_dir / f"{segment['id']}.png")
        raw.unlink(missing_ok=True)

    failed: list[str] = _run_image_pool(
        one,
        segments,
        log,
        label="OpenAI",
        workers=workers,
        progress_base=20,
        progress_span=60,
    )
    # 失败段串行慢速重试（与 agnes 同一套兜底）：降并发避开限流窗口，硬截止防挂起。
    for segment_id in list(failed):
        segment = next(item for item in segments if item["id"] == segment_id)
        for retry in range(3):
            try:
                time.sleep(8.0)
                _call_with_deadline(
                    lambda seg=segment: one(seg),
                    _SEGMENT_HARD_DEADLINE_S,
                    what=f"OpenAI {segment_id} 串行重试",
                )
                failed.remove(segment_id)
                _emit(log, f"OpenAI 分镜 {segment_id} 重试成功")
                break
            except Exception as error:  # noqa: BLE001
                _emit(log, f"OpenAI 分镜 {segment_id} 重试 {retry + 1}/3 仍失败（{error}）")
    if failed:
        raise ImageError(f"{len(failed)} 段生图失败（{', '.join(failed)}），已回退程序化卡；稍后可单张重生成")
    _sweep_stale_sources(generated_dir)


# 生图单段的软预算（段内 429 重试循环自查）与硬截止（收割侧强制放弃）。
# 实测 agnes 正常一段 10~20s；预算要覆盖 4 次请求 + 3 次退避的合法最坏路径。
_SEGMENT_SOFT_BUDGET_S = 420.0
_SEGMENT_HARD_DEADLINE_S = 600.0
_POOL_HEARTBEAT_S = 60.0


def _call_with_deadline(fn, timeout: float, *, what: str) -> None:
    """在守护线程里跑 fn，超过 timeout 就放弃等待并抛错。

    线程无法被杀死：卡死的线程（DNS 解析挂起、socket 假活等）会成为
    守护线程悄悄留在后台，绝不拖住流水线与进程退出。
    """
    box: dict = {}

    def runner():
        try:
            fn()
            box["ok"] = True
        except BaseException as error:  # noqa: BLE001 - 原样转交主线程
            box["error"] = error

    thread = threading.Thread(target=runner, daemon=True, name=f"img-deadline-{what}")
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise ImageError(f"{what} 超过 {timeout:.0f}s 无响应（疑似网络挂起），放弃等待")
    if "error" in box:
        raise box["error"]


def _run_image_pool(
    one,
    segments: list[dict],
    log,
    *,
    label: str,
    workers: int,
    progress_base: int,
    progress_span: int,
    segment_deadline: float = _SEGMENT_HARD_DEADLINE_S,
    heartbeat: float = _POOL_HEARTBEAT_S,
) -> list[str]:
    """并发执行单段生图，返回失败段 id 列表。

    加固要点（2026-11-26 生图线程卡死事故）：
    - 收割侧强制截止：单段超过 segment_deadline 直接放弃等待转串行重试，
      不再出现「一张卡住整批停摆 16 分钟」。
    - 心跳日志：超过 heartbeat 没有任何段完成就点名还在等谁，日志不再沉默。
    - 守护线程 + 信号量限流：卡死的线程不会阻止进程退出。
    """
    results: dict[str, object] = {}
    state_lock = threading.Lock()
    abandoned: set[str] = set()
    sem = threading.Semaphore(max(1, workers))

    def worker(segment: dict) -> None:
        seg_id = segment["id"]
        sem.acquire()
        try:
            with state_lock:
                if seg_id in abandoned:
                    return
            one(segment)
            with state_lock:
                results.setdefault(seg_id, "ok")
        except Exception as error:  # noqa: BLE001 - 失败收集后集中串行重试
            with state_lock:
                results.setdefault(seg_id, str(error) or type(error).__name__)
        finally:
            sem.release()

    threads = {
        segment["id"]: threading.Thread(target=worker, args=(segment,), daemon=True, name=f"{label}-{segment['id']}")
        for segment in segments
    }
    for thread in threads.values():
        thread.start()

    deadline_at = {s["id"]: time.monotonic() + segment_deadline for s in segments}
    remaining = set(deadline_at)
    total = len(segments)
    finished_count = 0
    last_activity = time.monotonic()
    while remaining:
        finished = [sid for sid in remaining if sid in results]
        for sid in finished:
            remaining.discard(sid)
            finished_count += 1
            outcome = results[sid]
            if outcome != "ok":
                _emit(log, f"{label} 分镜 {sid} 失败（{outcome}），稍后串行重试")
            _emit(log, f"{label} 分镜 {finished_count}/{total} 完成", progress_base + int(finished_count / total * progress_span))
            last_activity = time.monotonic()
        if not remaining:
            break
        now = time.monotonic()
        expired = [sid for sid in remaining if now > deadline_at[sid]]
        for sid in expired:
            remaining.discard(sid)
            with state_lock:
                abandoned.add(sid)
            _emit(log, f"{label} 分镜 {sid} 超过 {segment_deadline:.0f}s 无响应，放弃等待转串行重试")
            last_activity = time.monotonic()
        if remaining and now - last_activity > heartbeat:
            _emit(log, f"{label} 仍在等待 {len(remaining)} 段：{', '.join(sorted(remaining))}（已等 {now - last_activity:.0f}s 无进展）")
            last_activity = now
        time.sleep(min(2.0, max(0.2, heartbeat / 10)))
    return [sid for sid, outcome in results.items() if outcome != "ok"] + sorted(abandoned - set(results))


def _sweep_stale_sources(generated_dir: Path) -> None:
    """清理中间文件：png 已转出的 .source 残留直接删掉。

    临时名可能是 ``s01.source`` 也可能是带尝试种子的 ``s01.<seed>.source``；
    分段 id 不含点号，取第一段 stem 即可定位最终 png。
    """
    if not generated_dir.is_dir():
        return
    for raw in generated_dir.glob("*.source"):
        target = generated_dir / f"{raw.name.split('.')[0]}.png"
        if target.is_file() and target.stat().st_size > 0:
            raw.unlink(missing_ok=True)


def _agnes_images(
    project: dict,
    segments: list[dict],
    template: dict,
    config: dict,
    root: Path,
    log,
) -> None:
    """OpenAI-compatible agnes-image endpoint with a small worker pool."""
    def resolve(value: str | None, env_name: str) -> str:
        text = str(value or "").strip()
        if text.startswith("env:"):
            text = os.environ.get(text[4:], "").strip()
        return text or os.environ.get(env_name, "").strip()

    base = resolve(config.get("endpoint"), "IMG_BASE_URL").rstrip("/")
    model = resolve(config.get("model"), "IMG_MODEL")
    key = resolve(config.get("auth"), "IMG_API_KEY")
    if not base or not model or not key:
        raise ImageError("未配置 IMG_BASE_URL / IMG_MODEL / IMG_API_KEY")
    endpoint = base if base.endswith("/images/generations") else f"{base}/images/generations"
    size = str(config.get("size") or "1152x768")
    workers = max(1, min(8, int(config.get("workers") or 3)))
    generated_dir = root / "images" / "generated"
    generated_dir.mkdir(parents=True, exist_ok=True)

    def one(segment: dict) -> str:
        target = generated_dir / f"{segment['id']}.png"
        if target.is_file() and target.stat().st_size > 0:
            return segment["id"]
        payload = json.dumps({
            "model": model,
            "prompt": build_prompt(project, segment, template, config),
            "size": size,
            "n": 1,
        }).encode("utf-8")
        header_name = os.environ.get("IMG_API_KEY_HEADER", "").strip()
        headers = {"Content-Type": "application/json"}
        headers[header_name if header_name else "Authorization"] = key if header_name else f"Bearer {key}"
        # 429 限流退避重试：读 Retry-After，没有就指数退避；其余错误直接抛。
        # 段内软预算：超过预算说明一直被限流/挂起，放弃本段交给串行重试，不让一张图拖死整批。
        started_at = time.monotonic()
        for attempt in range(4):
            if time.monotonic() - started_at > _SEGMENT_SOFT_BUDGET_S:
                raise ImageError(f"{segment['id']} 生图耗时超过 {_SEGMENT_SOFT_BUDGET_S:.0f}s 预算（持续限流/挂起）")
            request = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    result = json.loads(response.read())
                break
            except urllib.error.HTTPError as error:
                if error.code != 429 or attempt == 3:
                    raise
                retry_after = error.headers.get("Retry-After") if error.headers else None
                try:
                    wait = min(60.0, float(retry_after))
                except (TypeError, ValueError):
                    wait = min(45.0, 5.0 * (2 ** attempt))
                _emit(log, f"agnes 限流（429），{wait:.0f}s 后重试 {segment['id']}（第 {attempt + 1}/3 次）")
                time.sleep(wait)
        entries = result.get("data") or []
        if not entries:
            raise ImageError("agnes 图片接口没有返回图片")
        entry = entries[0]
        raw = generated_dir / f"{segment['id']}.source"
        if entry.get("b64_json"):
            raw.write_bytes(base64.b64decode(entry["b64_json"]))
        elif entry.get("url"):
            with urllib.request.urlopen(entry["url"], timeout=180) as response:
                raw.write_bytes(response.read())
        else:
            raise ImageError("agnes 图片响应缺少 b64_json/url")
        _normalize_image(raw, target)
        raw.unlink(missing_ok=True)
        return segment["id"]

    total = len(segments)
    done = 0
    failed: list[str] = _run_image_pool(
        one,
        segments,
        log,
        label="agnes",
        workers=workers,
        progress_base=20,
        progress_span=60,
    )
    # 失败段串行慢速重试：降并发避开限流窗口；每段单独加硬截止，
    # 网络挂起也不会把流水线卡住；仍失败才交给程序化卡兜底。
    for segment_id in list(failed):
        segment = next(item for item in segments if item["id"] == segment_id)
        for retry in range(3):
            try:
                time.sleep(8.0)
                _call_with_deadline(
                    lambda seg=segment: one(seg),
                    _SEGMENT_HARD_DEADLINE_S,
                    what=f"agnes {segment_id} 串行重试",
                )
                failed.remove(segment_id)
                done += 1
                _emit(log, f"agnes 分镜 {done + len(failed)}/{total} 完成（重试成功）", 20 + int((done + len(failed)) / total * 60))
                break
            except Exception as error:  # noqa: BLE001
                _emit(log, f"agnes 分镜 {segment_id} 重试 {retry + 1}/3 仍失败（{error}）")
    if failed:
        raise ImageError(f"{len(failed)} 段生图失败（{', '.join(failed)}），已回退程序化卡；稍后可单张重生成")
    _sweep_stale_sources(generated_dir)
    _emit(log, f"agnes 全部 {total} 段完成")


def _image_size(template: dict, config: dict) -> str:
    configured = str(config.get("size") or "").strip()
    if configured:
        return configured
    canvas = template.get("canvas", {})
    width = float(canvas.get("width") or 960)
    height = float(canvas.get("height") or 720)
    ratio = width / max(1.0, height)
    if ratio > 1.2:
        return "1536x1024"
    if ratio < 0.83:
        return "1024x1536"
    return "1024x1024"


def _workflow_path(config: dict) -> Path | None:
    candidates = []
    if config.get("workflow_path"):
        candidates.append(Path(str(config["workflow_path"])).expanduser())
    if config.get("workflow"):
        name = str(config["workflow"])
        candidates.append(ROOT / "workflows" / (name if name.endswith(".json") else f"{name}.json"))
    for candidate in candidates:
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        if candidate.is_file():
            return candidate
    return None


# 设置页里按引擎选的模型文件 -> 对应加载器节点的输入项
MODEL_INPUTS = {
    "UNETLoader": "unet_name",
    "CLIPLoader": "clip_name",
    "VAELoader": "vae_name",
    "CheckpointLoaderSimple": "ckpt_name",
}


def _model_overrides(config: dict) -> dict:
    """只把用户显式选过的模型文件传给工作流；空值保留工作流自带的。"""
    return {
        key: str(config.get(key) or "").strip()
        for key in ("unet", "clip", "vae", "checkpoint")
        if str(config.get(key) or "").strip()
    }


def _inject_workflow(graph, prompt: str, segment_id: str, size: str = "", models: dict | None = None, seed: int | None = None, negative: str = ""):
    injected = False
    negative_done = False
    resolved_seed = int(seed) if seed is not None else _segment_seed(segment_id)
    width, height = _parse_size(size) or (0, 0)

    def is_negative(node) -> bool:
        title = str((node.get("_meta") or {}).get("title") or "").lower()
        class_type = str(node.get("class_type") or "").lower()
        return "negative" in title or "negative" in class_type

    def apply(node) -> None:
        nonlocal injected, negative_done
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            return
        for key in ("positive", "prompt", "text", "string"):
            if not injected and not is_negative(node) and isinstance(inputs.get(key), str):
                inputs[key] = prompt
                injected = True
                break
        # 负面词：工作流里带 negative_prompt / negative 文本输入就填（旧版 NEG 的落点）
        if negative and not negative_done:
            for key in ("negative_prompt", "negative"):
                if isinstance(inputs.get(key), str):
                    inputs[key] = negative
                    negative_done = True
                    break
        # 每段一个稳定 seed，避免所有分镜长得一模一样；重生成时传随机 seed
        for key in ("seed", "noise_seed"):
            if isinstance(inputs.get(key), int):
                inputs[key] = resolved_seed
        if width and height and isinstance(inputs.get("width"), int) and isinstance(inputs.get("height"), int):
            inputs["width"] = width
            inputs["height"] = height
        if str(node.get("class_type", "")).lower().startswith("saveimage"):
            inputs["filename_prefix"] = f"easel_{segment_id}"
        if models:
            model_key = MODEL_INPUTS.get(str(node.get("class_type") or ""))
            if model_key and models.get(model_key) and model_key in inputs:
                inputs[model_key] = models[model_key]

    def walk(value):
        if isinstance(value, dict):
            apply(value)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(graph)
    if not injected:
        raise ImageError("工作流里没有可注入 prompt 的文本输入")
    return graph


def _segment_seed(segment_id: str) -> int:
    """Stable per-segment seed; kept inside ComfyUI's signed 32-bit range."""
    digest = hashlib.sha256(str(segment_id).encode("utf-8")).hexdigest()
    return int(digest[:8], 16) & 0x7FFFFFFF


def _parse_size(size: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"\s*(\d{2,5})\s*[x×]\s*(\d{2,5})\s*", str(size or ""))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _wait_comfyui(endpoint: str, prompt_id: str, timeout: int = 900) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with urllib.request.urlopen(f"{endpoint}/history/{prompt_id}", timeout=30) as response:
            history = json.loads(response.read())
        if prompt_id in history:
            return history[prompt_id].get("outputs", {})
        time.sleep(1.5)
    raise ImageError("ComfyUI 生图超时")


def _find_image_output(outputs: dict) -> dict | None:
    for node_output in outputs.values():
        entries = node_output.get("images") if isinstance(node_output, dict) else None
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and str(entry.get("filename", "")).lower().endswith(IMAGE_SUFFIXES):
                return entry
    return None


def _normalize_image(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-frames:v", "1", str(target),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if result.returncode != 0 or not target.exists() or target.stat().st_size == 0:
        detail = (result.stderr or "").strip().splitlines()
        raise ImageError(detail[-1] if detail else "图片转码失败")


def _ffmpeg() -> str:
    return shutil.which(os.environ.get("EASEL_FFMPEG", "ffmpeg")) or os.environ.get("EASEL_FFMPEG", "ffmpeg")


def _api_key(config: dict) -> str:
    auth = str(config.get("auth") or "env:OPENAI_API_KEY").strip()
    if auth.startswith("env:"):
        return os.environ.get(auth[4:], "").strip()
    return auth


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
