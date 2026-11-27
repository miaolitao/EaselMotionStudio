#!/usr/bin/env python3
"""Script generation: prompt shape, clean-up and API failure handling."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from server import scriptwriter

PROJECT = {"id": "p1", "name": "月夜小屋", "template_id": "sleep-story", "script": ""}
TEMPLATE = {"id": "sleep-story", "name": "睡前故事"}

CONFIG = {
    "providers": {
        "text": {
            "active": "chat_llm",
            "chat_llm": {
                "type": "llm",
                "endpoint": "https://apihub.agnes-ai.com/v1",
                "model": "agnes-3.0-flash",
                "auth": "sk-test",
                "temperature": 0.8,
                "max_tokens": 1800,
                "system_prompt": "",
            },
        }
    }
}


def _response(content: str, create_mock: bool = False):
    # generate() 现在会校验 sleep-story 的固定收尾标记，桩回复统一带上。
    content = f"{content}\n\n晚风替你守着。\n\n明晚这时候，接着听。"
    payload = {"choices": [{"message": {"content": content}}]}
    response = MagicMock()
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__ = MagicMock(return_value=response)
    response.__exit__ = MagicMock(return_value=False)
    return response


class CleanScriptTests(unittest.TestCase):
    def test_strips_fence_heading_and_numbering(self):
        raw = "```markdown\n# 标题\n1. 第一段内容。\n\n第二段内容。\n```"
        self.assertEqual(scriptwriter.clean_script(raw), "第一段内容。\n\n第二段内容。")

    def test_keeps_paragraph_breaks(self):
        raw = "第一段。\n\n第二段。\n\n\n\n第三段。"
        self.assertEqual(scriptwriter.clean_script(raw), "第一段。\n\n第二段。\n\n第三段。")

    def test_removes_bullet_prefixes(self):
        raw = "一、开头一句。\n2) 中间一句。\n第三段：收尾一句。"
        cleaned = scriptwriter.clean_script(raw)
        self.assertNotIn("一、", cleaned)
        self.assertNotIn("2)", cleaned)
        self.assertNotIn("第三段：", cleaned)
        self.assertIn("开头一句。", cleaned)

    def test_keeps_text_that_merely_contains_ordinals(self):
        raw = "他走到第二段台阶上，抬头看见月亮。"
        self.assertEqual(scriptwriter.clean_script(raw), raw)


class PromptTests(unittest.TestCase):
    def test_prompt_carries_brief_duration_and_style(self):
        system, user, expected = scriptwriter.build_prompt(
            PROJECT, TEMPLATE, {}, "一个怕黑的小男孩", 60
        )
        self.assertIn("只输出正文", system)
        self.assertIn("一个怕黑的小男孩", user)
        self.assertIn("60 秒", user)
        self.assertIn("睡前故事风格", user)
        # sleep-story 按 0.8× 有效语速标定：60s × 3.5 字/秒
        self.assertEqual(expected, 210)

    def test_sleep_story_prompt_carries_template_skeleton(self):
        _, user, expected = scriptwriter.build_prompt(
            PROJECT, TEMPLATE, {}, "一个怕黑的小男孩", 1800
        )
        self.assertIn("结构骨架", user)
        # 骨架不再要求第一段写报题钩子，而是明确禁止复读片头口播
        self.assertIn("报题句", user)
        self.assertNotIn("第一段只有一句 8 秒能念完的报题钩子", user)
        self.assertIn("开场钩子", user)
        self.assertIn("全片预告", user)
        self.assertIn("晚风替你守着", user)
        self.assertIn("统一天下", user)          # 合规铁律进提示词
        self.assertIn("据记载", user)
        self.assertEqual(expected, 6300)  # 1800s × 3.5 字/秒

    def test_template_script_rules_are_injected_with_real_announcement(self):
        template = {
            **TEMPLATE,
            "script_rules": "片头报题规则：固定片头口播已经念过「今天咱们聊，{topic}。」，正文严禁复读。",
        }
        _, user, _ = scriptwriter.build_prompt(PROJECT, template, {}, "夜色", 60)
        self.assertIn("今天咱们聊，月夜小屋。", user)  # {topic} 替换成真实报题句
        self.assertIn("正文严禁复读", user)

    def test_registry_sleep_story_declares_script_rules(self):
        registry_path = Path(__file__).resolve().parents[1] / "templates" / "registry.json"
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        tpl = next(t for t in registry["templates"] if t["id"] == "sleep-story")
        self.assertIn("script_rules", tpl)
        self.assertIn("{topic}", tpl["script_rules"])

    def test_generic_prompt_has_no_skeleton(self):
        other = {**TEMPLATE, "id": "explainer", "name": "科普解说"}
        _, user, _ = scriptwriter.build_prompt(PROJECT, other, {}, "电池原理", 60)
        self.assertNotIn("结构骨架", user)
        self.assertIn("第一段直接抛钩子", user)

    def test_system_prompt_is_appended(self):
        system, _, _ = scriptwriter.build_prompt(
            PROJECT, TEMPLATE, {"system_prompt": "用四川话的语气写"}, "", 30
        )
        self.assertIn("四川话", system)

    def test_duration_is_clamped(self):
        self.assertEqual(scriptwriter._clamp_seconds(0), scriptwriter.MIN_SECONDS)
        self.assertEqual(scriptwriter._clamp_seconds(99999), scriptwriter.MAX_SECONDS)
        self.assertEqual(scriptwriter._clamp_seconds("abc"), scriptwriter.DEFAULT_SECONDS)


class GenerateTests(unittest.TestCase):
    def test_missing_config_raises_readable_error(self):
        empty = {"providers": {"text": {"active": "chat_llm", "chat_llm": {"type": "llm"}}}}
        with patch.dict(os.environ):
            for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
                os.environ.pop(key, None)
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate(PROJECT, TEMPLATE, empty)
        self.assertIn("未配置", str(ctx.exception))

    def test_non_llm_provider_is_rejected(self):
        config = {"providers": {"text": {"active": "template", "template": {"type": "template"}}}}
        with self.assertRaises(scriptwriter.ScriptError) as ctx:
            scriptwriter.generate(PROJECT, TEMPLATE, config)
        self.assertIn("不支持生成", str(ctx.exception))

    def test_generate_returns_segmented_script(self):
        content = "第一段写得长一点，把画面立起来。\n\n第二段推进情绪。\n\n第三段落到安睡。"
        with patch("urllib.request.urlopen", return_value=_response(content)) as opener:
            result = scriptwriter.generate(PROJECT, TEMPLATE, CONFIG, "月夜", 45)
        # 3 个正文段 + _response 桩统一补的固定收尾 2 段
        self.assertEqual(result["segments"], 5)
        self.assertEqual(result["model"], "agnes-3.0-flash")
        self.assertIn("月夜", result["brief"])
        request = opener.call_args[0][0]
        self.assertTrue(request.full_url.endswith("/chat/completions"))
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "agnes-3.0-flash")
        self.assertEqual(payload["messages"][0]["role"], "system")

    def test_http_401_maps_to_key_error(self):
        import urllib.error

        error = urllib.error.HTTPError("https://x/v1/chat/completions", 401, "unauthorized", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate(PROJECT, TEMPLATE, CONFIG, "", 30)
        self.assertIn("拒绝密钥", str(ctx.exception))

    def test_empty_answer_is_reported(self):
        with patch("urllib.request.urlopen", return_value=_json_response({"choices": [{"message": {"content": "   "}}]})):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate(PROJECT, TEMPLATE, CONFIG, "", 30)
        self.assertIn("空内容", str(ctx.exception))


def _json_response(payload: dict):
    response = MagicMock()
    response.headers = {"Content-Type": "application/json"}
    response.read.return_value = json.dumps(payload).encode("utf-8")
    response.__enter__ = MagicMock(return_value=response)
    response.__exit__ = MagicMock(return_value=False)
    return response


def _sse_response(lines: list[bytes]):
    """流式响应桩：支持 with 语句和逐行迭代（scriptwriter 的 SSE 解析靠它）。"""
    response = MagicMock()
    response.headers = {"Content-Type": "text/event-stream"}
    response.__iter__.return_value = iter(lines)
    response.__enter__ = MagicMock(return_value=response)
    response.__exit__ = MagicMock(return_value=False)
    return response


def _openai_sse(text_parts: list[str], finish_reason: str = "stop") -> list[bytes]:
    lines = []
    for part in text_parts:
        chunk = {"choices": [{"delta": {"content": part}, "finish_reason": None}]}
        lines.append(f"data: {json.dumps(chunk, ensure_ascii=False)}\n".encode("utf-8"))
    end = {"choices": [{"delta": {}, "finish_reason": finish_reason}]}
    lines.append(f"data: {json.dumps(end, ensure_ascii=False)}\n".encode("utf-8"))
    lines.append(b"data: [DONE]\n")
    lines.append(b"\n")
    return lines


FULL_TEXT = "夜色落下来。\n\n月亮爬上窗台。\n\n晚风替你守着。\n\n明晚这时候，接着听。"


class StreamingTests(unittest.TestCase):
    """流式起草：SSE 逐块回调，截断靠最后一帧 finish_reason 检测。"""

    def test_openai_stream_calls_on_delta_and_returns_clean_script(self):
        deltas: list[str] = []
        parts = ["夜色落下来。\n\n", "月亮爬上窗台。\n\n晚风", "替你守着。\n\n明晚这时候，接着听。"]
        with patch("urllib.request.urlopen", return_value=_sse_response(_openai_sse(parts))):
            result = scriptwriter.generate_streaming(PROJECT, TEMPLATE, CONFIG, "月夜", 30, on_delta=deltas.append)
        self.assertEqual("".join(deltas), FULL_TEXT, "on_delta 必须按顺序收到全部原始增量")
        self.assertEqual(result["script"], FULL_TEXT)
        self.assertGreater(result["chars"], 0)
        self.assertGreaterEqual(result["segments"], 3)

    def test_stream_payload_uses_stream_true(self):
        with patch("urllib.request.urlopen", return_value=_sse_response(_openai_sse(["正文"]))) as opener:
            with self.assertRaises(scriptwriter.ScriptError):
                scriptwriter.generate_streaming(PROJECT, TEMPLATE, CONFIG, "", 30)
        body = json.loads(opener.call_args[0][0].data)
        self.assertTrue(body["stream"])

    def test_truncated_stream_raises(self):
        with patch("urllib.request.urlopen", return_value=_sse_response(_openai_sse(["写了一半"], finish_reason="length"))):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate_streaming(PROJECT, TEMPLATE, CONFIG, "", 30)
        self.assertIn("max_token", str(ctx.exception))

    def test_stream_missing_ending_mark_raises(self):
        with patch("urllib.request.urlopen", return_value=_sse_response(_openai_sse(["写了一段没有收尾。"]))):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate_streaming(PROJECT, TEMPLATE, CONFIG, "", 30)
        self.assertIn("固定结尾", str(ctx.exception))

    def test_anthropic_stream_deltas_and_stop_reason(self):
        deltas: list[str] = []
        lines = [
            f"data: {json.dumps({'type': 'content_block_delta', 'delta': {'text': FULL_TEXT}})}\n".encode("utf-8"),
            f"data: {json.dumps({'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'}})}\n".encode("utf-8"),
            b"\n",
        ]
        with patch("urllib.request.urlopen", return_value=_sse_response(lines)):
            result = scriptwriter.generate_streaming(
                PROJECT, TEMPLATE, _config("anthropic"), "月夜", 30, on_delta=deltas.append
            )
        self.assertEqual("".join(deltas), FULL_TEXT)
        self.assertEqual(result["script"], FULL_TEXT)

    def test_anthropic_stream_truncated_by_stop_reason(self):
        lines = [
            f"data: {json.dumps({'type': 'content_block_delta', 'delta': {'text': '写到一半'}})}\n".encode("utf-8"),
            f"data: {json.dumps({'type': 'message_delta', 'delta': {'stop_reason': 'max_tokens'}})}\n".encode("utf-8"),
            b"\n",
        ]
        with patch("urllib.request.urlopen", return_value=_sse_response(lines)):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate_streaming(PROJECT, TEMPLATE, _config("anthropic"), "", 30)
        self.assertIn("max_token", str(ctx.exception))


def _config(api_format: str, endpoint: str = "http://127.0.0.1:3425") -> dict:
    return {
        "providers": {
            "text": {
                "active": "chat_llm",
                "chat_llm": {
                    "type": "llm",
                    "api_format": api_format,
                    "endpoint": endpoint,
                    "model": "workbuddy-ai/deepseek-v4.1-flash-sg",
                    "auth": "magpie",
                    "temperature": 0.8,
                    "max_tokens": 1800,
                    "system_prompt": "",
                },
            }
        }
    }


class AnthropicFormatTests(unittest.TestCase):
    """本地网关（magpie）走的是 Anthropic Messages，不是 /chat/completions。"""

    def test_posts_to_v1_messages_with_system_field(self):
        payload = {
            "content": [
                {"type": "thinking", "thinking": "先想一下怎么开头"},
                {"type": "text", "text": "第一段把画面立起来。\n\n第二段落到安睡。\n\n晚风替你守着。\n\n明晚这时候，接着听。"},
            ],
            "stop_reason": "end_turn",
        }
        with patch("urllib.request.urlopen", return_value=_json_response(payload)) as opener:
            result = scriptwriter.generate(PROJECT, TEMPLATE, _config("anthropic"), "月夜", 30)
        request = opener.call_args[0][0]
        self.assertTrue(request.full_url.endswith("/v1/messages"), request.full_url)
        self.assertEqual(request.headers.get("X-api-key"), "magpie")
        self.assertEqual(request.headers.get("Anthropic-version"), "2023-06-01")
        body = json.loads(request.data)
        self.assertIn("system", body, "Anthropic 的 system 是独立字段，不是 messages 里的 role")
        self.assertEqual([m["role"] for m in body["messages"]], ["user"])
        self.assertEqual(body["max_tokens"], 8000, "预算兜底 8000，给推理型模型的 thinking 留足余量")
        self.assertEqual(result["segments"], 4)

    def test_thinking_blocks_are_skipped(self):
        payload = {"content": [{"type": "thinking", "thinking": "不应该出现在正文里"}]}
        with patch("urllib.request.urlopen", return_value=_json_response(payload)):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate(PROJECT, TEMPLATE, _config("anthropic"), "", 30)
        self.assertIn("空内容", str(ctx.exception))

    def test_missing_content_array_is_reported(self):
        with patch("urllib.request.urlopen", return_value=_json_response({"id": "msg_1"})):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate(PROJECT, TEMPLATE, _config("anthropic"), "", 30)
        self.assertIn("content", str(ctx.exception))

    def test_bare_host_gets_v1_prepended(self):
        payload = {"content": [{"type": "text", "text": "一段话。\n\n晚风替你守着。\n\n明晚这时候，接着听。"}]}
        with patch("urllib.request.urlopen", return_value=_json_response(payload)) as opener:
            scriptwriter.generate(PROJECT, TEMPLATE, _config("anthropic", "http://127.0.0.1:3425"), "", 30)
        self.assertEqual(opener.call_args[0][0].full_url, "http://127.0.0.1:3425/v1/messages")

    def test_reasoning_only_reply_is_empty_not_a_crash(self):
        payload = {"choices": [{"message": {"content": None, "reasoning_content": "想了很久"}}]}
        with patch("urllib.request.urlopen", return_value=_json_response(payload)):
            with self.assertRaises(scriptwriter.ScriptError) as ctx:
                scriptwriter.generate(PROJECT, TEMPLATE, _config("openai"), "", 30)
        self.assertIn("空内容", str(ctx.exception))



class SseContentTypeTests(unittest.TestCase):
    def test_non_sse_response_raises_script_error(self):
        """网关 HTTP 200 + JSON 错误体：直接报错，而不是解析出空流。"""
        from server import scriptwriter

        class FakeResponse:
            def __init__(self):
                self.headers = {"Content-Type": "application/json"}

            def read(self):
                return json.dumps({"error": {"message": " insufficient_quota"}}).encode()

            def close(self):
                pass

        with patch.object(scriptwriter.urllib.request, "urlopen", return_value=FakeResponse()):
            with self.assertRaises(scriptwriter.ScriptError) as caught:
                scriptwriter._open_sse_stream("http://gw/chat/completions", {}, {})
        self.assertIn("SSE", str(caught.exception))
        self.assertIn("insufficient_quota", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
