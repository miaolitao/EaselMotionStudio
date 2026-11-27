"""一键发布：把成片分发到已登录的平台，后台跑、可查进度、可回填短信验证码。

发布动作本身仍然是 Easel 那套脚本在真发：
  xhs_publish.py publish-video / douyin_publish.py publish-video /
  web_publisher.py publish / biliup upload
这里只负责任务编排：拼命令、起子进程、读状态文件、把输出尾巴回传给前端。
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import accounts, workspace
except ImportError:  # running from server/ directly
    import accounts  # type: ignore
    import workspace  # type: ignore

TASKS_FILE = accounts.PUBLISH_DIR / "tasks.json"
PUBLISH_TIMEOUT = 1200  # 基础 20 分钟；再按视频体积追加（见 start()）
MAX_KEEP = 60
ACTIVE_STATES = ("starting", "running", "sms_required")

_LOCK = threading.Lock()
_TASKS: dict[str, dict] = {}
_PROCS: dict[str, subprocess.Popen] = {}
_LOADED = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load() -> None:
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    try:
        data = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for item in data.get("tasks", []):
        if isinstance(item, dict) and item.get("id"):
            if item.get("state") in ACTIVE_STATES:
                # 进程已经不在了：starting/running/sms_required 统一标失败，
                # 否则 active() 会一直为真，挡住这个项目的后续发布。
                item["state"] = "failed"
                item["message"] = "服务重启，任务已中断；若平台页面已提交过，请到平台后台确认"
            _TASKS[item["id"]] = item


def _save() -> None:
    accounts.PUBLISH_DIR.mkdir(parents=True, exist_ok=True)
    items = sorted(_TASKS.values(), key=lambda item: item.get("started_at", ""), reverse=True)[:MAX_KEEP]
    tmp = TASKS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"tasks": items}, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, TASKS_FILE)


# 发布成功后把作品链接回链到任务卡片：脚本日志里通常只有作品 ID，
# 没有现成 URL，所以先挑日志里的详情页地址，挑不到就用平台模板拼一条。
_WORK_ID_RE = re.compile(r"(?:作品|读回核验[：:]?)\s*([0-9A-Za-z_-]{8,})")
_WORK_URL_TEMPLATES = {
    "douyin": "https://www.douyin.com/video/{id}",
    "kuaishou": "https://www.kuaishou.com/short-video/{id}",
    "xiaohongshu": "https://www.xiaohongshu.com/explore/{id}",
    "bilibili": "https://www.bilibili.com/video/{id}",
}
_WORK_URL_HOSTS = {
    "douyin": ("douyin.com/video/",),
    "kuaishou": ("kuaishou.com/short-video/",),
    "xiaohongshu": ("xiaohongshu.com/explore/", "xiaohongshu.com/discovery/item/"),
    "bilibili": ("bilibili.com/video/",),
}
_NON_WORK_URL_HINTS = ("creator", "manage", "login", "passport", "studio", "upload")


def work_url_from_log(text: str, platform: str) -> str:
    """从发布日志提取作品详情页 URL；提取不到返回空串。"""
    text = str(text or "")
    for raw in re.findall(r"https?://[^\s<>\"']+", text):
        url = raw.rstrip("）。，；,;")
        lowered = url.lower()
        if any(hint in lowered for hint in _NON_WORK_URL_HINTS):
            continue
        if any(host in lowered for host in _WORK_URL_HOSTS.get(platform, ())):
            return url
    match = _WORK_ID_RE.search(text)
    template = _WORK_URL_TEMPLATES.get(platform)
    if match and template:
        return template.format(id=match.group(1).rstrip("，,。;；）)"))
    return ""


def task_view(task: dict) -> dict:
    result = {key: value for key, value in task.items() if key != "cmd"}
    log_path = Path(task.get("log_path") or "")
    if log_path.is_file():
        result["log"] = accounts.tail_text(log_path, 6000)
        if result.get("state") in ("sms_required", "running"):
            tail = result["log"].strip().splitlines()
            if tail:
                result["message"] = tail[-1][:300]
        # 老任务（本次改动之前成功的）没有 work_url 字段，查看时即时补一次。
        if result.get("state") == "success" and not result.get("work_url"):
            result["work_url"] = work_url_from_log(result["log"], task.get("platform", ""))
    return result


def list_for(project_id: str) -> list[dict]:
    with _LOCK:
        _load()
        items = [item for item in _TASKS.values() if item.get("project_id") == project_id]
    return [task_view(item) for item in sorted(items, key=lambda item: item.get("started_at", ""), reverse=True)]


def get(task_id: str) -> dict | None:
    with _LOCK:
        _load()
        task = _TASKS.get(task_id)
    return task_view(task) if task else None


def active(project_id: str | None = None) -> bool:
    with _LOCK:
        _load()
        return any(item.get("state") in ACTIVE_STATES
                   and (project_id is None or item.get("project_id") == project_id)
                   for item in _TASKS.values())


def active_platform(platform: str) -> bool:
    """某平台是否还有进行中的发布任务（退出登录前要查）。"""
    with _LOCK:
        _load()
        return any(item.get("platform") == platform and item.get("state") in ACTIVE_STATES
                   for item in _TASKS.values())


def reap_orphans() -> int:
    """服务重启后按 pid 回收上次中断的发布浏览器（命令行校验防误杀）。"""
    _load()
    killed = 0
    with _LOCK:
        tasks = [dict(item) for item in _TASKS.values() if item.get("pid")]
    for task in tasks:
        try:
            pid = int(task.get("pid") or 0)
        except (TypeError, ValueError):
            continue
        if pid <= 0 or not accounts._pid_alive_matches(pid):
            continue
        try:
            os.killpg(pid, signal.SIGKILL)  # start_new_session: pgid == pid
            killed += 1
        except (ProcessLookupError, PermissionError, OSError):
            pass
    return killed


def _video_and_cover(project: dict) -> tuple[Path, Path]:
    root = workspace.project_dir(project["id"])
    video = root / "output" / "final.mp4"
    if not video.is_file() or video.stat().st_size == 0:
        raise accounts.AccountError("还没有成片 output/final.mp4，先生成视频")
    cover = root / "publish" / "cover.png"
    if not cover.is_file() or cover.stat().st_size == 0:
        raise accounts.AccountError("还没有封面 publish/cover.png，先生成发布包")
    return video, cover


def _normalise_tags(tags) -> list[str]:
    if isinstance(tags, str):
        parts = tags.replace("，", ",").replace("#", ",").split(",")
    elif isinstance(tags, list):
        parts = [str(item) for item in tags]
    else:
        parts = []
    return [item.strip() for item in parts if item.strip()][:12]


def _meta(project: dict, body: dict) -> dict:
    video, cover = _video_and_cover(project)
    metadata = workspace.read_json(workspace.project_dir(project["id"]) / "publish" / "metadata.json", {}) or {}
    title = str(body.get("title") or metadata.get("title") or project.get("name") or "").strip()
    description = str(body.get("description") or metadata.get("description") or "").strip()
    tags = _normalise_tags(body.get("tags") or metadata.get("tags"))
    if not title:
        raise accounts.AccountError("标题不能为空")
    return {"title": title, "description": description, "tags": tags,
            "video": video, "cover": cover}


def _cover_for(platform: str, default: Path) -> Path:
    """按平台挑封面：抖音/快手有平台专属封面（sleep-story 会生成），没有就退回通用封面。"""
    preferred = {"douyin": "cover_douyin.png", "kuaishou": "cover_kuaishou.png"}.get(platform)
    if preferred:
        candidate = default.parent / preferred
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate
    return default


# 各平台标题上限（脚本里是硬校验，超一个字就整单失败）：抖音 30、小红书 20。
# 文案规则按「睡前故事篇之 X 分钟带你看完…，钩子」生成到 50 字，抖音必超，
# 所以发命令之前按平台裁一次——发布包里保留完整文案，只裁实际发出去的那份。
PLATFORM_TITLE_LIMIT = {"douyin": 30, "xiaohongshu": 20}


def fit_title(title: str, platform: str) -> str:
    """按平台上限裁标题：优先停在标点处，保住「睡前故事篇之 X 分钟带你看完…」的主干。"""
    text = str(title or "").strip()
    limit = PLATFORM_TITLE_LIMIT.get(platform)
    if not limit or len(text) <= limit:
        return text
    for index in range(min(limit, len(text) - 1), 0, -1):
        if text[index] in "，。；、,.;！!？? ":
            return text[:index].strip()
    return text[: max(1, limit - 1)].rstrip("，。；、,.; ") + "…"


def _publish_command(platform: str, meta: dict) -> tuple[list[str], Path | None, Path | None]:
    cfg = accounts.PLATFORM_MAP.get(platform)
    if not cfg:
        raise accounts.AccountError(f"未知平台：{platform}")
    backend = cfg["backend"]
    if backend == "wechat-oa":
        raise accounts.AccountError("公众号发的是图文稿，成片请发「微信视频号」")
    python = accounts.publish_python()
    scripts = accounts.scripts_root()
    base = str(accounts.profile_base())
    video = str(meta["video"])
    cover = str(_cover_for(platform, Path(meta["cover"])))
    title = fit_title(meta["title"], platform)
    body = meta["description"]
    tags = ",".join(meta["tags"])
    accounts.PUBLISH_DIR.mkdir(parents=True, exist_ok=True)
    status_file = accounts.PUBLISH_DIR / f"{platform}.json"
    code_file = accounts.PUBLISH_DIR / f"{platform}.code"

    if backend == "xhs":
        return ([python, "-u", str(scripts / "xhs_publish.py"), "publish-video", "--no-proxy",
                 "--profile-base", base, "--video", video, "--title", title,
                 "--content", body, "--tags", tags, "--exec"], None, None)
    if backend == "douyin":
        for path in (status_file, code_file):
            path.unlink(missing_ok=True)
        return ([python, "-u", str(scripts / "douyin_publish.py"), "publish-video", "--no-proxy",
                 "--profile-base", base, "--video", video, "--cover", cover,
                 "--title", title, "--content", body, "--tags", tags, "--exec",
                 "--status-file", str(status_file), "--sms-code-file", str(code_file)],
                status_file, code_file)
    if backend == "biliup":
        biliup = accounts.biliup_bin()
        if not biliup:
            raise accounts.AccountError("找不到 biliup，无法投稿 B 站（pip install biliup 后重试）")
        tag = (meta["tags"][0] if meta["tags"] else "日常")[:20]
        cmd = [biliup, "-u", str(accounts.BILI_COOKIE), "upload", video,
               "--title", title[:80], "--tid", "36", "--copyright", "1", "--tag", tag]
        if body:
            cmd += ["--desc", body[:2000]]
        return (cmd, None, None)
    # 快手 / 视频号 / 知乎
    return ([python, "-u", str(scripts / "web_publisher.py"), "publish", "--platform", cfg["wp"],
             "--profile-base", base, "--title", title, "--desc", body, "--tags", tags,
             "--media", video, "--cover", cover, "--exec"], None, None)


def _runner(task_id: str, cmd: list[str], status_file: Path | None, code_file: Path | None) -> None:
    log_path = Path(_TASKS[task_id]["log_path"])
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    deadline_s = int(_TASKS[task_id].get("timeout_s") or PUBLISH_TIMEOUT)
    pid_file = accounts.PUBLISH_DIR / f"task-{task_id}.pid"

    # 发布前先真校验登录态：marker 只是"上次成功"标记，cookie 过期是发布失败第一原因。
    # whoami 会起浏览器（B站是纯 HTTP），失败时任务直接失败并引导重新扫码。
    with _LOCK:
        _TASKS[task_id].update(state="running", message="正在校验登录态…")
        _save()
    try:
        identity = accounts.whoami(_TASKS[task_id]["platform"], force=True)
    except accounts.AccountError as error:
        with _LOCK:
            _TASKS[task_id].update(state="failed", relogin=True,
                                   message=f"登录态校验失败：{error}",
                                   finished_at=_now())
            _save()
        return
    if not identity.get("loggedIn"):
        with _LOCK:
            _TASKS[task_id].update(state="failed", relogin=True,
                                   message="登录态已失效，请到「账号登录」页重新扫码后再试",
                                   finished_at=_now())
            _save()
        return

    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(f"\n===== {_now()} 发布 {_TASKS[task_id]['platform']} =====\n")
        handle.write("CMD: " + " ".join(cmd) + "\n")
        handle.flush()
        try:
            proc = subprocess.Popen(cmd, cwd=str(accounts.ROOT), env=accounts._env(),
                                    stdout=handle, stderr=subprocess.STDOUT,
                                    start_new_session=True)
        except OSError as error:
            with _LOCK:
                _TASKS[task_id].update(state="failed", message=f"启动失败：{error}", finished_at=_now())
                _save()
            return
        with _LOCK:
            _TASKS[task_id]["pid"] = proc.pid
            _save()
        _PROCS[task_id] = proc
        accounts._write_pid(f"task-{task_id}", proc.pid)
        sms_flag = False
        while proc.poll() is None:
            if status_file is not None and status_file.is_file():
                try:
                    doc = json.loads(status_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    doc = {}
                state = str(doc.get("state") or "")
                if state == "sms_required" and not sms_flag:
                    sms_flag = True
                    with _LOCK:
                        _TASKS[task_id].update(state="sms_required",
                                               message=str(doc.get("message") or "平台要求短信验证，请输入验证码"))
                        _save()
                elif state not in ("sms_required", "") and sms_flag:
                    sms_flag = False
                    with _LOCK:
                        _TASKS[task_id].update(state="running", message="验证码已提交，继续发布…")
                        _save()
            if time.time() - started > deadline_s:
                accounts._terminate(proc)
                with _LOCK:
                    _TASKS[task_id].update(state="failed",
                                           message=f"发布超时（{deadline_s // 60} 分钟），已停止",
                                           finished_at=_now())
                    _save()
                break
            time.sleep(1)
        code = proc.poll()
    _PROCS.pop(task_id, None)
    accounts._clear_pid(f"task-{task_id}")
    pid_file.unlink(missing_ok=True)
    with _LOCK:
        task = _TASKS[task_id]
        if task.get("state") == "cancelled":
            return  # cancel() 已经收尾，不要覆盖成 failed
        tail = accounts.tail_text(log_path, 4000).strip().splitlines()
        already_failed = task.get("state") == "failed" and "超时" in str(task.get("message") or "")
        work_url = work_url_from_log(accounts.tail_text(log_path, 8000), task.get("platform", "")) if code == 0 else ""
        task.update(state="success" if code == 0 else "failed",
                    # 超时已经写过「发布超时」，别再用「退出码 -15」盖掉真实原因
                    message=("发布成功" if code == 0
                             else str(task.get("message") or "") if already_failed
                             else f"发布失败（退出码 {code}）"),
                    detail="\n".join(tail[-12:]),
                    finished_at=_now(),
                    exit_code=code,
                    work_url=work_url)
        _save()


def cancel(task_id: str) -> dict:
    """手动取消进行中的发布任务：停掉脚本进程组，状态标为 cancelled。"""
    with _LOCK:
        _load()
        task = _TASKS.get(task_id)
        if not task:
            raise accounts.AccountError("任务不存在或已过期")
        if task.get("state") not in ACTIVE_STATES:
            raise accounts.AccountError("任务已结束，无需取消")
        proc = _PROCS.get(task_id)
    if proc is not None and proc.poll() is None:
        accounts._terminate(proc)
    with _LOCK:
        task = _TASKS.get(task_id)
        if task and task.get("state") in ACTIVE_STATES:
            task.update(state="cancelled",
                        message="已手动取消发布；若平台页面已提交过，请到平台后台确认/删除",
                        finished_at=_now())
            _save()
    return task_view(_TASKS.get(task_id) or {})


def start(project: dict, platform: str, meta: dict) -> dict:
    cfg = accounts.PLATFORM_MAP.get(platform)
    if not cfg:
        raise accounts.AccountError(f"未知平台：{platform}")
    if cfg["publish"] != "video":
        raise accounts.AccountError(f"{cfg['name']} 发的是图文稿，成片请发「微信视频号」")
    if not accounts.is_logged_in(platform):
        raise accounts.AccountError(f"{cfg['name']} 还没登录，先去账号页扫码")
    cmd, status_file, code_file = _publish_command(platform, meta)
    # 上传时长和视频体积相关：基础 20 分钟，每 10MB 再加 6 秒（74MB≈20 分钟）。
    # 原先是 15 分钟 + 2 秒/MB，74MB 只有 900s，快手「上传+转码」会被误杀成失败。
    size_mb = meta["video"].stat().st_size / (1024 * 1024)
    timeout_s = max(PUBLISH_TIMEOUT, int(600 + size_mb * 6))
    task_id = uuid.uuid4().hex[:12]
    root = workspace.project_dir(project["id"])
    log_path = root / "publish" / f"publish-{platform}.log"
    task = {
        "id": task_id,
        "project_id": project["id"],
        "platform": platform,
        "platform_name": cfg["name"],
        "state": "running",
        "message": "已启动，正在打开平台发布页…",
        "detail": "",
        "started_at": _now(),
        "finished_at": "",
        "log_path": str(log_path),
        "title": fit_title(meta["title"], platform),
        "timeout_s": timeout_s,
        "pid": 0,
        "cmd": cmd,
    }
    with _LOCK:
        _load()
        _TASKS[task_id] = task
        _save()
    thread = threading.Thread(target=_runner, args=(task_id, cmd, status_file, code_file),
                              name=f"publish-{platform}", daemon=True)
    thread.start()
    return task_view(task)


def start_batch(project: dict, platforms: list[str], body: dict) -> list[dict]:
    if not platforms:
        raise accounts.AccountError("先选至少一个平台")
    meta = _meta(project, body)
    unknown = [item for item in platforms if item not in accounts.PLATFORM_MAP]
    if unknown:
        raise accounts.AccountError("未知平台：" + "、".join(unknown))
    # 先全部校验再开跑：否则第一个平台发出去了，第二个才报错，会变成半截发布
    for platform in platforms:
        cfg = accounts.PLATFORM_MAP[platform]
        if cfg["publish"] != "video":
            raise accounts.AccountError(f"{cfg['name']} 发的是图文稿，成片请发「微信视频号」")
        if not accounts.is_logged_in(platform):
            raise accounts.AccountError(f"{cfg['name']} 还没登录，先去账号页扫码")
    tasks = []
    for platform in platforms:
        tasks.append(start(project, platform, meta))
    return tasks


def submit_sms(task_id: str, code: str) -> dict:
    with _LOCK:
        _load()
        task = _TASKS.get(task_id)
    if not task:
        raise accounts.AccountError("任务不存在或已过期")
    digits = "".join(ch for ch in str(code or "") if ch.isdigit())
    if not 4 <= len(digits) <= 8:
        raise accounts.AccountError("验证码应为 4-8 位数字")
    path = accounts.PUBLISH_DIR / f"{task['platform']}.code"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(digits, encoding="utf-8")
    with _LOCK:
        _TASKS[task_id].update(state="running", message="验证码已提交，等待平台确认…")
        _save()
    return {"ok": True}
