#!/usr/bin/env python3
"""Draft a narration script with an OpenAI-compatible chat model.

The studio's second wizard step can either take a pasted script or ask a model
to write one.  This module owns the prompt, the HTTP call and the light clean-up
that turns the answer into segments the rest of the pipeline understands.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

try:
    from .segments import segment_text
    from .providers import ANTHROPIC_VERSION, api_format, normalize_base, resolve_value
except ImportError:  # running from server/ directly
    from segments import segment_text  # type: ignore
    from providers import ANTHROPIC_VERSION, api_format, normalize_base, resolve_value  # type: ignore

CHARS_PER_SECOND = 4.0
MIN_SECONDS = 10
MAX_SECONDS = 3600
DEFAULT_SECONDS = 60
MAX_BRIEF = 1200

SYSTEM_PROMPT = (
    "你是资深短视频口播撰稿人。你只输出正文段落：不写标题、不写序号、不写小标题、"
    "不做解释、不用 Markdown、不加括号旁白。"
)

# sleep-story 的结构骨架来自晚风讲史·睡前栏目的 SCRIPT_TEMPLATE.md：
# 固定片头口播承担报题 → 开场钩子 → 全片预告 → 主体各节 → 收束（固定结尾）。
# 片头 0-8s 会固定念「今天咱们聊，{题目}。」，所以正文严禁再写报题句，否则成片里同一句话出现两遍。
# 工作流的分段器按空行切段、TTS 逐段合成，所以骨架用「段落顺序」表达，不写任何标题。
SLEEP_STORY_STRUCTURE = (
    "结构骨架（按此顺序，全部用空行分段的纯文本呈现，禁止写任何标题或标记）：\n"
    "铁律：固定片头口播已经念过报题句「今天咱们聊，……」，正文从第一段起严禁出现报题句"
    "或任何变体（「今天咱们聊——」「咱们今天来聊聊」等同款开头一律不许写），直接从钩子进入正文；\n"
    "1. 开场钩子：用第二人称制造代入（「如果你是……」「你有没有过这种时候……」），"
    "连续短句，2–4 段，最后一句把人引向全片；\n"
    "2. 全片预告：把全片的高光意象连珠炮式抛出，每段 1–2 句，像预告片一样铺开钩子；\n"
    "3. 主体若干节：叙事型按时间线推进，盘点型倒序揭晓；每节内部 = "
    "一句定性 → 一个高光故事 → 一句收尾，一节可以拆成 2–4 段；\n"
    "4. 收束：从具体人物/事件升华到听者自己的情绪，做睡前安抚；最后两行固定结尾，一字不改：\n"
    "「明牌留给明天。今夜，先把自己度过去。」可按主题替换中间一句，但必须以这两行收尾：\n"
    "晚风替你守着。\n"
    "明晚这时候，接着听。\n"
    "合规铁律：只写人物命运与具体事件，不写「统一天下/大一统/发明中国/中央集权/正统」类结论句；"
    "史实关键断语用「据记载/据考证/传说」弱化；引文保留原文并加引号；"
    "语气温柔助眠，句子短，画面感强，不提「关注」「点赞」。"
)

# 各模板的有效语速（字/秒）：sleep-story 按温情读书 0.8× 有效语速标定。
TEMPLATE_RATE = {"sleep-story": 3.5}

TEMPLATE_STYLE = {
    "sleep-story": (
        "睡前故事风格：第二人称或第三人称近距离叙述，水墨奇幻的意象，句子短、画面感强，"
        "语气温柔助眠；开头一句立住悬念，结尾一句把人哄睡，不提「关注」「点赞」。"
    ),
    "history-narration": (
        "讲史口吻：时间线清楚，先抛出一个反常识的问题，再讲人物处境与关键转折，"
        "收尾留一句回味；不要生硬罗列年号。"
    ),
    "book-excerpt-rhythm": "书摘节奏：短句为主，多用金句与留白，每段只推进一个意思。",
    "short-drama": (
        "短剧对白：每一行以「甲：」或「乙：」开头，人物不超过两人，"
        "台词要短、有冲突、有钩子，不要写场景说明。"
    ),
    "product-promo": "产品种草：痛点前置 → 具体方案 → 真实利益 → 轻行动号召，说人话，不要形容词堆砌。",
    "explainer": "科普解说：先用一个具体例子破题，再讲清原理，最后给一句可带走的结论。",
    "data-visualization": "数据解读：先说结论，再说数据怎么变，最后说这对观众意味着什么。",
}

# 带完整结构骨架的模板：骨架优先于通用风格句。
TEMPLATE_STRUCTURE = {
    "sleep-story": SLEEP_STORY_STRUCTURE,
}

# 结构模板的硬性收尾标记：缺了它说明模型输出被截断，宁可报错也不给残文。
TEMPLATE_ENDING_MARK = {
    "sleep-story": "晚风替你守着",
}

FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$", re.MULTILINE)
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s.*$", re.MULTILINE)
BULLET_RE = re.compile(
    r"^\s*(?:"
    r"\d{1,2}[.、)](?!\d)"                       # 1. / 2、 / 3)
    r"|第[一二三四五六七八九十]{1,3}[段节][:：、.]"  # 第一段：/ 第2节.
    r"|段落?\s*\d{1,2}[:：、.]"                    # 段落1：
    r"|[一二三四五六七八九十]{1,3}、"                # 一、
    r")\s*",
    re.MULTILINE,
)


class ScriptError(RuntimeError):
    """A user-actionable script generation failure."""


def _output_budget(provider_config: dict, expected: int) -> int:
    """输出 token 预算：推理型模型会先烧一大段 thinking（实测 hy4flash 1800 全烧在思考上、
    正文一个字没写就截断），所以预算取「目标字数×3」与 8000 的较大值兜底。"""
    return max(_int(provider_config.get("max_tokens"), 1800), expected * 3, 8000)


def generate_streaming(
    project: dict,
    template: dict,
    config: dict,
    brief: str = "",
    target_seconds: int = DEFAULT_SECONDS,
    on_delta=None,
    on_thinking=None,
) -> dict:
    """与 generate 同参，但走流式接口逐段回调 on_delta(raw_delta)。

    流式过程中把模型的原始增量实时推给调用方（前端打字机）；
    全文到位后再做与 generate 相同的清洗、结尾校验和统计。
    """
    provider, provider_config = _active_provider(config)
    if provider_config.get("type") != "llm":
        raise ScriptError(f"当前文案引擎「{provider}」不支持生成，请在设置里选择文案模型")

    base = normalize_base(resolve_value(provider_config.get("endpoint"), "LLM_BASE_URL"))
    model = resolve_value(provider_config.get("model"), "LLM_MODEL")
    key = resolve_value(provider_config.get("auth"), "LLM_API_KEY")
    if not base or not model or not key:
        raise ScriptError("文案模型未配置：请在「设置 → 文案模型」填写 Base URL、模型和 API Key")

    seconds = _clamp_seconds(target_seconds)
    brief = str(brief or "").strip()[:MAX_BRIEF]
    system, user, expected = build_prompt(project, template, provider_config, brief, seconds)

    started = time.time()
    chat_config = {**provider_config, "max_tokens": _output_budget(provider_config, expected)}
    # 流式已经把增量实时推给了前端，所以只在「一个字都没收到」时静默加倍重试；
    # 收到过正文但被截断的情况没法重推，只能报错让用户调整。
    for attempt in range(3):
        parts: list[str] = []
        finish_reason = ""
        try:
            for delta, reason in _chat_stream(base, model, key, system, user, chat_config):
                if reason == "__thinking__":
                    # 推理模型的思考阶段：没有正文增量，通知调用方「思考中」避免前端像卡住。
                    if callable(on_thinking):
                        try:
                            on_thinking()
                        except TypeError:
                            on_thinking()
                    continue
                if delta:
                    parts.append(delta)
                    if callable(on_delta):
                        try:
                            on_delta(delta)
                        except TypeError:
                            on_delta(delta)
                if reason:
                    finish_reason = reason
        except (TimeoutError, OSError) as error:
            # 断流/读超时：把已收到的字数带出来，前端知道不是模型卡住而是连接断了。
            received = len("".join(parts))
            raise ScriptError(
                f"文案流式连接中断（已收到 {received} 字）：{error}"
            ) from error
        text = "".join(parts)
        truncated = finish_reason in ("length", "max_tokens")
        # 两种情况都要加倍预算重试：显式截断、或网关直接断流（无 stop_reason）导致正文为空——
        # 推理模型的思考把预算烧光后，网关有时不回 stop_reason 就断开了。
        if not truncated and text.strip():
            break
        if text.strip():
            raise ScriptError("文案模型输出被 max_token 预算截断，需要更大预算重试")
        if attempt == 2:
            raise ScriptError("文案模型把输出预算全花在了思考上，正文一个字没写；请换个非推理模型或稍后再试")
        chat_config = {**chat_config, "max_tokens": chat_config["max_tokens"] * 2}
    # OpenAI 的截断标记是 finish_reason=length；Anthropic 是 stop_reason=max_tokens。
    cleaned = _validate_reply(text, template, expected)
    segments = segment_text(cleaned)
    return {
        "script": cleaned,
        "chars": len(re.sub(r"\s", "", cleaned)),
        "segments": len(segments),
        "model": model,
        "provider": provider,
        "target_seconds": seconds,
        "expected_chars": expected,
        "elapsed_s": round(time.time() - started, 1),
        "brief": brief,
    }


def _validate_reply(text: str, template: dict, expected: int) -> str:
    """清洗 + 结尾校验：generate 与 generate_streaming 共用的收尾规则。"""
    cleaned = clean_script(text)
    if not cleaned:
        raise ScriptError("文案模型返回了空内容，换个说法再试一次")
    ending_mark = TEMPLATE_ENDING_MARK.get(str(template.get("id") or ""))
    if ending_mark and ending_mark not in cleaned:
        got = len(re.sub(r"\s", "", cleaned))
        raise ScriptError(
            f"文案模型没有写出固定结尾（「{ending_mark}」），多半是被输出预算截断"
            f"（得到 {got} 字 / 目标 {expected} 字）。试试把目标时长调小，或在设置里换更强的文案模型。"
        )
    return cleaned


def generate(project: dict, template: dict, config: dict, brief: str = "", target_seconds: int = DEFAULT_SECONDS, log=None) -> dict:
    provider, provider_config = _active_provider(config)
    if provider_config.get("type") != "llm":
        raise ScriptError(f"当前文案引擎「{provider}」不支持生成，请在设置里选择文案模型")

    base = normalize_base(resolve_value(provider_config.get("endpoint"), "LLM_BASE_URL"))
    model = resolve_value(provider_config.get("model"), "LLM_MODEL")
    key = resolve_value(provider_config.get("auth"), "LLM_API_KEY")
    if not base or not model or not key:
        raise ScriptError("文案模型未配置：请在「设置 → 文案模型」填写 Base URL、模型和 API Key")

    seconds = _clamp_seconds(target_seconds)
    brief = str(brief or "").strip()[:MAX_BRIEF]
    system, user, expected = build_prompt(project, template, provider_config, brief, seconds)
    _emit(log, f"文案模型 {model} · 目标 {seconds}s / 约 {expected} 字", 20)

    started = time.time()
    # 长稿需要更大的输出预算；推理型模型还要给 thinking 留足余量（见 _output_budget）。
    chat_config = {**provider_config, "max_tokens": _output_budget(provider_config, expected)}
    try:
        reply = _chat(base, model, key, system, user, chat_config)
    except ScriptError as error:
        # 网关报预算耗尽（HTTP 502 detail 或 finish_reason=length）时加倍重试一次。
        if "max_token" not in str(error):
            raise
        chat_config = {**chat_config, "max_tokens": chat_config["max_tokens"] * 2}
        reply = _chat(base, model, key, system, user, chat_config)
    text = _validate_reply(reply, template, expected)
    segments = segment_text(text)
    _emit(log, f"生成 {len(text)} 字 / {len(segments)} 段 · {time.time() - started:.1f}s", 100)
    return {
        "script": text,
        "chars": len(re.sub(r"\s", "", text)),
        "segments": len(segments),
        "model": model,
        "provider": provider,
        "target_seconds": seconds,
        "expected_chars": expected,
        "elapsed_s": round(time.time() - started, 1),
        "brief": brief,
    }


def build_prompt(project: dict, template: dict, provider_config: dict, brief: str, seconds: int) -> tuple[str, str, int]:
    template_id = str(template.get("id") or "")
    rate = TEMPLATE_RATE.get(template_id, CHARS_PER_SECOND)
    expected = max(60, int(seconds * rate))
    # 段数由「每段约 120 字」反推；原来硬 cap 到 40 段，长目标会出现
    # 「40 段 × 每段 90–150 字」但要求 1 万字的数学矛盾。
    paragraphs = max(3, round(expected / 120))
    topic = brief or str(project.get("name") or "").strip() or template.get("name", "")
    lines = [
        f"视频类型：{template.get('name', '短视频')}",
        f"项目名称：{project.get('name', '')}",
        f"本期主题 / 要点：{topic}",
        f"目标：口播约 {seconds} 秒，全文 {expected} 字左右，分成 {paragraphs} 段。",
        "",
        "写作要求：",
        f"1. 每段 90–150 字（写满，不要一两句就断段），段与段之间空一行；总段数控制在 {max(3, paragraphs - 2)}–{paragraphs + 2} 段；",
        "2. 只输出正文段落，不要任何标题、编号、解释或 Markdown 标记。",
    ]
    structure = TEMPLATE_STRUCTURE.get(template_id)
    item_no = 3
    if structure:
        lines.append(f"{item_no}. {structure}")
        item_no += 1
        lines.append(f"{item_no}. " + "字数硬要求：目标 {sec} 秒就是 {chars} 字左右，宁可把每节的高光故事写得更具体（时间、地点、人物、转折），也不许少字数。".format(sec=seconds, chars=expected))
        item_no += 1
    else:
        lines.append(
            f"{item_no}. 第一段直接抛钩子，最后一段落到情绪或结论上，不要写「本期就到这里」这类套话；"
        )
        item_no += 1
    rules = str(template.get("script_rules") or "").strip()
    if rules:
        announcement = _opening_announcement(project)
        if announcement:
            rules = rules.replace("{topic}", announcement)
        lines.append(f"{item_no}. {rules}")
        item_no += 1
    style = TEMPLATE_STYLE.get(template_id)
    if style:
        lines.append(f"{item_no}. {style}")
    extra_system = str(provider_config.get("system_prompt") or "").strip()
    system = SYSTEM_PROMPT + (f"\n\n{extra_system}" if extra_system else "")
    return system, "\n".join(lines), expected


def _opening_announcement(project: dict) -> str:
    """The exact sentence the fixed sleep-story opening already speaks aloud."""
    try:
        from .sleep_story import topic_text
    except ImportError:
        from sleep_story import topic_text  # type: ignore
    try:
        return topic_text(project)
    except Exception:  # noqa: BLE001 - fall back to the default announcement format
        return f"今天咱们聊，{str(project.get('name') or '').strip()}。"


def clean_script(raw: str) -> str:
    text = str(raw or "").strip()
    text = FENCE_RE.sub("", text)
    text = HEADING_RE.sub("", text)
    text = BULLET_RE.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    paragraphs = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    kept = [line for line in paragraphs if line]
    return "\n\n".join(kept).strip()


def _active_provider(config: dict) -> tuple[str, dict]:
    section = (config or {}).get("providers", {}).get("text", {})
    active = str(section.get("active") or "")
    provider = section.get(active)
    return active, provider if isinstance(provider, dict) else {}


def _clamp_seconds(value) -> int:
    try:
        seconds = int(float(value))
    except (TypeError, ValueError):
        return DEFAULT_SECONDS
    return max(MIN_SECONDS, min(MAX_SECONDS, seconds))


def _chat(base: str, model: str, key: str, system: str, user: str, provider_config: dict) -> str:
    if api_format(provider_config) == "anthropic":
        return _chat_messages(base, model, key, system, user, provider_config)
    return _chat_completions(base, model, key, system, user, provider_config)


def _chat_stream(base: str, model: str, key: str, system: str, user: str, provider_config: dict):
    """流式调文案模型：yield (delta_text, finish_reason)。

    finish_reason 只在流的最后出现（可能为空串）；截断检测靠它。
    """
    if api_format(provider_config) == "anthropic":
        yield from _chat_stream_messages(base, model, key, system, user, provider_config)
    else:
        yield from _chat_stream_completions(base, model, key, system, user, provider_config)


def _open_sse_stream(endpoint: str, payload: dict, headers: dict):
    """POST 请求并返回逐行读取的 SSE 响应（OpenAI 与 Anthropic 都是 SSE）。

    网关经常 HTTP 200 + JSON 错误体（密钥错/模型名错/额度不足），流式解析会得到
    空流；这里先校验 Content-Type，非 event-stream 就把错误体解析出来直接报错。
    """
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream", **headers},
        method="POST",
    )
    try:
        response = urllib.request.urlopen(request, timeout=300)
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = error.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001 - best effort
            detail = ""
        if error.code in (401, 403):
            raise ScriptError(f"文案模型拒绝密钥（HTTP {error.code}），请检查 API Key") from error
        if error.code == 404:
            raise ScriptError("文案接口 404：确认 Base URL 是否包含 /v1，以及 API 格式有没有选对（流式需网关支持 stream=true）") from error
        raise ScriptError(f"文案接口返回 HTTP {error.code}：{detail}") from error
    except urllib.error.URLError as error:
        raise ScriptError(f"连不上文案接口：{error.reason}") from error
    content_type = (response.headers.get("Content-Type") or "").lower()
    if "text/event-stream" not in content_type:
        body = ""
        try:
            body = response.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - best effort
            body = ""
        finally:
            response.close()
        message = body.strip()[:300]
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                error_field = parsed.get("error")
                message = str((error_field or {}).get("message") if isinstance(error_field, dict) else error_field
                              or parsed.get("message") or body.strip())
        except Exception:  # noqa: BLE001 - 不是 JSON 就展示原文
            pass
        raise ScriptError(f"文案接口没有返回 SSE 流（Content-Type: {content_type or '未知'}）：{message[:300]}")
    return response


def _chat_stream_completions(base: str, model: str, key: str, system: str, user: str, provider_config: dict):
    endpoint = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": _float(provider_config.get("temperature"), 0.8),
        "max_tokens": _int(provider_config.get("max_tokens"), 1800),
        "stream": True,
    }
    response = _open_sse_stream(endpoint, payload, {"Authorization": f"Bearer {key}"})
    with response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            choices = chunk.get("choices") or []
            if not choices:
                continue
            choice = choices[0]
            delta = choice.get("delta") or {}
            yield str(delta.get("content") or ""), str(choice.get("finish_reason") or "")


def _chat_stream_messages(base: str, model: str, key: str, system: str, user: str, provider_config: dict):
    endpoint = base if base.endswith("/messages") else f"{base}/messages"
    payload = {
        "model": model,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "temperature": min(1.0, _float(provider_config.get("temperature"), 0.8)),
        "max_tokens": _int(provider_config.get("max_tokens"), 1800),
        "stream": True,
    }
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    try:
        response = _open_sse_stream(endpoint, payload, headers)
    except ScriptError as error:
        if "拒绝密钥" not in str(error):
            raise
        response = _open_sse_stream(endpoint, payload, {"Authorization": f"Bearer {key}", "anthropic-version": ANTHROPIC_VERSION})
    with response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            event_type = str(chunk.get("type") or "")
            if event_type == "content_block_delta":
                delta = chunk.get("delta") or {}
                if str(delta.get("type") or "") == "thinking_delta":
                    yield "", "__thinking__"
                yield str(delta.get("text") or ""), ""
            elif event_type == "message_delta":
                yield "", str((chunk.get("delta") or {}).get("stop_reason") or "")


def _chat_completions(base: str, model: str, key: str, system: str, user: str, provider_config: dict) -> str:
    endpoint = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": _float(provider_config.get("temperature"), 0.8),
        "max_tokens": _int(provider_config.get("max_tokens"), 1800),
        "stream": False,
    }
    result = _post(endpoint, payload, {"Authorization": f"Bearer {key}"})
    choices = result.get("choices") or []
    if not choices:
        raise ScriptError("文案接口没有返回 choices")
    message = choices[0].get("message") or {}
    # 推理型模型会先给 reasoning_content，正文才是 content；content 可能是 null。
    text = str(message.get("content") or choices[0].get("text") or "")
    if choices[0].get("finish_reason") == "length":
        raise ScriptError("文案模型输出被 max_token 预算截断，需要更大预算重试")
    return text


def _chat_messages(base: str, model: str, key: str, system: str, user: str, provider_config: dict) -> str:
    """Anthropic Messages 格式（/v1/messages）：system 单独一个字段，正文在 content 数组里。

    本地网关（magpie 等）和 Claude 官方都走这条路；里面可能先给 thinking 块，要跳过。
    """
    endpoint = base if base.endswith("/messages") else f"{base}/messages"
    payload = {
        "model": model,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "temperature": min(1.0, _float(provider_config.get("temperature"), 0.8)),
        "max_tokens": _int(provider_config.get("max_tokens"), 1800),
    }
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    try:
        result = _post(endpoint, payload, headers)
    except ScriptError as error:
        if "拒绝密钥" not in str(error):
            raise
        # 少数网关只认 Bearer
        result = _post(endpoint, payload, {"Authorization": f"Bearer {key}", "anthropic-version": ANTHROPIC_VERSION})
    blocks = result.get("content")
    if not isinstance(blocks, list):
        raise ScriptError("文案接口没有返回 content")
    texts = [
        str(block.get("text") or "")
        for block in blocks
        if isinstance(block, dict) and block.get("type") in (None, "text")
    ]
    text = "".join(texts).strip()
    if result.get("stop_reason") == "max_tokens":
        raise ScriptError("文案模型输出被 max_token 预算截断，需要更大预算重试")
    return text


def _post(endpoint: str, payload: dict, headers: dict) -> dict:
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = error.read().decode("utf-8", "replace")[:200]
        except Exception:  # noqa: BLE001 - best effort
            detail = ""
        if error.code in (401, 403):
            raise ScriptError(f"文案模型拒绝密钥（HTTP {error.code}），请检查 API Key") from error
        if error.code == 404:
            raise ScriptError("文案接口 404：确认 Base URL 是否包含 /v1，以及 API 格式有没有选对") from error
        raise ScriptError(f"文案接口返回 HTTP {error.code}：{detail}") from error
    except urllib.error.URLError as error:
        raise ScriptError(f"连不上文案接口：{error.reason}") from error


def _float(value, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _int(value, fallback: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _emit(log, message: str, progress: int | None = None) -> None:
    if callable(log):
        log(message, progress)
