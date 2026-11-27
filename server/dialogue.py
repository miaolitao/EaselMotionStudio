#!/usr/bin/env python3
"""Cast setup and dialogue parsing for script-driven short dramas."""

from __future__ import annotations

import re

try:
    from . import visuals, workspace
    from .segments import sanitize_filename
except ImportError:
    import visuals  # type: ignore
    import workspace  # type: ignore
    from segments import sanitize_filename  # type: ignore

NARRATOR = "旁白"
VOICES = (
    "Tingting (中文（中国大陆）)",
    "Sandy (中文（中国大陆）)",
    "Rocko (中文（中国大陆）)",
    "Reed (中文（中国大陆）)",
    "Meijia (中文（台湾）)",
    "Sinji",
)
COLORS = ("0xe58a8a", "0x8fb4ff", "0x7fe0b0", "0xe0b36e", "0xd7a6d0", "0xc8a0ff")

# 说话人标记只认行首：正文中间的「注意：」「他说：」不再被当成角色名建卡。
_MARKER_RE = re.compile(r"^[ \t]*([^\s：:。！？!?，,；;]{1,8})(?:说道|说)?\s*[：:]", re.MULTILINE)


def parse_lines(segments: list[dict]) -> list[dict]:
    """Turn script segments into speaker-attributed dialogue lines."""
    lines: list[dict] = []
    for segment in segments:
        text = str(segment.get("text") or "").strip()
        if not text:
            continue
        for speaker, content in _split_marked(text):
            lines.append({
                "segment_id": segment.get("id", ""),
                "index": segment.get("index"),
                "speaker": speaker,
                "text": content,
            })
    return lines


def _split_marked(text: str) -> list[tuple[str, str]]:
    matches = list(_MARKER_RE.finditer(text))
    if not matches:
        return [("", text.strip())]
    result: list[tuple[str, str]] = []
    prefix = text[: matches[0].start()].strip()
    if prefix:
        result.append(("", prefix))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        content = text[match.end():end].strip()
        if content:
            result.append((match.group(1).strip(), content))
    return result or [("", text.strip())]


def build_cast(project: dict, segments: list[dict], template: dict, log=None) -> dict:
    """Create the character bible and one procedural card per character."""
    root = workspace.ensure_project(project, segments)
    names: list[str] = []
    for line in parse_lines(segments):
        name = str(line.get("speaker") or "").strip()
        if name and name not in names:
            names.append(name)
    if not names:
        names = [NARRATOR]

    characters = []
    total = len(names)
    for index, name in enumerate(names, start=1):
        character = {
            "id": sanitize_filename(name, f"role{index}"),
            "name": name,
            "index": index,
            "voice": VOICES[(index - 1) % len(VOICES)],
            "color": COLORS[(index - 1) % len(COLORS)],
            "description": _description(name, total),
            "card": "",
        }
        card = visuals.build_cast_card(project, template, character, log)
        character["card"] = f"cast/{character['id']}.png" if card else ""
        characters.append(character)
        _emit(log, f"角色卡 {index}/{total}：{name}", 20 + int(index / total * 70))

    payload = {
        "template_id": project.get("template_id", ""),
        "source": "script",
        "characters": characters,
    }
    workspace.write_json(root / "cast" / "cast.json", payload)
    return payload


def build_dialogue(project: dict, segments: list[dict], template: dict, log=None) -> dict:
    """Annotate segments with speaker, voice and color; persist the dialogue script."""
    root = workspace.ensure_project(project, segments)
    cast_data = workspace.read_json(root / "cast" / "cast.json", {}) or {}
    characters = cast_data.get("characters") or []
    by_name = {
        str(character.get("name")): character
        for character in characters
        if isinstance(character, dict)
    }
    default = characters[0] if characters else {
        "id": sanitize_filename(NARRATOR),
        "name": NARRATOR,
        "voice": VOICES[0],
        "color": COLORS[0],
        "description": _description(NARRATOR, 1),
        "card": "",
    }

    lines = parse_lines(segments)
    annotated: list[dict] = []
    for segment in segments:
        item = dict(segment)
        segment_lines = [line for line in lines if line["segment_id"] == item.get("id")]
        primary = next((line["speaker"] for line in segment_lines if line.get("speaker")), "")
        character = by_name.get(primary, default)
        item["speaker"] = str(character.get("name") or NARRATOR)
        item["voice"] = str(character.get("voice") or "")
        item["role"] = str(character.get("id") or "")
        item["color"] = str(character.get("color") or "")
        contents = [str(line.get("text") or "").strip() for line in segment_lines]
        if contents and all(contents):
            item["text"] = "\n".join(contents)
        annotated.append(item)
        for line in segment_lines:
            if not line.get("speaker"):
                line["speaker"] = item["speaker"]
            line["voice"] = item["voice"]
            line["color"] = item["color"]

    payload = {
        "template_id": project.get("template_id", ""),
        "characters": characters,
        "lines": lines,
        "segments": annotated,
        "speaker_count": len({line.get("speaker") for line in lines if line.get("speaker")}),
    }
    workspace.write_json(root / "dialogue" / "dialogue.json", payload)
    workspace.write_json(root / "segments.json", annotated)
    _emit(log, f"对白 {len(lines)} 行 · {payload['speaker_count']} 位角色", 90)
    return payload


def load_segments(project_id: str) -> list[dict] | None:
    """Return dialogue-annotated segments when this project has a dialogue pass."""
    data = workspace.read_json(
        workspace.project_dir(project_id) / "dialogue" / "dialogue.json", {}
    ) or {}
    items = data.get("segments")
    if isinstance(items, list) and items:
        return items
    return None


def _description(name: str, total: int) -> str:
    if name == NARRATOR:
        return "未标注说话人的文稿段落，由旁白统一叙述"
    if total == 1:
        return "文稿中唯一的登场角色"
    return f"文稿中标记为「{name}」的登场角色，使用独立音色与角色卡"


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
