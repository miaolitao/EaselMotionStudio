#!/usr/bin/env python3
"""ComfyUI prompt injection: every scene gets its own prompt, seed and size."""

import json
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

from server import audio, imagery

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / "workflows" / "qwen_image_2_1.json"
TTS_WORKFLOW = ROOT / "workflows" / "cosyvoice3.json"


class InjectWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.graph = json.loads(WORKFLOW.read_text(encoding="utf-8"))

    def test_shipped_workflow_is_api_format(self):
        for node_id, node in self.graph.items():
            with self.subTest(node=node_id):
                self.assertIn("class_type", node)
                self.assertIsInstance(node.get("inputs"), dict)

    def test_prompt_lands_on_positive_encoder_only(self):
        graph = imagery._inject_workflow(json.loads(json.dumps(self.graph)), "a quiet lake", "s01")
        encoder = graph["4"]["inputs"]
        self.assertEqual(encoder["prompt"], "a quiet lake")
        self.assertIn("watermark", encoder["negative_prompt"], "负向提示词必须保留")

    def test_seed_differs_per_segment_and_is_stable(self):
        first = imagery._inject_workflow(json.loads(json.dumps(self.graph)), "p", "s01")
        again = imagery._inject_workflow(json.loads(json.dumps(self.graph)), "p", "s01")
        other = imagery._inject_workflow(json.loads(json.dumps(self.graph)), "p", "s02")
        self.assertEqual(first["6"]["inputs"]["seed"], again["6"]["inputs"]["seed"])
        self.assertNotEqual(first["6"]["inputs"]["seed"], other["6"]["inputs"]["seed"])

    def test_size_override_and_filename_prefix(self):
        graph = imagery._inject_workflow(json.loads(json.dumps(self.graph)), "p", "s07", "960x720")
        self.assertEqual((graph["5"]["inputs"]["width"], graph["5"]["inputs"]["height"]), (960, 720))
        self.assertEqual(graph["8"]["inputs"]["filename_prefix"], "easel_s07")

    def test_bad_size_falls_back_to_workflow_default(self):
        graph = imagery._inject_workflow(json.loads(json.dumps(self.graph)), "p", "s01", "auto")
        self.assertEqual(graph["5"]["inputs"]["width"], 960, "工作流默认尺寸应与模板画布一致")

    def test_workflow_without_text_input_raises(self):
        with self.assertRaises(imagery.ImageError):
            imagery._inject_workflow({"1": {"class_type": "SaveImage", "inputs": {}}}, "p", "s01")


class InjectTtsWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.graph = json.loads(TTS_WORKFLOW.read_text(encoding="utf-8"))

    def test_shipped_tts_workflow_matches_cosyvoice_nodes(self):
        classes = [node["class_type"] for node in self.graph.values()]
        self.assertIn("FL_CosyVoice3_SpeakerClone", classes)
        self.assertIn("SaveAudio", classes)

    def test_injects_text_voice_speed_and_prefix(self):
        graph = audio._inject_workflow(
            json.loads(json.dumps(self.graph)), "夜深了。", "s02", voice="VoiceStudio_温情读书", speed=0.9
        )
        node = graph["2"]["inputs"]
        self.assertEqual(node["text"], "夜深了。")
        self.assertEqual(node["speaker_preset"], "VoiceStudio_温情读书")
        self.assertAlmostEqual(node["speed"], 0.9)
        self.assertEqual(graph["3"]["inputs"]["filename_prefix"], "easel_s02")

    def test_seed_fits_comfyui_int32(self):
        graph = audio._inject_workflow(json.loads(json.dumps(self.graph)), "t", "s03")
        seed = graph["2"]["inputs"]["seed"]
        self.assertLessEqual(seed, 2147483647, "ComfyUI 的 seed 输入是 32 位有符号整数")
        self.assertGreaterEqual(seed, 0)

    def test_missing_text_input_raises(self):
        with self.assertRaises(audio.AudioError):
            audio._inject_workflow({"1": {"class_type": "SaveAudio", "inputs": {}}}, "t", "s01")


if __name__ == "__main__":
    unittest.main()


def _tiny_png_b64():
    import base64
    # 标准的 1x1 PNG（ffmpeg 可解码）
    return base64.b64encode(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )).decode("ascii")


def _agnes_ok_response():
    payload = {"data": [{"b64_json": _tiny_png_b64()}]}
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__ = MagicMock(return_value=response)
    response.__exit__ = MagicMock(return_value=False)
    return response


def _agnes_http_429():
    return urllib.error.HTTPError("url", 429, "Too Many Requests", {"Retry-After": "0"}, None)


class AgnesRateLimitTests(unittest.TestCase):
    """429 限流退避重试；单段最终失败不拖垮整批。"""

    def setUp(self):
        import tempfile
        from unittest.mock import patch
        from server import store, workspace
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(workspace, "PROJECTS_DIR", root / "data" / "projects"),
            patch.dict("os.environ", {"IMG_BASE_URL": "http://agnes.test/v1", "IMG_MODEL": "m", "IMG_API_KEY": "k"}),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()
        self.project_id = "agnes-rl-1"
        store.create_project(self.project_id, "限流项目", "sleep-story", "助眠故事", ["scenes"])
        self.project = store.get_project(self.project_id)
        self.segments = [
            {"id": "s01", "index": 1, "text": "月色", "character_count": 2, "warning": None},
            {"id": "s02", "index": 2, "text": "江水", "character_count": 2, "warning": None},
        ]
        self.root = workspace.ensure_project(self.project, self.segments)
        self.config = {"providers": {"image": {"active": "agnes-image", "agnes-image": {"type": "agnes"}}}}
        self.template = {"id": "sleep-story", "name": "睡前故事"}

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)

    def _segment_of(self, request):
        """按请求 payload 里的分镜文案区分段（并发执行顺序不定，不能按调用次数）。"""
        data = json.loads(request.data.decode("utf-8"))
        return "s01" if "月色" in data.get("prompt", "") else "s02"

    def test_429_is_retried_with_backoff(self):
        def handler(request, timeout=0, **kwargs):
            if self._segment_of(request) == "s01":
                raise _agnes_http_429()
            return _agnes_ok_response()

        # s01 永远 429 会让整批失败，这里只测退避重试：给 s01 一次成功机会
        state = {"s01_hits": 0}

        def handler_retry(request, timeout=0, **kwargs):
            if self._segment_of(request) == "s01":
                state["s01_hits"] += 1
                if state["s01_hits"] == 1:
                    raise _agnes_http_429()
            return _agnes_ok_response()

        with patch("urllib.request.urlopen", side_effect=handler_retry), \
             patch.object(imagery.time, "sleep") as sleeper:
            imagery._agnes_images(self.project, self.segments, self.template, self.config, self.root, lambda *_: None)
        self.assertTrue((self.root / "images" / "generated" / "s01.png").stat().st_size > 0)
        self.assertTrue((self.root / "images" / "generated" / "s02.png").stat().st_size > 0)
        self.assertTrue(sleeper.called, "429 后必须退避等待再重试")

    def test_one_dead_segment_does_not_abort_batch(self):
        def handler(request, timeout=0, **kwargs):
            if self._segment_of(request) == "s01":
                raise _agnes_http_429()
            return _agnes_ok_response()

        with patch("urllib.request.urlopen", side_effect=handler), \
             patch.object(imagery.time, "sleep"):
            with self.assertRaises(imagery.ImageError) as ctx:
                imagery._agnes_images(self.project, self.segments, self.template, self.config, self.root, lambda *_: None)
        self.assertIn("s01", str(ctx.exception), "失败段要点名并交给程序化卡兜底")
        self.assertTrue((self.root / "images" / "generated" / "s02.png").stat().st_size > 0,
                        "另一段不受失败段影响，照常出图")


class ImagePoolHardeningTests(unittest.TestCase):
    """生图线程卡死加固：收割侧硬截止 + 心跳日志 + .source 残留清扫。"""

    def setUp(self):
        import tempfile
        from unittest.mock import patch
        from server import store, workspace
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        patchers = [
            patch.object(store, "DATA_DIR", root / "data"),
            patch.object(store, "DB_PATH", root / "data" / "studio.db"),
            patch.object(workspace, "PROJECTS_DIR", root / "data" / "projects"),
            patch.dict("os.environ", {"IMG_BASE_URL": "http://agnes.test/v1", "IMG_MODEL": "m", "IMG_API_KEY": "k"}),
        ]
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        store.init_db()
        store.create_project("pool-hard", "加固项目", "sleep-story", "睡前故事", ["scenes"])
        self.project = store.get_project("pool-hard")
        self.segments = [
            {"id": "s01", "index": 1, "text": "月色", "character_count": 2, "warning": None},
            {"id": "s02", "index": 2, "text": "江水", "character_count": 2, "warning": None},
        ]
        self.root = workspace.ensure_project(self.project, self.segments)
        self.template = {"id": "sleep-story", "name": "睡前故事"}
        self.config = {"providers": {"image": {"active": "agnes-image", "agnes-image": {"type": "agnes"}}}}
        self.logs: list[str] = []
        self.log = lambda msg, *a: self.logs.append(str(msg))

    def tearDown(self):
        self.addCleanup(self.tempdir.cleanup)

    def test_hung_segment_is_abandoned_and_batch_survives(self):
        """一段永远挂起：收割侧到点放弃，另一段照常完成，失败段进入串行重试通道。"""
        import base64 as b64

        def one(segment):
            if segment["id"] == "s01":
                time.sleep(30)  # 模拟 DNS/socket 挂起
                return
            (self.root / "images" / "generated").mkdir(parents=True, exist_ok=True)
            target = self.root / "images" / "generated" / f"{segment['id']}.png"
            target.write_bytes(b64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="))

        failed = imagery._run_image_pool(
            one, self.segments, self.log, label="agnes", workers=2,
            progress_base=20, progress_span=60,
            segment_deadline=1.5, heartbeat=0.5,
        )
        self.assertIn("s01", failed, "挂起段必须被放弃并标记失败")
        self.assertNotIn("s02", failed, "正常段不受挂起段影响")
        self.assertTrue(any("放弃等待" in msg for msg in self.logs), "放弃时必须打日志")
        self.assertTrue(any("仍在等待" in msg for msg in self.logs), "等待期间必须有心跳日志")

    def test_call_with_deadline_raises_on_hang(self):
        with self.assertRaises(imagery.ImageError) as ctx:
            imagery._call_with_deadline(lambda: time.sleep(10), 0.5, what="测试挂起")
        self.assertIn("无响应", str(ctx.exception))

    def test_call_with_deadline_propagates_error(self):
        def boom():
            raise imagery.ImageError("原始错误")
        with self.assertRaises(imagery.ImageError) as ctx:
            imagery._call_with_deadline(boom, 2.0, what="测试报错")
        self.assertEqual(str(ctx.exception), "原始错误")

    def test_stale_sources_swept(self):
        import base64 as b64
        gen = self.root / "images" / "generated"
        gen.mkdir(parents=True, exist_ok=True)
        png_bytes = b64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
        (gen / "s01.png").write_bytes(png_bytes)
        (gen / "s01.source").write_bytes(png_bytes)   # png 已在 -> 应清掉
        (gen / "s02.source").write_bytes(png_bytes)   # png 不在 -> 应保留
        imagery._sweep_stale_sources(gen)
        self.assertFalse((gen / "s01.source").exists(), "png 已转出的 .source 残留必须清掉")
        self.assertTrue((gen / "s02.source").exists(), "还没有 png 的 .source 不能误删")
