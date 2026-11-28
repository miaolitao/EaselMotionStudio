#!/usr/bin/env python3
"""账号登录与一键发布：登录态判定、迁移一次性、平台命令拼装、未登录拒发。"""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from server import accounts, publish_jobs


class AccountsTest(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.login_dir = self.root / "accounts" / "_login"
        self.publish_dir = self.root / "accounts" / "_publish"
        self.cookie = self.root / "accounts" / "bilibili-cookies.json"
        self.profile_base = self.root / "profiles"
        self.legacy = self.root / "legacy"
        patchers = [
            patch.object(accounts, "ACCOUNTS_DIR", self.root / "accounts"),
            patch.object(accounts, "DATA_DIR", self.root),
            patch.object(accounts, "LOGIN_DIR", self.login_dir),
            patch.object(accounts, "PUBLISH_DIR", self.publish_dir),
            patch.object(accounts, "BILI_COOKIE", self.cookie),
            patch.object(accounts, "profile_base", lambda: self.profile_base),
            patch.object(accounts, "legacy_root", lambda: self.legacy),
            patch.object(publish_jobs, "TASKS_FILE", self.publish_dir / "tasks.json"),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.tempdir.cleanup)
        self.login_dir.mkdir(parents=True, exist_ok=True)
        with accounts._PROC_LOCK:
            accounts._PROCS.clear()
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE.clear()

    # ---------------- 平台表 ----------------

    def test_platform_table(self):
        keys = [item["key"] for item in accounts.PLATFORMS]
        self.assertEqual(len(keys), 7)
        self.assertEqual(set(keys), {
            "xiaohongshu", "kuaishou", "weixin-channels", "zhihu",
            "bilibili", "douyin", "wechat-oa",
        })
        # 公众号是图文稿，不能把成片发过去
        self.assertEqual(accounts.PLATFORM_MAP["wechat-oa"]["publish"], "article")
        # 抖音、快手排前两个：一键发布默认就勾这两个
        self.assertEqual(keys[:2], ["douyin", "kuaishou"])

    # ---------------- 登录态判定 ----------------

    def test_marker_drives_login_state(self):
        self.assertFalse(accounts.is_logged_in("xiaohongshu"))
        (self.login_dir / "xiaohongshu.json").write_text(
            json.dumps({"state": "success", "message": "已登录"}), encoding="utf-8")
        self.assertTrue(accounts.is_logged_in("xiaohongshu"))
        status = accounts.login_status("xiaohongshu")
        self.assertEqual(status["state"], "success")
        self.assertEqual(status["qr"], "")

    def test_status_file_only_claims_qr_when_png_exists(self):
        (self.login_dir / "kuaishou.json").write_text(
            json.dumps({"state": "qr_ready", "message": "扫码"}), encoding="utf-8")
        self.assertEqual(accounts.login_status("kuaishou")["qr"], "")
        (self.login_dir / "kuaishou.png").write_bytes(b"png")
        status = accounts.login_status("kuaishou")
        self.assertEqual(status["qr"], "/api/accounts/qr/kuaishou.png")

    # ---------------- 昵称/头像缓存 ----------------

    def test_identity_cache_survives_restart(self):
        """服务重启后头像和昵称不能消失：落到 data/accounts/whoami.json。"""
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE.clear()
        accounts._WHOAMI_LOADED = False
        accounts._save_whoami_cache  # 确保函数已定义
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE["douyin"] = (123.0, {"loggedIn": True, "name": "晚风讲史", "avatar": "http://x/a.jpg"})
        accounts._save_whoami_cache()
        self.assertTrue((self.root / "accounts" / "whoami.json").is_file())
        # 模拟重启：内存清空、加载标记复位
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE.clear()
        accounts._WHOAMI_LOADED = False
        accounts._load_whoami_cache()
        info = accounts._WHOAMI_CACHE.get("douyin", (0, {}))[1]
        self.assertEqual(info.get("name"), "晚风讲史")
        self.assertEqual(info.get("avatar"), "http://x/a.jpg")

    def test_empty_identity_is_not_cached(self):
        """没抓到名字/头像就不要写缓存，免得把上次真结果覆盖成空。"""
        accounts._WHOAMI_LOADED = False
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE.clear()
            accounts._WHOAMI_CACHE["kuaishou"] = (1.0, {"loggedIn": True, "name": "", "avatar": ""})
        accounts._save_whoami_cache()
        self.assertFalse((self.root / "accounts" / "whoami.json").is_file())

    def test_logout_drops_saved_identity(self):
        accounts._WHOAMI_LOADED = False
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE.clear()
            accounts._WHOAMI_CACHE["douyin"] = (1.0, {"loggedIn": True, "name": "晚风讲史", "avatar": ""})
            accounts._WHOAMI_CACHE["kuaishou"] = (1.0, {"loggedIn": True, "name": "小快", "avatar": ""})
        accounts._save_whoami_cache()
        accounts._invalidate("douyin")
        saved = json.loads((self.root / "accounts" / "whoami.json").read_text(encoding="utf-8"))
        self.assertNotIn("douyin", saved)
        self.assertIn("kuaishou", saved)

    def test_login_success_captures_identity_in_background(self):
        """登录一成功就补抓身份，不用等用户点「校验账号」头像才出来。"""
        calls = []

        def fake_whoami(platform, force=False):
            calls.append(platform)
            with accounts._CACHE_LOCK:
                accounts._WHOAMI_CACHE[platform] = (1.0, {"loggedIn": True, "name": "晚风讲史", "avatar": ""})
            accounts._save_whoami_cache()
            return {"loggedIn": True, "name": "晚风讲史", "avatar": ""}

        (self.login_dir / "kuaishou.json").write_text(
            json.dumps({"state": "success", "message": "已登录"}), encoding="utf-8")
        accounts._AUTO_IDENTITY.clear()
        with patch.object(accounts, "whoami", fake_whoami), patch.object(accounts, "IDENTITY_DELAY_S", 0):
            accounts.login_status("kuaishou")
            for _ in range(100):
                if calls and (self.root / "accounts" / "whoami.json").is_file():
                    break
                time.sleep(0.02)
        self.assertEqual(calls, ["kuaishou"])
        self.assertTrue((self.root / "accounts" / "whoami.json").is_file())

    # ---------------- 已登录无身份时自动补抓 ----------------

    def _health_ok(self):
        return {"scripts_ok": True, "playwright": True, "ok": True,
                "scripts_root": "", "python": "", "playwright_ok": True,
                "biliup": "", "profile_base": "", "profiles": [],
                "login_dir": "", "reason": ""}

    def test_list_accounts_backfills_missing_identity(self):
        """从旧项目迁移过来的账号只有登录标记：进账号页要后台补抓头像/昵称。"""
        (self.login_dir / "douyin.json").write_text(
            json.dumps({"state": "success", "message": "晚风讲史"}), encoding="utf-8")
        started = []

        def fake_start_whoami(platform, force=True):
            started.append(platform)
            return {"state": "running"}

        accounts._IDENTITY_BACKFILLED.clear()
        with patch.object(accounts, "health", lambda refresh=False: self._health_ok()), \
             patch.object(accounts, "start_whoami", fake_start_whoami):
            accounts.list_accounts()
        self.assertIn("douyin", started)
        self.assertIn("douyin", accounts._IDENTITY_BACKFILLED)

    def test_backfill_skips_identity_cached_and_logged_out(self):
        """有身份缓存的、没登录的都不补抓：不要为看头像白起一轮浏览器。"""
        (self.login_dir / "douyin.json").write_text(
            json.dumps({"state": "success", "message": "晚风讲史"}), encoding="utf-8")
        accounts._WHOAMI_LOADED = True  # 不读盘，直接往内存塞身份
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE["douyin"] = (
                1.0, {"loggedIn": True, "name": "晚风讲史", "avatar": "http://x/a.jpg"})
        started = []

        def fake_start_whoami(platform, force=True):
            started.append(platform)
            return {"state": "running"}

        accounts._IDENTITY_BACKFILLED.clear()
        with patch.object(accounts, "health", lambda refresh=False: self._health_ok()), \
             patch.object(accounts, "start_whoami", fake_start_whoami):
            accounts.list_accounts()
        self.assertEqual(started, [])
        accounts._WHOAMI_LOADED = False
        with accounts._CACHE_LOCK:
            accounts._WHOAMI_CACHE.clear()

    def test_backfill_runs_once_per_service_cycle(self):
        """一个服务周期每个平台只补一次：刷新页面不能反复起浏览器。"""
        (self.login_dir / "kuaishou.json").write_text(
            json.dumps({"state": "success", "message": "小快"}), encoding="utf-8")
        started = []

        def fake_start_whoami(platform, force=True):
            started.append(platform)
            return {"state": "running"}

        accounts._IDENTITY_BACKFILLED.clear()
        with patch.object(accounts, "health", lambda refresh=False: self._health_ok()), \
             patch.object(accounts, "start_whoami", fake_start_whoami):
            accounts.list_accounts()
            accounts.list_accounts()
        self.assertEqual(started, ["kuaishou"])

    def test_backfill_skipped_when_env_broken(self):
        """脚本/playwright 不齐时 whoami 必失败：环境坏了就不要白起浏览器。"""
        (self.login_dir / "douyin.json").write_text(
            json.dumps({"state": "success", "message": "晚风讲史"}), encoding="utf-8")
        started = []

        def fake_start_whoami(platform, force=True):
            started.append(platform)
            return {"state": "running"}

        accounts._IDENTITY_BACKFILLED.clear()
        broken = self._health_ok()
        broken["scripts_ok"] = False
        with patch.object(accounts, "health", lambda refresh=False: broken), \
             patch.object(accounts, "start_whoami", fake_start_whoami):
            accounts.list_accounts()
        self.assertEqual(started, [])

    def test_bilibili_uses_cookie_file(self):
        self.assertFalse(accounts.is_logged_in("bilibili"))
        self.cookie.parent.mkdir(parents=True, exist_ok=True)
        self.cookie.write_text(json.dumps({"cookie_info": {"cookies": [{"name": "SESSDATA"}]}}),
                               encoding="utf-8")
        self.assertTrue(accounts.is_logged_in("bilibili"))

    def test_wechat_oa_uses_mp_marker(self):
        (self.login_dir / "wechat-oa-mp.json").write_text(
            json.dumps({"state": "success"}), encoding="utf-8")
        self.assertTrue(accounts.is_logged_in("wechat-oa"))

    # ---------------- 旧项目登录态迁移 ----------------

    def test_legacy_state_imported_only_once(self):
        legacy_login = self.legacy / "outputs" / "_login"
        legacy_login.mkdir(parents=True, exist_ok=True)
        (legacy_login / "douyin.json").write_text(
            json.dumps({"state": "success", "message": "旧项目登录"}), encoding="utf-8")
        legacy_cookie = self.legacy / "cookies.json"
        legacy_cookie.write_text(json.dumps({"cookie_info": {"cookies": [{"name": "SESSDATA"}]}}),
                                 encoding="utf-8")

        self.assertTrue(accounts.is_logged_in("douyin"))
        self.assertTrue(accounts.is_logged_in("bilibili"))
        self.assertTrue((self.root / "accounts" / ".migrated").is_file())

        # 在本项目里退出登录后，重启也不该再从旧项目把标记搬回来
        (self.login_dir / "douyin.json").unlink()
        self.cookie.unlink()
        self.assertFalse(accounts.is_logged_in("douyin"))
        self.assertFalse(accounts.is_logged_in("bilibili"))

    def test_logout_removes_marker_and_profile(self):
        (self.login_dir / "kuaishou.json").write_text(json.dumps({"state": "success"}), encoding="utf-8")
        profile = self.profile_base / "KuaishouProfile"
        profile.mkdir(parents=True, exist_ok=True)
        (profile / "Cookies").write_bytes(b"x")
        result = accounts.logout("kuaishou")
        self.assertTrue(result["ok"])
        self.assertFalse((self.login_dir / "kuaishou.json").exists())
        self.assertFalse(profile.exists())
        self.assertIn("KuaishouProfile", result["deleted"])

    def test_cancel_login_keeps_profile(self):
        class FakeProcess:
            def __init__(self):
                self.returncode = None
                self.pid = 999999999  # 不存在的 pid：killpg 会 ProcessLookupError，退回 terminate()

            def poll(self):
                return self.returncode

            def terminate(self):
                self.returncode = -15

            def wait(self, timeout=None):
                return self.returncode

            def kill(self):
                self.returncode = -9

        profile = self.profile_base / "DouyinProfile"
        profile.mkdir(parents=True, exist_ok=True)
        with accounts._PROC_LOCK:
            accounts._PROCS["douyin"] = FakeProcess()
        result = accounts.cancel_login("douyin")
        self.assertTrue(result["ok"])
        self.assertTrue(profile.exists(), "取消登录不该删 profile")
        marker = json.loads((self.login_dir / "douyin.json").read_text(encoding="utf-8"))
        self.assertEqual(marker["state"], "expired")

    # ---------------- 发布命令 ----------------

    def _command(self, platform):
        meta = {
            "title": "标题",
            "description": "简介",
            "tags": ["睡前故事"],
            "video": self.root / "final.mp4",
            "cover": self.root / "cover.png",
        }
        with patch.object(accounts, "publish_python", lambda: "/usr/bin/python3"), \
             patch.object(accounts, "scripts_root", lambda: self.root / "scripts"), \
             patch.object(accounts, "biliup_bin", lambda: "/opt/bin/biliup"):
            return publish_jobs._publish_command(platform, meta)

    def test_command_xiaohongshu_video(self):
        cmd, status, code = self._command("xiaohongshu")
        self.assertIn("xhs_publish.py", " ".join(cmd))
        # -u：输出不经块缓冲，任务卡住时日志能立刻看到卡在哪
        self.assertEqual(cmd[1], "-u")
        self.assertIn("publish-video", cmd)
        self.assertIn("--exec", cmd)
        self.assertIsNone(status)

    def test_command_douyin_has_sms_channel(self):
        cmd, status, code = self._command("douyin")
        self.assertIn("douyin_publish.py", " ".join(cmd))
        self.assertEqual(cmd[1], "-u")
        self.assertIn("--sms-code-file", cmd)
        self.assertIn("--status-file", cmd)
        self.assertTrue(str(status).endswith("douyin.json"))
        self.assertTrue(str(code).endswith("douyin.code"))

    def test_command_web_platforms(self):
        for platform, wp in (("kuaishou", "kuaishou"),
                             ("weixin-channels", "weixin-channels"),
                             ("zhihu", "zhihu")):
            cmd, _, _ = self._command(platform)
            self.assertIn("web_publisher.py", " ".join(cmd))
            self.assertEqual(cmd[1], "-u")
            self.assertEqual(cmd[cmd.index("--platform") + 1], wp)
            self.assertIn("--exec", cmd)

    def test_command_bilibili_uses_biliup(self):
        cmd, _, _ = self._command("bilibili")
        self.assertEqual(cmd[0], "/opt/bin/biliup")
        self.assertIn("upload", cmd)
        self.assertIn("--tid", cmd)

    def test_wechat_oa_publish_rejected(self):
        with self.assertRaises(accounts.AccountError):
            self._command("wechat-oa")

    def test_publish_requires_login(self):
        project = {"id": "p1", "name": "项目"}
        with patch.object(accounts, "is_logged_in", lambda platform: False):
            with self.assertRaises(accounts.AccountError):
                publish_jobs.start(project, "xiaohongshu", {"title": "t", "description": "",
                                                            "tags": [], "video": self.root,
                                                            "cover": self.root})

    # ---------------- 服务端路由 ----------------

    def test_routes_registered(self):
        source = (Path(__file__).resolve().parent.parent / "server" / "main.py").read_text(encoding="utf-8")
        for route in ("/api/accounts", "/api/login/", "/api/logout/",
                      "/api/accounts/qr/", "/api/publish/tasks/"):
            self.assertIn(route, source)
        self.assertIn('parts[4] == "run"', source)


if __name__ == "__main__":
    unittest.main()
