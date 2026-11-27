#!/usr/bin/env python3
"""可选 ASR 文字级 QC：把已合成的旁白转写回来，与文稿逐段比对。

默认关闭（项目设置 ``asr_qc`` 为 false），主流程仍然是「文稿对齐」，
不装 faster-whisper 也能出片。打开后：

1. 从 ``audio/manifest.json`` 找每段音频；
2. 用 faster-whisper（CPU / int8，模型默认 base，可用 EASEL_ASR_MODEL 改）转写；
3. 与 ``segments.json`` 的原文比对（pypinyin 可用时容忍同音字，否则逐字比）；
4. 结果写 ``qc/asr_report.json``，并在 QC 报告里追加一条硬检查。

这里不偷偷改文稿、不重录音频——不合格就把问题报出来，由人决定重跑哪一段。
"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from . import workspace
except ImportError:  # running from server/ directly
    import workspace  # type: ignore

# 与片头报题 QC 同一阈值，避免两处对「念对了」的判定不一样。
SCORE_THRESHOLD = 0.72
DEFAULT_MODEL = "base"


def model_size() -> str:
    return str(os.environ.get("EASEL_ASR_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def transcribe(path: Path, model: str | None = None) -> str:
    """转写单段 wav；依赖缺失或模型加载失败时用清晰错误抛出，不静默跳过。"""
    from faster_whisper import WhisperModel  # type: ignore

    engine = WhisperModel(model or model_size(), device="cpu", compute_type="int8")
    segments, _info = engine.transcribe(str(path), language="zh", beam_size=5, vad_filter=True)
    return "".join(str(item.text or "") for item in segments).strip()


def _similarity(expected: str, heard: str) -> tuple[float, str]:
    # 延迟导入，避免 asr_qc 与 sleep_story 互相 import 成环。
    try:
        from . import sleep_story
    except ImportError:
        import sleep_story  # type: ignore
    return sleep_story.pinyin_similarity(expected, heard)


def _check(label: str, ok: bool, detail: str) -> dict:
    return {"id": "asr_transcript", "label": label, "ok": bool(ok), "detail": detail}


def check_project(project: dict, segments: list[dict] | None = None, log=None) -> dict | None:
    """项目没开 asr_qc 时返回 None；开了则返回一条 QC 检查（不通过即成片失败）。"""
    settings = workspace.get_project_settings(project.get("id", ""))
    if not settings.get("asr_qc"):
        return None

    root = workspace.project_dir(project["id"])
    if segments is None:
        segments = workspace.read_json(root / "segments.json", []) or []
    manifest = workspace.read_json(root / "audio" / "manifest.json", {}) or {}
    by_id = {item.get("id"): item for item in manifest.get("segments", []) if isinstance(item, dict)}

    if not available():
        detail = "已开启 ASR 文字级 QC，但未安装 faster-whisper：pip install faster-whisper"
        if callable(log):
            log(detail, 90)
        return _check("ASR 文字级质检", False, detail)

    model = model_size()
    report = {
        "status": "fail",
        "model": model,
        "threshold": SCORE_THRESHOLD,
        "checked_at": workspace.now(),
        "segments": [],
    }
    scores: list[float] = []
    for segment in segments:
        seg_id = segment.get("id")
        expected = str(segment.get("text") or "").strip()
        if not expected:
            continue
        entry = by_id.get(seg_id, {})
        raw_path = str(entry.get("path") or "")
        audio_path = Path(raw_path) if raw_path else root / "audio" / f"{seg_id}.wav"
        if not audio_path.is_file():
            report["segments"].append({"id": seg_id, "ok": False, "detail": "缺少音频", "score": None})
            continue
        try:
            heard = transcribe(audio_path, model)
        except Exception as error:  # noqa: BLE001 - 单段失败也要写进报告
            report["segments"].append({"id": seg_id, "ok": False, "detail": f"转写失败：{error}", "score": None})
            continue
        score, method = _similarity(expected, heard)
        ok = score >= SCORE_THRESHOLD
        scores.append(score)
        report["segments"].append({
            "id": seg_id,
            "ok": ok,
            "score": score,
            "method": method,
            "expected": expected,
            "heard": heard,
        })
        if not ok and callable(log):
            log(f"ASR 文字级 QC：{seg_id} 相似度 {score}（{method}）", 90)

    passed = sum(1 for item in report["segments"] if item.get("ok"))
    total = len(report["segments"])
    average = round(sum(scores) / len(scores), 3) if scores else 0.0
    report["status"] = "pass" if total and passed == total else "fail"
    report["passed"] = passed
    report["total"] = total
    report["average_score"] = average
    workspace.write_json(root / "qc" / "asr_report.json", report)

    ok = report["status"] == "pass"
    method = report["segments"][0].get("method", "-") if report["segments"] else "-"
    detail = (f"{passed}/{total} 段通过 · 平均相似度 {average:.2f} "
              f"· 阈值 {SCORE_THRESHOLD} · {model}（{method}）")
    if callable(log):
        log(f"ASR 文字级 QC {'通过' if ok else '未过'}：{detail}", 95)
    return _check("ASR 文字级质检", ok, detail)
