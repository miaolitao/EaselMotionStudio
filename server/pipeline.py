#!/usr/bin/env python3
"""Real project pipeline: prepare -> voice -> scenes -> timeline -> render -> QC -> pack."""

from __future__ import annotations

import json
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import paths, audio, dialogue, gate, imagery, publish, qc, render, segments, sleep_story, visuals, workspace
    from .providers import DEFAULT_CONFIG, apply_runtime_environment, normalize_config
    from .store import (
        get_job,
        get_project,
        get_setting,
        list_jobs,
        update_job,
        update_project_status,
    )
except ImportError:
    import paths  # type: ignore
    import audio
    import dialogue
    import gate
    import imagery
    import publish
    import qc
    import render
    import segments
    import sleep_story
    import visuals
    import workspace
    from providers import DEFAULT_CONFIG, apply_runtime_environment, normalize_config
    from store import (
        get_job,
        get_project,
        get_setting,
        list_jobs,
        update_job,
        update_project_status,
    )

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
TEMPLATES = json.loads((ROOT / "templates" / "registry.json").read_text(encoding="utf-8"))

# 分道并行：旁白/片头（audio 道）与分镜生图（image 道）互不依赖，可同时执行省时间；
# 其余步骤（时间轴/渲染/合成/发布等）走独占道，与任何任务互斥。同道任务依然串行（写同一批产物）。
AUDIO_LANE_STEPS = {"opening", "tts"}
IMAGE_LANE_STEPS = {
    "scenes", "cards", "visual_pack", "infographic", "charts", "product_assets", "shots", "motion",
}


def step_lane(step: str) -> str:
    if step in AUDIO_LANE_STEPS:
        return "audio"
    if step in IMAGE_LANE_STEPS:
        return "image"
    return "exclusive"


def lanes_parallel(left: str, right: str) -> bool:
    """两条道是否可以同时执行：非独占且不同道。"""
    return left != "exclusive" and right != "exclusive" and left != right


_running: dict[str, set[str]] = {}
_mutating: set[str] = set()
_lock = threading.Lock()


class StepError(RuntimeError):
    """A user-actionable pipeline failure."""


class ProjectBusy(RuntimeError):
    """A destructive mutation cannot start because the project is busy."""


def busy_projects() -> list[str]:
    """正在跑任务或正在做破坏性改动的项目 id（迁移产物目录前要避开它们）。"""
    with _lock:
        running = {pid for pid, lanes in _running.items() if lanes}
        return sorted(running | set(_mutating))


@contextmanager
def project_mutation(project_id: str):
    """Serialize destructive edits (script/settings/cleanup/delete) with job starts.

    调用方在持锁期间可以安全地挪动产物、重置任务；这段时间内 ``start_job`` /
    ``start_project`` 会被拒绝，避免“检查时没在跑、清理时刚好开始”的竞态。
    """
    with _lock:
        if project_id in _mutating:
            raise ProjectBusy("项目正在保存或清理，请稍后重试")
        if _running.get(project_id):
            raise ProjectBusy("项目正在运行，请等当前任务完成")
        _mutating.add(project_id)
    try:
        yield
    finally:
        with _lock:
            _mutating.discard(project_id)


def template_for(project: dict) -> dict:
    template = next((item for item in TEMPLATES["templates"] if item["id"] == project.get("template_id")), None)
    if not template:
        raise StepError(f"未知模板：{project.get('template_id')}")
    return template


PROVIDER_CAPABILITIES = (
    ("text", "text_provider"),
    ("tts", "tts_provider"),
    ("image", "image_provider"),
)

# 模板里写的是旧引擎名，统一映射到当前注册表里的 provider key。
TEMPLATE_PROVIDER_ALIASES = {
    "tts": {
        "cosyvoice3": "local_cosyvoice3",
        "omnivoice": "local_cosyvoice3",
    },
    "image": {
        "qwen_image_2_1": "agnes_image",
        "local": "local_qwen_image",
        "sdxl": "local_qwen_image",
    },
    "asr": {"whisper_int8": "local_whisper"},
}

# 全新安装时各项能力的初始值；用户一旦在设置页改过，就以全局选择为准。
BASELINE_PROVIDERS = {"tts": "system_tts", "image": "procedural_cards", "asr": "script_aligned"}


def provider_config(project: dict | None = None, template: dict | None = None) -> dict:
    """全局设置 vs 模板推荐 vs 项目级选择。

    - 新鲜配置下，模板 `providers` 决定默认引擎（例如睡前故事用 agnes 生图）。
    - 用户在设置页显式选过引擎后，全局选择优先，模板不再覆盖。
    - 项目级选择始终最高优先级。
    """
    config = normalize_config(get_setting("provider_config", DEFAULT_CONFIG))
    if template:
        for capability, value in (template.get("providers") or {}).items():
            section = config.get("providers", {}).get(capability)
            if not isinstance(section, dict):
                continue
            if section.get("active") not in ("", BASELINE_PROVIDERS.get(capability)):
                continue
            target = TEMPLATE_PROVIDER_ALIASES.get(capability, {}).get(value, value)
            if target in section:
                section["active"] = target
    if project:
        settings = workspace.get_project_settings(project["id"])
        for capability, field in PROVIDER_CAPABILITIES:
            chosen = str(settings.get(field) or "").strip()
            section = config.get("providers", {}).get(capability)
            if chosen and isinstance(section, dict) and chosen in section:
                section["active"] = chosen
    apply_runtime_environment(config)
    return config


def resolved_providers(project: dict | None = None, template: dict | None = None) -> dict:
    """The provider each capability will actually use for this project."""
    providers = provider_config(project, template).get("providers", {})
    return {
        capability: str((providers.get(capability) or {}).get("active") or "")
        for capability in ("text", "tts", "image", "asr")
    }


def is_running(project_id: str) -> bool:
    """项目里是否还有任何任务在跑（含并行道）。"""
    with _lock:
        return bool(_running.get(project_id))


def lane_conflict(project_id: str, lane: str) -> bool:
    """要启动的道与正在跑的任务是否冲突：独占道与一切互斥，同道串行。"""
    with _lock:
        active = _running.get(project_id) or set()
        if not active:
            return False
        if lane == "exclusive" or "exclusive" in active:
            return True
        return lane in active


def running_lanes(project_id: str) -> set[str]:
    with _lock:
        return set(_running.get(project_id) or ())


def _begin(project_id: str, lane: str, allow_mutation: bool = False) -> bool:
    with _lock:
        if project_id in _mutating and not allow_mutation:
            return False
        active = _running.get(project_id) or set()
        if lane == "exclusive":
            if active:
                return False
        elif "exclusive" in active or lane in active:
            return False
        _running.setdefault(project_id, set()).add(lane)
        return True


def _end(project_id: str, lane: str) -> None:
    with _lock:
        lanes = _running.get(project_id)
        if lanes is not None:
            lanes.discard(lane)
            if not lanes:
                _running.pop(project_id, None)


def release(project_id: str) -> None:
    """强制删除时释放项目占用：不再算「运行中」，后续写入落到已删记录上无副作用。"""
    with _lock:
        _running.pop(project_id, None)


def _make_logger(job: dict):
    root = workspace.project_dir(job["project_id"])
    log_path = root / "logs" / f"{job['step']}.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # 渲染类步骤每秒都有进度日志；每条都开一次 SQLite 连接会和前端轮询互相拖慢。
    # 文件日志照写；DB 状态按时间窗合并（步骤收尾状态由 execute_job 直接落库，不受节流影响）。
    state = {"last_write": 0.0, "pending": {}}

    def log(message: str, progress: int | None = None) -> None:
        line = f"[{datetime.now(timezone.utc).isoformat(timespec='seconds')}] {message}"
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        fields: dict = {"message": str(message)[:400]}
        if progress is not None:
            fields["progress"] = max(0, min(99, int(progress)))
        state["pending"] = fields
        if time.monotonic() - state["last_write"] >= 1.0:
            update_job(job["id"], **fields)
            state["pending"] = {}
            state["last_write"] = time.monotonic()

    return log


def prepare_segments(project: dict, template: dict, log=None) -> list[dict]:
    """切段 + 睡前栏目去重 + 文案闸口。所有步骤都从这里拿分段，保证口径一致。"""
    segs = segments.segment_text(project.get("script", ""))
    segs = dialogue.load_segments(project["id"]) or segs
    if template.get("id") == "sleep-story":
        # 标题行不朗读、与片头报题重复的开头句去掉——TTS 少一段而时间轴还按原文算，
        # 两句话就会叠在一起，所以这一步必须在所有步骤之前统一做掉；
        # 去重后仍与片头撞车就直接失败（gate 抛 GateError），不让它进配音。
        segs = gate.prepare_body(project, segs, log)
    return segs


def _prepare(project: dict, template: dict, segs: list[dict], log) -> str:
    if not project.get("script", "").strip():
        raise StepError("文稿为空，请先在文稿工作台填写脚本")
    root = workspace.ensure_project(project, segs)
    (root / "script.txt").write_text(project["script"], encoding="utf-8")
    log(f"文稿 {len(segs)} 段 / {len(project['script'])} 字", 70)
    return f"文稿已就绪 · {len(segs)} 段"


def _opening(project: dict, template: dict, segs: list[dict], log) -> str:
    if template.get("id") == "sleep-story":
        tracks = sleep_story.build_opening(project, template, provider_config(project, template), log)
        return f"片头三段完成 · 正文 {tracks['body_at_s']:.2f}s"
    path = visuals.build_opening_card(project, template, log)
    log("片头卡完成", 90)
    return f"片头已生成 · {Path(path).name}"


def _tts(project: dict, template: dict, segs: list[dict], log) -> str:
    if not segs:
        raise StepError("没有可配音的分段")
    if template.get("id") == "short-drama":
        root = workspace.project_dir(project["id"])
        if not (root / "dialogue" / "dialogue.json").exists():
            log("短剧需要角色音色，先生成角色表与对白", 8)
            if not (root / "cast" / "cast.json").exists():
                dialogue.build_cast(project, segs, template, log)
            data = dialogue.build_dialogue(project, segs, template, log)
            segs = data.get("segments") or segs
    if template.get("id") == "sleep-story" and not segs:
        raise StepError("去重后没有可配音的分段")
    config = provider_config(project, template)
    manifest = audio.synthesize(project, segs, config, log)
    if manifest.get("provider") == "silence":
        raise StepError("所有配音引擎均不可用，只生成了静音占位；请检查 TTS 配置后重试")
    total = float(manifest.get("total_duration") or 0)
    # 旁白闸口：合成结果逐段复检（不是只在合成那一刻查），坏段不让往下走。
    # 所有模板都过这一关——「话说一半」不是睡前栏目独有的毛病。
    gate.assert_narration(project, segs, config, log)
    if template.get("id") == "sleep-story":
        report = sleep_story.build_tts_report(project, segs, log, cps_limit=gate.cps_limit(project, config))
        failed = [item["id"] for item in report if not item["ok"]]
        if failed:
            raise StepError("TTS QC 未通过：" + "、".join(failed))
    return f"旁白 {len(manifest.get('segments', []))} 段 · {total:.1f}s · {manifest.get('provider', 'unknown')}"


def _scenes(project: dict, template: dict, segs: list[dict], log) -> str:
    if not segs:
        raise StepError("没有可生成的分镜")
    if template.get("id") == "short-drama":
        root = workspace.project_dir(project["id"])
        if not (root / "cast" / "cast.json").exists():
            log("生成角色表与角色卡", 6)
            dialogue.build_cast(project, segs, template, log)
    cards = imagery.generate_scene_images(project, segs, template, provider_config(project, template), log)
    return f"分镜 {len(cards)} 张"


def _timeline(project: dict, template: dict, segs: list[dict], log) -> str:
    root = workspace.project_dir(project["id"])
    manifest = workspace.read_json(root / "audio" / "manifest.json")
    if not manifest or not manifest.get("segments"):
        raise StepError("缺少旁白音频，请先完成 TTS 步骤")
    # 分段与音频必须一一对应：少一段时时间轴会退回「按字数估时长」，
    # 于是同一句话既有音频又排了时长，听起来就是两句叠在一起。
    stale = gate.consistency_defects(project, segs, provider_config(project, template))
    if stale:
        detail = "；".join(f"{item['id']} {item['reason']}" for item in stale[:4])
        raise StepError(f"旁白与分段对不上（{detail}），请重跑「配音」后再排时间轴")
    timeline = render.build_timeline(project, segs, manifest, template)
    log(f"时间轴 {len(timeline['segments'])} 段 · {timeline['duration']:.1f}s", 90)
    return f"时间轴完成 · {timeline['duration']:.1f}s"


def _render(project: dict, template: dict, segs: list[dict], log) -> str:
    root = workspace.project_dir(project["id"])
    timeline = workspace.read_json(root / "timeline.json")
    if not timeline or not timeline.get("segments"):
        raise StepError("缺少 timeline.json，请先完成时间轴步骤")
    if template.get("id") == "sleep-story":
        path = sleep_story.render_frames(project, template, timeline, log)
        return f"播放器 UI 渲染完成 · {Path(path).name}"
    path = render.render_video(project, template, timeline, log)
    return f"粗剪完成 · {Path(path).name}"


def _mux(project: dict, template: dict, segs: list[dict], log) -> str:
    if template.get("id") == "sleep-story":
        path = sleep_story.mux_video(project, template, log)
    else:
        path = render.mux_video(project, template, log)
    # 封装成功后顺手清掉逐帧缓存：新版渲染是直接管进 ffmpeg 的，frames 只是旧版残留，
    # 一次全流程能堆几百兆到几 G，清掉不影响任何已完成步骤。
    try:
        result = workspace.cleanup_storage(project["id"], ["frames"])
        freed = sum(item.get("freed_bytes", 0) for item in result.get("cleaned", []))
        if freed > 1024 * 1024:
            log(f"已自动清理渲染帧缓存 {freed / 1024 / 1024:.0f}MB", 96)
    except Exception as error:  # noqa: BLE001 - 清理失败不影响成片
        print(f"[cleanup] 渲染帧缓存清理跳过：{error}")
    return f"成片输出 · {Path(path).name}"


def _qc(project: dict, template: dict, segs: list[dict], log) -> str:
    report = sleep_story.run_qc(project, template) if template.get("id") == "sleep-story" else qc.run_qc(project, template)
    failed = [check["label"] for check in report.get("checks", []) if not check.get("ok")]
    if failed:
        raise StepError("QC 未通过：" + "、".join(failed))
    # 质检通过后抽帧就没用了（每次重跑都会重抽，一个项目能堆十几兆）；失败时保留供排查
    try:
        workspace.cleanup_storage(project["id"], ["frames"])
    except Exception as error:  # noqa: BLE001
        print(f"[cleanup] 质检抽帧清理跳过：{error}")
    return f"QC 通过 · {len(report.get('checks', []))} 项 · {report.get('duration', 0):.1f}s"


def _publish(project: dict, template: dict, segs: list[dict], log) -> str:
    if template.get("id") == "sleep-story":
        # 文案由旧流程规则生成（睡前故事篇之X分钟…，5 个标签），不传项目名当标题
        result = sleep_story.build_pack(project, template, {})
        meta = result.get("metadata") or {}
        log(f"发布文案（规则生成）：{meta.get('title', '')}", 70)
        return f"发布包完成 · {Path(result['zip_path']).name}"
    metadata = {
        "title": project["name"],
        "description": f"{template['name']} · 由 Easel Motion Studio 生成",
        "tags": [template["name"], "Easel Motion", project["name"][:10]],
    }
    result = publish.build_pack(project, template, metadata)
    return f"发布包完成 · {Path(result['zip_path']).name}"


def _skip(project: dict, template: dict, segs: list[dict], log) -> str:
    log("该步骤为模板占位，已跳过", 90)
    return "模板占位步骤已跳过"


def _cast(project: dict, template: dict, segs: list[dict], log) -> str:
    result = dialogue.build_cast(project, segs, template, log)
    return f"角色 {len(result.get('characters', []))} 个 · 已生成角色卡"


def _dialogue(project: dict, template: dict, segs: list[dict], log) -> str:
    result = dialogue.build_dialogue(project, segs, template, log)
    return f"对白 {len(result.get('lines', []))} 行 · {result.get('speaker_count', 0)} 位角色"


HANDLERS = {
    "script": _prepare,
    "brief": _prepare,
    "story_bible": _prepare,
    "dataset": _prepare,
    "opening": _opening,
    "tts": _tts,
    "scenes": _scenes,
    "cards": _scenes,
    "visual_pack": _scenes,
    "infographic": _scenes,
    "charts": _scenes,
    "product_assets": _scenes,
    "shots": _scenes,
    "motion": _scenes,
    "timeline": _timeline,
    "render": _render,
    "mux": _mux,
    "qc": _qc,
    "publish_pack": _publish,
    "cast": _cast,
    "dialogue": _dialogue,
}


def _invalidate_downstream(project_id: str, step: str) -> None:
    """Mark every step after ``step`` as pending so stale artifacts are never reused.

    例外：与该步平行道（audio/image）互不依赖的步骤不重置——旁白重跑不需要作废分镜；
    正在并行执行的任务也不动，等它自己跑完。
    """
    lane = step_lane(step)
    jobs = list_jobs(project_id)
    seen = False
    for item in jobs:
        if item["step"] == step:
            seen = True
            continue
        if not seen:
            continue
        if item["state"] == "running":
            continue
        if item["state"] == "pending":
            continue
        other = step_lane(item["step"])
        if lanes_parallel(lane, other):
            continue
        update_job(item["id"], state="pending", progress=0, message=f"上游「{step}」已更新，等待重新生成")


def invalidate_downstream(project_id: str, step: str) -> None:
    """Public wrapper: reset every step after ``step``."""
    _invalidate_downstream(project_id, step)


def _safe_update_job(job_id: str, **fields) -> None:
    try:
        update_job(job_id, **fields)
    except Exception:  # noqa: BLE001 - 数据库/目录被删时收尾失败不能二次抛错
        pass


def _safe_log(log, message: str, progress: int | None = None) -> None:
    try:
        if progress is None:
            log(message)
        else:
            log(message, progress)
    except Exception:  # noqa: BLE001 - 日志写不进去也不能拦住任务状态
        pass


def execute_job(job_id: str) -> bool:
    job = get_job(job_id)
    if not job:
        return False
    project_id = job["project_id"]
    if workspace.is_marked_deleted(project_id):
        _safe_update_job(job_id, state="failed", message="项目已删除")
        return False
    project = get_project(project_id)
    if not project:
        _safe_update_job(job_id, state="failed", message="项目不存在")
        return False

    try:
        template = template_for(project)
        log = _make_logger(job)
        segs = prepare_segments(project, template, log)
        workspace.ensure_project(project, segs)
    except Exception as error:  # noqa: BLE001 - 准备阶段失败也要把任务标成 failed
        detail = str(error).strip() or error.__class__.__name__
        _safe_update_job(job_id, state="failed", progress=0, message=detail[:400])
        return False

    _safe_update_job(job_id, state="running", progress=1, message="开始执行")
    _safe_log(log, f"开始步骤：{job['step']}", 2)

    handler = HANDLERS.get(job["step"], _skip)
    try:
        message = handler(project, template, segs, log)
    except Exception as error:  # noqa: BLE001 - surfaced to the UI as a job failure
        detail = str(error).strip() or error.__class__.__name__
        _safe_log(log, f"失败：{detail}")
        _safe_log(log, traceback.format_exc()[-1200:])
        _safe_update_job(job_id, state="failed", progress=0, message=detail[:400])
        return False

    # 强制删除可能在渲染中途发生；项目没了就不要再写“成功”，也不要重建目录。
    if workspace.is_marked_deleted(project_id) or not get_project(project_id):
        _safe_log(log, "项目已删除，停止收尾")
        return False

    _safe_log(log, f"完成：{message}")
    _safe_update_job(job_id, state="succeeded", progress=100, message=str(message)[:400])
    try:
        _invalidate_downstream(job["project_id"], job["step"])
    except Exception:  # noqa: BLE001 - 下游重置失败不影响本步结果
        pass
    return True


def run_project(project_id: str) -> bool:
    project = get_project(project_id)
    if not project:
        return False
    update_project_status(project_id, "running")
    jobs = list_jobs(project_id)
    if any("模拟" in (job.get("message") or "") for job in jobs):
        for job in jobs:
            update_job(job["id"], state="pending", progress=0, message="切换到真实生成管线，重新执行")
    # 每成功一步都会把下游重置为 pending；这里必须重新读取，不能用工前的快照。
    while True:
        pending = [job for job in list_jobs(project_id) if job["state"] != "succeeded"]
        if not pending:
            break
        job = pending[0]
        if not execute_job(job["id"]):
            update_project_status(project_id, "failed")
            return False
    # 生成完成只代表「成片 + 发布包就绪」，发布必须由人在发布中心手动触发。
    update_project_status(project_id, "qc_ready")
    return True


def start_project(project_id: str, allow_mutation: bool = False) -> bool:
    if not _begin(project_id, "exclusive", allow_mutation=allow_mutation):
        return False

    def worker() -> None:
        try:
            run_project(project_id)
        except Exception as error:  # noqa: BLE001 - 后台线程不能静默死掉
            try:
                update_project_status(project_id, "failed")
            except Exception:
                pass
            print(f"[pipeline] 项目 {project_id} 运行失败：{error}")
        finally:
            _end(project_id, "exclusive")

    threading.Thread(target=worker, daemon=True).start()
    return True


def start_job(job_id: str, allow_mutation: bool = False) -> bool:
    job = get_job(job_id)
    if not job:
        return False
    project_id = job["project_id"]
    lane = step_lane(job["step"])
    if not _begin(project_id, lane, allow_mutation=allow_mutation):
        return False
    try:
        update_project_status(project_id, "in_progress")
    except Exception:  # noqa: BLE001 - 项目可能刚被删除
        _end(project_id, lane)
        return False

    def worker() -> None:
        ok = False
        try:
            ok = execute_job(job_id)
        except Exception as error:  # noqa: BLE001 - 兜底：任务行不能停在 running
            print(f"[pipeline] 任务 {job_id} 异常：{error}")
            _safe_update_job(
                job_id,
                state="failed",
                progress=0,
                message=f"任务异常：{str(error)[:300]}",
            )
        try:
            project = get_project(project_id)
            if project:
                jobs = list_jobs(project_id)
                others = running_lanes(project_id) - {lane}
                all_done = bool(jobs) and all(item["state"] == "succeeded" for item in jobs)
                has_failed = any(item["state"] == "failed" for item in jobs)
                if all_done:
                    # 生成完成 = 待发布；published 只由人工「发布视频」写入。
                    update_project_status(project_id, "qc_ready")
                elif not others and has_failed:
                    # 并行道里另一条还在跑时，等它结束再判断；这里只处理最后一跳。
                    update_project_status(project_id, "failed")
        except Exception:  # noqa: BLE001 - 状态更新失败不影响任务本身
            pass
        finally:
            _end(project_id, lane)
        if ok:
            try:
                _auto_chain(project_id, job["step"])
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=worker, daemon=True).start()
    return True


def _auto_chain(project_id: str, finished_step: str) -> str | None:
    """「自动连跑」开启时，步骤成功后自动入队工作流下一步。

    只在成功时续跑（失败停下等人工处理）；发布包完成即整链结束，
    发布动作永远由人在发布中心手动触发。
    """
    if finished_step == "publish_pack":
        return None
    project = get_project(project_id)
    if not project:
        return None
    if not workspace.get_project_settings(project_id).get("auto_chain"):
        return None
    workflow = project.get("workflow")
    steps = json.loads(workflow) if isinstance(workflow, str) else list(workflow or [])
    try:
        index = steps.index(finished_step)
    except ValueError:
        return None
    if index + 1 >= len(steps):
        return None
    next_step = steps[index + 1]
    target = next((job for job in list_jobs(project_id) if job["step"] == next_step), None)
    if not target or target["state"] == "running":
        return None
    if start_job(target["id"]):
        return next_step
    return None
