#!/usr/bin/env python3
"""发布文案规则（对齐旧版 Easel「晚风讲史 · 睡前栏目」规范）。

旧项目 SKILL.md / publish_pack.py 里写死的规范，这里是它的可执行版本：

- 标题：``睡前故事篇之X分钟 + 动作 + 主题，钩子``，正文 ≤50 字
  （X 取成片实际时长四舍五入到分钟；钩子从脚本开头那句悬念里取，不手写）。
- 标签：固定 5 个 —— ``睡前故事`` ``助眠`` 必打 + 3 个本期流量标签
  （主角 / 年代 / 题材，按脚本文本自动判定）。
- 简介：脚本开头的钩子句 + ``晚风讲史 · 睡前栏目（戴耳机效果更佳）``。

所有内容都从 ``script.txt`` 与 ``timeline.json`` 推导，不写死某期主题，
也不允许退化成「项目名当标题」。
"""
from __future__ import annotations

import re
from pathlib import Path

TITLE_LIMIT = 50
MANDATORY_TAGS = ["睡前故事", "助眠"]
BRAND_LINE = "晚风讲史 · 睡前栏目（戴耳机效果更佳）"

# 主题行里的动作词，命中即拆出来当标题的「动作」部分
ACTIONS = (
    "带你看完", "带你了解", "带你走进", "带你回顾", "带你重走",
    "拆解", "盘点", "讲讲", "聊聊", "了解", "看完", "读懂", "复盘",
)

# 年代/题材标签：按出现顺序取第一个命中，作为第 2 个流量标签
ERA_TAGS = (
    ("三国", ("三国", "魏蜀吴", "曹操", "刘备", "孙权", "诸葛亮", "司马懿")),
    ("春秋战国", ("春秋", "战国", "诸侯", "合纵", "连横")),
    ("秦朝", ("秦朝", "大秦", "秦始皇", "荆轲")),
    ("汉朝", ("汉朝", "西汉", "东汉", "刘邦", "汉武帝", "韩信", "卫青")),
    ("唐朝", ("唐朝", "大唐", "唐太宗", "武则天", "安史之乱", "李白", "杜甫")),
    ("宋朝", ("宋朝", "北宋", "南宋", "苏东坡", "苏轼", "王安石", "岳飞", "辛弃疾")),
    ("明朝", ("明朝", "大明", "朱元璋", "万历", "崇祯", "张居正")),
    ("清朝", ("清朝", "大清", "康熙", "乾隆", "慈禧", "曾国藩", "李鸿章")),
    ("民国", ("民国", "北洋", "奉系", "军阀", "张作霖", "袁世凯", "东北军", "张学良")),
)

# 主角名前面的爵位/称号，做标签时去掉（「东北王张作霖」→「张作霖」）
TITLE_PREFIX = re.compile(r"^(?:[\u4e00-\u9fa5]{1,3}王|[\u4e00-\u9fa5]{1,3}公|[\u4e00-\u9fa5]帝)(?=[\u4e00-\u9fa5]{2,4}$)")
DURATION_PREFIX = re.compile(r"^[0-9零〇一二三四五六七八九十百两]{1,6}\s*分钟")


def _lines(text: str) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


DOC_HEADER = re.compile(r"(口播稿|口播文稿|脚本|文稿|分镜|待审核|第[一二三四五六七八九十0-9]+期|v\d)")
NARRATION_START = re.compile(r"^(今晚|今天|此刻|夜色|我们|话说|这个故事)")


def _strip_label(line: str) -> str:
    """去掉「睡前历史人物志：」这类栏目前缀，只留主题描述。"""
    line = line.lstrip("#*>-• ").strip()
    for sep in ("：", ":"):
        if sep in line:
            line = line.split(sep, 1)[1].strip()
    return line


def _topic_line(script: str) -> str:
    """挑出真正的主题行：跳过 markdown 标题、文档头、过长的说明句。"""
    for line in _lines(script)[:6]:
        if line.startswith("##") or re.match(r"^\d{1,3}[.、\s]", line):
            continue
        raw = _strip_label(line)
        raw = re.split(r"[#（(]", raw)[0].strip()
        if not raw or DOC_HEADER.search(raw) or len(raw) < 8 or len(raw) > 34:
            continue
        if NARRATION_START.match(raw):
            continue
        return raw
    return ""


def topic_parts(script: str, project_name: str = "") -> tuple[str, str]:
    """从脚本首行拆出（动作, 主题），例如「带你看完」+「东北王张作霖的一生」。"""
    raw = DURATION_PREFIX.sub("", _topic_line(script)).strip()
    raw = re.sub(r"^[（(].*?[)）]", "", raw).strip()
    action, subject = "", ""
    for word in ACTIONS:
        if raw.startswith(word):
            action, subject = word, raw[len(word):].strip()
            break
    if not subject:
        subject = raw
    if not subject:
        subject = project_name.split("·")[-1].strip() or project_name.strip()
    subject = re.sub(r"\s+", "", subject).strip("。！？!?，, ")
    return action or "带你了解", subject


def _sentences(text: str) -> list[str]:
    return [chunk.strip() for chunk in re.split(r"(?<=[。！？!?])", text or "") if chunk.strip()]


def hook_sentence(script: str) -> str:
    """脚本开头的钩子句：优先取前三行里带问号的那句，否则取第二段首句。"""
    lines = _lines(script)
    for line in lines[1:4]:
        for sentence in _sentences(line):
            if sentence.endswith(("？", "?")) and 8 <= len(sentence) <= 60:
                return sentence
    for line in lines[1:3]:
        for sentence in _sentences(line):
            if len(sentence) >= 8:
                return sentence
    return ""


def _fit_clauses(sentence: str, budget: int) -> str:
    """把一句长话压进字数预算：从最后一个分句往前拼，保证语义完整。"""
    if not sentence or budget < 8:
        return ""
    if len(sentence) <= budget:
        return sentence
    tail = "？" if sentence.endswith(("？", "?")) else ""
    body = sentence.rstrip("？?！!。")
    clauses = [part for part in re.split(r"[，,]", body) if part.strip()]
    picked: list[str] = []
    for clause in reversed(clauses):
        candidate = "，".join([clause, *picked]) + tail
        if len(candidate) <= budget:
            picked.insert(0, clause)
        else:
            break
    return "，".join(picked) + tail if picked else ""


def _subject_tag(subject: str, project_name: str) -> str:
    name = subject.replace("的一生", "").replace("一生", "").strip()
    name = re.sub(r"(之|篇)$", "", name).strip()
    name = TITLE_PREFIX.sub("", name) or name
    name = re.sub(r"[#*\s]+", "", name)
    if not name:
        name = project_name.split("·")[-1].strip() or "历史人物"
    return name[:10]


def _topic_tag(text: str) -> str:
    """按关键词出现次数判定本期年代/题材，避免「提了一嘴清朝就被归到清朝」。"""
    scored = []
    for index, (tag, keywords) in enumerate(ERA_TAGS):
        score = sum(text.count(word) for word in keywords)
        if score:
            scored.append((score, -index, tag))
    if not scored:
        return "历史故事"
    return max(scored)[2]


def _third_tag(text: str, topic_tag: str, subject_tag: str) -> str:
    head = text[:400]
    if any(word in head for word in ("人物志", "人物", "的一生", "传记")):
        candidate = "历史人物"
    elif "计" in head or "谋" in head:
        candidate = "历史故事"
    else:
        candidate = "历史故事"
    if candidate in (topic_tag, subject_tag):
        candidate = "晚安"
    return candidate


def tags_for(script: str, project_name: str = "") -> list[str]:
    """5 个标签：睡前故事、助眠 + 主角、年代、题材。"""
    action, subject = topic_parts(script, project_name)
    subject_tag = _subject_tag(subject, project_name)
    topic_tag = _topic_tag(script or project_name)
    extra = [subject_tag, topic_tag, _third_tag(script, topic_tag, subject_tag)]
    tags: list[str] = list(MANDATORY_TAGS)
    for tag in extra + ["历史人物", "历史故事", "晚安"]:
        tag = tag.strip().lstrip("#")
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) >= 5:
            break
    return tags[:5]


def sleep_title(script: str, project_name: str, minutes: int) -> str:
    """「睡前故事篇之X分钟 + 动作 + 主题，钩子」，正文硬性 ≤50 字。"""
    action, subject = topic_parts(script, project_name)
    prefix = f"睡前故事篇之{max(1, int(minutes))}分钟"
    core = f"{action}{subject}".strip()
    budget = TITLE_LIMIT - len(prefix)
    if len(core) > budget:
        core = core[: max(4, budget - 1)].rstrip("，,。") + "…"
    title = prefix + core
    hook_budget = TITLE_LIMIT - len(title) - 1
    hook = _fit_clauses(hook_sentence(script), hook_budget)
    if hook:
        title = f"{title}，{hook}"
    return title[:TITLE_LIMIT]


def sleep_description(script: str) -> str:
    hook = _fit_clauses(hook_sentence(script), 48) or "今晚一个能让人睡着的人物故事。"
    return f"{hook}\n{BRAND_LINE}"


def cover_title(script: str, project_name: str = "") -> str:
    """封面大字：只放主题（「东北王张作霖」）。

    栏目前缀（睡前历史人物志）和时长（二十六分钟带你看完）都在标题行/播放器上，
    再刷到封面就会挤成两三行、盖住主角的脸——参考旧封面的做法是只留主题。
    """
    _action, subject = topic_parts(script, project_name)
    subject = re.sub(r"(的)?一生$", "", subject or "").strip()
    subject = re.sub(r"[#*\s]+", "", subject)
    if not subject:
        subject = (project_name.split("·")[-1] if project_name else "").strip() or "睡前故事"
    return subject[:12]


def cover_hook(script: str) -> str:
    """封面副标题：脚本开头的悬念句，压到一行能放下（参考旧封面 15–20 字）。"""
    return _fit_clauses(hook_sentence(script), 20)


def sleep_copy(project: dict, timeline: dict | None = None, script: str = "") -> dict:
    """按旧流程规则生成整组发布文案（标题 / 简介 / 5 标签 + 规则说明）。"""
    project = project or {}
    timeline = timeline or {}
    script = script or str(project.get("script") or "")
    name = str(project.get("name") or "").strip() or "睡前故事"
    duration = float(timeline.get("duration") or 0)
    minutes = max(1, round(duration / 60)) if duration else 1
    title = sleep_title(script, name, minutes)
    return {
        "title": title,
        "description": sleep_description(script),
        "tags": tags_for(script, name),
        "rule": {
            "template": "睡前故事篇之X分钟 + 动作 + 主题，钩子",
            "minutes": minutes,
            "title_chars": len(title),
            "title_limit": TITLE_LIMIT,
            "tags": "睡前故事、助眠 + 主角/年代/题材 共 5 个",
        },
    }


def _project_script(project_id: str) -> str:
    """优先读项目落盘的 script.txt，没有再退回数据库里的脚本。"""
    try:
        from . import workspace
    except ImportError:  # pragma: no cover
        import workspace  # type: ignore
    path = workspace.project_dir(project_id) / "script.txt"
    if path.is_file():
        return path.read_text(encoding="utf-8", errors="replace")
    return ""


def for_project(project: dict, timeline: dict | None = None) -> dict:
    """外部入口：读盘上脚本与时间轴，返回规则生成的发布文案。"""
    script = _project_script(project.get("id", "")) or str(project.get("script") or "")
    if not timeline:
        try:
            from . import workspace
        except ImportError:  # pragma: no cover
            import workspace  # type: ignore
        timeline = workspace.read_json(
            workspace.project_dir(project.get("id", "")) / "timeline.json", {}
        ) or {}
    return sleep_copy(project, timeline, script)
