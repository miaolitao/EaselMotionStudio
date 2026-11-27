#!/usr/bin/env python3
"""Discover what is actually installed on this machine.

The settings page should not ask people to type model names from memory: every
engine it can see (system voices, ComfyUI loaders, edge-tts, OpenAI-like APIs)
is enumerated here and offered as a real option. Everything degrades to an
empty list plus a readable note when the source is unavailable — the UI keeps a
free-text fallback so nothing becomes unusable.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import paths, providers
except ImportError:  # running from server/ directly
    import paths  # type: ignore
    import providers  # type: ignore

CACHE_TTL = 1800
_CACHE: dict = {"at": 0.0, "data": None}
# edge-tts 的 --list-voices 要走一次网络（约 5s），是整份清单里最慢的一项。
# 音色表一个月都不会变，单独缓存久一点。
EDGE_TTL = 3600
_EDGE_CACHE: dict = {"at": 0.0, "data": None}

# ComfyUI 节点 -> 需要枚举的输入项
IMAGE_LOADERS = (
    ("UNETLoader", ("unet_name",), "unets"),
    ("CLIPLoader", ("clip_name",), "clips"),
    ("VAELoader", ("vae_name",), "vaes"),
    ("CheckpointLoaderSimple", ("ckpt_name",), "checkpoints"),
)

WHISPER_MODELS = [
    "tiny", "tiny.en", "base", "base.en", "small", "small.en",
    "medium", "medium.en", "large-v2", "large-v3", "large-v3-turbo",
]

OPENAI_TTS_MODELS = ["tts-1", "tts-1-hd", "gpt-4o-mini-tts"]
OPENAI_TTS_VOICES = [
    "alloy", "ash", "ballad", "coral", "echo", "fable",
    "nova", "onyx", "sage", "shimmer", "verse",
]
OPENAI_IMAGE_MODELS = ["gpt-image-1", "gpt-image-1-mini", "dall-e-3", "dall-e-2"]


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def snapshot(config: dict, refresh: bool = False) -> dict:
    if not refresh and _CACHE["data"] and time.time() - _CACHE["at"] < CACHE_TTL:
        return _CACHE["data"]
    data = build(config)
    _CACHE.update(at=time.time(), data=data)
    return data


def clear_cache() -> None:
    _CACHE.update(at=0.0, data=None)


def build(config: dict) -> dict:
    providers_section = (config.get("providers") or {})
    image_section = providers_section.get("image") or {}
    tts_section = providers_section.get("tts") or {}
    text_section = providers_section.get("text") or {}

    qwen = image_section.get("local_qwen_image") or {}
    cosy = tts_section.get("local_cosyvoice3") or {}
    comfy_endpoint = str(qwen.get("endpoint") or cosy.get("endpoint") or "http://127.0.0.1:8188")

    # 每一项都要摸一遍本机/网关，串着跑要十几秒；并发一下，总耗时由最慢的那项决定。
    jobs = {
        "system_tts": system_voices,
        "edge_tts": edge_voices,
        "comfy": lambda: comfy_inventory(comfy_endpoint),
        "agnes_image": lambda: agnes_models(image_section.get("agnes_image") or {}),
        "chat_llm": lambda: agnes_models(text_section.get("chat_llm") or {}, kinds=("text",)),
    }
    found = dict(zip(jobs, _parallel(jobs.values())))
    inventory = found["comfy"] or {
        "online": False, "note": "ComfyUI 未连接",
        "unets": [], "clips": [], "vaes": [], "checkpoints": [],
        "cosy_speakers": [], "cosy_models": [], "cosy_devices": [],
    }
    empty_gateway = {"source": "API /models", "models": [], "image_models": [], "text_models": [], "note": "探测失败"}
    empty_voices = {"source": "", "voices": [], "note": "探测失败"}
    return {
        "generated_at": now(),
        "platform": sys.platform,
        "machine": platform.node(),
        "tts": {
            "system_tts": found["system_tts"] or empty_voices,
            "local_cosyvoice3": {
                "source": f"ComfyUI {comfy_endpoint}",
                "online": inventory["online"],
                "note": inventory["note"],
                "speakers": inventory["cosy_speakers"],
                "models": inventory["cosy_models"],
                "devices": inventory["cosy_devices"],
                "workflows": workflow_files(),
            },
            "edge_tts": found["edge_tts"] or empty_voices,
            "cloud_tts": {
                "source": "OpenAI 固定清单",
                "models": OPENAI_TTS_MODELS,
                "voices": OPENAI_TTS_VOICES,
            },
        },
        "image": {
            "procedural_cards": {"source": "内置", "themes": ["auto", "warm", "cool", "mono"]},
            "local_qwen_image": {
                "source": f"ComfyUI {comfy_endpoint}",
                "online": inventory["online"],
                "note": inventory["note"],
                "unets": inventory["unets"],
                "clips": inventory["clips"],
                "vaes": inventory["vaes"],
                "checkpoints": inventory["checkpoints"],
                "workflows": workflow_files(),
            },
            "agnes_image": found["agnes_image"] or empty_gateway,
            "cloud_image": {
                "source": "OpenAI 固定清单",
                "models": OPENAI_IMAGE_MODELS,
            },
        },
        "text": {"chat_llm": found["chat_llm"] or empty_gateway},
        "asr": {
            "script_aligned": {"source": "内置", "models": []},
            "local_whisper": {
                "source": "faster-whisper 预置模型名",
                "installed": _module_available("faster_whisper"),
                "models": WHISPER_MODELS,
            },
        },
    }


def _parallel(tasks) -> list:
    """并发跑多个探测；单个失败只让它自己变空，不拖累整份清单。"""
    tasks = list(tasks)
    results: list = [None] * len(tasks)

    def run(index: int, task) -> None:
        try:
            results[index] = task()
        except Exception:  # noqa: BLE001 - 探测失败按空清单处理
            results[index] = None

    with ThreadPoolExecutor(max_workers=min(6, len(tasks) or 1)) as pool:
        futures = [pool.submit(run, index, task) for index, task in enumerate(tasks)]
        for future in futures:
            future.result()
    return results


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:  # noqa: BLE001
        return False


# ---------- 系统语音 ----------

# 注意分隔符是「一个或多个空格」：名字长的音色（例如 Tingting (中文（中国大陆）)）
# 只剩一个空格对齐，用 \s{2,} 会把它整行丢掉。
VOICE_LINE = re.compile(r"^(?P<name>.+?)\s+(?P<locale>[a-z]{2,3}_[A-Z]{2,4})\s+#\s?(?P<sample>.*)$")


def system_voices() -> dict:
    if sys.platform == "win32":
        return {"source": "Windows SAPI", "voices": [], "note": "Windows 音色请在系统设置里添加；这里留空则用默认音色"}
    if sys.platform != "darwin":
        return {"source": "espeak-ng", "voices": [], "note": "Linux 使用 espeak-ng 默认音色"}
    say = shutil.which("say")
    if not say:
        return {"source": "say", "voices": [], "note": "没找到 say 命令"}
    try:
        result = subprocess.run([say, "-v", "?"], capture_output=True, text=True, timeout=10)
    except Exception as error:  # noqa: BLE001
        return {"source": "say", "voices": [], "note": f"读取失败：{error}"}
    voices = []
    seen = set()
    for line in (result.stdout or "").splitlines():
        match = VOICE_LINE.match(line.strip())
        if not match:
            continue
        name = match.group("name").strip()
        locale = match.group("locale").strip()
        if not locale.lower().startswith("zh") and not locale.lower().startswith("cmn"):
            continue
        if name in seen:
            continue
        seen.add(name)
        voices.append({
            "value": name,
            "label": f"{name} · {locale}",
            "locale": locale,
            "sample": match.group("sample").strip()[:40],
        })
    voices.sort(key=lambda item: item["value"])
    return {
        "source": "say -v ?",
        "voices": voices,
        "note": "" if voices else "系统里只有非中文音色",
    }


# ---------- edge-tts ----------

def edge_voices() -> dict:
    if _EDGE_CACHE["data"] and time.time() - _EDGE_CACHE["at"] < EDGE_TTL:
        return _EDGE_CACHE["data"]
    data = _edge_voices()
    if data.get("voices"):
        _EDGE_CACHE.update(at=time.time(), data=data)
    return data


def _edge_voices() -> dict:
    executable = shutil.which("edge-tts")
    if not executable:
        return {"source": "edge-tts", "voices": [], "note": "没装 edge-tts CLI"}
    try:
        result = subprocess.run([executable, "--list-voices"], capture_output=True, text=True, timeout=25)
    except Exception as error:  # noqa: BLE001
        return {"source": "edge-tts", "voices": [], "note": f"读取失败：{error}"}
    voices = []
    for line in (result.stdout or "").splitlines():
        parts = line.split()
        if not parts or not parts[0].startswith("zh-"):
            continue
        name = parts[0]
        gender = parts[1] if len(parts) > 1 else ""
        style = " ".join(parts[2:]) if len(parts) > 2 else ""
        voices.append({
            "value": name,
            "label": f"{name}{f' · {gender}' if gender else ''}",
            "locale": name.split("-")[0] + "-" + name.split("-")[1] if name.count("-") > 1 else "",
            "sample": style[:40],
        })
    return {
        "source": "edge-tts --list-voices",
        "voices": voices,
        "note": "" if voices else "需要联网才能列出音色",
    }


# ---------- ComfyUI ----------

def comfy_inventory(endpoint: str) -> dict:
    empty = {
        "online": False,
        "note": "ComfyUI 未连接",
        "unets": [], "clips": [], "vaes": [], "checkpoints": [],
        "cosy_speakers": [], "cosy_models": [], "cosy_devices": [],
    }
    try:
        with urllib.request.urlopen(f"{endpoint}/system_stats", timeout=2) as response:
            json.loads(response.read())
    except Exception as error:  # noqa: BLE001
        return {**empty, "note": f"ComfyUI 未连接：{error}"}

    inventory = {**empty, "online": True, "note": "ComfyUI 在线"}
    for class_type, keys, field in IMAGE_LOADERS:
        choices = providers.node_choices(endpoint, class_type, keys)
        inventory[field] = choices.get(keys[0], [])

    cosy = providers.node_choices(
        endpoint, "FL_CosyVoice3_SpeakerClone", ("speaker_preset",)
    )
    inventory["cosy_speakers"] = cosy.get("speaker_preset", [])
    models = providers.node_choices(endpoint, "FL_CosyVoice3_ModelLoader", ("model_version", "device"))
    inventory["cosy_models"] = models.get("model_version", [])
    inventory["cosy_devices"] = models.get("device", [])
    return inventory


def workflow_files() -> list[str]:
    root = paths.RESOURCE_ROOT / "workflows"
    if not root.is_dir():
        return []
    return sorted(path.stem for path in root.glob("*.json"))


# ---------- OpenAI 兼容网关 ----------

def agnes_models(provider: dict, kinds: tuple[str, ...] = ("text", "image", "video")) -> dict:
    """读该引擎的 /models，按模型名把聊天和生图分开列。"""
    base = providers.resolve_value(provider.get("endpoint"), providers.BASE_ENV.get("image", ""))
    if not base:
        base = providers.resolve_value(provider.get("endpoint"), "IMG_BASE_URL")
    key = providers.resolve_value(provider.get("auth"), "IMG_API_KEY")
    label = str(provider.get("label") or "")
    if not base or not key:
        provider_type = str(provider.get("type") or "")
        env_hint = "LLM" if provider_type == "llm" else "IMG"
        key = providers.resolve_value(provider.get("auth"), f"{env_hint}_API_KEY")
        base = providers.resolve_value(provider.get("endpoint"), f"{env_hint}_BASE_URL")
    if not base or not key:
        return {"source": "API /models", "models": [], "image_models": [], "text_models": [], "note": "还没配置 Base URL / Key"}
    ok, detail, models = providers._list_models(base.rstrip("/"), key)  # noqa: SLF001 - 同一份实现
    if not ok:
        return {"source": "API /models", "models": [], "image_models": [], "text_models": [], "note": detail or "读取失败"}
    image_models = [item for item in models if "-image-" in item]
    video_models = [item for item in models if "-video-" in item]
    text_models = [item for item in models if item not in image_models and item not in video_models]
    wanted = []
    if "text" in kinds:
        wanted.extend(text_models)
    if "image" in kinds:
        wanted.extend(image_models)
    return {
        "source": f"{base} /models",
        "models": wanted or models,
        "image_models": image_models,
        "text_models": text_models,
        "video_models": video_models,
        "all": models,
        "note": f"共 {len(models)} 个模型" if models else "网关没有返回模型列表",
    }
