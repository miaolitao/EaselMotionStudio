#!/usr/bin/env python3
"""Script segmentation, duration estimates, and subtitle helpers."""

from __future__ import annotations

import re

MAX_SEGMENT_CHARS = 150
CHARS_PER_SECOND = 3.6


def segment_text(text: str, limit: int = MAX_SEGMENT_CHARS) -> list[dict]:
    """Split a script into TTS-safe segments, preferring sentence boundaries."""
    if not text.strip():
        return []
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    output: list[dict] = []
    index = 1
    for paragraph_index, paragraph in enumerate(paragraphs, start=1):
        chunk = ""
        for sentence in re.split(r"(?<=[。！？；.!?])", paragraph):
            if not sentence:
                continue
            if len(chunk) + len(sentence) > limit and chunk:
                output.append(_segment(index, chunk, paragraph_index))
                index += 1
                chunk = sentence
            else:
                chunk += sentence
        if chunk.strip():
            output.append(_segment(index, chunk, paragraph_index))
            index += 1
    return output


def _segment(index: int, chunk: str, paragraph: int = 1) -> dict:
    content = chunk.strip()
    return {
        "id": f"s{index:02d}",
        "index": index,
        "section": f"段落 {paragraph}",
        "paragraph": paragraph,
        "text": content,
        "character_count": len(content),
        "warning": "超过 150 字" if len(content) > MAX_SEGMENT_CHARS else None,
    }


def estimate_duration(text: str, chars_per_second: float = CHARS_PER_SECOND) -> float:
    """Rough narration duration used when no audio exists yet."""
    return max(1.2, round(len(text.strip()) / chars_per_second, 2))


def wrap_text(text: str, max_chars: int = 18, max_lines: int = 3) -> str:
    """Wrap Chinese text for drawtext/ASS subtitles."""
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return ""
    lines: list[str] = []
    while clean and len(lines) < max_lines:
        if len(clean) <= max_chars:
            lines.append(clean)
            clean = ""
            break
        window = clean[: max_chars + 1]
        cut = max((window.rfind(mark) for mark in "，。！？；、,.!?;"), default=-1)
        if cut < max_chars // 2:
            cut = max_chars
        else:
            cut += 1
        lines.append(clean[:cut].strip())
        clean = clean[cut:].strip()
    if clean and lines:
        lines[-1] = lines[-1].rstrip("，。！？；、,.!?;") + "…"
    return "\n".join(lines)


def sanitize_filename(value: str, fallback: str = "untitled") -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", value, flags=re.UNICODE).strip("._")
    return cleaned[:80] or fallback
