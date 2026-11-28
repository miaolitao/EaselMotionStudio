"""多平台账号登录管理：扫码登录 / 登录态校验 / 退出。

发布脚本随本仓库自带（publish/shared/scripts/），开箱即用；旧项目的同目录
脚本只作为兜底（便于迁移期共用），可用环境变量覆盖：

  EASEL_PUBLISH_SCRIPTS     脚本目录
  EASEL_PUBLISH_PYTHON      带 playwright 的解释器（默认优先本仓库 .venv）
  EASEL_BROWSER_PROFILES    浏览器登录态根目录（默认 ~/.easel-browser-profiles，
                            旧项目共用同一目录，已登录过的账号到这里直接可用）
  EASEL_LEGACY_ROOT         旧项目根目录（仅用于一次性迁移登录标记 / cookie，
                            以及脚本 / 解释器缺失时的最后兜底）
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    from .paths import RESOURCE_ROOT, USER_ROOT
except ImportError:  # running from server/ directly
    from paths import RESOURCE_ROOT, USER_ROOT  # type: ignore

ROOT = RESOURCE_ROOT  # 发布脚本目录/子进程 cwd（只读资源）
DATA_DIR = USER_ROOT / "data"
ACCOUNTS_DIR = DATA_DIR / "accounts"
LOGIN_DIR = ACCOUNTS_DIR / "_login"
PUBLISH_DIR = ACCOUNTS_DIR / "_publish"
BILI_COOKIE = ACCOUNTS_DIR / "bilibili-cookies.json"

# 旧项目根目录只用于一次性迁移登录标记/cookie 和最后兜底；
# 默认路径不含用户名（~ 展开到当前用户），实际机器可用 EASEL_LEGACY_ROOT 覆盖。
DEFAULT_LEGACY_ROOT = Path.home() / "work" / "Easel"
LOGIN_TIMEOUT = 240

# platform -> 账号页展示与后端分支所需信息。publish 表示该平台一键发布的内容形态。
PLATFORMS: list[dict] = [
    # 抖音、快手是主阵地，排前两个，一键发布默认勾选这两个。
    {"key": "douyin", "name": "抖音", "backend": "douyin",
     "profile": "DouyinProfile", "publish": "video",
     "note": "创作服务平台，遇风控会要求短信验证"},
    {"key": "kuaishou", "name": "快手", "backend": "web", "wp": "kuaishou",
     "profile": "KuaishouProfile", "publish": "video",
     "note": "创作者中心只收视频"},
    {"key": "xiaohongshu", "name": "小红书", "backend": "xhs",
     "profile": "XiaohongshuProfile", "publish": "video",
     "note": "视频 / 图文都能发，这里按成片发视频"},
    {"key": "weixin-channels", "name": "微信视频号", "backend": "web", "wp": "weixin-channels",
     "profile": "ChannelsProfile", "publish": "video",
     "note": "扫码登录视频号助手"},
    {"key": "zhihu", "name": "知乎", "backend": "web", "wp": "zhihu",
     "profile": "ZhihuProfile", "publish": "video",
     "note": "发视频回答 / 文章"},
    {"key": "bilibili", "name": "B站", "backend": "biliup",
     "publish": "video",
     "note": "登录写 cookie，投稿走 biliup"},
    {"key": "wechat-oa", "name": "微信公众号", "backend": "wechat-oa",
     "profile": "WeixinMpProfile", "publish": "article",
     "note": "后台会话登录；公众号发图文稿，成片请走视频号"},
]

PLATFORM_MAP = {item["key"]: item for item in PLATFORMS}

_PROC_LOCK = threading.Lock()
_PROCS: dict[str, subprocess.Popen] = {}
_CACHE_LOCK = threading.Lock()
_WHOAMI_CACHE: dict[str, tuple[float, dict]] = {}
_WHOAMI_TTL = 600
# whoami 起浏览器要几十秒，改成后台任务：POST 启动、GET 查结果。
_WHOAMI_TASKS: dict[str, dict] = {}
_WHOAMI_TASK_LOCK = threading.Lock()
_PY_CACHE: dict[str, bool] = {}
_ENV_CACHE: tuple[float, dict] | None = None
_ENV_TTL = 600


class AccountError(RuntimeError):
    """账号操作失败（脚本缺失、校验无法确认等），消息直接给前端看。"""


# --------------------------------------------------------------------------- #
# 运行环境
# --------------------------------------------------------------------------- #

def legacy_root() -> Path:
    """旧项目根目录：只用于一次性迁移和最后兜底，不再承载本仓库自身能力。"""
    raw = os.environ.get("EASEL_LEGACY_ROOT", "").strip()
    return Path(raw).expanduser() if raw else DEFAULT_LEGACY_ROOT


def local_scripts_root() -> Path:
    """本仓库自带的发布脚本目录（standalone 的第一优先级）。"""
    return ROOT / "publish" / "shared" / "scripts"


def scripts_root() -> Path:
    raw = os.environ.get("EASEL_PUBLISH_SCRIPTS", "").strip()
    if raw:
        return Path(raw).expanduser()
    local = local_scripts_root()
    if (local / "web_publisher.py").is_file():
        return local
    return legacy_root() / "skills" / "shared" / "scripts"


def scripts_source() -> str:
    raw = os.environ.get("EASEL_PUBLISH_SCRIPTS", "").strip()
    if raw:
        return "env"
    if (local_scripts_root() / "web_publisher.py").is_file():
        return "local"
    return "legacy"


def profile_base() -> Path:
    raw = os.environ.get("EASEL_BROWSER_PROFILES", "").strip()
    return Path(raw).expanduser() if raw else Path.home() / ".easel-browser-profiles"


def _has_playwright(python: str) -> bool:
    if python in _PY_CACHE:
        return _PY_CACHE[python]
    try:
        result = subprocess.run([python, "-c", "import playwright"],
                                capture_output=True, timeout=20)
        ok = result.returncode == 0
    except Exception:  # noqa: BLE001 - 环境探测失败就是不可用
        ok = False
    _PY_CACHE[python] = ok
    return ok


def publish_python() -> str:
    """发布/扫码登录用的解释器：env > 本仓库 .venv > 旧项目 .venv > 当前解释器。

    本仓库 .venv 由 scripts/setup_publish.sh 创建（playwright + biliup）；
    旧项目解释器只是迁移期兜底，standalone 部署不依赖它。
    """
    raw = os.environ.get("EASEL_PUBLISH_PYTHON", "").strip()
    candidates = [raw] if raw else []
    candidates += [str(ROOT / ".venv" / "bin" / "python"),
                   str(legacy_root() / ".venv" / "bin" / "python"),
                   sys.executable]
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and _has_playwright(candidate):
            return candidate
    return raw or sys.executable


def biliup_bin() -> str:
    raw = os.environ.get("EASEL_BILIUP", "").strip()
    if raw:
        return raw
    found = shutil.which("biliup")
    if found:
        return found
    local = Path(publish_python()).parent / "biliup"
    return str(local) if local.is_file() else ""


def health(refresh: bool = False) -> dict:
    """账号/发布能力自检：脚本是否齐、解释器有没有 playwright、biliup 在不在。

    结果带 TTL 缓存（改了环境可 ``refresh=True`` 强制重探）；不刷新时超过
    ``_ENV_TTL`` 会自动重算一次。
    """
    global _ENV_CACHE
    now = time.time()
    if _ENV_CACHE is not None and not refresh and now - _ENV_CACHE[0] < _ENV_TTL:
        return _ENV_CACHE[1]
    scripts = scripts_root()
    required = ["xhs_publish.py", "douyin_publish.py", "web_publisher.py",
                "bili_login.py", "weixin_mp_stats.py"]
    missing = [name for name in required if not (scripts / name).is_file()]
    python = publish_python()
    playwright = _has_playwright(python)
    info = {
        "scripts_root": str(scripts),
        "scripts_source": scripts_source(),
        "scripts_ok": not missing,
        "missing_scripts": missing,
        "python": python,
        "playwright": playwright,
        "biliup": biliup_bin(),
        "profile_base": str(profile_base()),
        "profiles": sorted(item.name for item in profile_base().glob("*")
                           if item.is_dir() and not item.name.startswith(".")) if profile_base().is_dir() else [],
        "login_dir": str(LOGIN_DIR),
        "ok": not missing and playwright,
    }
    if not missing and not playwright:
        info["reason"] = f"{python} 里没有 playwright，扫码登录跑不起来"
    elif missing:
        info["reason"] = "缺少发布脚本：" + "、".join(missing)
    else:
        info["reason"] = ""
    _ENV_CACHE = (now, info)
    return info


def _env() -> dict:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    # 发布脚本会按「人类节奏」随机停顿；网页端手动点发布时不跳过，但要给它足够超时。
    return env


def _ensure_dirs() -> None:
    LOGIN_DIR.mkdir(parents=True, exist_ok=True)
    PUBLISH_DIR.mkdir(parents=True, exist_ok=True)


def _migrate_legacy_state() -> None:
    """一次性把旧项目的登录标记/cookie 迁过来。

    两个项目共用同一套浏览器 profile（~/.easel-browser-profiles），登录态本来就是同一份；
    旧项目只是多了一个「上次登录成功」的标记文件。这里只在第一次运行时复制一次，
    之后写 `.migrated` 锁住——否则用户在本项目里退出登录后，重启又会从旧项目把标记搬回来。
    """
    marker = ACCOUNTS_DIR / ".migrated"
    if marker.exists():
        return
    _ensure_dirs()
    source = legacy_root() / "outputs" / "_login"
    if source.is_dir():
        for name in [f"{key}.json" for key in PLATFORM_MAP] + ["wechat-oa-mp.json"]:
            src = source / name
            dst = LOGIN_DIR / name
            if src.is_file() and not dst.exists():
                try:
                    shutil.copyfile(src, dst)
                except OSError:
                    pass
    legacy_cookie = legacy_root() / "cookies.json"
    if legacy_cookie.is_file() and not BILI_COOKIE.exists():
        try:
            shutil.copyfile(legacy_cookie, BILI_COOKIE)
        except OSError:
            pass
    marker.write_text(datetime.now(timezone.utc).isoformat(timespec="seconds"), encoding="utf-8")


def _status_path(platform: str) -> Path:
    return LOGIN_DIR / f"{platform}.json"


def _qr_path(platform: str) -> Path:
    return LOGIN_DIR / f"{platform}.png"


def _code_path(platform: str) -> Path:
    return LOGIN_DIR / f"{platform}.code"


def _log_path(platform: str) -> Path:
    return LOGIN_DIR / f"{platform}.log"


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def tail_text(path: Path, limit: int = 4000) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-limit:]


# --------------------------------------------------------------------------- #
# 登录
# --------------------------------------------------------------------------- #

def _login_command(platform: str, cfg: dict) -> list[str]:
    python = publish_python()
    scripts = scripts_root()
    qr = _qr_path(platform)
    status = _status_path(platform)
    base = profile_base()
    timeout = str(LOGIN_TIMEOUT)
    backend = cfg["backend"]
    if backend == "xhs":
        return [python, str(scripts / "xhs_publish.py"), "login", "--no-proxy",
                "--profile-base", str(base), "--qr-out", str(qr),
                "--status-file", str(status), "--timeout", timeout]
    if backend == "biliup":
        return [python, str(scripts / "bili_login.py"), "login",
                "--qr-out", str(qr), "--status-file", str(status),
                "--cookie", str(BILI_COOKIE), "--timeout", timeout]
    if backend == "douyin":
        return [python, str(scripts / "douyin_publish.py"), "login", "--no-proxy",
                "--profile-base", str(base), "--qr-out", str(qr),
                "--status-file", str(status), "--sms-code-file", str(_code_path(platform)),
                "--timeout", timeout]
    return [python, str(scripts / "web_publisher.py"), "login-qr",
            "--platform", cfg["wp"], "--profile-base", str(base),
            "--qr-out", str(qr), "--status-file", str(status), "--timeout", timeout]


def _login_process_key(platform: str) -> str:
    return "wechat-oa-mp" if platform == "wechat-oa" else platform


def start_login(platform: str, restart: bool = False) -> dict:
    cfg = PLATFORM_MAP.get(platform)
    if not cfg:
        raise AccountError("未知平台")
    info = health()
    if not info["scripts_ok"]:
        raise AccountError(info["reason"])
    if not info["playwright"]:
        raise AccountError(info["reason"])
    if cfg["backend"] == "wechat-oa":
        return start_mp_login(platform, restart)
    _ensure_dirs()
    key = _login_process_key(platform)
    with _PROC_LOCK:
        existing = _PROCS.get(platform)
        if existing is not None and existing.poll() is None and not restart:
            return {"mode": "qr", **login_status(platform)}
        if existing is not None and existing.poll() is None:
            _terminate(existing)
        _PROCS.pop(platform, None)
    for path in (_qr_path(platform), _status_path(platform), _code_path(platform)):
        path.unlink(missing_ok=True)
    log_file = _log_path(platform).open("a", encoding="utf-8")
    try:
        proc = subprocess.Popen(_login_command(platform, cfg), cwd=str(ROOT), env=_env(),
                                stdout=log_file, stderr=subprocess.STDOUT,
                                start_new_session=True)
    finally:
        log_file.close()
    with _PROC_LOCK:
        _PROCS[platform] = proc
    _write_pid(platform, proc.pid)
    _invalidate(platform)
    status = login_status(platform)
    if status.get("state") == "unknown":
        status.update(state="starting", message="正在启动浏览器并准备二维码…")
    return {"mode": "qr", "process_key": key, **status}


def login_status(platform: str) -> dict:
    cfg = PLATFORM_MAP.get(platform)
    if not cfg:
        raise AccountError("未知平台")
    if cfg["backend"] == "wechat-oa":
        return mp_login_status(platform)
    data = {"state": "unknown", "message": ""}
    path = _status_path(platform)
    if path.is_file():
        doc = _read_json(path)
        data = {"state": str(doc.get("state") or "unknown"),
                "message": str(doc.get("message") or "")}
    with _PROC_LOCK:
        proc = _PROCS.get(platform)
    if data["state"] not in ("success", "expired", "error") and proc is not None and proc.poll() is not None:
        data = {"state": "error",
                "message": f"登录程序异常退出（退出码 {proc.returncode}），详见 {_log_path(platform).name}"}
    if data["state"] == "success":
        # 登录成功即补抓身份：头像/昵称不该等用户点「校验账号」才出现
        _auto_capture_identity(platform)
    qr = _qr_path(platform)
    if data["state"] in ("qr_ready", "window_login") and qr.is_file():
        data["qr"] = f"/api/accounts/qr/{platform}.png"
        try:
            data["qrTs"] = qr.stat().st_mtime_ns // 1_000_000
        except OSError:
            data["qrTs"] = 0
    else:
        data["qr"] = ""
        data["qrTs"] = 0
    return data


def cancel_login(platform: str) -> dict:
    """用户关掉二维码弹窗：停掉登录进程，但保留已有登录态与 profile。"""
    cfg = PLATFORM_MAP.get(platform)
    if not cfg:
        raise AccountError("未知平台")
    key = _login_process_key(platform)
    with _PROC_LOCK:
        proc = _PROCS.pop(key, None) or _PROCS.pop(platform, None)
    if proc is not None and proc.poll() is None:
        _terminate(proc)
        _write_marker(platform, "expired", "已取消登录")
    _clear_pid(key)
    _clear_pid(platform)
    _invalidate(platform)
    return {"ok": True}


def submit_sms(platform: str, code: str) -> dict:
    cfg = PLATFORM_MAP.get(platform)
    if not cfg or cfg["backend"] != "douyin":
        raise AccountError("该平台不需要短信验证码")
    digits = "".join(ch for ch in str(code or "") if ch.isdigit())
    if not 4 <= len(digits) <= 8:
        raise AccountError("验证码应为 4-8 位数字")
    _ensure_dirs()
    _code_path(platform).write_text(digits, encoding="utf-8")
    return {"ok": True}


def _terminate(proc: subprocess.Popen) -> None:
    """停掉登录/发布子进程及其浏览器子进程。

    进程用 ``start_new_session=True`` 启动，pgid == pid；直接 terminate 只能
    杀到 python 主进程，Chromium 会变孤儿。所以按进程组先 SIGTERM 再 SIGKILL。
    """
    import signal

    pid = getattr(proc, "pid", 0) or 0

    def _group(sig: int) -> None:
        if pid <= 0:
            # 拿不到 pid（测试桩/异常对象）就抛错，让调用方退回 proc.terminate()
            raise ProcessLookupError("no pid to signal")
        os.killpg(os.getpgid(pid), sig)

    try:
        _group(signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.terminate()
        except Exception:  # noqa: BLE001
            pass
    try:
        proc.wait(timeout=5)
        return
    except Exception:  # noqa: BLE001
        pass
    try:
        _group(signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    try:
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        pass


def _pid_path(key: str) -> Path:
    return LOGIN_DIR / f"{key}.pid"


def _write_pid(key: str, pid: int) -> None:
    _ensure_dirs()
    try:
        _pid_path(key).write_text(str(pid), encoding="utf-8")
    except OSError:
        pass


def _clear_pid(key: str) -> None:
    _pid_path(key).unlink(missing_ok=True)


def _pid_alive_matches(pid: int) -> bool:
    """pid 还活着，且命令行确实像我们的登录/发布进程（防止 pid 被复用误杀）。"""
    try:
        result = subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                                capture_output=True, text=True, timeout=5)
    except Exception:  # noqa: BLE001
        return False
    cmdline = (result.stdout or "").strip()
    if not cmdline:
        return False
    markers = (str(scripts_root()), "playwright", "biliup")
    return any(marker in cmdline for marker in markers)


def cleanup_orphan_browsers() -> int:
    """服务重启后回收上次遗留的登录浏览器进程（按 pid 文件 + 命令行校验）。"""
    _ensure_dirs()
    killed = 0
    import signal

    for path in LOGIN_DIR.glob("*.pid"):
        try:
            pid = int(path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            path.unlink(missing_ok=True)
            continue
        if _pid_alive_matches(pid):
            try:
                os.killpg(pid, signal.SIGKILL)
                killed += 1
            except (ProcessLookupError, PermissionError, OSError):
                pass
        path.unlink(missing_ok=True)
    return killed


# --------------------------------------------------------------------------- #
# 公众号后台会话
# --------------------------------------------------------------------------- #

def _mp_status_path() -> Path:
    return LOGIN_DIR / "wechat-oa-mp.json"


def _mp_qr_path() -> Path:
    return LOGIN_DIR / "wechat-oa-mp.png"


def mp_login_status(platform: str = "wechat-oa") -> dict:
    data = {"state": "unknown", "message": ""}
    path = _mp_status_path()
    if path.is_file():
        doc = _read_json(path)
        data = {"state": str(doc.get("state") or "unknown"),
                "message": str(doc.get("message") or "")}
    with _PROC_LOCK:
        proc = _PROCS.get("wechat-oa-mp")
    if data["state"] not in ("success", "expired", "error") and proc is not None and proc.poll() is not None:
        data = {"state": "error",
                "message": f"登录程序退出（退出码 {proc.returncode}），详见 wechat-oa-mp.log"}
    qr = _mp_qr_path()
    if data["state"] in ("qr_ready", "window_login") and qr.is_file():
        data["qr"] = "/api/accounts/qr/wechat-oa-mp.png"
        try:
            data["qrTs"] = qr.stat().st_mtime_ns // 1_000_000
        except OSError:
            data["qrTs"] = 0
    else:
        data["qr"] = ""
        data["qrTs"] = 0
    return data


def start_mp_login(platform: str = "wechat-oa", restart: bool = False) -> dict:
    info = health()
    if not info["scripts_ok"] or not info["playwright"]:
        raise AccountError(info["reason"] or "登录环境不完整")
    _ensure_dirs()
    with _PROC_LOCK:
        proc = _PROCS.get("wechat-oa-mp")
        if proc is not None and proc.poll() is None and not restart:
            return {"mode": "qr", **mp_login_status()}
        if proc is not None and proc.poll() is None:
            _terminate(proc)
        _PROCS.pop("wechat-oa-mp", None)
    for path in (_mp_qr_path(), _mp_status_path()):
        path.unlink(missing_ok=True)
    cmd = [publish_python(), str(scripts_root() / "weixin_mp_stats.py"), "login",
           "--no-proxy", "--profile-base", str(profile_base()),
           "--qr-out", str(_mp_qr_path()), "--status-file", str(_mp_status_path()),
           "--timeout", "240"]
    log_file = (LOGIN_DIR / "wechat-oa-mp.log").open("a", encoding="utf-8")
    try:
        proc = subprocess.Popen(cmd, cwd=str(ROOT), env=_env(),
                                stdout=log_file, stderr=subprocess.STDOUT,
                                start_new_session=True)
    finally:
        log_file.close()
    with _PROC_LOCK:
        _PROCS["wechat-oa-mp"] = proc
    _write_pid("wechat-oa-mp", proc.pid)
    _invalidate(platform)
    status = mp_login_status()
    if status.get("state") == "unknown":
        status.update(state="starting", message="正在启动浏览器并准备二维码…")
    return {"mode": "qr", "process_key": "wechat-oa-mp", **status}


# --------------------------------------------------------------------------- #
# 登录态判定 / 校验 / 退出
# --------------------------------------------------------------------------- #

def _bili_cookie_ok() -> bool:
    if not BILI_COOKIE.is_file():
        return False
    try:
        data = json.loads(BILI_COOKIE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    cookies = data.get("cookie_info", {}).get("cookies") if isinstance(data, dict) else None
    if isinstance(cookies, list) and cookies:
        return True
    return isinstance(data, dict) and bool(data.get("cookies"))


def is_logged_in(platform: str) -> bool:
    _migrate_legacy_state()
    cfg = PLATFORM_MAP.get(platform)
    if not cfg:
        return False
    backend = cfg["backend"]
    if backend == "biliup":
        return _bili_cookie_ok()
    if backend == "wechat-oa":
        return mp_login_status().get("state") == "success"
    return _read_json(_status_path(platform)).get("state") == "success"


def _invalidate(platform: str) -> None:
    with _CACHE_LOCK:
        _WHOAMI_CACHE.pop(platform, None)
    _save_whoami_cache()


# ---- 昵称/头像缓存落盘：服务重启后头像不该消失 ------------------------------ #
# 头像和昵称是「这个账号是谁」的唯一凭据，发布前要能一眼认出来。只放在内存里，
# 服务一重启就全没了，用户看到的就是一排「已登录」却不知道是哪个号。

_WHOAMI_FILE_NAME = "whoami.json"
_WHOAMI_LOADED = False


def _whoami_file() -> Path:
    return ACCOUNTS_DIR / _WHOAMI_FILE_NAME


def _load_whoami_cache() -> None:
    global _WHOAMI_LOADED
    if _WHOAMI_LOADED:
        return
    _WHOAMI_LOADED = True
    try:
        data = json.loads(_whoami_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    for platform, item in data.items():
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        avatar = str(item.get("avatar") or "")
        if not (name or avatar):
            continue  # 空身份没必要缓存，免得覆盖后面真校验出来的结果
        with _CACHE_LOCK:
            _WHOAMI_CACHE.setdefault(
                platform,
                (float(item.get("ts") or 0),
                 {"loggedIn": bool(item.get("loggedIn")), "name": name, "avatar": avatar}),
            )


def _save_whoami_cache() -> None:
    with _CACHE_LOCK:
        payload = {
            platform: {
                "loggedIn": bool(info.get("loggedIn")),
                "name": str(info.get("name") or ""),
                "avatar": str(info.get("avatar") or ""),
                "ts": ts,
            }
            for platform, (ts, info) in _WHOAMI_CACHE.items()
            if info.get("name") or info.get("avatar")
        }
    if not payload:
        return
    try:
        ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
        temp = _whoami_file().with_suffix(f".{os.getpid()}.tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp, _whoami_file())
    except OSError:
        pass  # 缓存写不进去不影响登录/发布


_AUTO_IDENTITY: set[str] = set()
IDENTITY_DELAY_S = 4  # 等登录脚本关掉自己的浏览器：同一 profile 抢锁会让 whoami 直接失败

# 进账号页时「已登录但没身份」平台的补抓记录：一个服务周期只补一次，
# 不然每次刷新页面都起一轮浏览器。
_IDENTITY_BACKFILLED: set[str] = set()


def _auto_capture_identity(platform: str) -> None:
    """登录刚成功时后台抓一次昵称/头像。

    以前要用户点「校验账号」头像才会出现，不点就永远是一排「已登录」。
    这里登录一成功就补上身份，并且落盘，重启服务也还在。
    """
    with _CACHE_LOCK:
        if platform in _AUTO_IDENTITY or platform in _WHOAMI_CACHE:
            return
        _AUTO_IDENTITY.add(platform)

    def run() -> None:
        time.sleep(IDENTITY_DELAY_S)
        try:
            whoami(platform, force=True)
        except Exception:  # noqa: BLE001 - 抓身份失败不影响登录态本身
            with _CACHE_LOCK:
                _AUTO_IDENTITY.discard(platform)

    threading.Thread(target=run, name=f"identity-{platform}", daemon=True).start()


def _write_marker(platform: str, state: str, message: str = "") -> None:
    key = _login_process_key(platform)
    _ensure_dirs()
    if key == "wechat-oa-mp":
        _write_json(_mp_status_path(), {"state": state, "message": message,
                                        "qr": "", "ts": int(time.time())})
    else:
        _write_json(_status_path(key), {"state": state, "message": message,
                                        "qr": "", "ts": int(time.time())})


def _whoami_command(platform: str, cfg: dict) -> list[str]:
    python = publish_python()
    scripts = scripts_root()
    base = str(profile_base())
    backend = cfg["backend"]
    if backend == "biliup":
        return [python, str(scripts / "bili_login.py"), "whoami", "--cookie", str(BILI_COOKIE)]
    if backend == "xhs":
        return [python, str(scripts / "xhs_publish.py"), "whoami", "--no-proxy",
                "--profile-base", base]
    if backend == "douyin":
        return [python, str(scripts / "douyin_publish.py"), "whoami", "--no-proxy",
                "--profile-base", base]
    if backend == "wechat-oa":
        return [python, str(scripts / "weixin_mp_stats.py"), "whoami", "--no-proxy",
                "--profile-base", base]
    return [python, str(scripts / "web_publisher.py"), "whoami",
            "--platform", cfg["wp"], "--profile-base", base]


def whoami(platform: str, force: bool = False) -> dict:
    """真校验登录态并读昵称/头像。起浏览器，数秒；结果带 TTL 缓存。"""
    cfg = PLATFORM_MAP.get(platform)
    if not cfg:
        raise AccountError("未知平台")
    info = health()
    if not info["scripts_ok"] or not info["playwright"]:
        raise AccountError(info["reason"])
    if cfg["backend"] == "wechat-oa" and mp_login_status().get("state") != "success":
        return {"loggedIn": False, "name": "", "avatar": ""}
    with _CACHE_LOCK:
        hit = _WHOAMI_CACHE.get(platform)
    # 身份不全（缺昵称/头像）的缓存短 TTL：尽快过期重抓，头像才能自愈（同旧项目逻辑）
    ttl = min(_WHOAMI_TTL, 60) if hit and hit[1].get("loggedIn") and not (hit[1].get("name") and hit[1].get("avatar")) else _WHOAMI_TTL
    if not force and hit and time.time() - hit[0] < ttl and hit[1].get("loggedIn") == is_logged_in(platform):
        return hit[1]
    try:
        result = subprocess.run(_whoami_command(platform, cfg), cwd=str(ROOT), env=_env(),
                                capture_output=True, text=True, encoding="utf-8",
                                timeout=90)
    except subprocess.TimeoutExpired as error:
        raise AccountError("校验超时（浏览器起不来或网络慢）") from error
    data = {"loggedIn": False, "name": "", "avatar": ""}
    confident = False
    for line in reversed((result.stdout or "").strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        data = {"loggedIn": bool(payload.get("loggedIn")),
                "name": str(payload.get("name") or ""),
                "avatar": str(payload.get("avatar") or "")}
        confident = (result.returncode == 0 and isinstance(payload.get("loggedIn"), bool)
                     and not payload.get("error"))
        break
    if not confident:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        hint = detail[-1][:180] if detail else "没有输出"
        raise AccountError(f"未能确认账号身份（{hint}），原登录状态未改动")
    with _CACHE_LOCK:
        _WHOAMI_CACHE[platform] = (time.time(), data)
    _save_whoami_cache()
    if cfg["backend"] != "biliup":
        if data["loggedIn"]:
            _write_marker(platform, "success", data["name"])
        else:
            _status_path(_login_process_key(platform)).unlink(missing_ok=True)
    return data


# --------------------------------------------------------------------------- #
# whoami 后台任务：起浏览器要几十秒，不能卡 HTTP 请求线程
# --------------------------------------------------------------------------- #

def whoami_task(platform: str) -> dict:
    """查询某平台 whoami 后台任务的状态/结果。"""
    if platform not in PLATFORM_MAP:
        raise AccountError("未知平台")
    with _WHOAMI_TASK_LOCK:
        task = _WHOAMI_TASKS.get(platform)
    if not task:
        return {"state": "idle", "result": None, "error": ""}
    view = {"state": task["state"], "error": task.get("error", "")}
    if task["state"] == "done":
        view["result"] = task.get("result") or {}
    return view


def start_whoami(platform: str, force: bool = True) -> dict:
    """后台发起一次 whoami 校验；同一平台同一时间只跑一个。"""
    if platform not in PLATFORM_MAP:
        raise AccountError("未知平台")
    with _WHOAMI_TASK_LOCK:
        running = _WHOAMI_TASKS.get(platform)
        if running and running.get("state") == "running":
            return whoami_task(platform)
        _WHOAMI_TASKS[platform] = {"state": "running", "result": None, "error": ""}

    def run() -> None:
        try:
            data = whoami(platform, force=force)
        except Exception as error:  # noqa: BLE001 - 错误信息要回给前端
            with _WHOAMI_TASK_LOCK:
                _WHOAMI_TASKS[platform] = {"state": "error", "result": None,
                                           "error": str(error)[:300]}
        else:
            with _WHOAMI_TASK_LOCK:
                _WHOAMI_TASKS[platform] = {"state": "done", "result": data, "error": ""}

    threading.Thread(target=run, name=f"whoami-{platform}", daemon=True).start()
    return whoami_task(platform)


def _purge(path: Path, deleted: list[str]) -> None:
    if not path.exists():
        return
    trash = DATA_DIR / "trash"
    trash.mkdir(parents=True, exist_ok=True)
    target = trash / f"{path.name}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    try:
        path.rename(target)
        deleted.append(path.name)
    except OSError:
        shutil.rmtree(path, ignore_errors=True)
        deleted.append(path.name)


def logout(platform: str) -> dict:
    cfg = PLATFORM_MAP.get(platform)
    if not cfg:
        raise AccountError("未知平台")
    deleted: list[str] = []
    key = _login_process_key(platform)
    with _PROC_LOCK:
        proc = _PROCS.pop(key, None)
        if proc is None:
            proc = _PROCS.pop(platform, None)
    if proc is not None and proc.poll() is None:
        _terminate(proc)
    base = profile_base().resolve()
    profile_name = cfg.get("profile")
    if profile_name:
        profile = (base / profile_name).resolve()
        if base in profile.parents and profile.is_dir():
            _purge(profile, deleted)
    if cfg["backend"] == "biliup" and BILI_COOKIE.is_file():
        _purge(BILI_COOKIE, deleted)
    for suffix in (".json", ".png", ".code", ".log", ".pid"):
        path = LOGIN_DIR / f"{platform}{suffix}"
        if path.is_file():
            path.unlink(missing_ok=True)
            deleted.append(path.name)
    _clear_pid(key)
    _clear_pid(platform)
    if cfg["backend"] == "wechat-oa":
        for name in ("wechat-oa-mp.json", "wechat-oa-mp.png", "wechat-oa-mp.log", "wechat-oa-mp.pid"):
            path = LOGIN_DIR / name
            if path.is_file():
                path.unlink(missing_ok=True)
                deleted.append(name)
    _invalidate(platform)
    return {"ok": True, "deleted": deleted}


# --------------------------------------------------------------------------- #
# 账号清单
# --------------------------------------------------------------------------- #

def _backfill_identities(accounts: list[dict]) -> None:
    """已登录却没头像/昵称的账号，后台静默补抓一次。

    从旧项目迁移过来 / 在旧版本里登录过的账号只有「已登录」标记，没有身份缓存
    （data/accounts/whoami.json 里没这条），用户看到的就是一排首字母占位。
    这里进账号页时自动补：起一次 whoami（复用 start_whoami 的单飞锁），
    抓到就落盘，之后每次打开秒显示。同一平台一个服务周期只补一次。
    """
    env = health()
    if not env["scripts_ok"] or not env["playwright"]:
        return  # 环境不齐时 whoami 必失败，不要白起浏览器
    for item in accounts:
        platform = item["platform"]
        if not item["loggedIn"] or platform in _IDENTITY_BACKFILLED:
            continue
        with _CACHE_LOCK:
            cached = _WHOAMI_CACHE.get(platform)
        if cached and (cached[1].get("name") or cached[1].get("avatar")):
            _IDENTITY_BACKFILLED.add(platform)
            continue  # 有身份就不动；只是内存丢了缓存才会走到这
        _IDENTITY_BACKFILLED.add(platform)  # 失败也只补一次：网络/风控原因反复起浏览器更糟
        start_whoami(platform, force=True)


def list_accounts(refresh_health: bool = False) -> dict:
    _load_whoami_cache()  # 先把上次抓到的昵称/头像读出来，重启服务后也能直接显示
    info = health(refresh=refresh_health)
    accounts = []
    for cfg in PLATFORMS:
        backend = cfg["backend"]
        note = cfg.get("note", "")
        if backend == "biliup" and not info["biliup"]:
            note = "登录可用；投稿需要 biliup（当前没找到）"
        accounts.append({
            "platform": cfg["key"],
            "name": cfg["name"],
            "backend": backend,
            "publish": cfg["publish"],
            "publish_supported": cfg["publish"] == "video" and info["ok"],
            "supported": info["ok"],
            "loggedIn": is_logged_in(cfg["key"]),
            "profile": cfg.get("profile", ""),
            "note": note,
        })
    _backfill_identities(accounts)
    with _CACHE_LOCK:
        cached = {key: value[1] for key, value in _WHOAMI_CACHE.items()}
    return {"accounts": accounts, "health": info, "whoami": cached}
