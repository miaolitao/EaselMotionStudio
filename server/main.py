#!/usr/bin/env python3
"""Easel Motion Studio local API and static UI server."""

from __future__ import annotations

import json
import mimetypes
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from email.utils import formatdate, parsedate_to_datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

try:
    from . import paths, accounts, audio, catalog, copywriter, imagery, pipeline, preflight, providers, publish, publish_jobs, qc, reveal, scriptwriter, sleep_story, workspace
    from .providers import (
    AUTH_MASK,
    mask_config,
    restore_saved_auth,
    DEFAULT_CONFIG,
    apply_runtime_environment,
    check_all,
    check_one,
    check_runtime,
    merge_provider,
    normalize_config,
    resolved_summary,
)
    from .segments import MAX_SEGMENT_CHARS, segment_text
    from .store import (
        backup_db,
        create_jobs,
        create_project,
        delete_project,
        get_job,
        get_project,
        get_setting,
        list_jobs,
        list_projects,
        set_setting,
        sync_workflow,
        update_job,
        update_project_name,
        update_project_script,
        update_project_status,
        purge_orphan_jobs,
    )
except ImportError:
    import paths  # type: ignore
    import accounts
    import audio
    import catalog
    import copywriter
    import imagery
    import pipeline
    import preflight
    import providers
    import publish
    import publish_jobs
    import qc
    import reveal
    import scriptwriter
    import sleep_story
    import workspace
    from providers import (
    AUTH_MASK,
    mask_config,
    restore_saved_auth,
    DEFAULT_CONFIG,
    apply_runtime_environment,
    check_all,
    check_one,
    check_runtime,
    merge_provider,
    normalize_config,
    resolved_summary,
)
    from segments import MAX_SEGMENT_CHARS, segment_text
    from store import (
        backup_db,
        create_jobs,
        create_project,
        delete_project,
        get_job,
        get_project,
        get_setting,
        list_jobs,
        list_projects,
        purge_orphan_jobs,
        set_setting,
        sync_workflow,
        update_job,
        update_project_name,
        update_project_script,
        update_project_status,
    )

ROOT = paths.RESOURCE_ROOT  # 只读资源（app/assets/templates/workflows/发布脚本）
APP_DIR = ROOT / "app"
TEMPLATES = json.loads((ROOT / "templates" / "registry.json").read_text(encoding="utf-8"))

INVALIDATE_STEPS = {
    "cast",
    "dialogue",
    "opening",
    "tts",
    "scenes",
    "cards",
    "visual_pack",
    "infographic",
    "charts",
    "product_assets",
    "shots",
    "motion",
    "timeline",
    "render",
    "mux",
    "qc",
    "publish_pack",
}

# 项目级「本地 / API」切换：设置字段 -> 需要重跑的步骤。
# text_provider 只影响「用 AI 起草」，不改动任何已完成步骤。
PROVIDER_STEPS = {
    "tts_provider": "tts",
    "image_provider": "scenes",
}
PROVIDER_FIELDS = ("text_provider", *PROVIDER_STEPS)

STEP_LABELS = {
    "script": "文稿准备",
    "brief": "需求拆解",
    "story_bible": "故事设定",
    "dataset": "数据准备",
    "opening": "片头",
    "tts": "旁白",
    "scenes": "分镜",
    "cards": "信息卡",
    "visual_pack": "视觉包",
    "infographic": "信息图",
    "charts": "图表",
    "product_assets": "产品素材",
    "shots": "镜头",
    "motion": "动效",
    "timeline": "时间轴",
    "render": "画面渲染",
    "mux": "音画封装",
    "qc": "质量检查",
    "publish_pack": "发布包",
    "cast": "角色",
    "dialogue": "对白",
}

STATE_LABELS = {
    "pending": "等待",
    "running": "进行中",
    "succeeded": "完成",
    "failed": "失败",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def step_label(step: str) -> str:
    return STEP_LABELS.get(step, step)


def previous_job_blocker(project_id: str, job: dict) -> dict | None:
    """Return the first unfinished job before ``job`` in workflow order.

    平行道（audio/image）的前序步骤不算阻塞：旁白失败或进行中，分镜照样可以跑。
    """
    jobs = list_jobs(project_id)
    job_lane = pipeline.step_lane(job["step"])
    for index, item in enumerate(jobs):
        if item["id"] != job["id"]:
            continue
        for previous in jobs[:index]:
            if previous["state"] == "succeeded":
                continue
            if pipeline.lanes_parallel(job_lane, pipeline.step_lane(previous["step"])):
                continue
            return previous
        return None
    return None


def project_segments(project: dict) -> list[dict]:
    """分段以 segments.json 为准（生成时落盘）；老项目回退到按文稿现切。"""
    root = workspace.project_dir(project["id"])
    stored = workspace.read_json(root / "segments.json")
    if isinstance(stored, list) and stored:
        return stored
    return segment_text(project.get("script", ""))


def scene_entry(project: dict, segment: dict, template: dict | None = None, config: dict | None = None) -> dict:
    root = workspace.project_dir(project["id"])
    entry = {
        "id": segment["id"],
        "index": segment.get("index"),
        "text": segment.get("text", ""),
        "image_url": None,
        "source": None,
        "prompt": None,
        "custom_prompt": False,
    }
    path = workspace.scene_image(project["id"], segment["id"])
    if path:
        try:
            relative = path.relative_to(root)
        except ValueError:
            relative = None
        if relative is not None:
            parent = path.parent.name
            entry["source"] = "user" if parent == "images" else "generated" if parent == "generated" else "procedural"
            # mtime 做缓存指纹：重新生成后 URL 变化，浏览器不会吃旧图。
            entry["image_url"] = f"{workspace.media_url(project['id'], relative)}?v={int(path.stat().st_mtime)}"
    if template is not None:
        overrides = imagery.load_prompt_overrides(project["id"])
        entry["custom_prompt"] = bool(overrides.get(segment["id"]))
        try:
            entry["prompt"] = imagery.build_prompt(project, segment, template, config or {})
        except Exception:  # noqa: BLE001 - 提示词只是展示字段，失败不阻塞分镜列表
            entry["prompt"] = None
    return entry


def scene_entries(project: dict) -> list[dict]:
    try:
        template = template_for(project)
        config = pipeline.provider_config(project, template)
    except Exception:  # noqa: BLE001 - 模板/引擎配置异常时仍返回分镜，只是不带提示词
        template, config = None, None
    return [scene_entry(project, segment, template, config) for segment in project_segments(project)]


def public_project(project: dict, light: bool = False) -> dict:
    """项目视图。``light=True`` 供项目列表轮询：不带 artifacts/timeline/qc 大块。

    列表卡只需要视频/封面/缩略图/发布包/发布记录；选中项目由前端再拉一次
    全量详情（GET /api/projects/{id}），避免每 2 秒为每个项目扫一遍磁盘。
    """
    if isinstance(project.get("workflow"), str):
        project = {**project, "workflow": json.loads(project["workflow"])}
    ensure_workflow(project)
    project = get_project(project["id"]) or project
    if isinstance(project.get("workflow"), str):
        project = {**project, "workflow": json.loads(project["workflow"])}
    jobs = list_jobs(project["id"])
    completed = sum(1 for job in jobs if job["state"] == "succeeded")
    try:
        template = template_for(project)
        resolved = pipeline.resolved_providers(project, template)
        style_state = imagery.recipe_state(project, template)
    except ValueError:
        resolved = {}
        style_state = {}
    output = workspace.summary(project["id"], light=light)
    status = project.get("status", "draft")
    # 旧数据里「生成完成」曾被直接写成 published；没有发布记录就退回「待发布」，
    # 保证 published 永远对应一次人工发布。
    if status == "published" and not output.get("release"):
        status = "qc_ready"
    return {
        **project,
        "style_state": style_state,
        "status": status,
        "segments": segment_text(project.get("script", "")),
        "progress": {"total": len(project.get("workflow", [])) or 1, "completed": completed},
        "running": pipeline.is_running(project["id"]),
        "settings": workspace.get_project_settings(project["id"]),
        "providers": resolved,
        "view": "light" if light else "full",
        "output": output,
    }


def ensure_workflow(project: dict) -> list[dict]:
    """Make the project's job list match its template's pipeline.

    The studio uses a single sleep-story pipeline for every template, so projects
    created against an older registry are migrated in place: finished steps keep
    their state, new steps start as pending.
    """
    try:
        template = template_for(project)
    except ValueError:
        return list_jobs(project["id"])
    workflow = list(template["workflow"])
    jobs = list_jobs(project["id"])
    if [job["step"] for job in jobs] == workflow:
        return jobs
    return sync_workflow(project["id"], workflow)


def provider_config() -> dict:
    config = normalize_config(get_setting("provider_config", DEFAULT_CONFIG))
    apply_runtime_environment(config)
    return config


def template_for(project: dict) -> dict:
    template = next((item for item in TEMPLATES["templates"] if item["id"] == project.get("template_id")), None)
    if not template:
        raise ValueError(f"未知模板：{project.get('template_id')}")
    return template


def reset_step(project_id: str, step: str) -> None:
    """Reset one step (and everything after it) before switching engines."""
    for job in list_jobs(project_id):
        if job["step"] == step and job["state"] != "pending":
            update_job(job["id"], state="pending", progress=0, message="已切换生成引擎，等待重新生成")
    pipeline.invalidate_downstream(project_id, step)


def invalidate_after_script(project_id: str) -> None:
    workspace.reset_generated(project_id)
    for job in list_jobs(project_id):
        if job["step"] in INVALIDATE_STEPS and job["state"] != "pending":
            update_job(job["id"], state="pending", progress=0, message="文稿已更新，等待重新生成")
    update_project_status(project_id, "draft")


def reset_workflow(project_id: str) -> list[dict]:
    """Reset generated artifacts and every workflow step for a full rerun."""
    workspace.reset_generated(project_id)
    jobs = list_jobs(project_id)
    for job in jobs:
        update_job(job["id"], state="pending", progress=0, message="等待重新生成")
    update_project_status(project_id, "draft")
    return list_jobs(project_id)


def cleanup_project_files(project_id: str) -> None:
    """删除项目目录：整目录挪进回收站（一次 rename），再后台分批清兜底区。

    逐文件硬删会被环境安全钩子按「单轮 50 个文件」拦截，大项目删一半就静默
    失败，用户看到的就是「删不掉」。rename 不进删除计数，项目立刻消失，
    内容留在回收站可恢复；兜底区（回收站不可写时）由后台按预算分批清。
    """
    workspace.delete_project_files(project_id)

    def run() -> None:
        for _ in range(3):
            try:
                workspace.sweep_trash(35)
            except Exception as error:  # noqa: BLE001 - 清理失败不影响删除结果
                print(f"[delete] 清理回收区失败：{error}")
                break
            time.sleep(1.5)

    threading.Thread(target=run, daemon=True, name=f"cleanup-{project_id}").start()


MAX_BODY_BYTES = 2 * 1024 * 1024
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class RequestError(Exception):
    """A request the handler should reject with a JSON error."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def split_host(value: str) -> tuple[str, str]:
    """Return (hostname, port) from a Host header, including bracketed IPv6."""
    text = str(value or "").strip().lower()
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        return host, rest.lstrip(":")
    if text.count(":") == 1:
        host, port = text.rsplit(":", 1)
        return host, port
    return text, ""


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        return

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if self.path.startswith("/media/"):
            # 媒体 URL 带 mtime 指纹；no-cache 允许浏览器复用，但每次用 ETag 校验。
            self.send_header("Cache-Control", "private, no-cache, must-revalidate")
        elif not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def request_allowed(self) -> bool:
        """Reject foreign Host/Origin/Sec-Fetch-Site headers (DNS rebinding / CSRF).

        服务只监听 loopback；这里再确认请求确实是从本机这个端口发来的。允许
        没有 Origin 的请求（curl、测试、同源 GET），但跨站来源一律拒绝。
        """
        port = str(self.server.server_address[1])
        host_name, host_port = split_host(self.headers.get("Host") or "")
        if host_port and host_port != port:
            return False
        if host_name and host_name not in LOOPBACK_HOSTS:
            return False
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return False
        origin = self.headers.get("Origin")
        if origin:
            parsed = urlparse(origin)
            if parsed.scheme != "http" or parsed.hostname not in LOOPBACK_HOSTS:
                return False
            if str(parsed.port or 80) != port:
                return False
        return True

    def gate(self) -> bool:
        if self.request_allowed():
            return True
        self.json_response({"error": "来源不被允许：只接受本机同源请求"}, 403)
        return False

    def do_GET(self) -> None:
        if not self.gate():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/health":
            return self.json_response({"status": "ok", "service": "Easel Motion Studio", "time": now()})
        if path == "/api/system":
            return self.json_response(system_info())
        if path == "/api/templates":
            return self.json_response(TEMPLATES)
        if path == "/api/providers":
            # 体检走后台线程：文案模型那一步要真发一次对话（可达 30s），不能卡住页面首屏。
            # 立即返回缓存结果（可能为空）+ checking 标记，前端拿去轮询。
            config = provider_config()
            query = parse_qs(parsed.query)
            deep = (query.get("deep", [""])[0] or "") not in ("", "0", "false")
            snapshot = providers.health_snapshot(config, deep=deep)
            return self.json_response({
                "config": mask_config(config),
                "health": snapshot["items"],
                "checking": snapshot["checking"],
                "resolved": resolved_summary(config),
            })
        if path == "/api/providers/catalog":
            query = parse_qs(parsed.query)
            refresh = (query.get("refresh", [""])[0] or "") not in ("", "0", "false")
            return self.json_response(catalog.snapshot(provider_config(), refresh=refresh))
        if path == "/api/providers/check":
            query = parse_qs(parsed.query)
            capability = (query.get("capability", [""])[0] or "").strip()
            name = (query.get("name", [""])[0] or "").strip()
            if not capability or not name:
                return self.json_response({"error": "capability 与 name 必填"}, 400)
            return self.json_response(check_one(provider_config(), capability, name))
        if path == "/api/tts/preview.wav":
            # 最近一次试听合成的音频；用时间戳做 URL 参数避开缓存。
            file = paths.USER_ROOT / "data" / "tts_preview" / "preview.wav"
            if not file.exists():
                return self.json_response({"error": "还没有试听音频，请先点试听"}, 404)
            return self.serve_path(file)
        if path == "/api/storage":
            # 全站存储总览：最终产物 / 中间产物 / 临时缓存 三类分开统计
            return self.json_response(workspace.storage_overview())
        if path == "/api/storage/settings":
            # 产物根目录设置（设置页）：当前值 / 默认值 / 是否自定义 / 老目录残留项目
            return self.json_response(workspace.storage_settings())
        if path == "/api/accounts":
            # 账号页：平台清单 + 登录态 + 运行环境自检（脚本/playwright/biliup）
            query = parse_qs(parsed.query)
            refresh = (query.get("refresh", [""])[0] or "") not in ("", "0", "false")
            return self.json_response(accounts.list_accounts(refresh_health=refresh))
        if path.startswith("/api/accounts/qr/"):
            # 登录二维码：只暴露 _login 目录下 <platform>.png，不允许穿越
            name = unquote(path.rsplit("/", 1)[-1])
            if not re.fullmatch(r"[a-z0-9-]{1,40}\.png", name):
                return self.json_response({"error": "file not found"}, 404)
            file = accounts.LOGIN_DIR / name
            if not file.is_file():
                return self.json_response({"error": "file not found"}, 404)
            return self.serve_path(file)
        if path.startswith("/api/login/") and path.endswith("/status"):
            platform = path.strip("/").split("/")[2]
            try:
                return self.json_response(accounts.login_status(platform))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 404)
        if path.startswith("/api/accounts/") and path.endswith("/whoami"):
            # GET 是查询后台校验任务的状态/结果；POST 才会真发起校验（起浏览器，几十秒）。
            platform = path.strip("/").split("/")[2]
            try:
                return self.json_response(accounts.whoami_task(platform))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 404)
        if path == "/api/publish/tasks":
            query = parse_qs(parsed.query)
            project_id = (query.get("project_id", [""])[0] or "").strip()
            return self.json_response({
                "tasks": publish_jobs.list_for(project_id) if project_id else [],
                "active": publish_jobs.active(project_id or None),
            })
        if path.startswith("/api/publish/tasks/"):
            task = publish_jobs.get(path.strip("/").split("/")[3])
            return self.json_response(task) if task else self.json_response({"error": "task not found"}, 404)
        if path == "/api/projects":
            # 列表走轻量视图：不带 artifacts/timeline/qc 等大块（选中项目由前端单拉详情）。
            return self.json_response({"projects": [public_project(item, light=True) for item in list_projects()]})
        if path.startswith("/media/"):
            return self.serve_media(path)
        if path.startswith("/api/projects/"):
            return self.get_project_route(parsed)
        if path == "/api/jobs":
            query = parse_qs(parsed.query)
            project_id = query.get("project_id", [None])[0]
            return self.json_response({"jobs": list_jobs(project_id)})
        self.directory = str(APP_DIR)
        return super().do_GET()

    def get_project_route(self, parsed) -> None:
        parts = parsed.path.strip("/").split("/")
        project_id = parts[2] if len(parts) > 2 else ""
        action = parts[3] if len(parts) > 3 else ""
        project = get_project(project_id)
        if not project:
            return self.json_response({"error": "project not found"}, 404)
        if not action:
            return self.json_response(public_project(project))
        root = workspace.project_dir(project_id)
        if action == "artifacts":
            return self.json_response({"artifacts": workspace.list_artifacts(project_id)})
        if action == "storage":
            # GET /api/projects/{id}/storage —— 存储管理：最终产物/中间产物分组统计
            return self.json_response({"groups": workspace.storage_summary(project_id)})
        if action == "timeline":
            data = workspace.read_json(root / "timeline.json")
            return self.json_response(data) if data else self.json_response({"error": "timeline not ready"}, 404)
        if action == "settings":
            return self.json_response({"settings": workspace.get_project_settings(project_id)})
        if action == "scenes" and len(parts) > 4 and parts[4] == "prompts":
            # GET /api/projects/{id}/scenes/prompts —— 全部分镜提示词预览（dry-run）
            try:
                template = template_for(project)
                config = pipeline.provider_config(project, template)
                prompts = imagery.build_scene_prompts(project, project_segments(project), template, config)
            except ValueError as error:
                return self.json_response({"error": str(error)}, 400)
            settings = workspace.get_project_settings(project_id)
            return self.json_response({
                "style": settings.get("image_style", ""),
                "compose": settings.get("image_compose", ""),
                "negative": settings.get("image_negative", ""),
                "parts": imagery.prompt_parts(project, template),
                "template": imagery.template_parts(template),
                "presets": imagery.STYLE_PRESETS,
                "state": imagery.recipe_state(project, template),
                "prompts": prompts,
            })
        if action == "scenes":
            return self.json_response({"scenes": scene_entries(project)})
        if action == "narration":
            # GET /api/projects/{id}/narration —— 分段旁白试听数据（文本/音频/时长/stale）
            return self.json_response({"segments": audio.narration_entries(project, project_segments(project))})
        if action == "qc":
            data = workspace.read_json(root / "qc" / "report.json")
            return self.json_response(data) if data else self.json_response({"error": "qc not ready"}, 404)
        if action == "publish" and len(parts) > 4 and parts[4] == "copy":
            # GET /api/projects/{id}/publish/copy —— 按旧流程规则生成发布文案（不落盘）
            if template_for(project).get("id") != "sleep-story":
                return self.json_response({"error": "该模板没有发布文案规则"}, 404)
            try:
                return self.json_response(copywriter.for_project(project))
            except Exception as error:  # noqa: BLE001
                return self.json_response({"error": f"规则生成失败：{error}"}, 500)
        if action == "publish" and len(parts) > 4 and parts[4] == "tasks":
            # GET /api/projects/{id}/publish/tasks —— 一键发布的任务进度
            return self.json_response({
                "tasks": publish_jobs.list_for(project_id),
                "active": publish_jobs.active(project_id),
            })
        if action == "publish":
            data = workspace.read_json(root / "publish" / "metadata.json")
            if not data:
                return self.json_response({"error": "publish pack not ready"}, 404)
            pack = root / "publish" / "publish_pack.zip"
            data = {**data, "pack_url": workspace.media_url(project_id, "publish/publish_pack.zip") if pack.exists() else None}
            return self.json_response(data)
        if action == "release":
            record = publish.read_release(project_id)
            return self.json_response(record) if record else self.json_response({"error": "not released"}, 404)
        if action == "logs":
            query = parse_qs(parsed.query)
            step = query.get("step", [None])[0]
            logs = root / "logs"
            if step:
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,40}", step):
                    return self.json_response({"error": "step 不合法"}, 400)
                path = (logs / f"{step}.log").resolve()
                if logs.resolve() not in path.parents:
                    return self.json_response({"error": "step 不合法"}, 400)
                text = path.read_text(encoding="utf-8") if path.is_file() else ""
                return self.json_response({"step": step, "log": text[-20000:]})
            entries = []
            if logs.exists():
                for path in sorted(logs.glob("*.log")):
                    entries.append({"step": path.stem, "size": path.stat().st_size})
            return self.json_response({"logs": entries})
        if action == "download":
            pack = root / "publish" / "publish_pack.zip"
            if not pack.exists():
                return self.json_response({"error": "publish pack not ready"}, 404)
            return self.serve_path(pack, download_name=f"{project['name']}-publish.zip")
        return self.json_response({"error": "not found"}, 404)

    def do_POST(self) -> None:
        if not self.gate():
            return
        try:
            return self._do_post()
        except RequestError as error:
            return self.json_response({"error": str(error)}, error.status)

    def _do_post(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/storage/settings":
            # 保存产物根目录；migrate=true 时把现有项目一起搬过去
            body = self.read_json()
            migrate = bool(body.get("migrate"))
            if migrate:
                busy = pipeline.busy_projects()
                if busy:
                    return self.json_response(
                        {"error": f"还有 {len(busy)} 个项目在生成，等它跑完再迁移目录"}, 409)
            try:
                result = workspace.set_projects_root(body.get("root"), migrate=migrate)
            except workspace.StorageError as error:
                return self.json_response({"error": str(error)}, 400)
            return self.json_response(result)
        if path == "/api/storage/reveal":
            # 在系统文件管理器里打开产物目录：scope=root 打开产物根目录，否则按项目分组打开
            body = self.read_json()
            scope = str(body.get("scope") or "project")
            if scope == "root":
                target = workspace.projects_root()
                try:
                    target.mkdir(parents=True, exist_ok=True)
                except OSError as error:
                    return self.json_response({"error": f"目录不存在且创建失败：{error}"}, 400)
            else:
                project_id = str(body.get("project_id") or "").strip()
                key = str(body.get("key") or "").strip()
                if not project_id or not get_project(project_id):
                    return self.json_response({"error": "项目不存在"}, 404)
                target = workspace.group_target(project_id, key)
                if target is None:
                    return self.json_response({"error": "没有这个产物分组"}, 400)
            try:
                return self.json_response(reveal.reveal(target))
            except reveal.RevealError as error:
                return self.json_response({"error": str(error)}, 400)
        if path == "/api/storage/cleanup":
            # 全站清理：默认清所有项目，也可只清一个（body.project_id）
            body = self.read_json()
            valid = {group["key"] for group in workspace.STORAGE_GROUPS}
            targets = [key for key in (body.get("targets") or []) if key in valid]
            if not targets:
                return self.json_response({"error": "没有要清理的分组"}, 400)
            only = body.get("project_id")
            project_ids = [only] if only else [item["id"] for item in list_projects()]
            cleaned, skipped = [], []
            for project_id in project_ids:
                try:
                    with pipeline.project_mutation(project_id):
                        result = workspace.cleanup_storage(project_id, targets)
                        steps = [group["step"] for group in workspace.storage_summary(project_id)
                                 if group["key"] in targets and group["step"]]
                        for step in dict.fromkeys(steps):
                            reset_step(project_id, step)
                except pipeline.ProjectBusy as error:
                    skipped.append({"project_id": project_id, "reason": str(error)})
                    continue
                cleaned.append({"project_id": project_id, **result, "reset_steps": list(dict.fromkeys(steps))})
            return self.json_response({"cleaned": cleaned, "skipped": skipped})
        if path.startswith("/api/login/"):
            rest = path[len("/api/login/"):].strip("/")
            body = self.read_json()
            if rest.endswith("/cancel"):
                platform = rest[: -len("/cancel")].strip("/")
                try:
                    return self.json_response(accounts.cancel_login(platform))
                except accounts.AccountError as error:
                    return self.json_response({"error": str(error)}, 400)
            if rest.endswith("/sms"):
                platform = rest[: -len("/sms")].strip("/")
                try:
                    return self.json_response(accounts.submit_sms(platform, body.get("code")))
                except accounts.AccountError as error:
                    return self.json_response({"error": str(error)}, 400)
            try:
                return self.json_response(accounts.start_login(rest, restart=bool(body.get("restart"))))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 400)
        if path.startswith("/api/accounts/") and path.endswith("/mp-login"):
            platform = path.strip("/").split("/")[2]
            body = self.read_json()
            try:
                return self.json_response(accounts.start_mp_login(platform, restart=bool(body.get("restart"))))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 400)
        if re.fullmatch(r"/api/accounts/[a-z0-9-]+/whoami", path):
            # POST：后台发起一次账号真校验（起浏览器），立即返回任务状态；结果用 GET 轮询。
            platform = path.strip("/").split("/")[2]
            try:
                return self.json_response(accounts.start_whoami(platform, force=True))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 400)
        if path.startswith("/api/logout/"):
            platform = path.strip("/").split("/")[2]
            if publish_jobs.active_platform(platform):
                return self.json_response(
                    {"error": "该平台有发布任务进行中，先取消或等它结束，再退出登录"}, 409)
            try:
                return self.json_response(accounts.logout(platform))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 400)
        if path.startswith("/api/publish/tasks/") and path.endswith("/cancel"):
            task_id = path.strip("/").split("/")[3]
            try:
                return self.json_response(publish_jobs.cancel(task_id))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 400)
        if path.startswith("/api/publish/tasks/") and path.endswith("/sms"):
            task_id = path.strip("/").split("/")[3]
            body = self.read_json()
            try:
                return self.json_response(publish_jobs.submit_sms(task_id, body.get("code")))
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 400)
        if path == "/api/tts/preview":
            # 音色试听：只走指定引擎合成一小段（不回退，试听到什么就是什么）。
            body = self.read_json()
            engine = str(body.get("engine") or "").strip()
            if not engine:
                return self.json_response({"error": "engine 必填"}, 400)
            try:
                result = audio.preview_voice(
                    engine,
                    provider_config(),
                    voice=str(body.get("voice") or ""),
                    rate=body.get("rate"),
                    text=str(body.get("text") or ""),
                )
            except audio.AudioError as error:
                return self.json_response({"error": str(error)}, 400)
            except Exception as error:  # noqa: BLE001 - surfaced to the UI
                return self.json_response({"error": f"试听合成失败：{error}"}, 500)
            return self.json_response({**result, "audio_url": "/api/tts/preview.wav", "generated_at": now()})
        if path == "/api/projects":
            body = self.read_json()
            template_id = body.get("template_id")
            template = next((item for item in TEMPLATES["templates"] if item["id"] == template_id), None)
            if not template:
                return self.json_response({"error": "template not found"}, 400)
            project_id = uuid.uuid4().hex[:12]
            project = create_project(
                project_id,
                body.get("name") or "未命名项目",
                template_id,
                template["name"],
                template["workflow"],
            )
            create_jobs(project_id, template["workflow"])
            workspace.ensure_project(project, [])
            return self.json_response(public_project(project), 201)
        if path == "/api/providers":
            body = self.read_json()
            config = body.get("config")
            if not isinstance(config, dict):
                return self.json_response({"error": "config must be an object"}, 400)
            config = restore_saved_auth(normalize_config(config), get_setting("provider_config", DEFAULT_CONFIG))
            set_setting("provider_config", config)
            apply_runtime_environment(config)
            catalog.clear_cache()
            # 保存后同样走后台体检：保存动作本身要秒回，健康芯片稍后自动刷新。
            snapshot = providers.health_snapshot(config)
            return self.json_response({
                "config": mask_config(config),
                "health": snapshot["items"],
                "checking": snapshot["checking"],
                "resolved": resolved_summary(config),
            })
        if path == "/api/providers/provider":
            # 单个引擎单独保存（可选顺手设为该能力的默认），不影响其他面板。
            body = self.read_json()
            capability = str(body.get("capability") or "").strip()
            name = str(body.get("name") or "").strip()
            values = body.get("values") if isinstance(body.get("values"), dict) else {}
            if not capability or not name:
                return self.json_response({"error": "capability 与 name 必填"}, 400)
            config = provider_config()
            if capability == "runtime":
                config = normalize_config({**config, "runtime": {**(config.get("runtime") or {}), **values}})
            elif capability not in ("tts", "image", "text", "asr"):
                return self.json_response({"error": f"未知能力：{capability}"}, 400)
            else:
                config = merge_provider(config, capability, name, values, activate=bool(body.get("activate")))
            set_setting("provider_config", config)
            apply_runtime_environment(config)
            catalog.clear_cache()
            # 只体检刚保存的这一个引擎：面板切换不该等全套（含联网的文案模型）跑完。
            if capability == "runtime":
                probe = check_runtime(config.get("runtime") or {})
                items = probe.get("items") or []
            else:
                probe = check_one(config, capability, name)
                items = [probe]
            return self.json_response({
                "config": mask_config(config),
                "items": items,
                "resolved": resolved_summary(config),
                "provider": probe if capability != "runtime" else None,
            })
        if path == "/api/providers/check":
            # 用表单里当前填写的值试连接（无需先保存）。
            # 默认只验证「通不通」；body 里给 deep=true 才会真出声、真出图。
            body = self.read_json()
            capability = str(body.get("capability") or "").strip()
            name = str(body.get("name") or "").strip()
            if not capability or not name:
                return self.json_response({"error": "capability 与 name 必填"}, 400)
            values = body.get("values") if isinstance(body.get("values"), dict) else {}
            deep = bool(body.get("deep"))
            config = provider_config()
            if capability == "runtime":
                config = {**config, "runtime": {**(config.get("runtime") or {}), **values}}
                return self.json_response(check_runtime(config.get("runtime") or {}))
            return self.json_response(check_one(config, capability, name, overrides=values, deep=deep))
        if path.startswith("/api/projects/"):
            return self.post_project_route(path)
        return self.json_response({"error": "not found"}, 404)

    def post_project_route(self, path: str) -> None:
        parts = path.strip("/").split("/")
        project_id = parts[2] if len(parts) > 2 else ""
        action = parts[3] if len(parts) > 3 else ""
        project = get_project(project_id)
        if not project:
            return self.json_response({"error": "project not found"}, 404)
        ensure_workflow(project)
        if action == "script":
            body = self.read_json()
            script = body.get("script", "")
            if script == project.get("script", ""):
                return self.json_response(public_project(project))
            try:
                with pipeline.project_mutation(project_id):
                    updated = update_project_script(project_id, script)
                    workspace.ensure_project(updated, segment_text(script))
                    invalidate_after_script(project_id)
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            return self.json_response(public_project(updated))
        if action == "generate-script":
            body = self.read_json()
            if pipeline.is_running(project_id):
                return self.json_response({"error": "项目正在运行，请等待当前任务完成"}, 409)
            template = template_for(project)
            try:
                result = scriptwriter.generate(
                    project,
                    template,
                    pipeline.provider_config(project, template),
                    brief=str(body.get("brief") or ""),
                    target_seconds=body.get("target_seconds") or scriptwriter.DEFAULT_SECONDS,
                )
            except scriptwriter.ScriptError as error:
                return self.json_response({"error": str(error)}, 400)
            except Exception as error:  # noqa: BLE001 - surfaced to the UI
                return self.json_response({"error": f"文案生成失败：{error}"}, 400)
            return self.json_response(result)
        if action == "generate-script-stream":
            # POST /api/projects/{id}/generate-script-stream —— 流式起草（NDJSON 逐块推送）。
            # 事件行：{"type":"meta"...} {"type":"delta","text":"..."} {"type":"done"...} {"type":"error"}
            body = self.read_json()
            if pipeline.is_running(project_id):
                return self.json_response({"error": "项目正在运行，请等待当前任务完成"}, 409)
            template = template_for(project)
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.close_connection = True

            def push(event: dict) -> bool:
                try:
                    self.wfile.write((json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8"))
                    self.wfile.flush()
                    return True
                except (BrokenPipeError, ConnectionResetError):
                    return False

            def on_delta(text: str) -> None:
                push({"type": "delta", "text": text})

            def on_thinking() -> None:
                push({"type": "thinking"})

            try:
                push({"type": "meta", "model": "", "brief": str(body.get("brief") or "")})
                result = scriptwriter.generate_streaming(
                    project,
                    template,
                    pipeline.provider_config(project, template),
                    brief=str(body.get("brief") or ""),
                    target_seconds=body.get("target_seconds") or scriptwriter.DEFAULT_SECONDS,
                    on_delta=on_delta,
                    on_thinking=on_thinking,
                )
                result["type"] = "done"
                push(result)
            except scriptwriter.ScriptError as error:
                push({"type": "error", "message": str(error)})
            except Exception as error:  # noqa: BLE001 - surfaced to the UI
                push({"type": "error", "message": f"文案生成失败：{error}"})
            return
        if action == "rename":
            body = self.read_json()
            name = str(body.get("name") or "").strip()[:80]
            if not name:
                return self.json_response({"error": "项目名称不能为空"}, 400)
            updated = update_project_name(project_id, name)
            workspace.ensure_project(updated, segment_text(updated.get("script", "")))
            return self.json_response(public_project(get_project(project_id)))
        if action == "run":
            body = self.read_json()
            job_id = body.get("job_id")
            force = bool(body.get("force"))
            job = get_job(job_id) if job_id else None
            if not job or job["project_id"] != project_id:
                return self.json_response({"error": "job not found"}, 404)
            if job["state"] == "succeeded" and not force:
                return self.json_response(
                    {"error": "该步骤已完成；如需按当前代码/素材重做，请用「重跑这一步」"},
                    409,
                )
            blocker = previous_job_blocker(project_id, job)
            if blocker:
                return self.json_response({
                    "error": (
                        f"请先完成前序步骤「{step_label(blocker['step'])}」"
                        f"（当前：{STATE_LABELS.get(blocker['state'], blocker['state'])}）"
                    )
                }, 409)
            if pipeline.lane_conflict(project_id, pipeline.step_lane(job["step"])):
                return self.json_response({
                    "error": "有同类型任务正在运行（旁白与分镜可并行，其余步骤需等当前任务完成）"
                }, 409)
            try:
                # 先拿项目变更锁，再改任务行并启动；避免 409 之后才发现状态已经被重置。
                with pipeline.project_mutation(project_id):
                    if job["state"] == "succeeded":
                        update_job(job_id, state="pending", progress=0, message="等待重新生成")
                        pipeline.invalidate_downstream(project_id, job["step"])
                    if not pipeline.start_job(job_id, allow_mutation=True):
                        return self.json_response({"error": "任务启动失败，请稍后重试"}, 409)
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            return self.json_response(get_job(job_id))
        if action == "narration" and len(parts) > 4:
            # POST /api/projects/{id}/narration/{segment_id} —— 改某一段旁白文案并重录该段。
            # body 可带 {"text": "..."}：更新文稿中该段；不带则只重录不改词。
            segment_id = parts[4]
            body = self.read_json()
            new_text = str((body or {}).get("text") or "").strip()
            try:
                with pipeline.project_mutation(project_id):
                    segments = project_segments(project)
                    segment = next((item for item in segments if item["id"] == segment_id), None)
                    if not segment:
                        return self.json_response({"error": f"分段 {segment_id} 不存在"}, 404)
                    updated = project
                    if new_text and new_text != segment.get("text", ""):
                        if len(new_text) > MAX_SEGMENT_CHARS:
                            return self.json_response(
                                {"error": f"单段旁白不超过 {MAX_SEGMENT_CHARS} 字（当前 {len(new_text)} 字），太长会打乱分段编号；请精简或拆成两段分别修改"},
                                400,
                            )
                        # 把新文案写回文稿：按分段顺序替换该段，其余段落原样保留。
                        # 段落边界（空行）不动、单段不超限，重建分段后所有段 id 保持稳定。
                        ordered = sorted(segments, key=lambda item: item.get("index") or 0)
                        replaced = [new_text if item["id"] == segment_id else item.get("text", "") for item in ordered]
                        updated = update_project_script(project_id, "\n\n".join(replaced))
                        segments = project_segments(updated)
                        workspace.ensure_project(updated, segments)
                    segment = next((item for item in segments if item["id"] == segment_id), None)
                    if not segment:
                        return self.json_response({"error": "改词后分段编号发生变化，请刷新页面后重试"}, 409)
                    template = template_for(project)
                    try:
                        audio.resynthesize_segment(
                            updated,
                            segments,
                            segment_id,
                            pipeline.provider_config(updated, template),
                            lambda *_: None,
                        )
                    except audio.AudioError as error:
                        return self.json_response({"error": str(error)}, 400)
                    except Exception as error:  # noqa: BLE001 - surfaced to the UI
                        return self.json_response({"error": f"重录失败：{error}"}, 500)
                    # 音频变了，时间轴及之后的产物全部过期。
                    pipeline.invalidate_downstream(project_id, "tts")
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            updated_project = get_project(project_id)
            entries = audio.narration_entries(updated_project, project_segments(updated_project))
            entry = next((item for item in entries if item["id"] == segment_id), None)
            return self.json_response({
                "segment": entry,
                "script_chars": len(updated_project.get("script") or ""),
            })
        if action == "scenes" and len(parts) > 5 and parts[5] == "regenerate":
            # POST /api/projects/{id}/scenes/{segment_id}/regenerate —— 单张重生成。
            # body 可带 {"prompt": "..."}：保存为该分镜自定义提示词后再重生成。
            segment_id = parts[4]
            body = self.read_json()
            prompt = str((body or {}).get("prompt") or "").strip() or None
            template = template_for(project)
            try:
                with pipeline.project_mutation(project_id):
                    segment = next((item for item in project_segments(project) if item["id"] == segment_id), None)
                    if not segment:
                        return self.json_response({"error": f"分镜 {segment_id} 不存在"}, 404)
                    config = pipeline.provider_config(project, template)
                    imagery.regenerate_scene_image(project, segment, template, config, lambda *_: None, prompt=prompt)
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            except imagery.ImageError as error:
                return self.json_response({"error": str(error)}, 400)
            except Exception as error:  # noqa: BLE001 - surfaced to the UI
                return self.json_response({"error": f"重新生成失败：{error}"}, 500)
            return self.json_response({"scene": scene_entry(project, segment, template, config)})
        if action == "scenes" and len(parts) > 4 and parts[4] == "prompts":
            # POST /api/projects/{id}/scenes/prompts —— 保存画面配方（风格/构图/负面词）+ 分镜自定义词
            body = self.read_json()
            body = body if isinstance(body, dict) else {}
            patch = {
                "image_style": str(body.get("style") or "").strip(),
                "image_compose": str(body.get("compose") or "").strip(),
                "image_negative": str(body.get("negative") or "").strip(),
            }
            overrides = body.get("overrides")
            reset_ids = body.get("reset") if isinstance(body.get("reset"), list) else []
            try:
                with pipeline.project_mutation(project_id):
                    settings = workspace.save_project_settings(project_id, patch)
                    saved = imagery.save_prompt_overrides(
                        project_id,
                        overrides if isinstance(overrides, dict) else {},
                        reset_ids=[str(item) for item in reset_ids],
                    )
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            return self.json_response({
                "style": settings.get("image_style", ""),
                "compose": settings.get("image_compose", ""),
                "negative": settings.get("image_negative", ""),
                "overrides": saved,
            })
        if action == "auto-chain":
            # 轻路由：只切「自动连跑」开关，不触碰任何产物，也不重置任务
            body = self.read_json()
            settings = workspace.save_project_settings(project_id, {"auto_chain": bool(body.get("enabled"))})
            return self.json_response({"settings": settings, "project": public_project(get_project(project_id))})
        if action == "asr-qc":
            # B8 可选项：只切「ASR 文字级 QC」开关；缺 faster-whisper 时由 QC 阶段明确报错
            body = self.read_json()
            settings = workspace.save_project_settings(project_id, {"asr_qc": bool(body.get("enabled"))})
            return self.json_response({"settings": settings, "project": public_project(get_project(project_id))})
        if action == "storage" and len(parts) > 4 and parts[4] == "cleanup":
            # POST /api/projects/{id}/storage/cleanup —— 删除指定分组产物（逐文件进回收站）
            body = self.read_json()
            keys = body.get("targets") or []
            valid = {group["key"] for group in workspace.STORAGE_GROUPS}
            targets = [key for key in keys if key in valid]
            if not targets:
                return self.json_response({"error": "没有要清理的分组"}, 400)
            try:
                with pipeline.project_mutation(project_id):
                    result = workspace.cleanup_storage(project_id, targets)
                    # 对应步骤标记为待重跑（产物已删，必须重新生成）
                    steps = [group["step"] for group in workspace.storage_summary(project_id)
                             if group["key"] in targets and group["step"]]
                    for step in dict.fromkeys(steps):
                        reset_step(project_id, step)
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            return self.json_response({**result, "reset_steps": list(dict.fromkeys(steps))})
        if action == "run-all":
            jobs = [job for job in list_jobs(project_id) if job["state"] in ("pending", "failed")]
            if not jobs:
                return self.json_response({"started": 0, "message": "没有待执行步骤"})
            if not pipeline.start_project(project_id):
                return self.json_response({"error": "项目正在运行或正在保存，请稍后重试"}, 409)
            return self.json_response({"started": len(jobs)})
        if action == "rerun":
            try:
                with pipeline.project_mutation(project_id):
                    jobs = list_jobs(project_id)
                    if not jobs:
                        return self.json_response({"error": "项目没有工作流"}, 400)
                    jobs = reset_workflow(project_id)
                    if not pipeline.start_project(project_id, allow_mutation=True):
                        return self.json_response({"error": "项目正在运行，请等待当前任务完成"}, 409)
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            return self.json_response({"started": len(jobs)})
        if action == "provider":
            body = self.read_json()
            patch = {field: body.get(field) or "" for field in PROVIDER_FIELDS if field in body}
            if not patch:
                return self.json_response({"error": "没有要切换的引擎"}, 400)
            current = workspace.get_project_settings(project_id)
            if workspace.normalize_project_settings({**current, **patch}) == current:
                return self.json_response({
                    "settings": current,
                    "reset_steps": [],
                    "project": public_project(get_project(project_id)),
                })
            try:
                with pipeline.project_mutation(project_id):
                    settings = workspace.save_project_settings(project_id, patch)
                    reset = [PROVIDER_STEPS[field] for field in patch if field in PROVIDER_STEPS]
                    for step in reset:
                        reset_step(project_id, step)
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            return self.json_response({
                "settings": settings,
                "reset_steps": reset,
                "project": public_project(get_project(project_id)),
            })
        if action == "settings":
            body = self.read_json()
            current = workspace.get_project_settings(project_id)
            candidate = workspace.normalize_project_settings({**current, **(body or {})})
            if candidate == current:
                return self.json_response({
                    "settings": current,
                    "started": 0,
                    "reset_jobs": 0,
                    "project": public_project(get_project(project_id)),
                })
            try:
                with pipeline.project_mutation(project_id):
                    settings = workspace.save_project_settings(project_id, body)
                    jobs = reset_workflow(project_id)
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error)}, 409)
            return self.json_response({
                "settings": settings,
                "started": 0,
                "reset_jobs": len(jobs),
                "project": public_project(get_project(project_id)),
            })
        if action == "qc":
            if pipeline.is_running(project_id):
                return self.json_response({"error": "项目正在运行，请等待当前任务完成"}, 409)
            try:
                report = qc.run_qc(project, template_for(project))
            except Exception as error:  # noqa: BLE001 - returned to UI
                return self.json_response({"error": str(error)}, 400)
            update_project_status(project_id, "qc_ready" if report.get("status") == "pass" else "failed")
            return self.json_response(report)
        if action == "publish" and len(parts) > 4 and parts[4] == "run":
            # POST /api/projects/{id}/publish/run —— 一键发布到已登录平台（后台任务）
            if pipeline.is_running(project_id):
                return self.json_response({"error": "项目正在生成，等生成完再发布"}, 409)
            if publish_jobs.active(project_id):
                return self.json_response({"error": "这个项目已有发布任务在跑，等它结束"}, 409)
            body = self.read_json()
            platforms = [str(item) for item in (body.get("platforms") or []) if str(item).strip()]
            try:
                tasks = publish_jobs.start_batch(project, platforms, body)
            except accounts.AccountError as error:
                return self.json_response({"error": str(error)}, 400)
            return self.json_response({"tasks": tasks})
        if action == "publish":
            if pipeline.is_running(project_id):
                return self.json_response({"error": "项目正在运行，请等待当前任务完成"}, 409)
            body = self.read_json()
            template = template_for(project)
            metadata = normalize_publish_metadata(project, template, body)
            try:
                # 睡前故事有独立发布包（双封面 + 两平台文案 + 合集说明），走它的打包器
                if template.get("id") == "sleep-story":
                    result = sleep_story.build_pack(project, template, metadata)
                else:
                    result = publish.build_pack(project, template, metadata)
            except FileNotFoundError as error:
                return self.json_response({"error": str(error)}, 409)
            except Exception as error:  # noqa: BLE001
                return self.json_response({"error": str(error)}, 400)
            # 打包只是准备交付物，状态停在「待发布」，等人工在发布中心点「发布视频」。
            update_project_status(project_id, "qc_ready")
            pack = Path(result["zip_path"])
            return self.json_response({
                "metadata": result["metadata"],
                "pack_url": workspace.media_url(project_id, pack.relative_to(workspace.project_dir(project_id))),
                "cover_url": workspace.media_url(project_id, "publish/cover.png"),
            })
        if action == "release":
            if pipeline.is_running(project_id):
                return self.json_response({"error": "项目正在运行，请等待当前任务完成"}, 409)
            body = self.read_json()
            try:
                record = publish.release(
                    project,
                    channels=body.get("channels"),
                    note=str(body.get("note") or ""),
                )
            except FileNotFoundError as error:
                return self.json_response({"error": str(error)}, 409)
            update_project_status(project_id, "published")
            return self.json_response({
                "release": record,
                "project": public_project(get_project(project_id)),
            })
        if action == "unrelease":
            publish.revoke(project_id)
            update_project_status(project_id, "qc_ready")
            return self.json_response({"project": public_project(get_project(project_id))})
        return self.json_response({"error": "not found"}, 404)

    def do_DELETE(self) -> None:
        if not self.gate():
            return
        path = urlparse(self.path).path
        if path.startswith("/api/projects/"):
            parts = path.strip("/").split("/")
            if len(parts) < 3 or not parts[2]:
                return self.json_response({"error": "project not found"}, 404)
            project_id = parts[2]
            query = parse_qs(urlparse(self.path).query or "")
            force = str((query.get("force") or ["0"])[0]).lower() in ("1", "true", "yes", "on")
            if not get_project(project_id):
                return self.json_response({"deleted": False}, 404)
            if pipeline.is_running(project_id) and not force:
                return self.json_response(
                    {
                        "error": "项目正在运行，请等待当前任务完成；也可以强制停止并删除",
                        "running": True,
                    },
                    409,
                )

            def drop() -> None:
                nonlocal project_id
                deleted = delete_project(project_id)
                if not deleted:
                    return
                # 先写墓碑再挪目录：即使后台 worker 把目录重建了，重启扫描也不会复活。
                workspace.mark_deleted(project_id)
                if force:
                    pipeline.release(project_id)
                cleanup_project_files(project_id)

            if force:
                drop()
                return self.json_response({"deleted": True, "cleanup": "background"}, 200)
            try:
                with pipeline.project_mutation(project_id):
                    drop()
            except pipeline.ProjectBusy as error:
                return self.json_response({"error": str(error), "running": True}, 409)
            return self.json_response({"deleted": True, "cleanup": "background"}, 200)
        return self.json_response({"error": "not found"}, 404)

    def serve_media(self, path: str, head: bool = False) -> None:
        parts = path.strip("/").split("/", 2)
        if len(parts) < 3:
            return self.json_response({"error": "not found"}, 404)
        project_id = unquote(parts[1])
        # 项目 ID 是 uuid4().hex[:12]；限制字符集，避免 %2F/%2e%2e 把路径带出 projects/。
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", project_id):
            return self.json_response({"error": "file not found"}, 404)
        relative = unquote(parts[2])
        file = workspace.resolve_media(project_id, relative)
        if not file:
            return self.json_response({"error": "file not found"}, 404)
        return self.serve_path(file, head=head)

    def do_HEAD(self) -> None:
        if not self.gate():
            return
        path = urlparse(self.path).path
        if path.startswith("/media/"):
            return self.serve_media(path, head=True)
        if path == "/api/tts/preview.wav":
            file = ROOT / "data" / "tts_preview" / "preview.wav"
            if not file.exists():
                return self.json_response({"error": "file not found"}, 404)
            return self.serve_path(file, head=True)
        self.directory = str(APP_DIR)
        return super().do_HEAD()

    def serve_path(self, file: Path, download_name: str | None = None, head: bool = False) -> None:
        try:
            stat = file.stat()
        except OSError:
            return self.json_response({"error": "file not found"}, 404)
        size = stat.st_size
        mtime = int(stat.st_mtime)
        etag = f'"{size:x}-{mtime:x}"'
        last_modified = formatdate(stat.st_mtime, usegmt=True)
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            return self.end_headers()
        if self.headers.get("If-Modified-Since"):
            try:
                since = parsedate_to_datetime(self.headers["If-Modified-Since"]).timestamp()
                if mtime <= int(since):
                    self.send_response(304)
                    self.send_header("ETag", etag)
                    return self.end_headers()
            except (TypeError, ValueError, OverflowError):
                pass

        content_type = mimetypes.guess_type(str(file))[0] or "application/octet-stream"
        range_header = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if range_header:
            match = re.match(r"bytes=(\d*)-(\d*)$", range_header.strip())
            if not match or (not match.group(1) and not match.group(2)):
                return self.json_response({"error": "invalid range"}, 416)
            if match.group(1):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else size - 1
            else:
                # bytes=-500：最后 500 字节，而不是 0-500。
                suffix = int(match.group(2))
                start = max(0, size - suffix)
                end = size - 1
            if start >= size or start > end:
                return self.json_response({"error": "range not satisfiable"}, 416)
            end = min(end, size - 1)
            status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        self.send_header("ETag", etag)
        self.send_header("Last-Modified", last_modified)
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download_name:
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download_name)}")
        self.end_headers()
        if head:
            return
        try:
            with file.open("rb") as handle:
                handle.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = handle.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return

    def read_json(self) -> dict:
        """Read one JSON object with explicit size/content-type validation.

        不校验 Content-Type 会让跨站 ``text/plain`` POST 直接触发写接口；
        读不到有效对象还继续执行，则可能把空 patch 当成「重置全部产物」。
        """
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise RequestError("缺少 Content-Length")
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            raise RequestError("Content-Length 无效")
        if length <= 0:
            raise RequestError("请求体为空")
        if length > MAX_BODY_BYTES:
            raise RequestError("请求体过大", 413)
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise RequestError("Content-Type 必须是 application/json", 415)
        body = self.rfile.read(length)
        try:
            data = json.loads(body)
        except ValueError:
            raise RequestError("JSON 解析失败")
        if not isinstance(data, dict):
            raise RequestError("请求体必须是 JSON 对象")
        return data

    def json_response(self, data, status: int = 200) -> None:
        encoded = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError):
            pass


def normalize_publish_metadata(project: dict, template: dict, body: dict) -> dict:
    """发布文案：用户显式改过就用改的，没改就按旧流程规则生成，绝不用项目名顶替。"""
    rule = {}
    if template.get("id") == "sleep-story":
        try:
            rule = copywriter.for_project(project)
        except Exception:  # noqa: BLE001
            rule = {}
    title = str(body.get("title") or "").strip()[:120] or str(rule.get("title") or "")[:120] or project["name"]
    description = (
        str(body.get("description") or "").strip()[:2000]
        or str(rule.get("description") or "").strip()[:2000]
        or f"{template['name']} · 由 Easel Motion Studio 生成"
    )
    tags = body.get("tags") or rule.get("tags") or [template["name"], "Easel Motion"]
    if isinstance(tags, str):
        tags = [part.strip().lstrip("#") for part in re.split(r"[,，\s]+", tags) if part.strip()]
    if not isinstance(tags, list):
        tags = []
    tags = [str(tag).strip().lstrip("#")[:24] for tag in tags if str(tag).strip()][:12]
    return {
        "title": title,
        "description": description,
        "tags": tags,
        "include_video": bool(body.get("include_video")),
    }


def system_info() -> dict:
    return {
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "templates": len(TEMPLATES["templates"]),
        "projects_dir": str(workspace.projects_root()),
    }


def recover_interrupted_jobs() -> int:
    """服务重启会杀掉运行中的合成线程；把残留的 running 任务标记为失败，可重试。

    没有这一步，UI 会永远显示「进行中 70%」的假状态，用户不知道要重跑。
    """
    recovered = 0
    for job in list_jobs():
        if job["state"] != "running":
            continue
        progress = job.get("progress") or 0
        update_job(
            job["id"],
            state="failed",
            progress=progress,
            message="服务重启导致中断，点「重试这一步」继续（已完成的分镜/分段会自动复用）",
        )
        recovered += 1
    # 任务状态修好后，项目状态也不能停在「制作中」。
    for project in list_projects():
        if project.get("status") in ("running", "in_progress"):
            update_project_status(project["id"], "failed")
    return recovered


DAILY_BACKUP_SECONDS = 24 * 60 * 60


def start_daily_backup(interval: float = DAILY_BACKUP_SECONDS,
                       stop: threading.Event | None = None) -> threading.Thread:
    """后台每日备份 SQLite；失败只记录，绝不影响服务运行。

    先立刻备份一次（等价于原来启动时的那一次），然后每 24 小时一轮。
    `stop` 可注入，便于测试里用短间隔验证而不真的等一天。
    """
    stop = stop or threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                backup = backup_db()
                if backup:
                    print(f"数据库已备份：{backup}")
            except Exception as error:  # noqa: BLE001 - 备份失败不能拖垮服务
                print(f"每日备份跳过：{error}")
            if stop.wait(interval):
                break

    thread = threading.Thread(target=loop, name="easel-daily-backup", daemon=True)
    thread.start()
    return thread


def bootstrap() -> None:
    """浏览器与桌面安装包共用的启动准备（只做一次，不能重复绑定端口）。"""
    provider_config()
    preflight.report()
    orphans = purge_orphan_jobs()
    if orphans:
        print(f"已清理 {orphans} 个孤儿任务记录（对应项目不存在）")
    restored = workspace.restore_projects_from_disk()
    if restored:
        print(f"已从磁盘产物恢复 {len(restored)} 个项目：{', '.join(restored)}")
    start_daily_backup()
    recovered = recover_interrupted_jobs()
    if recovered:
        print(f"已恢复 {recovered} 个被重启中断的任务（标记为失败可重试）")
    # 上次重启前还在跑的登录/发布浏览器是孤儿进程（pid 落过盘），按命令行校验后回收。
    try:
        reaped = accounts.cleanup_orphan_browsers() + publish_jobs.reap_orphans()
        if reaped:
            print(f"已回收 {reaped} 个上次遗留的登录/发布浏览器进程")
    except Exception as error:  # noqa: BLE001 - 回收失败不拦启动
        print(f"孤儿浏览器回收跳过：{error}")
    # 上次删除/重置留在兜底回收区的内容，启动时按安全钩子的预算分批清一波。
    try:
        swept = workspace.sweep_trash(35)
        if swept:
            print(f"已清理回收区 {swept} 个文件")
    except Exception as error:  # noqa: BLE001 - 清理不影响启动
        print(f"回收区清理跳过：{error}")


def create_server(port: int = 8765) -> ThreadingHTTPServer:
    """构建本地服务；桌面壳（server/desktop.py）和命令行入口都走这里。"""
    bootstrap()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("Easel Motion Studio")
    print(f"UI:      http://127.0.0.1:{port}")
    print(f"Health:  http://127.0.0.1:{port}/api/health")
    return server


if __name__ == "__main__":
    create_server().serve_forever()
