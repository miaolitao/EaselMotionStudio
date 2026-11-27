#!/usr/bin/env python3

import json
import os
import shutil
import sys
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from server import providers


def _payload(data: dict):
    response = MagicMock()
    response.read.return_value = json.dumps(data).encode("utf-8")
    response.__enter__ = MagicMock(return_value=response)
    response.__exit__ = MagicMock(return_value=False)
    return response


class ProviderTests(unittest.TestCase):
    def test_api_auth_env_present(self):
        with patch.dict(os.environ, {"DEMO_KEY": "secret"}, clear=False):
            ok, message = providers.check_api_auth("env:DEMO_KEY")
        self.assertTrue(ok)
        self.assertIn("DEMO_KEY", message)

    def test_api_auth_env_missing(self):
        os.environ.pop("MISSING_KEY", None)
        ok, message = providers.check_api_auth("env:MISSING_KEY")
        self.assertFalse(ok)
        self.assertIn("not set", message)

    def test_unknown_provider_type(self):
        result = providers.check_provider("tts", "x", {"type": "nope"}, {})
        self.assertFalse(result["ok"])
        self.assertIn("unknown", result["message"])

    def test_default_config_shape(self):
        self.assertIn("tts", providers.DEFAULT_CONFIG["providers"])
        self.assertIn("image", providers.DEFAULT_CONFIG["providers"])
        self.assertIn("asr", providers.DEFAULT_CONFIG["providers"])

    def test_agnes_reports_every_missing_field(self):
        with patch.dict(os.environ, {"IMG_BASE_URL": "", "IMG_MODEL": "", "IMG_API_KEY": ""}, clear=False):
            ok, message = providers.check_agnes({"endpoint": "", "model": "", "auth": ""})
        self.assertFalse(ok)
        for field in ("base_url", "model", "api_key"):
            self.assertIn(field, message)

    def test_agnes_accepts_literal_values(self):
        response = _payload({"data": [{"id": "agnes-image-2.5-flash"}, {"id": "agnes-image-2.1-flash"}]})
        config = {
            "endpoint": "https://apihub.example.com/v1",
            "model": "agnes-image-2.5-flash",
            "auth": "sk-test",
        }
        with patch("urllib.request.urlopen", return_value=response) as opener:
            ok, message = providers.check_agnes(config)
        self.assertTrue(ok)
        self.assertIn("agnes-image-2.5-flash", message)
        self.assertIn("模型已核对", message)
        self.assertIn("apihub.example.com/v1/models", opener.call_args[0][0].full_url)

    def test_agnes_rejects_model_missing_from_list(self):
        response = _payload({"data": [{"id": "agnes-image-2.1-flash"}]})
        config = {"endpoint": "https://apihub.example.com/v1", "model": "does-not-exist", "auth": "sk-test"}
        with patch("urllib.request.urlopen", return_value=response):
            ok, message = providers.check_agnes(config)
        self.assertFalse(ok)
        self.assertIn("没有模型", message)

    def test_agnes_rejects_bad_key(self):
        error = urllib.error.HTTPError("https://x/v1/models", 401, "unauthorized", {}, None)
        config = {"endpoint": "https://apihub.example.com/v1", "model": "m", "auth": "k"}
        with patch("urllib.request.urlopen", side_effect=error):
            ok, message = providers.check_agnes(config)
        self.assertFalse(ok)
        self.assertIn("拒绝密钥", message)

    def test_llm_probe_actually_calls_chat_completions(self):
        response = _payload({"choices": [{"message": {"content": "pong"}}]})
        config = {
            "type": "llm",
            "endpoint": "https://apihub.example.com/v1",
            "model": "agnes-3.0-flash",
            "auth": "sk-test",
        }
        with patch("urllib.request.urlopen", return_value=response) as opener:
            ok, message = providers.check_llm(config)
        self.assertTrue(ok)
        self.assertIn("实测可用", message)
        request = opener.call_args[0][0]
        self.assertTrue(request.full_url.endswith("/chat/completions"), "必须真的发 chat 请求，而不是只看配置")
        body = json.loads(request.data)
        self.assertEqual(body["model"], "agnes-3.0-flash")
        self.assertGreaterEqual(body["max_tokens"], 1)

    def test_llm_reports_404_as_wrong_base_url(self):
        error = urllib.error.HTTPError("https://x/v1/chat/completions", 404, "not found", {}, None)
        config = {"type": "llm", "endpoint": "https://x", "model": "m", "auth": "k"}
        with patch("urllib.request.urlopen", side_effect=error):
            ok, message = providers.check_llm(config)
        self.assertFalse(ok)
        self.assertIn("/v1", message)

    def test_llm_without_choices_is_not_ok(self):
        response = _payload({"choices": []})
        config = {"type": "llm", "endpoint": "https://x/v1", "model": "m", "auth": "k"}
        with patch("urllib.request.urlopen", return_value=response):
            ok, message = providers.check_llm(config)
        self.assertFalse(ok)
        self.assertIn("choices", message)

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 ffmpeg")
    def test_procedural_really_renders_a_frame(self):
        ok, message = providers.check_procedural("ffmpeg")
        self.assertTrue(ok, message)
        self.assertIn("实测出图", message)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("say"), "需要 macOS say")
    def test_system_tts_really_synthesizes(self):
        ok, message = providers.check_system_tts()
        self.assertTrue(ok, message)
        self.assertIn("实测出声", message)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("say") is not None, "需要 ffmpeg")
    def test_comfyui_reports_missing_model(self):
        response = _payload({"gpu": {}})
        stats = _payload({"devices": [{"name": "mps"}]})
        object_info = _payload({"UNETLoader": {"input": {"required": {"unet_name": [["other.safetensors"], {}]}}}})
        workflow = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "missing.safetensors"}}}
        with patch("urllib.request.urlopen", side_effect=[stats, object_info]):
            ok, message = providers.check_comfyui("http://127.0.0.1:8188", workflow)
        self.assertFalse(ok)
        self.assertIn("missing.safetensors 未安装", message)

    def test_comfyui_reports_ready_models(self):
        stats = _payload({"devices": [{"name": "mps"}]})
        object_info = _payload({"VAELoader": {"input": {"required": {"vae_name": [["v.safetensors"], {}]}}}})
        workflow = {"3": {"class_type": "VAELoader", "inputs": {"vae_name": "v.safetensors"}}}
        with patch("urllib.request.urlopen", side_effect=[stats, object_info]):
            ok, message = providers.check_comfyui("http://127.0.0.1:8188", workflow)
        self.assertTrue(ok)
        self.assertIn("模型已就位", message)

    def test_agnes_rejects_unreachable_endpoint(self):
        config = {"endpoint": "http://127.0.0.1:9/v1", "model": "m", "auth": "k"}
        ok, message = providers.check_agnes(config)
        self.assertFalse(ok)
        self.assertIn("连不上", message)

    def test_check_one_unknown_name(self):
        result = providers.check_one({"providers": {"image": {}}}, "image", "ghost")
        self.assertFalse(result["ok"])

    def test_provider_type_agnes_is_dispatchable(self):
        result = providers.check_provider("image", "agnes_image", {"type": "agnes", "endpoint": "", "model": "", "auth": ""}, {})
        self.assertEqual(result["type"], "agnes")
        self.assertNotIn("unknown", result["message"])


class LightCheckTests(unittest.TestCase):
    """点「测试连接」只要确认通不通：不写文件、不跑合成。"""

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("say"), "需要 macOS say")
    def test_system_voice_accepts_bare_name(self):
        ok, message = providers.check_system_voice({"voice": "Tingting"})
        self.assertTrue(ok, message)
        self.assertIn("say 就绪", message)
        self.assertNotIn("实测出声", message, "轻量自检不应该真的合成音频")

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("say"), "需要 macOS say")
    def test_system_voice_reports_unknown_voice(self):
        ok, message = providers.check_system_voice({"voice": "绝对不存在的音色"})
        self.assertFalse(ok)
        self.assertIn("没有音色", message)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("say"), "需要 macOS say")
    def test_system_voice_empty_uses_default(self):
        ok, message = providers.check_system_voice({})
        self.assertTrue(ok, message)
        self.assertIn("系统默认", message)

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 ffmpeg")
    def test_procedural_light_skips_rendering(self):
        ok, message = providers.check_procedural_light("ffmpeg")
        self.assertTrue(ok, message)
        self.assertIn("分镜卡随时可画", message)
        self.assertNotIn("实测出图", message)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("say"), "需要 macOS say")
    def test_check_provider_defaults_to_light(self):
        light = providers.check_provider("tts", "system_tts", {"type": "system", "voice": "Tingting"}, {})
        deep = providers.check_provider("tts", "system_tts", {"type": "system", "voice": "Tingting"}, {}, deep=True)
        self.assertTrue(light["ok"], light["message"])
        self.assertIn("say 就绪", light["message"])
        self.assertIn("实测出声", deep["message"])

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 ffmpeg")
    def test_check_all_is_light_by_default(self):
        config = {
            "providers": {
                "tts": {"active": "system_tts", "system_tts": {"type": "system", "voice": ""}},
                "image": {"active": "procedural_cards", "procedural_cards": {"type": "procedural"}},
                "asr": {"active": "script_aligned", "script_aligned": {"type": "local"}},
            },
            "runtime": {"ffmpeg_path": "ffmpeg", "ffprobe_path": ""},
        }
        results = providers.check_all(config)
        messages = " ".join(item["message"] for item in results)
        self.assertNotIn("实测出声", messages)
        self.assertNotIn("实测出图", messages)
        self.assertTrue(all(item["ok"] for item in results), messages)


class ApiFormatTests(unittest.TestCase):
    """文案模型有两条接口路线：OpenAI /chat/completions 与 Anthropic /messages。"""

    def test_api_format_aliases(self):
        for value in ("anthropic", "Anthropic Messages", "anthropic_messages", "claude", "messages"):
            self.assertEqual(providers.api_format({"api_format": value}), "anthropic", value)
        for value in ("openai", "OpenAI Chat", "", None, "chat"):
            self.assertEqual(providers.api_format({"api_format": value}), "openai", value)

    def test_normalize_base_adds_v1_once(self):
        self.assertEqual(providers.normalize_base("http://127.0.0.1:3425"), "http://127.0.0.1:3425/v1")
        self.assertEqual(providers.normalize_base("http://127.0.0.1:3425/"), "http://127.0.0.1:3425/v1")
        self.assertEqual(providers.normalize_base("http://127.0.0.1:3425/v1"), "http://127.0.0.1:3425/v1")
        self.assertEqual(providers.normalize_base("https://x/v1/chat/completions"), "https://x/v1/chat/completions")
        self.assertEqual(providers.normalize_base(""), "")

    def test_probe_messages_sends_anthropic_headers(self):
        response = _payload({"content": [{"type": "text", "text": "pong"}], "stop_reason": "end_turn"})
        with patch("urllib.request.urlopen", return_value=response) as opener:
            ok, message = providers.probe_messages("http://127.0.0.1:3425/v1", "m", "magpie")
        self.assertTrue(ok, message)
        self.assertIn("实测可用", message)
        request = opener.call_args[0][0]
        self.assertTrue(request.full_url.endswith("/v1/messages"), request.full_url)
        self.assertEqual(request.headers.get("X-api-key"), "magpie")
        self.assertEqual(request.headers.get("Anthropic-version"), providers.ANTHROPIC_VERSION)

    def test_probe_messages_flags_missing_content(self):
        with patch("urllib.request.urlopen", return_value=_payload({"id": "msg_1"})):
            ok, message = providers.probe_messages("http://127.0.0.1:3425/v1", "m", "k")
        self.assertFalse(ok)
        self.assertIn("content", message)

    def test_check_llm_routes_by_api_format(self):
        config = {
            "type": "llm",
            "api_format": "anthropic",
            "endpoint": "http://127.0.0.1:3425",
            "model": "m",
            "auth": "magpie",
        }
        with patch.object(providers, "probe_messages", return_value=(True, "走 messages")) as messages:
            self.assertEqual(providers.check_llm(config), (True, "走 messages"))
        self.assertEqual(messages.call_args[0][0], "http://127.0.0.1:3425/v1", "裸地址要补上 /v1")
        with patch.object(providers, "probe_chat", return_value=(True, "走 chat")) as chat:
            self.assertEqual(providers.check_llm({**config, "api_format": "openai"}), (True, "走 chat"))
        self.assertTrue(chat.called)



class AuthMaskTests(unittest.TestCase):
    def test_mask_config_hides_real_key_keeps_env_ref(self):
        config = {"providers": {"tts": {
            "cloud_tts": {"type": "api", "auth": "sk-real-secret"},
            "local_x": {"type": "api", "auth": "env:OPENAI_API_KEY"},
            "procedural_cards": {"type": "procedural"},
        }}}
        masked = providers.mask_config(config)
        self.assertEqual(masked["providers"]["tts"]["cloud_tts"]["auth"], providers.AUTH_MASK)
        self.assertEqual(masked["providers"]["tts"]["local_x"]["auth"], "env:OPENAI_API_KEY")
        # 原配置不被改写
        self.assertEqual(config["providers"]["tts"]["cloud_tts"]["auth"], "sk-real-secret")

    def test_restore_saved_auth_restores_masked_and_empty(self):
        previous = {"providers": {"tts": {"cloud_tts": {"auth": "sk-real-secret"}}}}
        config = {"providers": {"tts": {
            "cloud_tts": {"auth": providers.AUTH_MASK},
            "other": {"auth": ""},
        }}}
        restored = providers.restore_saved_auth(config, previous)
        self.assertEqual(restored["providers"]["tts"]["cloud_tts"]["auth"], "sk-real-secret")
        self.assertEqual(restored["providers"]["tts"]["other"]["auth"], "")

    def test_apply_overrides_keeps_saved_auth(self):
        provider = {"type": "api", "auth": "sk-kept", "model": "m1"}
        merged = providers.apply_overrides(provider, {
            "auth": providers.AUTH_MASK, "model": "m2",
        })
        self.assertEqual(merged["auth"], "sk-kept", "哨兵 = 保持已存密钥")
        self.assertEqual(merged["model"], "m2")
        merged = providers.apply_overrides(provider, {"auth": "", "model": "m3"})
        self.assertEqual(merged["auth"], "sk-kept", "留空 = 保持已存密钥")
        self.assertEqual(merged["model"], "m3")
        merged = providers.apply_overrides(provider, {"auth": "sk-new"})
        self.assertEqual(merged["auth"], "sk-new", "显式输入新值才覆盖")


if __name__ == "__main__":
    unittest.main()
