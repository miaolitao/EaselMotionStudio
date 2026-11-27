#!/usr/bin/env python3
"""出片门禁：把「必须永远成立」的判断前移到流水线，而不是靠人事后听片。

两次历史事故都不是某一行代码写错，而是流程里没有一处负责断言：

1. 片头报题和正文首句是同一句话（「东北王」念两遍）——两处文本各自生成，
   从来没有人比对过；
2. 某段旁白只念了半句（「到底怎么一步步」没读完）——自检只在合成当次执行，
   复用旧音频、换引擎之后没人复检，坏素材照样进成片。

所以门禁卡在三个固定闸口，不通过就让任务失败、绝不进入下一步：

    prepare_segments → 文案闸口：正文开头不得复读片头（按片头**实际口播**文本比）
    tts              → 旁白闸口：逐段完整、与分段一一对应、语速在合理区间
    qc               → 成片闸口：同一套判据在出片前再验一次

闸口只做判断和报错，不静默修补——修不了的情况必须让人看到，而不是出一版坏片。
"""

from __future__ import annotations

from pathlib import Path

try:
    from . import audio, sleep_story, workspace
except ImportError:  # running from server/ directly
    import audio  # type: ignore
    import sleep_story  # type: ignore
    import workspace  # type: ignore


class GateError(RuntimeError):
    """门禁未通过：任务必须停下，不允许带着问题出片。"""


# 只看正文开头两段：复读片头只会出现在开头，往后扫反而容易误伤正文里的人名。
LEAD_SCAN_SEGMENTS = 2
LEAD_SCAN_SENTENCES = 2


def _emit(log, message: str, progress: int | None = None) -> None:
    if not callable(log):
        return
    try:
        log(message, progress) if progress is not None else log(message)
    except TypeError:
        log(message)


# ---------------------------------------------------------------- 文案闸口


def spoken_topic(project: dict) -> str:
    """片头实际念的报题文本（``opening_tracks.json`` 为唯一口径）。"""
    return sleep_story.spoken_topic(project)


def lead_conflicts(project: dict, segments: list[dict], topic: str | None = None) -> list[dict]:
    """正文开头是否有句子在复读片头报题。

    返回冲突列表（空列表即通过）；每项带 ``id`` / ``sentence`` / ``score``，
    可以直接拼进错误信息给用户看。
    """
    topic = topic if topic is not None else spoken_topic(project)
    if not topic:
        return []
    issues: list[dict] = []
    for segment in segments[:LEAD_SCAN_SEGMENTS]:
        text = str(segment.get("text") or "")
        if not text.strip():
            continue
        for sentence in sleep_story.split_sentences(text)[:LEAD_SCAN_SENTENCES]:
            score = sleep_story.lead_similarity(sentence, topic)
            if score >= sleep_story.LEAD_DUP_THRESHOLD:
                issues.append({
                    "id": segment.get("id"),
                    "sentence": sentence.strip(),
                    "score": score,
                })
        # 一段里的第二句之后不再扫：复读只会顶在最前面
        if issues:
            break
    return issues


def prepare_body(project: dict, segments: list[dict], log=None) -> list[dict]:
    """文案闸口：先按片头实际报题去重，再断言正文开头不再复读。

    去重（能修）与报错（修不了）分开：去重负责削掉标题行/复读句，
    削完还撞车说明文稿开头本身写的就是报题，必须人工改稿。
    """
    try:
        cleaned = sleep_story.dedupe_body_lead(project, segments, log, topic=spoken_topic(project))
    except ValueError as error:  # 整篇都是报题复读，去重后什么都不剩
        _emit(log, f"文案闸口未通过：{error}", 40)
        raise GateError(f"文案闸口未通过：{error}") from None
    issues = lead_conflicts(project, cleaned)
    if issues:
        detail = "；".join(
            f"{item['id']}「{item['sentence'][:24]}」与报题重合 {item['score']:.0%}" for item in issues
        )
        _emit(log, f"文案闸口未通过：{detail}", 40)
        raise GateError(
            f"正文开头还在复读片头报题（{detail}）。"
            "请把文稿开头改成本期第一个信息点，或调整项目设置里的片头报题。"
        )
    _emit(log, f"文案闸口通过 · 报题「{spoken_topic(project)[:28]}」", 45)
    return cleaned


# ---------------------------------------------------------------- 旁白闸口


def cps_limit(project: dict | None = None, config: dict | None = None) -> float:
    """语速上限（字/秒）：引擎配置和项目「语速」取更宽的那个。

    项目设置的语速是 ``rate``（170 为 1 倍），和引擎配置里的 ``speed`` 是同一件事
    的两种写法；门禁两边都要认，否则用户调快语速后正常句会被判「吞字」。
    """
    limit = audio.cps_limit(config)
    if project:
        rate = float(workspace.get_project_settings(project["id"]).get("rate") or 0)
        if rate > 0:
            limit = max(limit, audio.BASE_CPS * max(1.0, rate / 170.0))
    return limit


def narration_defects(
    project: dict,
    segments: list[dict],
    config: dict | None = None,
    cps_limit_value: float | None = None,
    log=None,
) -> list[dict]:
    """逐段核对旁白：文件在、文本对得上、念完了（残留/吞字都算缺陷）。

    除单段质量，还核对「分段 ⇄ 音频」是一一对应：TTS 少一段而时间轴仍按原文
    排，两句话就会叠在一起——那是另一条复读的来路，同样归这条闸口管。
    """
    root = workspace.project_dir(project["id"])
    manifest = workspace.read_json(root / "audio" / "manifest.json", {}) or {}
    items = manifest.get("segments") or []
    by_id = {item.get("id"): item for item in items}
    limit = float(cps_limit_value or cps_limit(project, config))
    issues: list[dict] = []
    for segment in segments:
        seg_id = segment.get("id")
        text = str(segment.get("text") or "")
        item = by_id.get(seg_id)
        if not item:
            issues.append({"id": seg_id, "reason": "缺少旁白音频", "detail": "该段没有合成结果"})
            continue
        raw_path = str(item.get("path") or "")
        path = Path(raw_path) if raw_path else root / "audio" / f"{seg_id}.wav"
        if not path.is_absolute():
            path = root / path
        if not path.is_file() or path.stat().st_size == 0:
            issues.append({"id": seg_id, "reason": "音频文件缺失", "detail": path.name})
            continue
        recorded = str(item.get("text") or "")
        if recorded.strip() != text.strip():
            issues.append({"id": seg_id, "reason": "音频与文稿不一致", "detail": "配音后文稿被改过，请重跑 TTS"})
            continue
        reason = audio.segment_defect(path, text, limit)
        if reason:
            chars = audio.speech_chars(text)
            duration = float(item.get("duration") or 0)
            issues.append({"id": seg_id, "reason": reason, "detail": f"{chars} 字 / {duration:.2f}s"})
    known = {segment.get("id") for segment in segments}
    extra = [str(item.get("id")) for item in items if item.get("id") not in known]
    if extra:
        issues.append({
            "id": "、".join(extra[:3]),
            "reason": "音频多出已删除的分段",
            "detail": f"{len(extra)} 段对不上，请重跑 TTS",
        })
    return issues


def consistency_defects(
    project: dict,
    segments: list[dict],
    config: dict | None = None,
) -> list[dict]:
    """轻量一致性核对：只看元数据，不读波形（时间轴这类前置步骤用）。

    拦的典型情况是「改了文稿、只重排时间轴」——音频还是旧的、字幕已经是新的，
    成片里口型和文字对不上。深度质量检查留给 tts / qc 闸口。
    """
    root = workspace.project_dir(project["id"])
    manifest = workspace.read_json(root / "audio" / "manifest.json", {}) or {}
    items = manifest.get("segments") or []
    by_id = {item.get("id"): item for item in items}
    limit = cps_limit(project, config)
    issues: list[dict] = []
    for segment in segments:
        seg_id = segment.get("id")
        text = str(segment.get("text") or "")
        item = by_id.get(seg_id)
        if not item:
            issues.append({"id": seg_id, "reason": "缺少旁白音频", "detail": "该段没有合成结果"})
            continue
        if str(item.get("text") or "").strip() != text.strip():
            issues.append({"id": seg_id, "reason": "音频与文稿不一致", "detail": "配音之后文稿被改过"})
            continue
        chars = audio.speech_chars(text)
        duration = float(item.get("duration") or 0)
        if chars and duration and chars / duration > limit:
            issues.append({
                "id": seg_id,
                "reason": f"语速 {chars / duration:.1f} 字/秒，疑似吞字",
                "detail": f"{chars} 字 / {duration:.2f}s",
            })
    known = {segment.get("id") for segment in segments}
    extra = [str(item.get("id")) for item in items if item.get("id") not in known]
    if extra:
        issues.append({"id": "、".join(extra[:3]), "reason": "音频多出已删除的分段", "detail": f"{len(extra)} 段"})
    return issues


def assert_narration(
    project: dict,
    segments: list[dict],
    config: dict | None = None,
    log=None,
) -> None:
    """旁白闸口：任何一段不完整都直接失败，不带着坏音频往下走。"""
    if not segments:
        raise GateError("旁白闸口：没有可配音的分段，请先确认文稿")
    issues = narration_defects(project, segments, config, log=log)
    if not issues:
        _emit(log, f"旁白闸口通过 · {len(segments)} 段逐段完整", 92)
        return
    detail = "；".join(f"{item['id']} {item['reason']}" for item in issues[:6])
    more = f" 等 {len(issues)} 处" if len(issues) > 6 else ""
    _emit(log, f"旁白闸口未通过：{detail}{more}", 90)
    raise GateError(
        f"旁白闸口未通过：{detail}{more}。"
        "坏段会自动重录，请直接重跑「配音」；若反复出现，把语速调慢一点再试。"
    )


# ---------------------------------------------------------------- 成片闸口


def checks(
    project: dict,
    segments: list[dict],
    config: dict | None = None,
    template: dict | None = None,
) -> list[dict]:
    """给 QC 报告用的门禁检查（与前面的闸口同一套判据，防止中途被替换）。

    「正文不复读报题」只对有固定片头的睡前栏目成立；其它模板没有报题口播，
    硬套会把「项目名正好是第一句」当成复读，所以按模板收窄。
    """
    if not segments:
        return [{
            "id": "gate_segments",
            "label": "分段就绪",
            "ok": False,
            "detail": "缺少 segments.json，无法核对正文与旁白",
        }]
    items: list[dict] = []
    if template is None or template.get("id") == "sleep-story":
        lead = lead_conflicts(project, segments)
        items.append({
            "id": "gate_lead",
            "label": "正文不复读报题",
            "ok": not lead,
            "detail": (
                f"报题「{spoken_topic(project)[:18]}」"
                if not lead
                else "；".join(f"{item['id']}「{item['sentence'][:14]}」{item['score']:.0%}" for item in lead)
            ),
        })
    narration = narration_defects(project, segments, config)
    items.append({
        "id": "gate_narration",
        "label": "旁白逐段完整",
        "ok": not narration,
        "detail": (
            f"{len(segments)} 段全部完整"
            if not narration
            else "；".join(f"{item['id']} {item['reason']}" for item in narration[:4])
        ),
    })
    return items
