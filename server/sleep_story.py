#!/usr/bin/env python3
"""Sleep-story column production helpers.

This module reproduces the distinctive parts of the original
``晚风讲史·睡前栏目`` pipeline: a fixed 0-8s opening, CosyVoice3-oriented
narration QC, narrative pauses, a frame-by-frame player UI, layered audio
mixing, 14 content checks and platform publish packs.
"""
from __future__ import annotations

import difflib
import json
import math
import os
import random
import re
import shutil
import subprocess
import wave
from pathlib import Path

try:
    from . import paths, audio, segments as segment_utils, visuals, workspace
except ImportError:  # running from server/ directly
    import paths  # type: ignore
    import audio  # type: ignore
    import segments as segment_utils  # type: ignore
    import visuals  # type: ignore
    import workspace  # type: ignore

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
ASSETS = ROOT / "assets" / "sleep-story"
FONTS = ROOT / "assets" / "fonts"

BODY_AT_S = 8.36
SLOGAN_DELAY_MS = 40
TAG_DELAY_MS = 1520
TOPIC_DELAY_MS = 3600
SLOGAN_GAIN = 2.5
TAG_GAIN = 2.0
TOPIC_GAIN = 2.0
SENTENCE_GAP = 0.35
SECTION_GAP = 1.5
ENDING_HOLD = 12.0
SUBTITLE_MAX = 18
SEEDS = (42, 7, 123, 2024, 999)
SAMPLE_RATE = 48000

_PUNCT = re.compile(r"[\s，。！？；：、,.!?;:…—\-]+")
# 报题去包装：栏目前缀 / 「X分钟带你看完…」/ 「·」「：」这类分隔
_COLUMN_PREFIX = re.compile(r"^睡前.{0,12}?(?:志|篇|故事|栏目|专栏)(?:篇|之)?\s*")
_DURATION_WRAP = re.compile(r"^\s*\d+\s*分钟\s*带你看完(.+?)(?:的?一生)?\s*$")
_TOPIC_SEP = re.compile(r"[·•：:｜|]")
_LEAD_JOINER = re.compile(r"^[之·•：:｜|\s]+")
_HEADLINE_HINT = re.compile(r"分钟|带你看完|完整版|上集|下集|全集")
_SENTENCE_END = re.compile(r"[。！？!?]$")
# 口播抬头：「今天咱们聊」「咱们聊聊」「来，说说」——两边剥离后再比，口径才一致
_LEAD_WRAPPER = re.compile(r"^(?:今天|咱们|我们|那|就|来|先|再)*(?:聊聊|聊一聊|聊|说说|说说看|讲讲|看看|看一下)")
LEAD_DUP_THRESHOLD = 0.6  # 正文首句与片头报题的重复度阈值；再低会误删正常的开场句


def _ffmpeg() -> str:
    return shutil.which(os.environ.get("EASEL_FFMPEG", "ffmpeg")) or os.environ.get("EASEL_FFMPEG", "ffmpeg")


def _emit(log, message: str, progress: int | None = None) -> None:
    if not callable(log):
        return
    try:
        log(message, progress) if progress is not None else log(message)
    except TypeError:
        log(message)


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path: Path, default=None):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def topic_text(project: dict, settings: dict | None = None) -> str:
    settings = settings if settings is not None else workspace.get_project_settings(project["id"])
    value = str(settings.get("opening_topic") or "").strip()
    if value:
        return value
    return f"今天咱们聊，{topic_subject(project)}。"


def spoken_topic(project: dict, settings: dict | None = None) -> str:
    """片头**实际念出来的**报题文本——全流程唯一口径。

    报题既可能来自 ``opening_topic`` 设置，也可能是「今天咱们聊，{题目}。」。
    片头合成时把最终文本写进了 ``opening/opening_tracks.json``；正文去重必须
    按这一份实际口播文本判断，否则设置一改、两处口径分叉，正文就会复读片头。
    """
    root = workspace.project_dir(project["id"])
    tracks = _read_json(root / "opening" / "opening_tracks.json", {}) or {}
    recorded = str(tracks.get("topic_text") or "").strip()
    if recorded:
        return recorded
    return topic_text(project, settings)


def topic_subject(project: dict) -> str:
    """从项目名里取出「题目」本身，去掉栏目后缀和「X分钟带你看完…」这类包装。

    报题只念题目：项目名 ``睡前历史人物志·东北王张作霖`` 念成
    ``今天咱们聊，东北王张作霖。``——栏目名已经由片头 tag 交代过，再念一遍
    会和正文开头的标题行撞车。
    """
    raw = str(project.get("name") or "").strip()
    text = _COLUMN_PREFIX.sub("", raw)
    text = _LEAD_JOINER.sub("", text).strip()
    match = _DURATION_WRAP.match(text)
    if match:
        text = match.group(1)
    parts = [part.strip() for part in _TOPIC_SEP.split(text) if part.strip()]
    if parts:
        text = parts[-1]
    text = text.strip("，,。.、 ")
    return text or raw or "本期睡前故事"


def topic_end_s(project: dict) -> float | None:
    """Actual end time of the opening announcement (delay + wav duration).

    延迟从 opening_tracks.json 读（三段按实际时长排队后不再是固定值）。
    """
    root = workspace.project_dir(project["id"])
    tracks = _read_json(root / "opening" / "opening_tracks.json", {}) or {}
    topic = root / "opening" / "voB_topic.wav"
    if not topic.is_file():
        return None
    try:
        with wave.open(str(topic), "rb") as handle:
            duration = handle.getnframes() / float(handle.getframerate() or SAMPLE_RATE)
    except Exception:  # noqa: BLE001 - unreadable wav falls back to the fixed body time
        return None
    delay = TOPIC_DELAY_MS / 1000
    for track in tracks.get("tracks", []):
        if track.get("file") == "voB_topic.wav":
            delay = float(track.get("delay_ms") or TOPIC_DELAY_MS) / 1000
    return delay + duration


def body_at_s(project: dict) -> float:
    """正文起点：优先读片头落盘的 body_at_s（报题说完再留气口）。"""
    root = workspace.project_dir(project["id"])
    tracks = _read_json(root / "opening" / "opening_tracks.json", {}) or {}
    value = tracks.get("body_at_s")
    try:
        return float(value) if value else BODY_AT_S
    except (TypeError, ValueError):
        return BODY_AT_S


def _normalize_text(value: str) -> str:
    return _PUNCT.sub("", str(value or "")).lower()


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？；!?;])", str(text or "").strip())
    return [part for part in parts if part.strip()]


def _similar(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def split_sentences(text: str) -> list[str]:
    """按句末标点切句（公开别名，供去重与门禁共用）。"""
    return _split_sentences(text)


def _lead_key(value: str) -> str:
    """把一个句子/题目剥成「可比的正文内核」：去标点、去口播抬头、去栏目/时长包装。"""
    text = _normalize_text(value)
    previous = None
    while previous != text:
        previous = text
        text = _LEAD_WRAPPER.sub("", text)
        text = _COLUMN_PREFIX.sub("", text)
    match = _DURATION_WRAP.match(text)
    if match:
        text = match.group(1)
    return _LEAD_JOINER.sub("", text)


def lead_similarity(sentence: str, topic: str) -> float:
    """一句正文与片头报题的重复度（0-1）。

    先整句比，再剥掉「今天咱们聊」「睡前人物志」「X分钟带你看完」这类包装后比。
    长句不算复读：正文里提到人名是正常的（「东北王张作霖，1883年生在奉天」），
    只有「基本就是把题目再说一遍」才算——所以内核长度明显超过题目时直接判 0。
    """
    left = _lead_key(sentence)
    right = _lead_key(topic)
    if not left or not right:
        return 0.0
    if len(left) > len(right) * 1.4 + 2:
        return round(min(_similar(_normalize_text(sentence), _normalize_text(topic)), 0.59), 3)
    direct = _similar(_normalize_text(sentence), _normalize_text(topic))
    stripped = _similar(left, right)
    return round(max(direct, stripped), 3)


def looks_like_headline(text: str, project: dict) -> bool:
    """判断一段文字是不是「标题行」——标题是看的，不该念进正文。

    典型形态：没有句末标点、长度像标题、带栏目名 / 时长包装，例如
    ``睡前历史人物志：二十六分钟带你看完东北王张作霖的一生``。
    """
    raw = str(text or "").strip()
    if not raw or len(raw) > 40 or "。" in raw:
        return False
    if _SENTENCE_END.search(raw):
        return False
    norm = _normalize_text(raw)
    name = _normalize_text(project.get("name"))
    subject = _normalize_text(topic_subject(project))
    if name and (norm in name or name in norm):
        return True
    if subject and subject in norm and len(norm) <= len(subject) + 12:
        return True
    return bool(_HEADLINE_HINT.search(raw))


def dedupe_body_lead(project: dict, segments: list[dict], log=None, topic: str | None = None) -> list[dict]:
    """Drop the title line / sentences that merely repeat the fixed opening announcement.

    片头已经念过「今天咱们聊，{题目}。」，正文开头若再来一遍标题行，听感就是复读。
    这里先去掉正文首段的标题行，再削掉与报题高度重合的开头句，最后把清理过的
    分段写回 ``segments.json``——所有步骤都按同一份分段走。

    ``topic`` 默认取片头**实际口播**的文本（``opening_tracks.json``），不按当前
    设置重算——口径分叉正是「报题念一遍、正文又来一遍」的根因。
    """
    if not segments:
        return segments
    topic = _normalize_text(topic if topic is not None else spoken_topic(project))
    removed = 0
    start = 0
    while start < len(segments) and looks_like_headline(segments[start].get("text") or "", project):
        _emit(log, f"正文首段是标题行，不朗读：{str(segments[start].get('text'))[:36]}")
        start += 1
        removed += 1
    cleaned = [{**segment} for segment in segments[start:]]
    if cleaned:
        first = cleaned[0]
        sentences = _split_sentences(first.get("text") or "")
        dropped = 0
        while sentences and topic and lead_similarity(sentences[0], topic) >= LEAD_DUP_THRESHOLD:
            _emit(log, f"正文首句与片头报题重复，已去重：{sentences[0][:36]}")
            sentences.pop(0)
            dropped += 1
        if dropped:
            removed += dropped
            if sentences:
                first["text"] = "".join(sentences)
            else:
                cleaned.pop(0)
    if not removed:
        return segments
    if not cleaned:
        raise ValueError("正文与片头报题完全重复，请修改文稿开头")
    for new_index, segment in enumerate(cleaned, start=1):
        segment["index"] = new_index
    root = workspace.ensure_project(project)
    workspace.write_json(root / "segments.json", cleaned)
    _emit(log, f"正文去重完成：移除 {removed} 处，剩 {len(cleaned)} 段")
    return cleaned


def build_opening(project: dict, template: dict, config: dict, log=None) -> dict:
    """Create the fixed 0-8s opening and its single source of truth.

    片头三段（口号/tag/报题）**全部用当前配音引擎合成**（温情读书男声），
    不再混用原声素材——原素材是女声，和正文男声割裂。口号/tag 文本固定，
    合成结果按文本 sha1 缓存：只有换音色/换文本才会重合成，日常零额外耗时。
    """
    root = workspace.ensure_project(project)
    opening = root / "opening"
    opening.mkdir(parents=True, exist_ok=True)
    settings = workspace.get_project_settings(project["id"])
    text = topic_text(project, settings)

    import hashlib

    previous = _read_json(opening / "opening_tracks.json", {}) or {}
    previous_sha = str(previous.get("voice_sha1") or "")
    voice_now = str((config or {}).get("providers", {}).get("tts", {}).get("active") or "")

    # 固定文案：口号只念口号本身（之前误把 tag 文案拼进口号，合成 5.8s 与后两段叠音）
    slogan_text = "就它了开睡。"
    tag_text = "千奇风云人物之，晚风讲史。"
    topic_sha1 = hashlib.sha1(text.encode("utf-8")).hexdigest()
    slogan_sha1 = hashlib.sha1(slogan_text.encode("utf-8")).hexdigest()
    tag_sha1 = hashlib.sha1(tag_text.encode("utf-8")).hexdigest()

    def _synthesize(name: str, content: str, content_sha1: str, target: Path, delay_pct: int) -> None:
        cached_sha = str(previous.get(f"{name}_sha1") or "")
        if (
            target.exists()
            and target.stat().st_size > 20000
            and cached_sha == content_sha1
            and previous_sha == voice_now
        ):
            return  # 同文本 + 同引擎：命中缓存
        _emit(log, f"合成片头{name}：{content}", delay_pct)
        result = audio.synthesize_to(content, config, target, log, settings)
        _emit(log, f"{name}合成完成 · {result['provider']} · {result['duration']:.1f}s", delay_pct + 10)

    _synthesize("口号", slogan_text, slogan_sha1, opening / "voB_slogan.wav", 5)
    _synthesize("栏目tag", tag_text, tag_sha1, opening / "voB_tag.wav", 15)
    _synthesize("报题", text, topic_sha1, opening / "voB_topic.wav", 25)

    # 三段按实际时长顺序排队进场：前一段说完下一段才进，合成音频长度不固定也不会叠音。
    def _wav_duration(path: Path) -> float:
        try:
            with wave.open(str(path), "rb") as handle:
                return handle.getnframes() / float(handle.getframerate() or SAMPLE_RATE)
        except Exception:  # noqa: BLE001 - 读不到就退回固定间隔
            return 0.0

    slogan_dur = _wav_duration(opening / "voB_slogan.wav") or 1.4
    tag_dur = _wav_duration(opening / "voB_tag.wav") or 2.0
    topic_dur = _wav_duration(opening / "voB_topic.wav") or 3.0
    slogan_delay = SLOGAN_DELAY_MS / 1000
    tag_delay = round(slogan_delay + slogan_dur + 0.15, 3)
    topic_delay = round(tag_delay + tag_dur + 0.2, 3)
    # 正文起点 = 报题说完再留一口气口；不再用写死的 8.36s，报题长就自动让位
    body_at_s = round(topic_delay + topic_dur + 0.25, 3)

    tracks = [
        {"file": "voB_slogan.wav", "delay_ms": int(round(slogan_delay * 1000)), "gain": SLOGAN_GAIN, "role": "slogan"},
        {"file": "voB_tag.wav", "delay_ms": int(round(tag_delay * 1000)), "gain": TAG_GAIN, "role": "tag"},
        {"file": "voB_topic.wav", "delay_ms": int(round(topic_delay * 1000)), "gain": TOPIC_GAIN, "role": "topic"},
    ]
    payload = {
        "spec": "睡前栏目固定片头 0-8s：口号 + 栏目 tag + 本期报题，全部由当前配音引擎合成；正文从 8.36s 起",
        "slogan": "voB_slogan.wav",
        "tag": "voB_tag.wav",
        "topic": "voB_topic.wav",
        "topic_text": text,
        "topic_text_sha1": topic_sha1,
        "slogan_text": slogan_text,
        "slogan_sha1": slogan_sha1,
        "tag_text": tag_text,
        "tag_sha1": tag_sha1,
        "voice_sha1": voice_now,
        "body_at_s": body_at_s,
        "tracks": tracks,
    }
    _write_json(opening / "opening_tracks.json", payload)
    verify = verify_opening(project, log=log)
    payload["verification"] = verify
    _write_json(opening / "opening_tracks.json", payload)
    _emit(log, "片头三段完成 · opening_tracks.json 已写入", 95)
    return payload


def pinyin_similarity(expected: str, heard: str) -> tuple[float, str]:
    """Compare two Chinese strings, tolerating homophones when pypinyin exists."""
    try:
        from pypinyin import lazy_pinyin  # type: ignore

        left = "".join(lazy_pinyin(expected or ""))
        right = "".join(lazy_pinyin(heard or ""))
        method = "pinyin"
    except Exception:
        left = _PUNCT.sub("", expected or "")
        right = _PUNCT.sub("", heard or "")
        method = "character_fallback"
    if not left and not right:
        return 1.0, method
    return round(difflib.SequenceMatcher(None, left, right).ratio(), 3), method


def verify_opening(project: dict, heard_text: str | None = None, log=None) -> dict:
    root = workspace.project_dir(project["id"])
    tracks = _read_json(root / "opening" / "opening_tracks.json", {}) or {}
    expected = str(tracks.get("topic_text") or topic_text(project))
    if heard_text is None:
        # 没有 ASR 时无法知道实际念了什么；不要把 expected 跟自己比当成“通过”。
        topic = root / "opening" / "voB_topic.wav"
        exists = topic.is_file() and topic.stat().st_size > 20000
        # QC 时间窗按实际进场延迟算（三段排队后不再是固定 0/1.5/3.6s）
        delays = {t.get("role"): float(t.get("delay_ms") or 0) / 1000 for t in tracks.get("tracks", [])}
        slogan_at = delays.get("slogan", 0.0)
        tag_at = delays.get("tag", 1.5)
        topic_at = delays.get("topic", 3.6)
        result = {
            "expected": expected,
            "heard": None,
            "score": None,
            "threshold": 0.72,
            "method": "not_measured",
            "text_verified": False,
            "ok": exists,
            "windows": [
                (slogan_at, tag_at, "就它了开睡"),
                (tag_at, topic_at, "千奇风云人物之"),
                (topic_at, topic_at + 4.0, expected),
            ],
        }
        _write_json(root / "opening" / "verify.json", result)
        if not result["ok"]:
            _emit(log, "片头报题音频缺失，QC 未过", 90)
        return result
    score, method = pinyin_similarity(expected, heard_text)
    result = {
        "expected": expected,
        "heard": heard_text,
        "score": score,
        "threshold": 0.72,
        "method": method,
        "text_verified": True,
        "ok": score >= 0.72,
        "windows": [(0.0, 1.5, "就它了开睡"), (1.5, 3.6, "千奇风云人物之"), (3.6, 7.2, expected)],
    }
    _write_json(root / "opening" / "verify.json", result)
    if not result["ok"]:
        _emit(log, f"片头报题 QC 未过：{score}（{method}）", 90)
    return result


def build_tts_report(project: dict, segments: list[dict], log=None, cps_limit: float | None = None) -> list[dict]:
    """Write the per-segment TTS QC report used by the original pipeline.

    默认流程没有 ASR，无法验证“实际念出来的字”。这里只校验每段音频存在且时长
    合理，文字分标记为 ``not_measured``——不要让 text/text 比出来的 1.0 假装 QC。

    「合理」的下界按语速上限反推：``字数 / 语速上限`` 就是这句话最短可能用时。
    原来用 ``估算时长 * 0.35`` 太松，被截断一半的分段照样能过——13s 那句「到底
    怎么一步步」就是这么混过去的。
    """
    root = workspace.project_dir(project["id"])
    manifest = _read_json(root / "audio" / "manifest.json", {}) or {}
    by_id = {item.get("id"): item for item in manifest.get("segments", [])}
    limit = float(cps_limit or audio._CPS_LIMIT)
    report = []
    for segment in segments:
        item = by_id.get(segment.get("id"), {})
        duration = float(item.get("duration") or 0)
        chars = audio.speech_chars(segment.get("text", ""))
        estimated = segment_utils.estimate_duration(segment.get("text", ""))
        # 字数为 0 的分段（纯标点/空行）没有可比的语速，退回很松的时长检查
        floor = max(0.5, chars / limit) if chars else max(0.5, estimated * 0.35)
        ok = duration >= floor and duration > 0
        report.append({
            "id": segment.get("id"),
            "section": segment.get("section") or "正文",
            "text": segment.get("text", ""),
            "duration": duration,
            "chars": chars,
            "min_duration": round(floor, 3),
            "hl": 1 if segment.get("highlight") else 0,
            "score": None,
            "method": "duration_only",
            "ok": ok,
        })
    _write_json(root / "tts_report.json", report)
    failed = [item["id"] for item in report if not item["ok"]]
    if failed:
        _emit(log, f"TTS QC 未过：{', '.join(failed)}", 90)
    else:
        _emit(log, f"TTS QC {len(report)}/{len(report)} 全过", 95)
    return report


def split_cues(text: str, start: float, duration: float) -> list[list]:
    """Split a narration segment into <=18-character weighted cues."""
    parts = [part.strip() for part in re.split(r"(?<=[。！？；])", text or "") if part.strip()]
    chunks: list[str] = []
    for part in parts:
        while len(part) > SUBTITLE_MAX:
            cut = SUBTITLE_MAX
            for index in range(SUBTITLE_MAX, 9, -1):
                if part[index - 1] in "，、；：—":
                    cut = index
                    break
            chunks.append(part[:cut])
            part = part[cut:]
        if part:
            chunks.append(part)
    if not chunks:
        return []
    weights = [max(2, len(chunk)) for chunk in chunks]
    total = float(sum(weights))
    cues = []
    cursor = start
    for chunk, weight in zip(chunks, weights):
        end = cursor + duration * weight / total
        cues.append([round(cursor, 2), round(end, 2), chunk])
        cursor = end
    return cues


def build_shots(timeline: dict) -> list[list]:
    """Collapse per-segment images into one shot per narrative paragraph."""
    shots: list[list] = []
    grouped: dict[int, dict] = {}
    for segment in timeline.get("segments", []):
        paragraph = int(segment.get("paragraph") or 1)
        current = grouped.get(paragraph)
        if current is None:
            current = {
                "start": float(segment["start"]),
                "end": float(segment["end"]),
                "image": segment.get("image", ""),
            }
            grouped[paragraph] = current
        else:
            current["end"] = float(segment["end"])
    for paragraph in sorted(grouped):
        item = grouped[paragraph]
        shots.append([item["start"], item["end"], item["image"], 0.78, False, 1.00, 1.07])
    if shots and timeline.get("ending_hold"):
        last = timeline["segments"][-1]
        shots.append([float(last["end"]), float(timeline["duration"]), last.get("image", ""), 0.78, False, 1.00, 1.05])
    return shots


def make_sfx(project: dict, timeline: dict, log=None) -> Path:
    """Programmatically build the original whoosh/drum/click/noise bed."""
    root = workspace.project_dir(project["id"])
    target = root / "render" / "sfx.wav"
    target.parent.mkdir(parents=True, exist_ok=True)
    duration = min(float(timeline.get("duration") or 60), 120.0)
    import array

    # 最坏 120s × 48kHz = 576 万采样；用 array 而不是 Python list + 逐元素 to_bytes，
    # 峰值内存从数百 MB 降到几十 MB。
    samples = array.array("f", [0.0]) * max(1, int(duration * SAMPLE_RATE))
    end = len(samples)

    def add(index: int, value: float) -> None:
        if 0 <= index < end:
            samples[index] += value

    brown = 0.0
    for step in range(int(0.55 * SAMPLE_RATE)):
        t = step / SAMPLE_RATE
        envelope = (1.0 - t / 0.55) ** 2
        # 转场呼啸：低频随机游走代替纯白噪声（白噪声听着像静电）
        brown += (random.random() * 2 - 1) * 0.05
        brown *= 0.995
        add(int(1.25 * SAMPLE_RATE) + step, brown * 0.45 * envelope)
    for step in range(int(0.6 * SAMPLE_RATE)):
        t = step / SAMPLE_RATE
        add(int(1.9 * SAMPLE_RATE) + step, math.sin(2 * math.pi * 68 * t) * 0.85 * math.exp(-4.5 * t))
    for step in range(int(0.08 * SAMPLE_RATE)):
        t = step / SAMPLE_RATE
        add(int(3.85 * SAMPLE_RATE) + step, math.sin(2 * math.pi * 880 * t) * 0.35 * math.exp(-20 * t))
    # 4.2s-11.9s：风声垫底。原来是纯白噪声，旁白句间停顿里听着像「嘶嘶」电流声；
    # 改成棕噪声（低频随机游走）+ 缓慢起伏 + 两端淡入淡出，像远处的风。
    noise_start = int(4.2 * SAMPLE_RATE)
    noise_end = min(end, int(11.9 * SAMPLE_RATE))
    span = max(1, noise_end - noise_start)
    fade_in = int(1.2 * SAMPLE_RATE)
    fade_out = int(1.8 * SAMPLE_RATE)
    brown = 0.0
    for index in range(noise_start, noise_end):
        brown += (random.random() * 2 - 1) * 0.02
        brown *= 0.998  # 泄漏，防止直流漂移
        rel = index - noise_start
        gain = min(1.0, rel / fade_in, (span - rel) / fade_out)
        wobble = 0.72 + 0.28 * math.sin(2 * math.pi * 0.23 * (index / SAMPLE_RATE))
        add(index, brown * 0.25 * max(0.0, gain) * wobble)

    with wave.open(str(target), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        pcm = array.array("h", (
            int(max(-1.0, min(1.0, value)) * 32767) for value in samples
        ))
        handle.writeframes(pcm.tobytes())
    _emit(log, "转场音效已生成", 96)
    return target


def _cover_fit(image, width: int, height: int):
    from PIL import Image

    scale = max(width / image.width, height / image.height)
    size = (max(width, int(image.width * scale)), max(height, int(image.height * scale)))
    resized = image.resize(size, Image.Resampling.LANCZOS)
    left = (resized.width - width) // 2
    top = (resized.height - height) // 2
    return resized.crop((left, top, left + width, top + height))


def _grade(image, darken: float = 0.82, boost: bool = False,
           scrim_strength: float = 0.30, vignette: float = 0.26):
    """底图电影感调色：整体压暗 + 左侧渐变 scrim + 四周暗角（原版 prep_img）。

    压暗让标题/字幕/卡片浮起来，左侧 scrim 给专辑卡和字幕留出对比，暗角收画面。
    不做这层处理，生成图直接铺满会显得平、亮，跟原版成片质感差一截。

    纯 PIL 实现（不依赖 numpy，打包免带 ~30MB 依赖）：scrim/暗角用低分辨率
    渐变图放大叠加——视觉精度足够，渲染逐帧调用也更快。
    """
    from PIL import Image, ImageEnhance

    if boost:
        image = ImageEnhance.Color(image).enhance(1.3)
        image = ImageEnhance.Contrast(image).enhance(1.12)
    base = image.convert("RGB")
    width, height = base.size
    # 整体压暗：直接乘系数（point 运算，无采样损失）
    base = base.point(lambda v: max(0, min(255, int(v * darken))))
    # 低分辨率渐变（64x64 → 放大平滑），keep = clamp(255 - scrim - (255-vig)*0.35, 64, 250)
    grad_w, grad_h = 64, 64
    scrim_data = [
        scrim_strength * ((1.0 - (x + 0.5) / grad_w) ** 1.1)          # 0..~0.3，比例
        for _y in range(grad_h) for x in range(grad_w)
    ]
    vig_data = [
        1.0 - vignette * max(0.0, min(1.0,
            ((x + 0.5) / grad_w - 0.5) ** 2 + ((y + 0.5) / grad_h - 0.5) ** 2) ** 0.5 * 2 - 0.3)
        for y in range(grad_h) for x in range(grad_w)
    ]
    keep = Image.new("L", (grad_w, grad_h))
    keep.putdata([
        max(64, min(250, int(255 * (1.0 - scrim_data[i] - (1.0 - vig_data[i]) * 0.35))))
        for i in range(grad_w * grad_h)
    ])
    keep = keep.resize((width, height), Image.Resampling.BILINEAR)
    return Image.composite(base, Image.new("RGB", base.size, (0, 0, 0)), keep)


def _shot_frame(shot: tuple, t: float, width: int, height: int):
    """单个镜头在 t 时刻的画面：按 zoom0→zoom1 缓推（原版 shot_bg 的 Ken Burns）。"""
    from PIL import Image

    start, end, image, zoom0, zoom1 = shot
    progress = min(1.0, max(0.0, (t - start) / max(1e-6, end - start)))
    scale = zoom0 + (zoom1 - zoom0) * progress
    big_w, big_h = max(width, int(width * scale)), max(height, int(height * scale))
    big = image.resize((big_w, big_h), Image.Resampling.BILINEAR)
    left, top = (big_w - width) // 2, (big_h - height) // 2
    return big.crop((left, top, left + width, top + height))


def _fit_title(text: str, font_path: str | None, max_width: int, max_lines: int = 3,
               base_size: int = 72, floor_size: int = 52):
    """右侧毛笔大标题：语义断行 + 大字号（对齐原版晚风讲史 72px 版式）。

    原版是手写死两行 72px；长标题硬切会溢出，所以这里按「·」/空格等分隔符
    先拆成语义块，单块超宽再按字数均分（「三国谋士谁最强」→ 三国谋士 / 谁最强），
    然后从 72px 起逐级缩字号直到放得下——保持大字力度，最多三行。
    返回 (行列表, 选用字体)。
    """
    import re

    from PIL import Image, ImageDraw, ImageFont

    text = str(text or "").strip() or "睡前故事"
    # 毛笔字体（MaShanZheng）没有「·」字形，会渲染成方框，替换为断行分隔符
    for dot in ("·", "•", "・", "∙"):
        text = text.replace(dot, " ")
    parts = [part for part in re.split(r"[\s,，、|｜/]+", text) if part] or [text]
    dummy = ImageDraw.Draw(Image.new("RGB", (8, 8)))

    def wide(chunk: str, font) -> int:
        return dummy.textbbox((0, 0), chunk, font=font)[2]

    chosen_font = None
    chosen_lines = [text]
    for size in range(base_size, floor_size - 1, -4):
        try:
            font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default()
        except OSError:
            font = ImageFont.load_default()
        chosen_font = font
        # 单块太宽就按字数均分成两半（保持词意大致连续，不出现 1 字孤行）
        blocks: list[str] = []
        for part in parts:
            if wide(part, font) <= max_width:
                blocks.append(part)
                continue
            count = len(part)
            per = max(1, (count + 1) // 2)
            blocks.extend(part[i:i + per] for i in range(0, count, per))
        # 贪心合行：能并进当前行就并，并了会超宽才换行
        lines: list[str] = []
        current = ""
        for block in blocks:
            if current and wide(current + block, font) > max_width:
                lines.append(current)
                current = block
            else:
                current += block
        if current:
            lines.append(current)
        if len(lines) <= max_lines and all(wide(line, font) <= max_width for line in lines):
            return lines, font
        chosen_lines = lines
    # 字号已到下限仍超行数：裁到最后允许的行数，末行加省略号
    if chosen_font is not None and len(chosen_lines) > max_lines:
        kept = chosen_lines[:max_lines]
        last = kept[-1]
        while last and wide(last + "…", chosen_font) > max_width:
            last = last[:-1]
        kept[-1] = last + "…"
        chosen_lines = kept
    return chosen_lines, chosen_font


def _draw_red_brush(draw, cx: int, y: int, width_px: int, alpha: int = 255, seed: int = 8) -> None:
    """标题下的红笔刷：三条错位圆角条叠出笔触（原版 draw_title 的做法）。"""
    import random as _random

    rng = _random.Random(seed)
    width_px = max(160, int(width_px))
    for index, (dy, scale, a) in enumerate([(0, 1.0, 190), (4, 0.95, 150), (-4, 0.87, 110)]):
        w = int(width_px * scale)
        x0 = int(cx - w / 2 + rng.randint(-6, 6))
        height = 9 + index * 2
        draw.rounded_rectangle(
            [x0, y + dy, x0 + w, y + dy + height],
            radius=5,
            fill=(150 + index * 10, 26, 20, int(a * alpha / 255)),
        )


def _draw_headphone_hint(draw, x: int, y: int, font) -> None:
    """「佩戴 🎧 效果更加哦」：黑体 + 矢量耳机图标（原版 draw_title 的做法）。"""
    color = (232, 228, 219, 235)
    label = "佩戴"
    draw.text((x, y), label, font=font, fill=color, anchor="lm")
    icon_x = x + int(draw.textlength(label, font=font)) + 16
    draw.arc([icon_x, y - 16, icon_x + 30, y + 12], 180, 360, fill=color, width=4)
    draw.rounded_rectangle([icon_x, y - 2, icon_x + 8, y + 14], radius=3, fill=color)
    draw.rounded_rectangle([icon_x + 22, y - 2, icon_x + 30, y + 14], radius=3, fill=color)
    draw.text((icon_x + 44, y), "效果更加哦", font=font, fill=color, anchor="lm")


def _draw_player_controls(draw, width: int, height: int) -> None:
    """底部播放器控制图标：下载 / 快退 / 暂停 / 快进 / 更多（原版 draw_controls）。"""
    white = (245, 241, 232, 255)
    y = height - 30
    x0 = 160
    # 下载（箭头 + 托盘）
    draw.line([(x0, y - 14), (x0, y + 4)], fill=white, width=5)
    draw.polygon([(x0 - 10, y), (x0 + 10, y), (x0, y + 12)], fill=white)
    draw.line([(x0 - 14, y + 16), (x0 + 14, y + 16)], fill=white, width=4)
    # 快退（双三角）
    for offset in (0, 14):
        draw.polygon([(238 + offset, y - 12), (238 + offset, y + 12), (222 + offset, y)], fill=white)
    # 暂停（双竖条，居中）
    mid = width // 2
    draw.rounded_rectangle([mid - 14, y - 16, mid, y + 16], radius=3, fill=white)
    draw.rounded_rectangle([mid + 14, y - 16, mid + 28, y + 16], radius=3, fill=white)
    # 快进（双三角）
    right = width - 260
    for offset in (0, 14):
        draw.polygon([(right - offset, y - 12), (right - offset, y + 12), (right - 14 - offset, y)], fill=white)
    # 更多（三点）
    more_x = width - 148
    for index in range(3):
        draw.ellipse([more_x + index * 18 - 4, y - 4, more_x + index * 18 + 4, y + 4], fill=white)



# ---- 原版晚风讲史品牌资产（源流程：Easel/outputs/苏东坡/render_player_ui.py）----
_BRAND_BADGE = "晚风映画"
_BRAND_TITLE = "晚风讲史"
_BRAND_PINYIN = "wanfengjiangshi"
_BRUSH_FONT_CANDIDATES = [
    str(FONTS / "MaShanZheng.ttf"),
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "C:/Windows/Fonts/simkai.ttf",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
]
_BLACK_FONT_CANDIDATES = [
    str(FONTS / "NotoSansSC-Black.ttf"),
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]
_GEORGIA_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Georgia Bold Italic.ttf",
    "C:/Windows/Fonts/georgiab.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf",
]


def _require_imaging() -> None:
    """Fail with an install hint instead of a bare ModuleNotFoundError.

    调色已改纯 PIL 实现，不再依赖 numpy（desktop.spec 也排除它）。
    """
    missing = []
    try:
        import PIL  # noqa: F401
    except ImportError:
        missing.append("Pillow")
    if missing:
        raise RuntimeError(
            f"睡前故事渲染需要 {' + '.join(missing)}；"
            "请在项目根目录运行 python3 -m pip install -r requirements.txt 后重试"
        )


def _first_font(candidates: list[str], size: int):
    from PIL import ImageFont

    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return None


def _ease_out(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def _square_crop(image, size: int):
    """居中方形裁切后缩放——封面卡画与 CD 盘面印刷共用同一素材。"""
    from PIL import Image

    image = image.convert("RGB")
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    return image.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)


def _draw_album_card(art_square, black_font, brush_font, pinyin_font):
    """专辑卡（原版规格）：主题画满幅 + 底部渐变压暗 + 品牌字 + 出品徽标 + 右缘半圆缺口。

    缺口是真实透明挖孔（露出底下抽出的盘面），切口带高光弧——同原片插套结构。
    """
    from PIL import Image, ImageDraw

    card = Image.new("RGBA", (270, 286), (0, 0, 0, 0))
    art = art_square.convert("RGBA").resize((250, 250), Image.Resampling.LANCZOS)
    # 自上而下的电影感压暗（底部 45% 渐变到深黑，放品牌字）
    grad = Image.new("L", art.size, 0)
    dg = ImageDraw.Draw(grad)
    for i in range(120):
        dg.line([(0, 130 + i), (250, 130 + i)], fill=int(235 * (i / 120) ** 1.4))
    dark = Image.new("RGBA", art.size, (5, 6, 10, 255))
    art = Image.composite(dark, art, grad)
    d = ImageDraw.Draw(art)
    # 出品徽标（左上，同原片 DVD 徽标位置）
    if black_font is not None:
        d.rounded_rectangle([12, 12, 92, 34], radius=3, outline=(238, 234, 226, 220), width=2)
        d.text((52, 23), _BRAND_BADGE, font=black_font, fill=(238, 234, 226, 230), anchor="mm")
    if brush_font is not None:
        d.text((125, 196), _BRAND_TITLE, font=brush_font, fill=(246, 242, 233), anchor="mm")
    if pinyin_font is not None:
        d.text((125, 226), _BRAND_PINYIN, font=pinyin_font, fill=(226, 222, 214, 235), anchor="mm")
    card.paste(art, (10, 10))
    dd = ImageDraw.Draw(card)
    dd.rectangle([9, 9, 260, 260], outline=(240, 236, 228, 240), width=3)
    dd.rectangle([14, 14, 255, 255], outline=(0, 0, 0, 90), width=1)
    # 卡右缘半圆缺口（真实切掉：透明挖孔，露出底下的盘面）
    notch = Image.new("L", (110, 110), 0)
    nd = ImageDraw.Draw(notch)
    nd.ellipse([7, 7, 103, 103], fill=255)               # 缺口 r=48，圆心=卡右缘 (260,136)
    ca = card.split()[3]
    ca.paste(0, (260 - 55, 136 - 55, 260 + 55, 136 + 55), notch)
    card.putalpha(ca)
    # 切口边缘高亮（纸边一刀切的感觉）
    ja = Image.new("RGBA", (110, 110), (0, 0, 0, 0))
    jd = ImageDraw.Draw(ja)
    jd.arc([7, 7, 103, 103], 90, 270, fill=(238, 234, 226, 220), width=3)
    jd.arc([10, 10, 100, 100], 90, 270, fill=(0, 0, 0, 110), width=1)
    card.alpha_composite(ja, (260 - 48 - 7, 136 - 48 - 7))
    return card


def _build_disc_static(radius: int):
    """真实 CD 细节静态层：白色塑料环带 / 盘缘内阴影 / 银色金属环带 / 印刷轴环+放射压纹。"""
    from PIL import Image, ImageDraw

    static = Image.new("RGBA", (radius * 2, radius * 2), (0, 0, 0, 0))
    sd = ImageDraw.Draw(static)
    r = radius
    # 白色塑料环带（轴环 r30 → r48，落位后藏在卡后，缺口处微露）
    sd.ellipse([r - 48, r - 48, r + 48, r + 48], fill=(236, 233, 227, 252))
    sd.ellipse([r - 48, r - 48, r + 48, r + 48], outline=(208, 205, 198, 200), width=2)
    sd.ellipse([r - 31, r - 31, r + 31, r + 31], fill=(0, 0, 0, 0))
    # 盘缘内阴影（立体感）
    for i in range(10):
        sd.ellipse([i, i, radius * 2 - 1 - i, radius * 2 - 1 - i],
                   outline=(0, 0, 0, int(30 * (1 - i / 10))), width=1)
    # 外圈银色金属环带 + 塑边高光
    sd.ellipse([2, 2, radius * 2 - 5, radius * 2 - 5], outline=(206, 209, 216, 215), width=11)
    sd.ellipse([2, 2, radius * 2 - 3, radius * 2 - 3], outline=(242, 240, 236, 235), width=2)
    # 印刷轴环（白环 + 放射压纹，中孔透出画面）
    sd.ellipse([r - 30, r - 30, r + 30, r + 30], fill=(234, 231, 224, 246))
    sd.ellipse([r - 30, r - 30, r + 30, r + 30], outline=(150, 146, 140, 230), width=2)
    for k in range(24):
        a = math.radians(k * 15)
        sd.line([r + 18 * math.cos(a), r + 18 * math.sin(a),
                 r + 27 * math.cos(a), r + 27 * math.sin(a)],
                fill=(208, 205, 198, 150), width=1)
    sd.ellipse([r - 17, r - 17, r + 17, r + 17], fill=(0, 0, 0, 0))
    sd.ellipse([r - 17, r - 17, r + 17, r + 17], outline=(120, 116, 112, 160), width=1)
    return static


def _build_disc_shadow(radius: int):
    from PIL import Image, ImageDraw, ImageFilter

    sh = Image.new("RGBA", (radius * 2 + 36, radius * 2 + 36), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([16, 18, radius * 2 + 16, radius * 2 + 18], fill=(0, 0, 0, 150))
    return sh.filter(ImageFilter.GaussianBlur(9))


def _build_disc_highlight(radius: int):
    """静止高光（玻璃反光，不随盘转）。"""
    from PIL import Image, ImageDraw

    hl = Image.new("RGBA", (radius * 2, radius * 2), (0, 0, 0, 0))
    dh = ImageDraw.Draw(hl)
    dh.pieslice([6, 6, radius * 2 - 6, radius * 2 - 6], 200, 250, fill=(255, 255, 255, 34))
    dh.pieslice([6, 6, radius * 2 - 6, radius * 2 - 6], 20, 55, fill=(255, 255, 255, 24))
    dh.arc([4, 4, radius * 2 - 4, radius * 2 - 4], 195, 255, fill=(255, 255, 255, 70), width=3)
    return hl


def _build_handoff_glow():
    """卡与盘交接侧的暖金光晕：盘刚露出的部分始终被照亮，不出现暗缝。"""
    from PIL import Image, ImageDraw

    g = Image.new("RGBA", (260, 260), (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    for i in range(110, 0, -1):
        gd.ellipse([130 - i, 130 - i, 130 + i, 130 + i],
                   fill=(255, 216, 145, int(255 * (1 - i / 110) ** 1.5)))
    return g


def _cd_disc(ctx, angle_deg: float):
    """盘面：封面画满幅印刷（随盘旋转，同原片「画从卡面延续到盘上」）+ 真实 CD 细节。"""
    from PIL import Image

    radius = int(ctx["cd_r"])
    art = ctx["cd_art"].rotate(angle_deg, resample=Image.Resampling.BICUBIC)
    disc = Image.new("RGBA", (radius * 2, radius * 2), (0, 0, 0, 0))
    cx, cy = art.width // 2, art.height // 2
    disc.paste(art.crop((cx - radius, cy - radius, cx + radius, cy + radius)), (0, 0))
    disc.putalpha(ctx["cd_mask"])
    disc.alpha_composite(ctx["disc_static"])
    return disc


_FRAME_CTX: dict | None = None


def _frame_worker_init(ctx: dict) -> None:
    """Multiprocessing initializer: give each worker the shared render context."""
    global _FRAME_CTX
    from PIL import ImageFont

    ctx = dict(ctx)
    font_path = ctx.get("font_path")
    try:
        ctx["fonts"] = {
            "title": ImageFont.truetype(font_path, 56) if font_path else ImageFont.load_default(),
            "sub": ImageFont.truetype(font_path, 44) if font_path else ImageFont.load_default(),
            "small": ImageFont.truetype(font_path, 24) if font_path else ImageFont.load_default(),
        }
    except OSError:
        fallback = ImageFont.load_default()
        ctx["fonts"] = {"title": fallback, "sub": fallback, "small": fallback}
    _FRAME_CTX = ctx


def _frame_worker(frame_index: int):
    return _compose_frame(frame_index, _FRAME_CTX or {})


def _compose_frame(frame_index: int, ctx: dict):
    """Draw one composed player-UI frame and return raw RGB24 bytes."""
    import math

    from PIL import Image, ImageDraw

    width = int(ctx["width"])
    height = int(ctx["height"])
    fps = int(ctx["fps"])
    t = frame_index / fps
    prepared = ctx["prepared"]

    # 分镜底图：按 zoom 缓推 + 0.5s 交叉溶解（原版 shot_bg；不做缓推画面会像贴图）
    current_shot = prepared[0]
    previous_shot = None
    for index, shot in enumerate(prepared):
        if shot[0] <= t < shot[1] or index == len(prepared) - 1:
            current_shot = shot
            if index > 0 and t - shot[0] < 0.5:
                previous_shot = prepared[index - 1]
            break
    frame = _shot_frame(current_shot, t, width, height).convert("RGBA")
    if previous_shot is not None:
        blend = (t - current_shot[0]) / 0.5
        frame = Image.blend(
            _shot_frame(previous_shot, t, width, height),
            frame.convert("RGB"),
            blend,
        ).convert("RGBA")
    draw = ImageDraw.Draw(frame, "RGBA")

    # CD：2.2s-3.8s 从专辑卡底下旋转着抽出（过冲回弹），之后持续慢转——图层在卡之下
    cd_r = int(ctx["cd_r"])
    if t >= 2.2:
        card_c = ctx["card_center"]
        cd_c = ctx["cd_center"]
        total = cd_c[0] - card_c[0]
        overshoot = 18
        t1 = 3.8
        if t <= t1:
            p = _ease_out((t - 2.2) / (t1 - 2.2))
            x = card_c[0] + (total + overshoot) * p
            y = card_c[1] + (cd_c[1] - card_c[1]) * p
            angle = math.degrees((total + overshoot) * p / cd_r) + 360.0 * p
        elif t <= t1 + 0.4:
            k = (t - t1) / 0.4
            x = cd_c[0] + overshoot * (1 - _ease_out(k))
            y = cd_c[1]
            angle = math.degrees((total + overshoot) / cd_r) + 360.0 + (t - t1) * 4.5
        else:
            x, y = cd_c
            angle = math.degrees((total + overshoot) / cd_r) + 360.0 + (t - t1) * 4.5
        shadow = ctx["cd_shadow"]
        frame.paste(shadow, (int(x) - cd_r - 10, int(y) - cd_r - 8), shadow)
        disc = _cd_disc(ctx, angle)
        frame.paste(disc, (int(x) - cd_r, int(y) - cd_r), disc)
        # 交接侧暖金光晕：随抽出进度渐亮，盘刚露出的部分始终被照亮
        glow_alpha = int(100 * _ease_out((t - 2.2) / 1.6))
        if glow_alpha > 0:
            glow = ctx["cd_glow"]
            mask = glow.split()[3].point(lambda v: int(v * glow_alpha / 100))
            frame.paste(glow, (344 - 130, 212 - 130), mask)
        # 静止高光（玻璃反光，不随盘转）
        highlight = ctx["cd_highlight"]
        frame.paste(highlight, (int(x) - cd_r, int(y) - cd_r), highlight)

    # 专辑卡：1.8s-2.2s 原地淡入+微缩放，2.2s 后用恒定层（压在 CD 上层）
    if 1.8 <= t < 2.2:
        p = _ease_out((t - 1.8) / 0.4)
        img = ctx["card_img"]
        if p < 1.0:
            s = 0.92 + 0.08 * p
            img = img.resize((int(270 * s), int(286 * s)), Image.Resampling.BILINEAR)
            r_, g_, b_, a_ = img.split()
            img = Image.merge("RGBA", (r_, g_, b_, a_.point(lambda v: int(v * p))))
        frame.paste(img, (44 + (270 - img.width) // 2, 76 + (286 - img.height) // 2), img)
    elif t >= 2.2:
        frame.alpha_composite(ctx["album_card"])

    # 恒定 UI（标题/提示/按钮），预渲染一次
    frame.alpha_composite(ctx["ui_static"])

    # 字幕：装饰层（线+星）共用，文字用预先裁好的小图居中贴
    subtitle = ""
    for cue in ctx["cues"]:
        if float(cue[0]) <= t < float(cue[1]):
            subtitle = str(cue[2])
            break
    entry = ctx["subtitle_texts"].get(subtitle)
    if entry is not None:
        frame.alpha_composite(ctx["subtitle_deco"])
        text_img, offset_x, offset_y = entry
        frame.alpha_composite(text_img, (width // 2 - offset_x, 530 - offset_y))

    # 频谱条：180 根竖条，高度由配音 RMS 包络驱动（原版 draw_spectrum 版式）
    envelope = ctx.get("envelope") or []
    flicker = ctx.get("flicker") or []
    energy = float(envelope[frame_index]) if 0 <= frame_index < len(envelope) else 0.0
    if energy < 0.02:  # 纯静音段压平，避免一直空跳
        energy = 0.02
    bars = 180
    gap = 4
    base_y = 656
    max_h = 70
    x0 = (width - bars * gap) // 2
    fl = flicker[frame_index % len(flicker)] if flicker else None
    for bar in range(bars):
        jitter = fl[bar] if fl and bar < len(fl) else 0.6
        bar_height = max(2, int(max_h * energy * jitter * (0.55 + 0.45 * math.sin(frame_index * 0.2 + bar * 0.35) ** 2)))
        ratio = bar / bars
        color = (int(178 + 62 * ratio), int(226 - 22 * ratio), int(242 - 34 * ratio))
        draw.rectangle(
            [x0 + bar * gap, base_y - bar_height, x0 + bar * gap + 2, base_y],
            fill=(*color, int(210 * (0.4 + 0.6 * bar_height / max_h))),
        )

    # 漂浮粒子
    for px, py, size in ctx["particles"]:
        x = int((px + frame_index * size * 0.2) % width)
        y = int((py - frame_index * size * 0.1) % height)
        draw.ellipse((x, y, x + 2, y + 2), fill=(255, 240, 200, 90))

    # 片头 0-1.8s：主题画全屏缓推 + 「今天咱们聊 / 主题」+ 两侧红笔刷，1.2-1.8s 溶解进播放器 UI
    if t < 1.8 and ctx.get("intro_source") is not None:
        zoom = 1.16 + 0.06 * min(1.0, t / 1.8)
        crop_w, crop_h = int(width / zoom), int(height / zoom)
        left, top = (width - crop_w) // 2, (height - crop_h) // 2
        full = ctx["intro_source"].crop((left, top, left + crop_w, top + crop_h))
        full = full.resize((width, height), Image.Resampling.LANCZOS)
        full = full.point(lambda value: int(value * 0.78)).convert("RGBA")
        alpha_in = min(1.0, frame_index / (fps * 0.27))  # 约 8 帧淡入
        intro = ImageDraw.Draw(full, "RGBA")
        intro.text((width // 2, int(height * 0.40)), "今天咱们聊", font=ctx["intro_font"],
                   fill=(246, 242, 233, int(255 * alpha_in)), anchor="mm")
        topic_font = ctx["intro_topic_font"]
        topic_line_h = int(topic_font.size * 1.22)
        topic_lines = ctx.get("intro_lines") or [ctx["intro_topic"]]
        topic_top = int(height * 0.55)
        for index, line in enumerate(topic_lines):
            intro.text((width // 2, topic_top + index * topic_line_h), line, font=topic_font,
                       fill=(246, 242, 233, int(255 * alpha_in)), anchor="mm")
        # 红色短笔刷贴在主题文字首行两侧（同原片「- 山东响马 -」样式）
        brush_alpha = int(210 * alpha_in)
        half = int(ctx.get("intro_first_width") or width * 0.4) // 2
        brush_y0 = int(topic_top - topic_line_h * 0.09)
        brush_y1 = brush_y0 + int(topic_line_h * 0.18)
        left_x1 = width // 2 - half - 24
        right_x0 = width // 2 + half + 24
        intro.rounded_rectangle([left_x1 - 68, brush_y0, left_x1, brush_y1],
                                radius=5, fill=(150, 26, 20, brush_alpha))
        intro.rounded_rectangle([right_x0, brush_y0, right_x0 + 68, brush_y1],
                                radius=5, fill=(150, 26, 20, brush_alpha))
        dissolve = 1.0 if t < 1.2 else max(0.0, 1 - (t - 1.2) / 0.6)
        if dissolve > 0:
            frame = Image.blend(frame.convert("RGB"), full.convert("RGB"), dissolve).convert("RGBA")

    return frame.convert("RGB").tobytes()


def _build_subtitle_layers(cues: list, width: int, height: int) -> tuple[object, dict]:
    """字幕资源：装饰层（线+星，所有句子共用）+ 逐句文字小图。

    原版 draw_subtitle 是每帧现画线+星+文字；这里线星是固定版式，做成一张共用层，
    文字只裁实际大小的小图。否则每句一张整画布 RGBA（2.7MB/句），长视频几百句
    会让渲染上下文涨到几百 MB、多进程复制时把内存吃光。
    返回 (装饰层, {文字: (小图, 中心x, 中心y)})。
    """
    from PIL import Image, ImageDraw

    if _first_font(_BLACK_FONT_CANDIDATES, 44) is None:
        raise RuntimeError(
            "找不到中文字体：请把 NotoSansSC-Black.ttf 放到 assets/fonts/，"
            "或安装任一中文字体后重试"
        )

    cx, cy = width // 2, 530
    deco = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    deco_draw = ImageDraw.Draw(deco, "RGBA")
    line_color = (238, 234, 226, 230)

    def star(draw, center_x: int, center_y: int, radius: int, fill) -> None:
        import math as _math

        points = []
        for index in range(8):
            angle = _math.radians(index * 45 - 90)
            r = radius if index % 2 == 0 else radius * 0.42
            points.append((center_x + r * _math.cos(angle), center_y + r * _math.sin(angle)))
        draw.polygon(points, fill=fill)

    deco_draw.line([(150, cy - 44), (width - 150, cy - 44)], fill=line_color, width=2)
    star(deco_draw, cx, cy - 44, 9, (245, 241, 232, 230))
    star(deco_draw, cx - 36, cy - 44, 4, (238, 234, 226, 230))
    star(deco_draw, cx + 36, cy - 44, 4, (238, 234, 226, 230))
    deco_draw.line([(220, cy + 48), (width - 220, cy + 48)], fill=line_color, width=2)

    measure = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    texts: dict[str, tuple[object, int, int]] = {}
    for cue in cues:
        if len(cue) < 3:
            continue
        text = str(cue[2] or "")
        highlight = bool(cue[3]) if len(cue) > 3 else False
        if not text or text in texts:
            continue
        size = 52
        font = None
        while size >= 34:
            font = _first_font(_BLACK_FONT_CANDIDATES, size)
            if font is None:
                break
            if measure.textlength(text, font=font) <= width - 240:
                break
            size -= 2
        if font is None:
            font = _first_font(_BLACK_FONT_CANDIDATES, 44)
        if font is None:
            continue
        text_w = int(measure.textlength(text, font=font)) + 12
        text_h = int(size * 1.7)
        layer = Image.new("RGBA", (text_w, text_h), (0, 0, 0, 0))
        color = (250, 214, 130, 255) if highlight else (246, 244, 239, 255)
        ImageDraw.Draw(layer, "RGBA").text((text_w // 2, text_h // 2), text, font=font,
                                           fill=color, anchor="mm")
        texts[text] = (layer, text_w // 2, text_h // 2)
    return deco, texts


def _audio_envelope(timeline: dict, fps: int, total_frames: int) -> list[float]:
    """按段落配音 RMS 算每帧响度包络，驱动底部频谱条（原版 load_env 的做法）。"""
    import array
    import math as _math
    import wave

    values = [0.0] * max(1, total_frames)
    for segment in timeline.get("segments") or []:
        path = str(segment.get("audio") or "")
        if not path or not Path(path).is_file():
            continue
        try:
            with wave.open(path, "rb") as handle:
                rate = handle.getframerate()
                channels = handle.getnchannels()
                raw = handle.readframes(handle.getnframes())
        except (OSError, wave.Error):
            continue
        samples = array.array("h")
        samples.frombytes(raw[: len(raw) // 2 * 2])
        if channels > 1:
            samples = samples[::channels]
        window = max(1, rate // fps)
        start_frame = int(round(float(segment.get("start") or 0) * fps))
        for index in range(len(samples) // window):
            chunk = samples[index * window:(index + 1) * window]
            rms = _math.sqrt(sum(value * value for value in chunk) / len(chunk)) / 32768.0
            target = start_frame + index
            if 0 <= target < len(values) and rms > values[target]:
                values[target] = rms
    # 用 95 分位做参考电平（峰值常被片头报题/音效拉高，直接除以峰值会让
    # 正常旁白只剩 0.05，频谱看着像一条平线），再开方提亮小音量段。
    loud = sorted(value for value in values if value > 0.005)
    reference = loud[int(len(loud) * 0.95)] if loud else 0.0
    if reference > 0:
        values = [min(1.0, (value / reference) ** 0.7) if value > 0.005 else 0.0 for value in values]
    # 三点平滑，避免频谱跳变太生硬
    smoothed = values[:]
    for index in range(1, len(values) - 1):
        smoothed[index] = (values[index - 1] + values[index] + values[index + 1]) / 3
    return smoothed


def _spectrum_flicker(frames: int = 240, bars: int = 180, seed: int = 20261122) -> list[list[float]]:
    """频谱抖动曲线：预生成 240 帧循环使用（12s 后才重复，看不出循环）。"""
    import random as _random

    rng = _random.Random(seed)
    current = [rng.uniform(0.3, 0.9) for _ in range(bars)]
    frames_out: list[list[float]] = []
    for _ in range(max(1, frames)):
        current = [value * 0.85 + rng.uniform(0.15, 1.0) * 0.15 for value in current]
        frames_out.append(current[:])
    return frames_out



def _build_render_context(project: dict, timeline: dict) -> tuple[dict, int]:
    """构建播放器 UI 渲染上下文（预渲染恒定层 + 打包每帧参数）。

    抽出来是为了「只预览某一秒」时不用整片渲染：预览与成片共用同一份上下文，
    版式不会漂移。返回 (ctx, 总帧数)。
    """
    _require_imaging()
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont

    width = int(timeline.get("width") or 960)
    height = int(timeline.get("height") or 720)
    fps = int(timeline.get("fps") or 24)
    total_frames = max(1, int(round(float(timeline.get("duration") or 0) * fps)))
    font_path = visuals.find_font()
    try:
        font_title = ImageFont.truetype(font_path, 56) if font_path else ImageFont.load_default()
        font_sub = ImageFont.truetype(font_path, 44) if font_path else ImageFont.load_default()
        font_small = ImageFont.truetype(font_path, 24) if font_path else ImageFont.load_default()
    except OSError:
        font_title = font_sub = font_small = ImageFont.load_default()

    shots = timeline.get("shots") or build_shots(timeline)
    prepared: list[tuple[float, float, object, float, float]] = []
    for shot in shots:
        path = Path(shot[2])
        if not path.exists() or path.stat().st_size == 0:
            continue
        image = Image.open(path).convert("RGB")
        image = _cover_fit(image, width, height)
        # shots 统一是 [start, end, image, darken, boost, zoom0, zoom1]（老版格式）
        darken = float(shot[3]) if len(shot) > 3 and isinstance(shot[3], (int, float)) else 0.82
        boost = bool(shot[4]) if len(shot) > 4 else False
        zoom0 = float(shot[5]) if len(shot) > 5 and isinstance(shot[5], (int, float)) else 1.0
        zoom1 = float(shot[6]) if len(shot) > 6 and isinstance(shot[6], (int, float)) else zoom0 + 0.06
        image = _grade(image, darken=darken, boost=boost)
        prepared.append((float(shot[0]), float(shot[1]), image, zoom0, zoom1))
    if not prepared:
        raise FileNotFoundError("缺少可分镜图片，请先运行场景生成步骤")
    # 片头全屏用未调色原图：prepared 已经压暗过，再套片头的 0.78 会糊成一团
    intro_source = None
    for shot in shots:
        path = Path(shot[2])
        if path.exists() and path.stat().st_size > 0:
            intro_source = _cover_fit(Image.open(path).convert("RGB"), width, height)
            break
    if intro_source is None:
        intro_source = prepared[0][2]
    cues = []
    for cue in timeline.get("cues") or []:
        if len(cue) >= 4:
            cues.append((float(cue[0]), float(cue[1]), str(cue[2]), bool(cue[3])))
        else:
            cues.append((float(cue[0]), float(cue[1]), str(cue[2])))
    segments = timeline.get("segments") or []

    # 恒定 UI 层：标题 / 红笔刷 / 佩戴提示 / 角标 / 播放器控件只画一次
    # 版式对齐原版 render_player_ui.draw_title：72px 毛笔大字 + 红笔刷 + 耳机图标 + 右上角标
    brush_path = next((p for p in _BRUSH_FONT_CANDIDATES if Path(p).is_file()), None) or font_path
    ui_static = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(ui_static, "RGBA")
    title = str(timeline.get("show_title") or project.get("name") or "睡前故事")
    title_cx = int(width * 0.766)
    # 标题以 title_cx 为中心，右边界留 24px、左边界到卡片右侧约 460px
    title_max_width = min(width - title_cx - 24, title_cx - int(width * 0.47)) * 2
    title_lines, title_font = _fit_title(title, brush_path, max(240, title_max_width), max_lines=3)
    line_h = int(title_font.size * 1.17)
    first_y = 108
    last_width = 0
    for index, line in enumerate(title_lines):
        draw.text((title_cx, first_y + index * line_h), line, font=title_font,
                  fill=(245, 241, 232, 240), anchor="mm")
        last_width = int(draw.textlength(line, font=title_font))
    brush_y = first_y + (len(title_lines) - 1) * line_h + 46
    _draw_red_brush(draw, title_cx, brush_y, min(int(width * 0.33), last_width + 64))
    hint_font = _first_font(_BLACK_FONT_CANDIDATES, max(24, int(height * 0.047))) or font_small
    hint_y = min(brush_y + 50, height - 110)
    _draw_headphone_hint(draw, title_cx - 166, hint_y, hint_font)
    corner_font = _first_font(_BLACK_FONT_CANDIDATES, max(16, int(height * 0.028))) or font_small
    draw.text((width - 12, 12), "历史科普  无不良引导", font=corner_font,
              fill=(226, 222, 214, 215), anchor="ra")
    _draw_player_controls(draw, width, height)

    # 专辑卡（原版规格：画满幅+渐变压暗+品牌字+右缘半圆缺口）
    first_shot = next((s for s in shots if s[2] and Path(s[2]).exists() and Path(s[2]).stat().st_size > 0), None)
    if first_shot is not None:
        cd_art = _square_crop(Image.open(Path(first_shot[2])), 320)
    else:
        cd_art = _square_crop(prepared[0][2], 320)
    card_art = cd_art.resize((250, 250), Image.Resampling.LANCZOS)
    brush_font = _first_font(_BRUSH_FONT_CANDIDATES, 46) or font_small
    black_font = _first_font(_BLACK_FONT_CANDIDATES, 14) or font_small
    pinyin_font = _first_font(_GEORGIA_CANDIDATES, 14) or font_small
    card = _draw_album_card(card_art, black_font, brush_font, pinyin_font)
    album_card = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    album_card.paste(card, (44, 76), card)

    # 真实 CD 静态细节层 + 抽出动画配角（阴影/光晕/高光），每帧只做旋转盘面印刷
    cd_r = 120
    cd_mask = Image.new("L", (cd_r * 2, cd_r * 2), 0)
    ImageDraw.Draw(cd_mask).ellipse([0, 0, cd_r * 2 - 1, cd_r * 2 - 1], fill=255)
    disc_static = _build_disc_static(cd_r)
    cd_shadow = _build_disc_shadow(cd_r)
    cd_highlight = _build_disc_highlight(cd_r)
    cd_glow = _build_handoff_glow()

    subtitle_deco, subtitle_texts = _build_subtitle_layers(cues, width, height)
    random.seed(20261125)
    particles = [(random.uniform(0, width), random.uniform(0, height), random.uniform(0.5, 1.6)) for _ in range(46)]
    envelope = _audio_envelope(timeline, fps, total_frames)
    flicker = _spectrum_flicker()
    intro_topic = str(timeline.get("intro_topic") or title)
    intro_font = _first_font(_BRUSH_FONT_CANDIDATES, max(40, int(width * 0.079))) or font_sub
    # 主题文字可能很长（如「三十六计之明修栈道，暗度陈仓」），按宽度断行缩字号，
    # 否则会溢出画布并把两侧红笔刷压在字上。
    intro_lines, intro_topic_font = _fit_title(
        intro_topic, brush_path, int(width * 0.66), max_lines=2,
        base_size=max(40, int(width * 0.067)), floor_size=34,
    )
    intro_first_width = 0
    try:
        from PIL import ImageDraw as _ImageDraw

        _measure = _ImageDraw.Draw(Image.new("RGB", (8, 8)))
        intro_first_width = int(_measure.textlength(intro_lines[0], font=intro_topic_font))
    except Exception:  # noqa: BLE001 - 仅用于笔刷定位
        intro_first_width = int(width * 0.4)

    ctx = {
        "width": width,
        "height": height,
        "fps": fps,
        "prepared": prepared,
        "intro_source": intro_source,
        "album_card": album_card,
        "card_img": card,
        "card_center": (174, 219),
        "cd_center": (378, 212),
        "cd_r": cd_r,
        "cd_art": cd_art,
        "cd_mask": cd_mask,
        "disc_static": disc_static,
        "cd_shadow": cd_shadow,
        "cd_highlight": cd_highlight,
        "cd_glow": cd_glow,
        "ui_static": ui_static,
        "subtitle_deco": subtitle_deco,
        "subtitle_texts": subtitle_texts,
        "cues": cues,
        "segments": segments,
        "particles": particles,
        "font_path": font_path,
        "envelope": envelope,
        "flicker": flicker,
        "intro_topic": intro_topic,
        "intro_lines": intro_lines,
        "intro_first_width": intro_first_width,
        "intro_font": intro_font,
        # 版式自检用：标题字号/行数/红笔刷位置（测试与排障都靠这几个值）
        "title_lines": title_lines,
        "title_font_size": title_font.size,
        "title_brush_y": brush_y,
        "intro_topic_font": intro_topic_font,
    }

    return ctx, total_frames


def preview_frame(project: dict, timeline: dict, seconds: float, target: Path) -> Path:
    """渲染某一秒的单帧预览（与成片共用同一份渲染上下文，版式不会漂移）。"""
    from PIL import Image

    ctx, total_frames = _build_render_context(project, timeline)
    index = max(0, min(total_frames - 1, int(round(float(seconds) * int(ctx["fps"])))))
    raw = _compose_frame(index, ctx)
    image = Image.frombytes("RGB", (int(ctx["width"]), int(ctx["height"])), raw)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target)
    return target


def render_frames(project: dict, template: dict, timeline: dict, log=None) -> str:
    """Render the player-UI composition straight into ffmpeg (raw pipe, cached layers)."""
    root = workspace.project_dir(project["id"])
    frames_dir = root / "render" / "frames"
    if frames_dir.is_dir():  # 清理旧版逐帧 JPG 残留（每片可达数 GB）
        for old in frames_dir.glob("f*.jpg"):
            old.unlink(missing_ok=True)
    ctx, total_frames = _build_render_context(project, timeline)
    width = int(ctx["width"])
    height = int(ctx["height"])
    fps = int(ctx["fps"])

    silent = root / "render" / "rough.mp4"
    temp = root / "render" / "rough.tmp.mp4"
    err_path = root / "render" / "ffmpeg_render.log"
    command = [
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
        *visuals.video_codec_args(width, height, fps, crf=18),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temp),
    ]
    # 帧写入是阻塞的：用 watchdog 在硬截止后 kill，避免 ffmpeg 卡死时整个任务永远 running。
    deadline_s = max(600.0, total_frames / max(1, fps) * 4 + 600)

    def _write_progress(done: int) -> None:
        if done % 600 == 0 or done == total_frames:
            _emit(log, f"渲染 {done}/{total_frames} 帧", 10 + int(80 * done / max(1, total_frames)))

    import threading

    err_path.parent.mkdir(parents=True, exist_ok=True)
    with err_path.open("wb") as err_file:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=err_file,
        )
        watchdog = threading.Timer(deadline_s, proc.kill)
        watchdog.daemon = True
        watchdog.start()
        failure = ""
        code = None
        try:
            try:
                use_pool = total_frames > 800
                if use_pool:
                    from multiprocessing import Pool

                    workers = max(2, min(8, os.cpu_count() or 4))
                    with Pool(processes=workers, initializer=_frame_worker_init, initargs=(ctx,)) as pool:
                        for done, payload in enumerate(pool.imap(_frame_worker, range(total_frames), chunksize=48), 1):
                            proc.stdin.write(payload)
                            _write_progress(done)
                else:
                    _frame_worker_init(ctx)
                    for index in range(total_frames):
                        proc.stdin.write(_frame_worker(index))
                        _write_progress(index + 1)
                proc.stdin.close()
                code = proc.wait(timeout=300)
            except BrokenPipeError:
                code = proc.wait()
                failure = f"ffmpeg 提前退出（code {code}）"
            except subprocess.TimeoutExpired:
                proc.kill()
                code = proc.wait()
                failure = "ffmpeg 收尾超过 300s"
        finally:
            watchdog.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()

    stderr = err_path.read_text(encoding="utf-8", errors="replace")[-800:]
    if failure or code != 0:
        temp.unlink(missing_ok=True)
        raise RuntimeError(f"{failure or f'ffmpeg 编码失败（code {code}）'}：{stderr}")
    try:
        os.replace(temp, silent)
    except OSError as error:
        temp.unlink(missing_ok=True)
        raise RuntimeError(f"成片写入失败：{error}") from error

    make_sfx(project, timeline, log)
    _emit(log, f"播放器 UI 渲染完成 · {total_frames} 帧 · {fps}fps 管道直写", 98)
    return str(silent)


def _filter_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def mux_video(project: dict, template: dict, log=None) -> str:
    """Mix opening tracks, narration, sfx and optional BGM with a tree amix."""
    root = workspace.project_dir(project["id"])
    rough = root / "render" / "rough.mp4"
    if not rough.exists():
        raise FileNotFoundError("缺少 render/rough.mp4，请先运行渲染步骤")
    opening = _read_json(root / "opening" / "opening_tracks.json", {}) or {}
    timeline = _read_json(root / "timeline.json", {}) or {}
    manifest = _read_json(root / "audio" / "manifest.json", {}) or {}
    output = root / "output" / "final.mp4"
    temp = root / "output" / "final.tmp.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)

    inputs: list[tuple[Path, int, float]] = []
    for track in opening.get("tracks", []):
        path = root / "opening" / str(track.get("file") or "")
        if path.is_file():
            inputs.append((path, int(track.get("delay_ms") or 0), float(track.get("gain") or 1.0)))
    for item in manifest.get("segments", []):
        path = Path(str(item.get("path") or ""))
        if not path.is_absolute():
            path = root / path
        if path.is_file():
            start = next((float(seg.get("start") or 0) for seg in timeline.get("segments", []) if seg.get("id") == item.get("id")), 0.0)
            inputs.append((path, int(round(start * 1000)), 1.0))
    sfx = root / "render" / "sfx.wav"
    if sfx.is_file():
        inputs.append((sfx, 0, 0.6))
    bgm = None
    for suffix in (".mp3", ".wav", ".m4a", ".aac", ".flac"):
        candidate = root / "assets" / f"bgm{suffix}"
        if candidate.is_file():
            bgm = candidate
            break
    if bgm:
        inputs.append((bgm, 0, 0.12))

    command = [_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(rough)]
    for path, _, _ in inputs:
        if path == bgm:
            command += ["-stream_loop", "-1"]
        command += ["-i", str(path)]

    filters = []
    for index, (_, delay, gain) in enumerate(inputs, start=1):
        filters.append(f"[{index}:a]adelay={delay}|{delay},volume={gain}[a{index}]")
    groups = [[f"[a{index}]" for index in range(1, len(inputs) + 1)][i:i + 20] for i in range(0, len(inputs), 20)]
    if not groups:
        groups = [["[0:a]"]]
    mixed = []
    for index, group in enumerate(groups):
        label = f"m{index}"
        filters.append(f"{''.join(group)}amix=inputs={len(group)}:normalize=0[{label}]")
        mixed.append(f"[{label}]")
    if len(mixed) == 1:
        filters.append(f"{mixed[0]}apad=pad_dur={float(timeline.get('duration') or 0):.2f}[aout]")
    else:
        filters.append(
            f"{''.join(mixed)}amix=inputs={len(mixed)}:normalize=0,"
            f"apad=pad_dur={float(timeline.get('duration') or 0):.2f}[aout]"
        )

    command += [
        "-filter_complex", ";".join(filters),
        "-map", "0:v", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-t", f"{float(timeline.get('duration') or 0):.2f}",
        "-movflags", "+faststart", str(temp),
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        temp.unlink(missing_ok=True)
        raise RuntimeError("混流超过 1800s 无响应") from None
    if result.returncode != 0:
        temp.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout or "").strip()[-800:]
        raise RuntimeError(detail or "ffmpeg 混流失败")
    if not temp.is_file() or temp.stat().st_size == 0:
        temp.unlink(missing_ok=True)
        raise RuntimeError("混流没有产出有效成片")
    os.replace(temp, output)
    _emit(log, f"混流完成 · {len(inputs)} 路音频", 98)
    return str(output)


def _grab_frame(video: Path, target: Path, t: float) -> None:
    subprocess.run([
        _ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
        "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(target),
    ], check=True, capture_output=True, text=True, timeout=120)


def _audio_segment(video: Path, start: float, end: float) -> list[float]:
    result = subprocess.run([
        _ffmpeg(), "-hide_banner", "-loglevel", "error",
        "-ss", f"{start:.3f}", "-t", f"{max(0.05, end - start):.3f}",
        "-i", str(video), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "wav", "-",
    ], capture_output=True, timeout=120)
    import io

    with wave.open(io.BytesIO(result.stdout), "rb") as handle:
        raw = handle.readframes(handle.getnframes())
    return [int.from_bytes(raw[i:i + 2], "little", signed=True) / 32767 for i in range(0, len(raw), 2)]


def _rms_db(samples: list[float]) -> float:
    if not samples:
        return -99.0
    rms = math.sqrt(sum(value * value for value in samples) / len(samples))
    return 20 * math.log10(rms + 1e-9)


def _read_wav_samples(path: Path) -> list[float]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        start = int(1.85 * rate)
        count = max(1, int(0.2 * rate))
        handle.setpos(min(start, max(0, handle.getnframes() - count)))
        raw = handle.readframes(count)
    return [int.from_bytes(raw[i:i + 2], "little", signed=True) / 32767 for i in range(0, len(raw), 2)]


def _spectral_centroid(samples: list[float]) -> float:
    if not samples:
        return 9999.0
    sample = samples[:4096]
    power = []
    for k in range(1, 64):
        real = sum(value * math.cos(2 * math.pi * k * n / len(sample)) for n, value in enumerate(sample))
        imag = sum(value * math.sin(2 * math.pi * k * n / len(sample)) for n, value in enumerate(sample))
        power.append(real * real + imag * imag)
    total = sum(power) or 1
    return sum((k + 1) * value for k, value in enumerate(power)) / total * (SAMPLE_RATE / len(sample))


def run_qc(project: dict, template: dict) -> dict:
    """Run the 14 content checks from the original sleep-story pipeline."""
    _require_imaging()
    from PIL import Image, ImageChops, ImageStat

    root = workspace.project_dir(project["id"])
    video = root / "output" / "final.mp4"
    if not video.exists():
        raise FileNotFoundError("找不到 output/final.mp4")
    timeline = _read_json(root / "timeline.json", {}) or {}
    fps = int(timeline.get("fps") or 30)
    duration = float(timeline.get("duration") or 0)
    # QC 的画面区域原来按 960×720 写死；换画布（如 1080×1920）区域会跑偏，
    # 改成按实际帧尺寸等比换算（基准值就是 960×720 下的原坐标）。
    frame_w = int(timeline.get("width") or 960)
    frame_h = int(timeline.get("height") or 720)

    def scaled_region(x0, y0, x1, y1) -> tuple[int, int, int, int]:
        return (int(x0 * frame_w / 960), int(y0 * frame_h / 720),
                int(x1 * frame_w / 960), int(y1 * frame_h / 720))

    cache = root / "qc" / "frames"
    cache.mkdir(parents=True, exist_ok=True)
    frames: dict[str, object] = {}

    def grab(key: str, t: float):
        if key not in frames:
            target = cache / f"{key}.png"
            _grab_frame(video, target, min(max(0.0, t), max(0.1, duration - 0.1)))
            frames[key] = Image.open(target).convert("RGB")
        return frames[key]

    def diff(a, b, region=None):
        left, right = grab(*a), grab(*b)
        if region:
            x0, y0, x1, y1 = region
            left = left.crop((x0, y0, x1, y1))
            right = right.crop((x0, y0, x1, y1))
        stat = ImageStat.Stat(ImageChops.difference(left, right))
        return sum(stat.mean) / len(stat.mean)

    checks = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"id": f"c{len(checks) + 1:02d}", "label": name, "ok": bool(ok), "detail": detail})

    check("片头画面有变化", diff(("a", 0.5), ("b", 1.0)) > 0.2, f"{diff(('a', 0.5), ('b', 1.0)):.2f}")
    check("品牌/UI 落版进场", diff(("c", 1.9), ("d", 2.8)) > 3.0, f"{diff(('c', 1.9), ('d', 2.8)):.2f}")
    check("主题卡溶解", diff(("e", 1.3), ("f", 1.7)) > 0.6, f"{diff(('e', 1.3), ('f', 1.7)):.2f}")
    sfx = root / "render" / "sfx.wav"
    centroid = _spectral_centroid(_read_wav_samples(sfx)) if sfx.exists() else 0
    check("1.9s 落位低频鼓点", 0 < centroid < 1500 or not sfx.exists(), f"{centroid:.0f} Hz")
    region = scaled_region(100, 100, 540, 330)
    left_img = grab("g", 2.3).crop(region)
    right_img = grab("h", 3.7).crop(region)
    from PIL import ImageStat as Stat

    def centroid_x(image):
        gray = image.convert("L")
        width, height = gray.size
        total = weight = 0
        for y in range(0, height, 4):
            for x in range(0, width, 4):
                value = gray.getpixel((x, y))
                if value > 180:
                    total += x
                    weight += 1
        return total / weight if weight else 0

    shift = centroid_x(right_img) - centroid_x(left_img)
    check("CD 从卡下抽出", shift >= max(20, int(40 * frame_w / 960)), f"{shift:.0f}px")

    starts = [float(seg.get("start") or 0) for seg in timeline.get("segments", [])]
    for name, index in (("开场旁白进入", 0), ("第一节旁白进入", min(2, len(starts) - 1)),
                        ("中段旁白进入", min(len(starts) // 2, len(starts) - 1)),
                        ("后段旁白进入", max(0, len(starts) - 2))):
        if starts:
            level = _rms_db(_audio_segment(video, starts[index] + 0.5, starts[index] + 2.5))
            check(name, level > -32, f"{level:.1f} dB")
        else:
            check(name, False, "无时间轴分段")

    shots = timeline.get("shots") or build_shots(timeline)
    boundary = float(shots[2][0]) if len(shots) > 2 else duration / 2
    scene_diff = diff(("i", boundary - 0.9), ("j", boundary + 0.9), (0, 300, 960, 700))
    check("场景切换发生", scene_diff > 4.0, f"{scene_diff:.2f}")
    early = sum(grab(f"v{i}", t).getpixel((340, 210))[0] for i, t in enumerate((5.0, 8.0, 11.0))) / 3
    late = sum(grab(f"w{i}", t).getpixel((340, 210))[0] for i, t in enumerate((duration / 2, duration * 0.7, duration * 0.85))) / 3
    check("交接区亮度稳定", abs(early - late) < 18, f"{early:.0f} vs {late:.0f}")
    cues = timeline.get("cues") or []
    if len(cues) >= 2:
        first_cue = float(cues[0][0]) + 0.4
        later_cue = float(cues[min(2, len(cues) - 1)][0]) + 0.4
    else:
        first_cue = boundary + 0.4
        later_cue = min(duration - 1, boundary + 3.0)
    if later_cue <= first_cue:
        later_cue = min(duration - 1, first_cue + 2.0)
    sub_diff = diff(("k", first_cue), ("l", later_cue), (200, 480, 760, 580))
    check("字幕持续换句", sub_diff > 1.0, f"{sub_diff:.2f}")
    tail = _rms_db(_audio_segment(video, max(0, duration - 3.2), max(0.1, duration - 1.8)))
    check("结尾无旁白", tail < -22, f"{tail:.1f} dB")
    end_diff = diff(("m", duration - 1.5), ("n", duration - 0.5))
    check("结尾定格", end_diff < 6.0, f"{end_diff:.2f}")

    # 成片闸口：正文复读报题、旁白缺口这两类，机器必须能在出片前判出来。
    # 判据与 tts 阶段共用 gate 模块——同一套标准，改一处两处同时生效。
    try:  # gate 依赖本模块，只能延迟导入
        from . import gate
    except ImportError:
        import gate  # type: ignore

    segments = _read_json(root / "segments.json", []) or []
    for item in gate.checks(project, segments, template=template):
        check(item["label"], item["ok"], item["detail"])

    verify = _read_json(root / "opening" / "verify.json", {}) or {}
    report = {
        "status": "pass" if all(item["ok"] for item in checks) else "fail",
        "checked_at": workspace.now(),
        "checks": checks,
        "duration": duration,
        "video_path": str(video),
        "opening_transcript": {
            "score": verify.get("score", 1.0),
            "method": verify.get("method", "text_self_check"),
            "ok": verify.get("ok", True),
        },
    }
    _write_json(root / "qc" / "report.json", report)
    return report


# ---- 发布封面（源流程：Easel make_cover.py 金色毛笔大字版式）----
_GOLD_TOP = (255, 246, 219)
_GOLD_BOTTOM = (232, 184, 92)
_INK = (12, 9, 7)
_SONG_FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Songti.ttc",
    "/usr/share/fonts/truetype/noto/NotoSerifCJK-Regular.ttc",
]


def _load_font(candidates: list[str], size: int, index: int = 0):
    from PIL import ImageFont

    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size, index=index)
            except Exception:
                continue
    return ImageFont.load_default()


def _cover_darken(image):
    """逐行自适应压暗（源流程 make_cover.py）：用 HSV 的 V 判亮度才能压住高饱和底色，
    目标亮度顶部 100 → 底部 120；纵向滑动平均抹平亮度突变（否则出现横贯亮带）。"""
    from PIL import Image

    w, h = image.size
    v = image.convert("HSV").split()[2]
    px = v.load()
    step = max(1, w // 160)
    cols = list(range(0, w, step))
    raw: list[float] = []
    for y in range(h):
        lv = sum(px[x, y] for x in cols) / len(cols)
        t = y / max(1, h - 1)
        target = 100 + 20 * t
        need = 1 - target / max(lv, 1)
        base = 0.30 - 0.14 * t
        raw.append(max(base, min(need, 0.92)) * 255)
    k = max(9, int(h / 25)) | 1
    pad = k // 2
    ext = [raw[0]] * pad + raw + [raw[-1]] * pad
    acc = sum(ext[:k])
    ov = Image.new("L", (1, h))
    o = ov.load()
    for y in range(h):
        if y:
            acc += ext[y + k - 1] - ext[y - 1]
        o[0, y] = int(round(acc / k))
    return Image.composite(Image.new("RGB", (w, h), _INK), image, ov.resize((w, h)))


def _gold_text(image, text: str, font, xy, stroke_width: int) -> None:
    """描边 + 金色竖向渐变填充的毛笔字（源流程 make_cover.py）。"""
    from PIL import Image, ImageDraw

    W, H = image.size
    x, y = xy
    stroke = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stroke)
    sd.text((x, y + max(6, font.size // 22)), text, font=font, fill=(0, 0, 0, 120))
    sd.text((x, y), text, font=font, fill=(22, 14, 8, 255), stroke_width=stroke_width,
            stroke_fill=(22, 14, 8, 255))
    image.paste(stroke, (0, 0), stroke)

    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).text((x, y), text, font=font, fill=255)
    grad = Image.new("RGB", (1, H))
    gp = grad.load()
    for yy in range(H):
        t = min(1.0, max(0.0, (yy - y) / max(1, font.size)))
        gp[0, yy] = tuple(int(a + (b - a) * t) for a, b in zip(_GOLD_TOP, _GOLD_BOTTOM))
    image.paste(grad.resize((W, H)), (0, 0), mask)


_COVER_ONE_LINE_MAX = 7  # 参考旧封面：「十大意难平人物」7 字一行，「明修栈道 暗度陈仓」8 字两行


def _split_cover_title(text: str, max_lines: int = 2) -> list[str]:
    """把封面大字切成行：先按词组断，再两头均分，不从词中间硬切。

    旧实现按像素宽度逐字硬切，切出来是「睡前历史人 / 物志 东北 / 王张作霖」这种断词；
    而且最后一行是在循环外补的，``len(lines) > max_lines`` 的校验漏掉它——所以限 2 行
    也能出 3 行，把整张脸都盖住了。
    """
    text = " ".join(str(text or "").split())
    if not text:
        return []
    parts = text.split(" ")
    if 2 <= len(parts) <= max_lines:
        return parts
    text = "".join(parts)
    if len(text) <= _COVER_ONE_LINE_MAX:
        return [text]
    lines: list[str] = []
    rest = text
    while rest and len(lines) < max_lines - 1:
        ideal = len(rest) // (max_lines - len(lines))
        best = ideal
        best_score = None
        for candidate in range(max(2, ideal - 2), min(len(rest) - 2, ideal + 2) + 1):
            # 均分点附近挑一个「不断词、不带虚词开头」的位置
            score = abs(candidate - ideal)
            score += 2.0 if rest[candidate] in "的了与和及之" else 0.0
            score += 1.5 if rest[candidate - 1] in "的了" else 0.0
            if best_score is None or score < best_score:
                best, best_score = candidate, score
        lines.append(rest[:best])
        rest = rest[best:]
    if rest:
        lines.append(rest)
    return lines


def _fit_cover_title(lines: list[str], max_width: int, draw, start: int, floor: int):
    """封面大字自适应字号：所有行都塞进 ``max_width`` 为止（毛笔字按像素量）。"""
    size = max(floor, start)
    while size > floor:
        font = _load_font(_BRUSH_FONT_CANDIDATES, size)
        if all(draw.textlength(line, font=font) <= max_width for line in lines):
            return lines, font
        size -= 4
    return lines, _load_font(_BRUSH_FONT_CANDIDATES, floor)


def _fit_cover_hook(text: str, max_width: int, draw, start: int, floor: int):
    """钩子句：先缩字号，缩到下限还放不下才断两行（参考旧封面都是一行）。"""
    text = " ".join(str(text or "").split())
    lines = [text] if text else [""]
    size = max(floor, start)
    split_done = False
    while size >= floor:
        font = _load_font(_SONG_FONT_CANDIDATES, size)
        if all(draw.textlength(line, font=font) <= max_width for line in lines):
            return lines, font
        if size <= floor and not split_done and len(text) >= 12:
            cut = len(text) // 2
            for index in range(cut, min(len(text) - 3, cut + 6)):
                if text[index] in "，,。！？":
                    cut = index + 1
                    break
            lines = [text[:cut], text[cut:]]
            split_done = True
            size = start  # 断行后重新从大字号试
            continue
        size -= 2
    return lines, _load_font(_SONG_FONT_CANDIDATES, floor)


def build_publish(project: dict, template: dict, metadata: dict | None = None) -> dict:
    """Build dual covers and platform-specific publish files."""
    _require_imaging()
    from PIL import Image, ImageDraw, ImageEnhance, ImageFont

    root = workspace.project_dir(project["id"])
    video = root / "output" / "final.mp4"
    if not video.exists():
        raise FileNotFoundError("找不到 output/final.mp4")
    metadata = metadata or {}
    timeline = _read_json(root / "timeline.json", {}) or {}
    # 发布文案走旧流程规则（睡前故事篇之X分钟…，≤50 字，5 个标签）：
    # 只有用户显式改过文案才用传入值，否则一律按脚本自动生成，避免项目名当标题。
    script = ""
    copywriter = None
    try:
        try:
            from . import copywriter  # noqa: F811 - 下面回退用同一名字
        except ImportError:
            import copywriter  # type: ignore  # noqa: F811
        script = (root / "script.txt").read_text(encoding="utf-8", errors="replace") if (root / "script.txt").is_file() else ""
        rule_copy = copywriter.sleep_copy(project, timeline, script)
    except Exception:  # noqa: BLE001
        rule_copy = {"title": "", "description": "", "tags": []}
    minutes = rule_copy.get("rule", {}).get("minutes") or max(1, round(float(timeline.get("duration") or 0) / 60))
    title = str(metadata.get("title") or "").strip() or rule_copy.get("title") or f"睡前故事篇之{minutes}分钟带你了解{project.get('name') or '历史人物'}。"
    title = title[:50]
    extra = [str(tag).strip().lstrip("#") for tag in (metadata.get("tags") or []) if str(tag).strip()]
    rule_tags = [str(tag).strip().lstrip("#") for tag in (rule_copy.get("tags") or [])]
    tags = [tag for tag in (extra or rule_tags) if tag][:5]
    if len(tags) < 5:
        for tag in rule_tags + ["睡前故事", "助眠", "历史人物"]:
            if tag and tag not in tags:
                tags.append(tag)
            if len(tags) >= 5:
                break
    description = str(metadata.get("description") or "").strip() or rule_copy.get("description") or f"{project.get('name') or '睡前故事'} · 戴上耳机，听完就睡。"

    shots = timeline.get("shots") or build_shots(timeline)
    art_path = Path(shots[0][2]) if shots else root / "scenes" / "opening.png"
    art = Image.open(art_path).convert("RGB") if art_path.is_file() else Image.new("RGB", (960, 720), (20, 28, 44))
    # 封面：大字只放主题（「东北王张作霖」），栏目前缀和时长留给品牌行/播放器——
    # 以前把整串项目名刷上去（睡前历史人物志 东北王张作霖），必然挤成三行压住脸。
    cover_title = ""
    hook = str(metadata.get("hook") or "").strip()
    if copywriter is not None:
        try:
            cover_title = copywriter.cover_title(script, str(project.get("name") or ""))
            hook = hook or copywriter.cover_hook(script)
        except Exception:  # noqa: BLE001
            cover_title = ""
    if not cover_title:
        cover_title = str(project.get("name") or "睡前故事").split("·")[-1].strip() or "睡前故事"
    hook = hook or "戴上耳机，听完就睡"
    for dot in ("·", "•", "・", "∙"):  # 毛笔字体无「·」字形，渲染成方框
        cover_title = cover_title.replace(dot, " ")
    cover_title = " ".join(cover_title.split())

    cover_dir = root / "publish"
    cover_dir.mkdir(parents=True, exist_ok=True)
    covers = {}
    # 抖音要两张：竖封面 3:4（主页/信息流用这张）+ 横封面 4:3（搜索、合集用）。
    # 只出竖版时，横版是平台拿竖版裁出来的，底部的字会被裁掉一半。
    for name, width, height in (
        ("cover_douyin.png", 1080, 1440),
        ("cover_douyin_4x3.png", 1440, 1080),
        ("cover_kuaishou.png", 960, 540),
    ):
        # 源流程版式：主题画铺底 + 逐行自适应压暗 + 底部成组的「金色毛笔大字 / 钩子句 / 品牌行」。
        # 文字必须落在下三分之一：主角的脸在上半张，字压脸既看不清人也不好看。
        canvas = _cover_darken(_cover_fit(ImageEnhance.Color(art).enhance(1.2), width, height))
        d = ImageDraw.Draw(canvas, "RGBA")
        u = height / 1440
        mx = int(60 * u)
        maxw = width - mx * 2
        clines = _split_cover_title(cover_title)
        longest = max((len(line) for line in clines), default=1)
        start = int(min(250, max(150, 1180 / max(1, longest))) * u)
        clines, cfont = _fit_cover_title(clines, maxw, d, start, int(96 * u))
        hlines, hfont = _fit_cover_hook(hook, maxw, d, int(50 * u), int(30 * u))
        bf = _load_font(_SONG_FONT_CANDIDATES, int(40 * u))

        line_step = int(cfont.size * 1.06)
        title_h = line_step * len(clines)
        hook_h = int(hfont.size * 1.22) * len(hlines)
        gap_title = int(46 * u)
        gap_brand = int(36 * u)
        bottom = int(height * 0.09)  # 参考旧封面：整块文字压在下三分之一，底部留白约 9%
        block_h = title_h + gap_title + hook_h + gap_brand + bf.size
        y = height - bottom - block_h

        for line in clines:
            tw = d.textlength(line, font=cfont)
            _gold_text(canvas, line, cfont, ((width - tw) / 2, y), max(int(5 * u), cfont.size // 24))
            y += line_step
        y += gap_title
        for line in hlines:
            lw = d.textlength(line, font=hfont)
            d.text(((width - lw) / 2, y), line, font=hfont, fill=(240, 216, 166),
                   stroke_width=max(2, int(3 * u)), stroke_fill=(20, 14, 8))
            y += int(hfont.size * 1.22)
        y += gap_brand
        brand_text = f"{_BRAND_TITLE} · 睡前栏目"
        bw = d.textlength(brand_text, font=bf)
        d.text(((width - bw) / 2, y), brand_text, font=bf, fill=(226, 222, 214, 235))
        target = cover_dir / name
        canvas.save(target)
        covers[name] = target

    compatibility_cover = cover_dir / "cover.png"
    shutil.copyfile(covers["cover_douyin.png"], compatibility_cover)

    declaration = "发布时必须勾选『内容由 AI 生成』声明（抖音：发布页 → 生成服务声明；快手：发布设置 → AI 标识）。"
    hashtags = " ".join(f"#{tag}" for tag in tags)
    files = {}
    for platform in ("douyin", "kuaishou"):
        cover = "cover_douyin.png" if platform == "douyin" else "cover_kuaishou.png"
        cover_line = (f"封面：{cover}（竖 3:4）+ cover_douyin_4x3.png（横 4:3）"
                      if platform == "douyin" else f"封面：{cover}")
        text = (
            f"# {title}\n\n{description}\n\n{hashtags}\n\n"
            f"标题正文 {len(title)} 字 / 标签 {len(tags)} 个\n\n"
            f"⚠️ {declaration}\n\n{cover_line}\n"
            f"合集：晚风讲史 · 睡前栏目\n"
        )
        target = cover_dir / f"publish_{platform}.txt"
        target.write_text(text, encoding="utf-8")
        files[target.name] = target
    collection = cover_dir / "collection.md"
    collection.write_text(
        "# 合集设置\n\n- 合集名：晚风讲史 · 睡前栏目\n"
        "- 合集简介：每晚一个能让人睡着的夜晚/人物故事，戴上耳机听完就睡。\n",
        encoding="utf-8",
    )
    files[collection.name] = collection
    copy_file = cover_dir / "copy.md"
    copy_file.write_text(
        "\n\n---\n\n".join(path.read_text(encoding="utf-8") for path in files.values() if path.name.startswith("publish_")),
        encoding="utf-8",
    )
    files[copy_file.name] = copy_file
    files[compatibility_cover.name] = compatibility_cover

    data = {
        "title": title,
        "description": description,
        "tags": tags,
        "template": template.get("name", "睡前故事"),
        "template_id": template.get("id", "sleep-story"),
        "duration": float(timeline.get("duration") or 0),
        "created_at": workspace.now(),
        "video": "output/final.mp4",
        "covers": [f"publish/{name}" for name in covers],
        "ai_declaration": declaration,
        "collection": "晚风讲史 · 睡前栏目",
        "include_video": bool((metadata or {}).get("include_video")),
    }
    workspace.write_json(cover_dir / "metadata.json", data)
    files["metadata.json"] = cover_dir / "metadata.json"
    return {"metadata": data, "covers": {key: str(value) for key, value in covers.items()}, "files": files}


def build_pack(project: dict, template: dict, metadata: dict | None = None) -> dict:
    """Create the sleep-story publish pack zip from the platform artifacts."""
    import zipfile

    root = workspace.project_dir(project["id"])
    result = build_publish(project, template, metadata)
    pack = root / "publish" / "publish_pack.zip"
    temp_pack = root / "publish" / "publish_pack.tmp.zip"
    try:
        with zipfile.ZipFile(temp_pack, "w", zipfile.ZIP_DEFLATED) as archive:
            if bool((metadata or {}).get("include_video")):
                archive.write(root / "output" / "final.mp4", "final.mp4", compress_type=zipfile.ZIP_STORED)
            for name, path in result["files"].items():
                archive.write(path, f"publish/{name}", compress_type=zipfile.ZIP_STORED)
        with zipfile.ZipFile(temp_pack) as archive:
            if archive.testzip() is not None:
                raise RuntimeError("发布包校验失败：zip 内容损坏")
        os.replace(temp_pack, pack)
    except Exception:
        temp_pack.unlink(missing_ok=True)
        raise
    return {**result, "zip_path": str(pack)}
