#!/usr/bin/env python3
"""Post-render quality checks."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import asr_qc, gate, workspace
except ImportError:  # running from server/ directly
    import asr_qc  # type: ignore
    import gate  # type: ignore
    import workspace  # type: ignore


def _ffmpeg() -> str:
    return shutil.which(os.environ.get("EASEL_FFMPEG", "ffmpeg")) or os.environ.get("EASEL_FFMPEG", "ffmpeg")


def _ffprobe() -> str:
    return shutil.which(os.environ.get("EASEL_FFPROBE", "ffprobe")) or os.environ.get("EASEL_FFPROBE", "ffprobe")


def _probe(path: Path) -> dict:
    try:
        result = subprocess.run(
            [
                _ffprobe(), "-v", "error", "-print_format", "json",
                "-show_format", "-show_streams", str(path),
            ],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"ffprobe 超过 60s 无响应：{path.name}") from None
    if result.returncode != 0:
        raise RuntimeError((result.stderr or "ffprobe failed").strip())
    return json.loads(result.stdout)


def _mean_volume(path: Path) -> float | None:
    try:
        result = subprocess.run(
            [
                _ffmpeg(), "-hide_banner", "-nostdin", "-i", str(path), "-t", "60",
                "-af", "volumedetect", "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=300,
        )
    except subprocess.TimeoutExpired:
        return None
    match = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", result.stderr or "")
    return float(match.group(1)) if match else None


def run_qc(project: dict, template: dict) -> dict:
    root = workspace.project_dir(project["id"])
    video = root / "output" / "final.mp4"
    if not video.exists():
        raise FileNotFoundError("找不到 output/final.mp4，请先完成渲染与封装")
    probe = _probe(video)
    streams = probe.get("streams", [])
    video_stream = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio_stream = next((item for item in streams if item.get("codec_type") == "audio"), None)
    duration = float(probe.get("format", {}).get("duration") or 0)
    width = int(video_stream.get("width") or 0) if video_stream else 0
    height = int(video_stream.get("height") or 0) if video_stream else 0
    canvas = template.get("canvas", {})
    expected_width = int(canvas.get("width", 0))
    expected_height = int(canvas.get("height", 0))
    mean_volume = _mean_volume(video) if audio_stream else None
    timeline = workspace.read_json(root / "timeline.json", {}) or {}
    segment_count = len(timeline.get("segments", []))
    timeline_duration = float(timeline.get("duration") or 0)

    checks = [
        {
            "id": "video_stream",
            "label": "视频流",
            "ok": video_stream is not None,
            "detail": f"{video_stream.get('codec_name')} · {width}×{height}" if video_stream else "缺少视频流",
        },
        {
            "id": "audio_stream",
            "label": "音频流",
            "ok": audio_stream is not None,
            "detail": audio_stream.get("codec_name", "缺少音频流") if audio_stream else "缺少音频流",
        },
        {
            "id": "duration",
            "label": "时长",
            "ok": duration > 1.0,
            "detail": f"{duration:.1f}s",
        },
        {
            "id": "resolution",
            "label": "画布尺寸",
            "ok": width == expected_width and height == expected_height,
            "detail": f"{width}×{height} / 期望 {expected_width}×{expected_height}",
        },
        {
            "id": "audio_level",
            "label": "音量",
            "ok": mean_volume is not None and mean_volume > -50,
            "detail": f"平均 {mean_volume:.1f} dB" if mean_volume is not None else "无法读取音量",
        },
        {
            "id": "timeline",
            "label": "时间轴",
            "ok": segment_count > 0,
            "detail": f"{segment_count} 个分镜",
        },
        {
            "id": "timeline_sync",
            "label": "时间轴对齐",
            "ok": timeline_duration > 0 and abs(duration - timeline_duration) <= 0.75,
            "detail": f"成片 {duration:.1f}s / 时间轴 {timeline_duration:.1f}s",
        },
    ]
    # 成片闸口：正文复读、旁白残缺这两类问题在出片前必须由机器判定，
    # 判据与 tts 阶段同一套（gate 模块），防止中途被替换或补跑绕过。
    segments = workspace.read_json(root / "segments.json", []) or []
    checks.extend(gate.checks(project, segments, template=template))
    # B8 可选项：项目开了 asr_qc 才做文字级转写比对（默认关，不影响主流程）。
    asr_check = asr_qc.check_project(project, segments)
    if asr_check:
        checks.append(asr_check)
    report = {
        "status": "pass" if all(item["ok"] for item in checks) else "fail",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "duration": duration,
        "width": width,
        "height": height,
        "mean_volume": mean_volume,
        "checks": checks,
        "video_path": str(video),
    }
    workspace.write_json(root / "qc" / "report.json", report)
    return report
