#!/usr/bin/env python3

import os
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from server import main, providers, render, segments, workspace


class TextFeatureTests(unittest.TestCase):
    def test_short_text_is_not_truncated(self):
        self.assertEqual(segments.wrap_text("晚安，明天见。", 18, 2), "晚安，明天见。")

    def test_subtitle_pages_do_not_add_ellipsis(self):
        text = "这是一段很长的旁白，用来验证字幕分页不会偷偷截断内容。" * 4
        chunks = render._subtitle_chunks(text, 960, 720, 12, 2)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all("…" not in chunk for chunk in chunks))
        self.assertTrue(all(chunk.count("\n") < 2 for chunk in chunks))


class WorkspaceFeatureTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.patcher = patch.object(workspace, "PROJECTS_DIR", Path(self.tempdir.name))
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.project = {
            "id": "p1",
            "name": "测试项目",
            "template_id": "sleep-story",
            "template_name": "睡前故事",
            "script": "第一句。",
        }
        workspace.ensure_project(self.project, segments.segment_text(self.project["script"]))
        root = workspace.project_dir("p1")
        (root / "scenes" / "opening.png").write_bytes(b"opening")
        (root / "scenes" / "s01.png").write_bytes(b"scene")

    def test_summary_uses_scene_thumbnail_and_urls(self):
        result = workspace.summary("p1")
        self.assertTrue(result["workspace_ready"])
        self.assertEqual(result["thumbnail_url"], "/media/p1/scenes/s01.png")
        self.assertTrue(result["artifacts"])

    def test_settings_survive_generated_artifact_reset(self):
        saved = workspace.save_project_settings("p1", {
            "voice": "Tingting",
            "rate": 200,
            "pause_ms": 500,
            "subtitle_chars": 12,
        })
        self.assertEqual(saved["rate"], 200)
        workspace.reset_generated("p1")
        self.assertEqual(workspace.get_project_settings("p1")["pause_ms"], 500)
        self.assertFalse((workspace.project_dir("p1") / "scenes" / "s01.png").exists())


class ProviderFeatureTests(unittest.TestCase):
    def test_legacy_provider_names_are_mapped(self):
        config = providers.normalize_config({
            "providers": {
                "tts": {"active": "cosyvoice3"},
                "image": {"active": "qwen_image_2_1"},
                "asr": {"active": "whisper_int8"},
            }
        })
        self.assertEqual(config["providers"]["tts"]["active"], "local_cosyvoice3")
        self.assertEqual(config["providers"]["image"]["active"], "local_qwen_image")
        self.assertEqual(config["providers"]["asr"]["active"], "local_whisper")

    def test_runtime_environment_is_applied(self):
        with patch.dict(os.environ, {}, clear=False):
            providers.apply_runtime_environment({"runtime": {"ffmpeg_path": "ffmpeg", "ffprobe_path": "ffprobe"}})
            self.assertEqual(os.environ["EASEL_FFMPEG"], "ffmpeg")
            self.assertEqual(os.environ["EASEL_FFPROBE"], "ffprobe")


class MediaRangeTests(unittest.TestCase):
    def _serve(self):
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        patcher = patch.object(workspace, "PROJECTS_DIR", Path(tempdir.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        target = Path(tempdir.name) / "p1" / "output" / "final.mp4"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"0123456789")
        server = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, target

    def test_media_endpoint_supports_range(self):
        server, _ = self._serve()
        url = f"http://127.0.0.1:{server.server_address[1]}/media/p1/output/final.mp4"
        request = urllib.request.Request(url, headers={"Range": "bytes=2-5"})
        with urllib.request.urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.read(), b"2345")
            self.assertEqual(response.headers["Content-Range"], "bytes 2-5/10")

    def test_media_endpoint_rejects_project_escape(self):
        server, _ = self._serve()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        for path in (
            "/media/%2e%2e/studio.db",
            "/media/%2e%2e%2f%2e%2e/.env",
            "/media/..%2F..%2Fdata/studio.db",
            "/media/%2Fetc/%2Fhosts",
        ):
            with self.subTest(path=path):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(base + path, timeout=5)
                self.assertEqual(caught.exception.code, 404)

    def test_write_requests_require_same_origin_json(self):
        server, _ = self._serve()
        url = f"http://127.0.0.1:{server.server_address[1]}/api/providers/check"
        payload = json.dumps({"capability": "runtime", "name": "runtime"}).encode()
        cases = [
            ({"Content-Type": "text/plain"}, 415),
            ({"Content-Type": "application/json", "Origin": "http://evil.test"}, 403),
            ({"Content-Type": "application/json", "Host": "evil.test:8765"}, 403),
        ]
        for headers, expected in cases:
            with self.subTest(headers=headers):
                request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request, timeout=5)
                self.assertEqual(caught.exception.code, expected)


class RenameRouteTests(unittest.TestCase):
    def test_rename_does_not_invalidate_generated_artifacts(self):
        project = {
            "id": "p1",
            "name": "旧名字",
            "script": "第一句。",
            "template_id": "sleep-story",
        }
        updated = {**project, "name": "新名字"}
        server = ThreadingHTTPServer(("127.0.0.1", 0), main.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/api/projects/p1/rename"
        request = urllib.request.Request(
            url,
            data=json.dumps({"name": "新名字"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with (
            patch.object(main, "get_project", side_effect=[project, updated]),
            patch.object(main, "update_project_name", return_value=updated),
            patch.object(main, "public_project", side_effect=lambda item: item),
            patch.object(main.workspace, "ensure_project"),
            patch.object(main, "invalidate_after_script") as invalidate,
        ):
            with urllib.request.urlopen(request, timeout=5) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["name"], "新名字")
            invalidate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
