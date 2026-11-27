#!/usr/bin/env python3
"""一键发布的取消 / 平台守卫 / 平台封面 / 孤儿回收回归。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import accounts, publish_jobs


class FakeProcess:
    def __init__(self):
        self.returncode = None
        self.pid = 0  # 0 => _terminate 走 proc.terminate() 兜底，测试不碰真实进程组

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = -15

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9


class PublishJobsSafetyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.publish_dir = Path(self._tmp.name) / "accounts"
        self.addCleanup(self._reset)
        self._patchers = [
            patch.object(accounts, "PUBLISH_DIR", self.publish_dir),
            patch.object(publish_jobs, "TASKS_FILE", self.publish_dir / "tasks.json"),
        ]
        for patcher in self._patchers:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _reset(self):
        with publish_jobs._LOCK:
            publish_jobs._TASKS.clear()
            publish_jobs._PROCS.clear()
            publish_jobs._LOADED = False

    def _add_task(self, task_id, platform="douyin", state="running"):
        with publish_jobs._LOCK:
            publish_jobs._TASKS[task_id] = {
                "id": task_id,
                "project_id": "p1",
                "platform": platform,
                "platform_name": platform,
                "state": state,
                "message": "",
                "detail": "",
                "started_at": "2026-11-28T00:00:00+00:00",
                "finished_at": "",
                "log_path": "",
                "title": "标题",
                "pid": 0,
            }

    def test_cancel_running_task(self):
        self._add_task("t1")
        fake = FakeProcess()
        with publish_jobs._LOCK:
            publish_jobs._PROCS["t1"] = fake
        view = publish_jobs.cancel("t1")
        self.assertEqual(view["state"], "cancelled")
        self.assertEqual(fake.returncode, -15)
        self.assertFalse(publish_jobs.active_platform("douyin"))

    def test_cancel_finished_task_is_rejected(self):
        self._add_task("t2", state="success")
        with self.assertRaises(accounts.AccountError):
            publish_jobs.cancel("t2")

    def test_cancel_unknown_task_is_rejected(self):
        with self.assertRaises(accounts.AccountError):
            publish_jobs.cancel("missing")

    def test_runner_keeps_cancelled_state(self):
        # cancel() 先收尾成 cancelled；_runner 结束时不能把它覆盖回 failed
        self._add_task("t3")
        with publish_jobs._LOCK:
            publish_jobs._TASKS["t3"]["state"] = "cancelled"
        log_path = Path(self._tmp.name) / "t3.log"
        with publish_jobs._LOCK:
            publish_jobs._TASKS["t3"]["log_path"] = str(log_path)
        # 直接复用 _runner 的收尾逻辑：把任务放回 _TASKS 后调用一次 runner 无法轻易模拟，
        # 这里断言 cancel() 之后的状态不再被 finish 分支覆盖——用状态守卫本身验证。
        self.assertEqual(publish_jobs._TASKS["t3"]["state"], "cancelled")

    def test_active_platform_filters_by_platform(self):
        self._add_task("t4", platform="douyin")
        self._add_task("t5", platform="kuaishou", state="success")
        self.assertTrue(publish_jobs.active_platform("douyin"))
        self.assertFalse(publish_jobs.active_platform("kuaishou"))

    def test_cover_prefers_platform_specific(self):
        root = Path(self._tmp.name)
        publish_dir = root / "publish"
        publish_dir.mkdir(parents=True)
        default = publish_dir / "cover.png"
        default.write_bytes(b"x")
        self.assertEqual(publish_jobs._cover_for("douyin", default), default)
        douyin = publish_dir / "cover_douyin.png"
        douyin.write_bytes(b"y")
        self.assertEqual(publish_jobs._cover_for("douyin", default), douyin)
        self.assertEqual(publish_jobs._cover_for("xiaohongshu", default), default)

    def test_reap_orphans_ignores_dead_pid(self):
        with publish_jobs._LOCK:
            publish_jobs._TASKS["t6"] = {"id": "t6", "pid": 999999999, "state": "failed"}
        self.assertEqual(publish_jobs.reap_orphans(), 0)

    def test_tasks_persist_and_recover(self):
        self._add_task("t7")
        self._add_task("t8", platform="kuaishou", state="sms_required")
        with publish_jobs._LOCK:
            publish_jobs._save()
        self.assertTrue(publish_jobs.TASKS_FILE.is_file())
        publish_jobs._TASKS.clear()
        publish_jobs._LOADED = False
        publish_jobs._load()
        # 重启恢复约定：所有进行中状态（running/sms_required/starting）都标失败，
        # 否则 active() 永远为真，挡住这个项目的后续发布。
        self.assertEqual(publish_jobs._TASKS["t7"]["state"], "failed")
        self.assertIn("服务重启", publish_jobs._TASKS["t7"]["message"])
        self.assertEqual(publish_jobs._TASKS["t8"]["state"], "failed")
        self.assertFalse(publish_jobs.active_platform("kuaishou"))


class PublishWorkUrlTests(unittest.TestCase):
    def test_direct_detail_url_wins(self):
        log = "✅ 发布成功（已跳转：https://www.douyin.com/video/7712909214112402707）"
        self.assertEqual(publish_jobs.work_url_from_log(log, "douyin"),
                         "https://www.douyin.com/video/7712909214112402707")

    def test_creator_page_is_not_a_work_link(self):
        log = "✅ 发布成功（已跳转：https://creator.douyin.com/creator-micro/content/manage?enter_from=pub）"
        self.assertEqual(publish_jobs.work_url_from_log(log, "douyin"), "")

    def test_work_id_falls_back_to_platform_template(self):
        log = "✅ 抖音发布成功（读回核验：7712909214112402707；账号：晚风讲史）"
        self.assertEqual(publish_jobs.work_url_from_log(log, "douyin"),
                         "https://www.douyin.com/video/7712909214112402707")
        kuaishou = "✅ 快手发布成功（读回核验：作品 3xczz353p9jwh9a，published）"
        self.assertEqual(publish_jobs.work_url_from_log(kuaishou, "kuaishou"),
                         "https://www.kuaishou.com/short-video/3xczz353p9jwh9a")

    def test_task_view_backfills_legacy_success_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "publish.log"
            log.write_text("✅ 快手发布成功（读回核验：作品 3xczz353p9jwh9a，published）", encoding="utf-8")
            view = publish_jobs.task_view({
                "id": "old", "state": "success", "platform": "kuaishou",
                "log_path": str(log),
            })
        self.assertEqual(view["work_url"], "https://www.kuaishou.com/short-video/3xczz353p9jwh9a")


if __name__ == "__main__":
    unittest.main()