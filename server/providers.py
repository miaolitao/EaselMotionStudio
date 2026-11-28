#!/usr/bin/env python3
"""Provider registry and capability health checks."""

from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from copy import deepcopy
from pathlib import Path

try:
    from . import paths
except ImportError:  # running from server/ directly
    import paths  # type: ignore

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）

DEFAULT_CONFIG = {
    "providers": {
        "tts": {
            "active": "local_cosyvoice3",
            "system_tts": {
                "type": "system",
                "voice": "Tingting",
                "rate": 170,
                "fallback": True,
            },
            "local_cosyvoice3": {
                "type": "comfyui",
                "endpoint": "http://127.0.0.1:8188",
                "workflow": "cosyvoice3",
                "workflow_path": "",
                "model_version": "",
                "voice": "VoiceStudio_温情读书",
                "speed": 0.92,
                "parallel": 4,
            },
            "edge_tts": {"type": "local", "voice": "zh-CN-XiaoxiaoNeural"},
            "cloud_tts": {
                "type": "api",
                "vendor": "openai",
                "endpoint": "https://api.openai.com/v1",
                "model": "tts-1",
                "voice": "alloy",
                "auth": "env:OPENAI_API_KEY",
            },
        },
        "image": {
            "active": "agnes_image",
            "procedural_cards": {"type": "procedural", "theme": "auto"},
            "local_qwen_image": {
                "type": "comfyui",
                "endpoint": "http://127.0.0.1:8188",
                "workflow": "qwen_image_2_1",
                "workflow_path": "",
                "unet": "",
                "clip": "",
                "vae": "",
                "prompt_suffix": "",
                "size": "",
                "concurrency": 2,
            },
            "agnes_image": {
                "type": "agnes",
                "endpoint": "env:IMG_BASE_URL",
                "model": "env:IMG_MODEL",
                "auth": "env:IMG_API_KEY",
                "size": "1152x768",
                "workers": 3,
            },
            "cloud_image": {
                "type": "api",
                "vendor": "openai",
                "endpoint": "https://api.openai.com/v1",
                "model": "gpt-image-1",
                "size": "",
                "auth": "env:OPENAI_API_KEY",
            },
        },
        "asr": {
            "active": "script_aligned",
            "script_aligned": {"type": "local", "label": "脚本对齐（无需 ASR）"},
            "local_whisper": {
                "type": "faster_whisper",
                "model": "large-v3-turbo",
                "compute_type": "int8",
                "device": "cpu",
            },
        },
        "text": {
            "active": "chat_llm",
            "chat_llm": {
                "type": "llm",
                "api_format": "openai",
                "endpoint": "env:LLM_BASE_URL",
                "model": "env:LLM_MODEL",
                "auth": "env:LLM_API_KEY",
                "temperature": 0.8,
                "max_tokens": 1800,
                "system_prompt": "",
            },
        },
    },
    "runtime": {
        "ffmpeg_path": "ffmpeg",
        "ffprobe_path": "",
        "video_encoder": "libx264",
        "worker_count": 4,
        "platform": "auto",
        "project_dir": "Documents/EaselMotionStudio",
    },
}


def merge_config(base: dict, override: dict) -> dict:
    result = deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_config(result[key], value)
        else:
            result[key] = value
    return result


def normalize_config(stored: dict | None) -> dict:
    """Merge new provider defaults into older saved settings."""
    stored = stored or {}
    config = merge_config(DEFAULT_CONFIG, stored)
    providers = stored.get("providers", {}) if isinstance(stored, dict) else {}
    aliases = {
        "tts": {
            "cosyvoice3": "local_cosyvoice3",
            "omnivoice": "local_cosyvoice3",
        },
        "image": {
            "qwen_image_2_1": "local_qwen_image",
            "sdxl": "local_qwen_image",
        },
        "asr": {
            "whisper_int8": "local_whisper",
            "whisper": "local_whisper",
        },
        "text": {
            "openai_chat": "chat_llm",
            "llm": "chat_llm",
            "gpt": "chat_llm",
        },
    }
    defaults = {
        "tts": "system_tts",
        "image": "procedural_cards",
        "asr": "script_aligned",
        "text": "chat_llm",
    }
    for capability, fallback in defaults.items():
        capability_config = config["providers"][capability]
        active = capability_config.get("active")
        if active not in capability_config:
            capability_config["active"] = aliases.get(capability, {}).get(active, fallback)
        if capability_config.get("active") not in capability_config:
            capability_config["active"] = fallback
    return config


def load_env_file(path: Path | None = None) -> None:
    """Load KEY=VALUE pairs from a local .env without overriding the real environment."""
    target = path or paths.USER_ROOT / ".env"
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, _, value = text.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def apply_runtime_environment(config: dict) -> None:
    """Expose configured binary paths to worker modules without globals."""
    load_env_file()
    runtime = (config or {}).get("runtime", {})
    ffmpeg_path = str(runtime.get("ffmpeg_path") or "ffmpeg")
    # 打包态裸名 ffmpeg 解析不到（GUI 启动的 App 的 PATH 不含 bundle 目录）：
    # 先试随包二进制（Contents/Frameworks/ffmpeg），找不到再按裸名走 PATH。
    if not os.path.isabs(ffmpeg_path) and getattr(sys, "frozen", False):
        bundled = Path(sys.executable).resolve().parent.parent / "Frameworks" / ffmpeg_path
        if bundled.is_file():
            ffmpeg_path = str(bundled)
    os.environ["EASEL_FFMPEG"] = ffmpeg_path
    os.environ["EASEL_FFPROBE"] = _resolved_ffprobe(ffmpeg_path, runtime.get("ffprobe_path"))
    # 视频编码器：libx264（默认）/ h264_videotoolbox（Mac 硬编）/ auto。
    # 渲染模块通过 visuals.video_codec_args() 读取。
    encoder = str(runtime.get("video_encoder") or "").strip() or "libx264"
    os.environ["EASEL_ENCODER"] = encoder


def _resolved_ffprobe(ffmpeg_path: str, ffprobe_path: str | None) -> str:
    configured = str(ffprobe_path or "").strip()
    if configured:
        return configured
    resolved = shutil.which(ffmpeg_path)
    sibling = Path(resolved).with_name("ffprobe") if resolved else None
    return str(sibling) if sibling and sibling.exists() else "ffprobe"


_CACHE: dict[str, tuple[float, tuple[bool, str]]] = {}
CACHE_TTL = 20

# ComfyUI 加载器节点 -> 模型文件名输入项
LOADER_INPUTS = {
    "UNETLoader": "unet_name",
    "CLIPLoader": "clip_name",
    "VAELoader": "vae_name",
    "CheckpointLoaderSimple": "ckpt_name",
    "DualCLIPLoader": "clip_name1",
}


def clear_cache() -> None:
    _CACHE.clear()


def _cached(key: str, compute):
    now = time.monotonic()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    result = compute()
    _CACHE[key] = (now, result)
    return result


def check_comfyui(endpoint: str, workflow: dict | None = None) -> tuple[bool, str]:
    """ComfyUI 真实体检：在线 + 工作流引用的模型文件是否真的装好了。"""
    try:
        with urllib.request.urlopen(f"{endpoint}/system_stats", timeout=3) as response:
            payload = json.loads(response.read())
        devices = payload.get("devices", [])
        name = devices[0].get("name", "unknown") if devices else "unknown"
    except Exception as error:  # noqa: BLE001 - surfaced to the UI
        return False, f"ComfyUI 连不上：{error}"
    if not workflow:
        return True, f"ComfyUI 在线 · {name}"
    missing = _missing_models(endpoint, workflow)
    if missing:
        return False, f"ComfyUI 在线 · {name} · " + " · ".join(missing[:3])
    return True, f"ComfyUI 在线 · {name} · 模型已就位"


def _missing_models(endpoint: str, workflow: dict) -> list[str]:
    problems: list[str] = []
    checked: set[tuple[str, str]] = set()
    for node in workflow.values():
        if not isinstance(node, dict):
            continue
        class_type = str(node.get("class_type") or "")
        input_key = LOADER_INPUTS.get(class_type)
        if not input_key:
            continue
        filename = str((node.get("inputs") or {}).get(input_key) or "")
        if not filename or (class_type, filename) in checked:
            continue
        checked.add((class_type, filename))
        available = _loader_choices(endpoint, class_type)
        if available is None:
            problems.append(f"节点 {class_type} 不可用")
        elif filename not in available:
            problems.append(f"{filename} 未安装")
    return problems


def _loader_choices(endpoint: str, class_type: str) -> list[str] | None:
    """该加载器节点可选的文件列表；节点不存在或查询失败返回 None。"""
    input_key = LOADER_INPUTS.get(class_type, "")
    choices = node_choices(endpoint, class_type, (input_key,)) if input_key else {}
    return choices.get(input_key)


def node_required(endpoint: str, class_type: str) -> dict | None:
    """ComfyUI 某个节点的必填输入定义；节点不存在或查询失败返回 None。"""
    try:
        with urllib.request.urlopen(f"{endpoint}/object_info/{class_type}", timeout=5) as response:
            info = json.loads(response.read())
    except Exception:  # noqa: BLE001 - 老版本 ComfyUI / 节点未安装
        return None
    node = info.get(class_type) or {}
    return (node.get("input") or {}).get("required") or None


def node_choices(endpoint: str, class_type: str, keys: tuple[str, ...]) -> dict[str, list[str]]:
    """从节点定义里取下拉候选值：{输入项: [可选值]}。"""
    required = node_required(endpoint, class_type)
    if not required:
        return {}
    choices: dict[str, list[str]] = {}
    for key in keys:
        spec = required.get(key)
        if isinstance(spec, list) and spec and isinstance(spec[0], list):
            choices[key] = [str(item) for item in spec[0]]
    return choices


def check_ffmpeg(path: str) -> tuple[bool, str]:
    executable = shutil.which(path)
    if not executable:
        return False, f"ffmpeg not found: {path}"
    try:
        result = subprocess.run([executable, "-version"], capture_output=True, text=True, timeout=5)
        version = result.stdout.splitlines()[0] if result.stdout else "unknown"
        return True, version
    except Exception as error:
        return False, f"ffmpeg check failed: {error}"


def resolve_value(value: str | None, env_name: str) -> str:
    """A field may hold `env:VAR`, a literal value, or nothing (fall back to env)."""
    text = str(value or "").strip()
    if text.startswith("env:"):
        text = os.environ.get(text[4:], "").strip()
    return text or os.environ.get(env_name, "").strip()


def check_api_auth(auth: str) -> tuple[bool, str]:
    if not auth:
        return False, "未填写密钥"
    if auth.startswith("env:"):
        variable = auth[4:]
        return (True, f"{variable} is set") if os.environ.get(variable) else (False, f"{variable} is not set")
    return True, "密钥已填写（保存在本机）"


def check_agnes(config: dict) -> tuple[bool, str]:
    """agnes-image：查 /models 并核对模型名是否真的在可用列表里。"""
    return _check_openai_like(config, ("IMG_BASE_URL", "IMG_MODEL", "IMG_API_KEY"), "agnes")


ANTHROPIC_VERSION = "2023-06-01"

def normalize_base(base: str) -> str:
    """Base URL 补上 /v1。

    本地网关（magpie 之类）常只给 `http://127.0.0.1:3425`，真正的路径在 /v1 下面；
    已经写了 /v1 或完整路径的保持原样，别画蛇添足。
    """
    value = str(base or "").strip().rstrip("/")
    if not value:
        return ""
    if value.endswith("/chat/completions") or value.endswith("/messages"):
        return value
    if re.search(r"/v\d+$", value):
        return value
    return f"{value}/v1"


def api_format(provider: dict) -> str:
    """文案模型用哪种接口说话：openai → /chat/completions，anthropic → /messages。

    本地网关（magpie 之类）经常两种都实现，选错会 404 或 400，所以这一项要能配。
    """
    value = re.sub(r"[\s\-]+", "_", str((provider or {}).get("api_format") or "").strip().lower())
    if value in ("anthropic", "messages", "claude", "anthropic_messages"):
        return "anthropic"
    return "openai"


def check_llm(config: dict) -> tuple[bool, str]:
    """文案模型：真的发一次最小请求，确认模型名和密钥都能用。"""
    base, model, key, missing = _resolve_triplet(config, ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"))
    if missing:
        return False, "缺少 " + " / ".join(missing)
    base = normalize_base(base)
    if api_format(config) == "anthropic":
        return probe_messages(base, model, key, "文案模型")
    return probe_chat(base, model, key, "文案模型")


def _resolve_triplet(config: dict, env_names: tuple[str, str, str]):
    base = resolve_value(config.get("endpoint"), env_names[0]).rstrip("/")
    model = resolve_value(config.get("model"), env_names[1])
    key = resolve_value(config.get("auth"), env_names[2])
    missing = [
        name
        for name, value in (("base_url", base), ("model", model), ("api_key", key))
        if not value
    ]
    return base, model, key, missing


def _check_openai_like(config: dict, env_names: tuple[str, str, str], label: str) -> tuple[bool, str]:
    base, model, key, missing = _resolve_triplet(config, env_names)
    if missing:
        return False, "缺少 " + " / ".join(missing)
    ok, detail, models = _list_models(base, key)
    if not ok:
        return False, f"{label} {detail}"
    if models and model not in models:
        sample = "、".join(models[:3])
        return False, f"{label} 没有模型 {model}" + (f"（可用：{sample} 等 {len(models)} 个）" if sample else "")
    return True, f"{label} 在线 · {model}" + (" · 模型已核对" if models else " · 未核对模型")


def _list_models(base: str, key: str) -> tuple[bool, str, list[str]]:
    request = urllib.request.Request(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            return False, f"拒绝密钥（HTTP {error.code}）", []
        if error.code == 404:
            return True, "", []  # 网关没开 /models，退化为可达
        return False, f"返回 HTTP {error.code}", []
    except urllib.error.URLError as error:
        return False, f"连不上：{error.reason}", []
    except Exception as error:  # noqa: BLE001
        return False, f"请求失败：{error}", []
    entries = payload.get("data") if isinstance(payload, dict) else None
    models = [str(item.get("id")) for item in entries or [] if isinstance(item, dict) and item.get("id")]
    return True, "", models


def probe_messages(base: str, model: str, key: str, label: str = "模型") -> tuple[bool, str]:
    """Anthropic Messages 版的最小请求：验证 x-api-key、模型名、/messages 路径。"""
    endpoint = base if base.endswith("/messages") else f"{base}/messages"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 16,
    }
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    started = time.monotonic()
    try:
        data = _post_json(endpoint, payload, headers)
    except urllib.error.HTTPError as error:
        if error.code not in (401, 403):
            return False, _probe_error(error, label)
        # 有的网关只认 Bearer，换一种再试一次
        try:
            data = _post_json(endpoint, payload, {"Authorization": f"Bearer {key}", "anthropic-version": ANTHROPIC_VERSION})
        except urllib.error.HTTPError:
            return False, _probe_error(error, label)
        except urllib.error.URLError as retry_error:
            return False, f"{label} 连不上：{retry_error.reason}"
    except urllib.error.URLError as error:
        return False, f"{label} 连不上：{error.reason}"
    except Exception as error:  # noqa: BLE001
        return False, f"{label} 请求失败：{error}"
    blocks = (data or {}).get("content")
    if not isinstance(blocks, list):
        return False, f"{label} 响应里没有 content"
    latency = time.monotonic() - started
    return True, f"{label} 实测可用 · {model} · {latency:.1f}s"


def _post_json(endpoint: str, payload: dict, headers: dict) -> dict:
    """POST 一段 JSON 并解析响应；HTTPError 交给调用方按语义翻译。"""
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def _probe_error(error: urllib.error.HTTPError, label: str) -> str:
    detail = _error_detail(error)
    if error.code in (401, 403):
        return f"{label} 拒绝密钥（HTTP {error.code}）"
    if error.code == 404:
        return f"{label} 接口 404：确认 Base URL 是否含 /v1"
    if error.code == 429:
        return f"{label} 密钥可用但被限流（429）"
    return f"{label} 返回 HTTP {error.code}：{detail}"


def probe_chat(base: str, model: str, key: str, label: str = "模型") -> tuple[bool, str]:
    """一次真实的最小对话请求——验证密钥、模型名、接口路径三者都对。"""
    endpoint = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    base_payload = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 16,
        "stream": False,
    }
    started = time.monotonic()
    for payload in ({**base_payload, "temperature": 0}, base_payload):
        try:
            request = urllib.request.Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                data = json.loads(response.read())
            break
        except urllib.error.HTTPError as error:
            detail = _error_detail(error)
            if error.code in (401, 403):
                return False, f"{label} 拒绝密钥（HTTP {error.code}）"
            if error.code == 404:
                return False, f"{label} 接口 404：确认 Base URL 是否含 /v1"
            if error.code == 400 and "temperature" in payload:
                continue  # 有些模型不接受 temperature，去掉再试一次
            if error.code == 429:
                return False, f"{label} 密钥可用但被限流（429）"
            return False, f"{label} 返回 HTTP {error.code}：{detail}"
        except urllib.error.URLError as error:
            return False, f"{label} 连不上：{error.reason}"
        except Exception as error:  # noqa: BLE001
            return False, f"{label} 请求失败：{error}"
    else:
        return False, f"{label} 请求未完成"
    choices = (data.get("choices") or []) if isinstance(data, dict) else []
    if not choices:
        return False, f"{label} 响应里没有 choices"
    latency = time.monotonic() - started
    return True, f"{label} 实测可用 · {model} · {latency:.1f}s"


def _error_detail(error: urllib.error.HTTPError) -> str:
    try:
        payload = json.loads(error.read())
    except Exception:  # noqa: BLE001 - 响应体可能不是 JSON
        return ""
    if isinstance(payload, dict):
        body = payload.get("error")
        if isinstance(body, dict):
            return str(body.get("message") or "")[:120]
        if isinstance(body, str):
            return body[:120]
    return ""



def check_system_voice(config: dict) -> tuple[bool, str]:
    """轻量自检：只确认后端在、音色在本机存在，不合成音频。

    「测试」的目的是确认这条链路通，不是产出文件——真出声属于渲染阶段的事。
    """
    if sys.platform == "darwin":
        executable = shutil.which("say")
        if not executable:
            return False, "macOS 没找到 say"
        voice = str(config.get("voice") or "").strip()
        try:
            result = subprocess.run([executable, "-v", "?"], capture_output=True, text=True, timeout=15)
        except Exception as error:  # noqa: BLE001
            return False, f"say 检测失败：{error}"
        listing = result.stdout or ""
        if not voice:
            return True, "say 就绪 · 跟随系统默认音色"
        if voice in listing or f"{voice} (" in listing:
            return True, f"say 就绪 · {voice}"
        return False, f"本机没有音色 {voice}，换一个或留空用系统默认"
    if os.name == "nt":
        executable = shutil.which("powershell") or shutil.which("pwsh")
        return (True, "PowerShell + SAPI 就绪") if executable else (False, "没找到 PowerShell")
    executable = shutil.which("espeak-ng") or shutil.which("espeak")
    return (True, "espeak 就绪") if executable else (False, "没找到 espeak-ng")


def check_procedural_light(ffmpeg_path: str) -> tuple[bool, str]:
    """只确认 ffmpeg 在，不真画一帧。"""
    ok, message = check_ffmpeg(ffmpeg_path)
    if not ok:
        return False, message
    return True, f"ffmpeg 就绪 · 分镜卡随时可画（{message.split(' Copyright')[0]}）"


def check_system_tts() -> tuple[bool, str]:
    """真的合成一小段音频，确认系统语音能出声。"""
    if sys.platform == "darwin":
        executable = shutil.which("say")
        if not executable:
            return False, "macOS 没找到 say"
        handle, path = tempfile.mkstemp(suffix=".aiff")
        os.close(handle)
        try:
            result = subprocess.run(
                [executable, "-o", path, "测试"],
                capture_output=True, text=True, timeout=20,
            )
            size = Path(path).stat().st_size if Path(path).exists() else 0
            if result.returncode == 0 and size > 1000:
                return True, f"macOS say 实测出声 · {size // 1024}KB"
            return False, f"say 合成失败：{(result.stderr or '').strip()[:80] or '输出为空'}"
        except Exception as error:  # noqa: BLE001 - surfaced to the UI
            return False, f"say 检测失败：{error}"
        finally:
            Path(path).unlink(missing_ok=True)
    if os.name == "nt":
        executable = shutil.which("powershell") or shutil.which("pwsh")
        if not executable:
            return False, "没找到 PowerShell"
        handle, path = tempfile.mkstemp(suffix=".wav")
        os.close(handle)
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.SetOutputToWaveFile('{path}'); $s.Speak('test'); $s.Dispose()"
        )
        try:
            result = subprocess.run([executable, "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=40)
            size = Path(path).stat().st_size if Path(path).exists() else 0
            if size > 1000:
                return True, f"Windows SAPI 实测出声 · {size // 1024}KB"
            return False, f"SAPI 合成失败：{(result.stderr or '').strip()[:80] or '输出为空'}"
        except Exception as error:  # noqa: BLE001
            return False, f"SAPI 检测失败：{error}"
        finally:
            Path(path).unlink(missing_ok=True)
    executable = shutil.which("espeak-ng") or shutil.which("espeak")
    if not executable:
        return False, "没找到 espeak-ng"
    handle, path = tempfile.mkstemp(suffix=".wav")
    os.close(handle)
    try:
        result = subprocess.run([executable, "-w", path, "test"], capture_output=True, text=True, timeout=20)
        size = Path(path).stat().st_size if Path(path).exists() else 0
        if result.returncode == 0 and size > 1000:
            return True, f"espeak 实测出声 · {size // 1024}KB"
        return False, f"espeak 合成失败：{(result.stderr or '').strip()[:80] or '输出为空'}"
    except Exception as error:  # noqa: BLE001
        return False, f"espeak 检测失败：{error}"
    finally:
        Path(path).unlink(missing_ok=True)


def check_procedural(ffmpeg_path: str) -> tuple[bool, str]:
    """用 ffmpeg 真画一帧渐变卡，确认程序化分镜可用。"""
    executable = shutil.which(ffmpeg_path) or ffmpeg_path
    handle, path = tempfile.mkstemp(suffix=".png")
    os.close(handle)
    try:
        result = subprocess.run(
            [executable, "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", "gradients=s=160x120", "-frames:v", "1", path],
            capture_output=True, text=True, timeout=20,
        )
        size = Path(path).stat().st_size if Path(path).exists() else 0
        if result.returncode == 0 and size > 500:
            return True, f"ffmpeg 实测出图 · {size // 1024 or 1}KB"
        return False, f"ffmpeg 画卡失败：{(result.stderr or '').strip()[:90] or '输出为空'}"
    except Exception as error:  # noqa: BLE001
        return False, f"程序化分镜检测失败：{error}"
    finally:
        Path(path).unlink(missing_ok=True)


def _check_comfyui_provider(config: dict, endpoint: str) -> tuple[bool, str]:
    workflow = _load_workflow(config)
    if workflow is None:
        return False, "未配置可用的工作流 JSON"
    return check_comfyui(endpoint, workflow)


MODEL_ENV = {"text": "LLM_MODEL", "image": "IMG_MODEL", "tts": "", "asr": ""}
BASE_ENV = {"text": "LLM_BASE_URL", "image": "IMG_BASE_URL", "tts": "", "asr": ""}


def resolved_summary(config: dict) -> dict:
    """Every capability's effective engine, with env: references resolved (no secrets)."""
    summary = {}
    for capability in ("text", "tts", "image", "asr"):
        section = (config.get("providers") or {}).get(capability) or {}
        active = str(section.get("active") or "")
        provider = section.get(active) if isinstance(section.get(active), dict) else {}
        raw_model = provider.get("model")
        raw_endpoint = provider.get("endpoint")
        summary[capability] = {
            "active": active,
            "type": str(provider.get("type") or ""),
            "model": resolve_value(raw_model, MODEL_ENV.get(capability, "")) if raw_model else "",
            "endpoint": resolve_value(raw_endpoint, BASE_ENV.get(capability, "")) if raw_endpoint else "",
        }
    return summary


def check_provider(capability: str, name: str, config: dict, runtime: dict, deep: bool = False) -> dict:
    """体检一个引擎（按配置指纹缓存 20 秒）。

    设置页每次打开都会调它；文案模型体检是一次真实对话，不能每次都付钱/等 30s。
    配置一改指纹就变，缓存自然失效；「测试连接」按钮如需强制刷新可先 clear_cache()。
    """
    fingerprint = hashlib.sha1(
        json.dumps([capability, name, config, bool(deep)], sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return _cached(f"provider:{fingerprint}", lambda: _check_provider_uncached(capability, name, config, runtime, deep))


def _check_provider_uncached(capability: str, name: str, config: dict, runtime: dict, deep: bool = False) -> dict:
    """体检一个引擎；不做缓存，由 ``check_provider`` 包一层。"""
    provider_type = config.get("type", "")
    if provider_type == "comfyui":
        endpoint = config.get("endpoint", "http://127.0.0.1:8188")
        key = f"comfyui:{name}:{endpoint}:{config.get('workflow') or config.get('workflow_path')}"
        ok, message = _cached(key, lambda: _check_comfyui_provider(config, endpoint))
    elif provider_type == "agnes":
        ok, message = check_agnes(config)
    elif provider_type == "llm":
        ok, message = check_llm(config)
    elif provider_type == "api":
        label = "OpenAI TTS" if capability == "tts" else "OpenAI 生图"
        target = {**config, "endpoint": config.get("endpoint") or "https://api.openai.com/v1"}
        ok, message = _check_openai_like(target, ("OPENAI_API_KEY", "OPENAI_API_KEY", "OPENAI_API_KEY"), label)
    elif provider_type == "system":
        ok, message = check_system_tts() if deep else check_system_voice(config)
    elif provider_type == "procedural":
        ffmpeg_path = runtime.get("ffmpeg_path", "ffmpeg")
        ok, message = check_procedural(ffmpeg_path) if deep else check_procedural_light(ffmpeg_path)
    elif provider_type == "faster_whisper":
        try:
            import faster_whisper  # noqa: F401

            ok, message = True, "faster-whisper 可导入（未加载权重）"
        except Exception as error:  # noqa: BLE001
            ok, message = False, (
                f"未安装 faster-whisper（可选组件，不影响出片）：{error}。"
                "要用就跑一次 pip install faster-whisper"
            )
    elif provider_type == "local":
        if name == "edge_tts":
            executable = shutil.which("edge-tts")
            if not executable:
                ok, message = False, "没装 edge-tts CLI"
            else:
                result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=15)
                ok, message = (True, f"edge-tts {result.stdout.strip()[:40]}") if result.returncode == 0 else (False, "edge-tts 运行失败")
        else:
            ok, message = True, "脚本对齐模式：不需要识别音频"
    else:
        ok, message = False, f"unknown provider type: {provider_type}"
    return {"capability": capability, "name": name, "type": provider_type, "ok": ok, "message": message}


def _workflow_file(config: dict) -> Path | None:
    root = ROOT
    candidates = []
    if config.get("workflow_path"):
        candidates.append(Path(str(config["workflow_path"])).expanduser())
    if config.get("workflow"):
        name = str(config["workflow"])
        candidates.append(root / "workflows" / (
            name if name.endswith(".json") else f"{name}.json"
        ))
    for path in candidates:
        resolved = path if path.is_absolute() else root / path
        if resolved.is_file():
            return resolved
    return None


def _workflow_exists(config: dict) -> bool:
    return _workflow_file(config) is not None


def _load_workflow(config: dict) -> dict | None:
    path = _workflow_file(config)
    if not path:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def check_one(config: dict, capability: str, name: str, overrides: dict | None = None, deep: bool = False) -> dict:
    """健康检查一个具体引擎；默认走轻量模式（只验证连通与配置是否对得上）。

    ``overrides`` 让设置页可以拿表单里当前填的值试一下，不必先保存。
    ``deep`` 才做「真出声 / 真出图」的重活。
    """
    section = config.get("providers", {}).get(capability, {})
    provider = section.get(name) if isinstance(section, dict) else None
    if not isinstance(provider, dict):
        return {"capability": capability, "name": name, "type": "", "ok": False, "message": "未找到该引擎"}
    provider = apply_overrides(provider, overrides)
    return check_provider(capability, name, provider, config.get("runtime", {}), deep=deep)


# type 决定体检方式，不允许从表单覆盖；其余标量字段都可以按引擎单独保存。
UNEDITABLE_FIELDS = ("type", "active")
# GET /api/providers 返回的配置里，真实密钥不回传前端，用这个哨兵占位；
# 保存/试连时遇到哨兵或空值就沿用库里已存的真值（留空 = 保持不变）。
AUTH_MASK = "__EASEL_SAVED__"


def mask_config(config: dict) -> dict:
    """返回给前端的配置副本：真实密钥替换为哨兵，env: 引用原样保留。"""
    masked = deepcopy(config)
    for section in (masked.get("providers") or {}).values():
        if not isinstance(section, dict):
            continue
        for provider in section.values():
            if not isinstance(provider, dict):
                continue
            auth = str(provider.get("auth") or "")
            if auth and not auth.startswith("env:"):
                provider["auth"] = AUTH_MASK
    return masked


def restore_saved_auth(config: dict, previous: dict | None) -> dict:
    """把掩码/空 auth 还原成库里已存的真值（全量保存路径用）。"""
    previous = previous or {}
    for capability, section in (config.get("providers") or {}).items():
        if not isinstance(section, dict):
            continue
        previous_section = (previous.get("providers") or {}).get(capability)
        if not isinstance(previous_section, dict):
            continue
        for name, provider in section.items():
            if not isinstance(provider, dict) or provider.get("auth") not in ("", AUTH_MASK):
                continue
            previous_provider = previous_section.get(name)
            if isinstance(previous_provider, dict) and previous_provider.get("auth"):
                provider["auth"] = previous_provider["auth"]
    return config


def apply_overrides(provider: dict, values: dict | None) -> dict:
    merged = deepcopy(provider)
    for key, value in (values or {}).items():
        if not isinstance(key, str) or key in UNEDITABLE_FIELDS or key.startswith("_"):
            continue
        if key == "auth" and (value is None or str(value).strip() in ("", AUTH_MASK)):
            # auth 是回传敏感字段：空值/哨兵都表示"保持已存值"，不覆盖。
            continue
        if value is None:
            merged[key] = ""
        elif isinstance(value, (str, int, float, bool)):
            merged[key] = value.strip() if isinstance(value, str) else value
    return merged


def merge_provider(config: dict, capability: str, name: str, values: dict | None, activate: bool = False) -> dict:
    """只改一个引擎的字段（可选把它设为该能力的默认），其余配置保持不动。"""
    updated = deepcopy(config)
    providers = updated.setdefault("providers", {})
    section = providers.setdefault(capability, {})
    current = section.get(name) if isinstance(section.get(name), dict) else {}
    section[name] = apply_overrides(current, values)
    if activate:
        section["active"] = name
    return normalize_config(updated)


def check_all(config: dict, deep: bool = False) -> list[dict]:
    runtime = config.get("runtime", {})
    results = []
    for capability in ("tts", "image", "asr", "text"):
        providers = config.get("providers", {}).get(capability, {})
        active = providers.get("active")
        if active and active in providers and isinstance(providers[active], dict):
            results.append(check_provider(capability, active, providers[active], runtime, deep=deep))
    result = check_runtime(runtime)
    results.extend(result["items"])
    return results


# ---- 全量体检的后台化：GET /api/providers 不再同步跑 30s 的 LLM 探测 ---- #

_HEALTH_LOCK = threading.Lock()
_HEALTH: dict = {"key": None, "at": 0.0, "items": None, "checking": False}
_HEALTH_TTL = 300


def _health_fingerprint(config: dict, deep: bool) -> str:
    payload = json.dumps([config, bool(deep)], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def health_snapshot(config: dict, deep: bool = False) -> dict:
    """立即返回缓存的全量体检结果；没有新鲜结果就起后台线程算。

    返回 ``{"items": [...], "checking": bool}``：items 可能为上次结果或空列表，
    ``checking=True`` 时前端稍后重新拉一次就能拿到新结果。配置一变指纹就变。
    """
    key = _health_fingerprint(config, deep)
    with _HEALTH_LOCK:
        fresh = (
            _HEALTH["key"] == key
            and _HEALTH["items"] is not None
            and time.monotonic() - _HEALTH["at"] < _HEALTH_TTL
        )
        if fresh:
            return {"items": _HEALTH["items"], "checking": False}
        stale = _HEALTH["items"] if _HEALTH["key"] == key else None
        if _HEALTH["checking"]:
            return {"items": stale or [], "checking": True}
        _HEALTH["checking"] = True

    def worker() -> None:
        try:
            items = check_all(config, deep=deep)
        except Exception:  # noqa: BLE001 - 体检失败也要解除 checking 状态
            items = []
        with _HEALTH_LOCK:
            _HEALTH.update(key=key, at=time.monotonic(), items=items, checking=False)

    threading.Thread(target=worker, name="provider-health", daemon=True).start()
    return {"items": stale or [], "checking": True}


def check_runtime(runtime: dict) -> dict:
    """运行时面板的单独体检：ffmpeg + ffprobe。"""
    ffmpeg_path = str(runtime.get("ffmpeg_path") or "ffmpeg")
    ok_ffmpeg, message_ffmpeg = check_ffmpeg(ffmpeg_path)
    ffprobe_path = _resolved_ffprobe(ffmpeg_path, runtime.get("ffprobe_path"))
    ok_ffprobe, message_ffprobe = check_ffmpeg(ffprobe_path)
    items = [
        {"capability": "render", "name": "ffmpeg", "type": "binary", "ok": ok_ffmpeg, "message": message_ffmpeg},
        {"capability": "render", "name": "ffprobe", "type": "binary", "ok": ok_ffprobe, "message": message_ffprobe},
    ]
    ok = ok_ffmpeg and ok_ffprobe
    summary = (
        f"ffmpeg 可用 · ffprobe 可用" if ok
        else " · ".join(item["message"] for item in items if not item["ok"])
    )
    return {"capability": "runtime", "name": "runtime", "type": "runtime", "ok": ok, "message": summary, "items": items}
