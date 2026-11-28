#!/usr/bin/env python3
"""Render the settings page in Node to catch template regressions.

The settings page is plain string templating, so it runs without a browser.
What matters now: every engine has its own panel with its own 测试/保存 pair, and
the dropdown candidates really come from the catalog payload instead of thin air.
"""


from __future__ import annotations
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "app.js"
START = "/* ---------- settings ---------- */"
SHARED = ("/* ---------- shared：", "/* ---------- projects ---------- */")
END = "function providerOptions(capability) {"

STUBS = """
const state = {
  system: { platform: "macOS", projects_dir: "data/projects" },
  storageSettings: {
    root: "/tmp/easel/projects", default_root: "/tmp/easel/projects",
    customized: false, exists: true, writable: true, projects: 1, legacy_projects: []
  },
  providerHealth: [
    { capability: "image", name: "agnes_image", ok: true, message: "agnes 在线 · agnes-image-2.5-flash" }
  ],
  providerCatalog: {
    generated_at: "2026-11-25T13:50:00+00:00",
    tts: {
      system_tts: { source: "say -v ?", voices: [
        { value: "Tingting", label: "Tingting · zh_CN", locale: "zh_CN", sample: "你好" },
        { value: "Sinji", label: "Sinji · zh_HK", locale: "zh_HK", sample: "你好" }
      ] },
      local_cosyvoice3: {
        source: "ComfyUI http://127.0.0.1:8188", online: true, note: "ComfyUI 在线",
        speakers: ["VoiceStudio_温情读书", "中文女"],
        models: ["CosyVoice3-0.5B", "CosyVoice3-1.5B"],
        devices: ["mps", "cpu"],
        workflows: ["cosyvoice3", "qwen_image_2_1"]
      },
      edge_tts: { source: "edge-tts --list-voices", voices: [
        { value: "zh-CN-XiaoxiaoNeural", label: "zh-CN-XiaoxiaoNeural · Female" }
      ] },
      cloud_tts: {
        source: "OpenAI 固定清单",
        models: ["tts-1", "tts-1-hd", "gpt-4o-mini-tts"],
        voices: ["alloy", "nova"]
      }
    },
    image: {
      procedural_cards: { source: "内置", themes: ["auto", "warm", "cool", "mono"] },
      local_qwen_image: {
        source: "ComfyUI http://127.0.0.1:8188", online: true, note: "ComfyUI 在线",
        unets: ["qwen_image_2_1_fp8.safetensors"],
        clips: ["qwen_2.5_vl_7b_fp8_scaled.safetensors"],
        vaes: ["qwen_image_vae.safetensors"],
        checkpoints: [],
        workflows: ["cosyvoice3", "qwen_image_2_1"]
      },
      agnes_image: {
        source: "https://apihub.agnes-ai.com/v1 /models",
        models: ["agnes-image-2.1-flash", "agnes-image-2.5-flash"],
        image_models: ["agnes-image-2.1-flash", "agnes-image-2.5-flash"],
        text_models: [],
        note: "共 13 个模型"
      },
      cloud_image: { source: "OpenAI 固定清单", models: ["gpt-image-1", "dall-e-3"] }
    },
    text: {
      chat_llm: {
        source: "https://apihub.agnes-ai.com/v1 /models",
        models: ["agnes-3.0-flash"],
        text_models: ["agnes-3.0-flash", "gpt-4o-mini"],
        image_models: [],
        note: "共 13 个模型"
      }
    },
    asr: {
      script_aligned: { source: "内置", models: [] },
      local_whisper: { source: "faster-whisper 预置模型名", installed: false, models: ["tiny", "large-v3-turbo"] }
    }
  },
  providerConfig: {
    runtime: { ffmpeg_path: "ffmpeg", ffprobe_path: "" },
    providers: {
      tts: {
        active: "local_cosyvoice3",
        system_tts: { type: "system", voice: "Tingting", rate: 170 },
        local_cosyvoice3: {
          type: "comfyui", endpoint: "http://127.0.0.1:8188", workflow_path: "",
          voice: "", model_version: "", speed: 0.92
        },
        edge_tts: { type: "local", voice: "zh-CN-XiaoxiaoNeural" },
        cloud_tts: { type: "api", endpoint: "https://api.openai.com/v1", model: "tts-1", voice: "alloy", auth: "env:OPENAI_API_KEY" }
      },
      image: {
        active: "agnes_image",
        procedural_cards: { type: "procedural", theme: "auto" },
        local_qwen_image: {
          type: "comfyui", endpoint: "http://127.0.0.1:8188", workflow_path: "",
          unet: "", clip: "", vae: "", prompt_suffix: "", concurrency: 2
        },
        agnes_image: {
          type: "agnes",
          endpoint: "https://apihub.agnes-ai.com/v1",
          model: "agnes-image-2.5-flash",
          auth: "sk-demo",
          size: "1152x768",
          workers: 3
        },
        cloud_image: { type: "api", endpoint: "https://api.openai.com/v1", model: "gpt-image-1", size: "", auth: "env:OPENAI_API_KEY" }
      },
      text: {
        active: "chat_llm",
        chat_llm: {
          type: "llm",
          api_format: "anthropic",
          endpoint: "https://apihub.agnes-ai.com/v1",
          model: "agnes-3.0-flash",
          auth: "sk-demo",
          temperature: 0.8,
          max_tokens: 1800,
          system_prompt: ""
        }
      },
      asr: {
        active: "script_aligned",
        script_aligned: { type: "local" },
        local_whisper: { type: "faster_whisper", model: "large-v3-turbo", device: "cpu", compute_type: "int8" }
      }
    }
  }
};
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
}
function providerLabel(key) { return key; }
function providerOptions(capability) {
  return Object.keys(capability || {}).filter(key => key !== "active")
    .map(key => `<option value="${key}">${key}</option>`).join("");
}
function providerMessage(item) { return item.message || ""; }
"""

CHECKS = """
const tabs = ["runtime", "tts", "image", "text", "asr"];
const htmlByTab = {};
for (const tab of tabs) {
  state.settingsTab = tab;
  htmlByTab[tab] = renderSettings();
}
const html = tabs.map(tab => htmlByTab[tab]).join("\\n");
function loadStorageSettings() {}
const count = pattern => (html.match(pattern) || []).length;
const checks = {
  "tab 条渲染出来": (htmlByTab.runtime.match(/class="settings-tab /g) || []).length === 5,
  "默认 tab 高亮 runtime": htmlByTab.runtime.includes('class="settings-tab active"'),
  "运行时面板在 runtime tab": htmlByTab.runtime.includes('id="panel-runtime-runtime"'),
  "产物路径在 runtime tab": htmlByTab.runtime.includes('id="projects-root-input"') && htmlByTab.runtime.includes('id="projects-root-migrate"'),
  "体检结果在 runtime tab": htmlByTab.runtime.includes("全部体检结果") && htmlByTab.runtime.includes("agnes 在线"),
  "保存全部配置在 runtime tab": htmlByTab.runtime.includes("saveProviders()"),
  "系统语音面板在 tts tab": htmlByTab.tts.includes('id="panel-tts-system_tts"'),
  "CosyVoice 面板在 tts tab": htmlByTab.tts.includes('id="panel-tts-local_cosyvoice3"'),
  "Edge TTS 面板在 tts tab": htmlByTab.tts.includes('id="panel-tts-edge_tts"'),
  "OpenAI TTS 面板在 tts tab": htmlByTab.tts.includes('id="panel-tts-cloud_tts"'),
  "tts 默认引擎可切换": htmlByTab.tts.includes('id="active-tts"') && htmlByTab.tts.includes("activateProvider('tts'"),
  "分镜卡面板在 image tab": htmlByTab.image.includes('id="panel-image-procedural_cards"'),
  "ComfyUI 生图面板在 image tab": htmlByTab.image.includes('id="panel-image-local_qwen_image"'),
  "agnes 面板在 image tab": htmlByTab.image.includes('id="panel-image-agnes_image"'),
  "GPT Image 面板在 image tab": htmlByTab.image.includes('id="panel-image-cloud_image"'),
  "文案模型面板在 text tab": htmlByTab.text.includes('id="panel-text-chat_llm"'),
  "脚本对齐面板在 asr tab": htmlByTab.asr.includes('id="panel-asr-script_aligned"'),
  "whisper 面板在 asr tab": htmlByTab.asr.includes('id="panel-asr-local_whisper"'),
  "每个引擎都有独立测试": count(/onclick="testPanel\\(/g) === 12,
  "有字段的引擎都能单独保存": count(/onclick="savePanel\\(/g) === 11,
  "系统音色来自本机清单": html.includes("Tingting · zh_CN") && html.includes("Sinji · zh_HK"),
  "Cosy 音色来自节点候选": html.includes("VoiceStudio_温情读书"),
  "Cosy 模型版本可选": html.includes("CosyVoice3-1.5B"),
  "ComfyUI UNet 候选进下拉": html.includes("qwen_image_2_1_fp8.safetensors"),
  "ComfyUI VAE 候选进下拉": html.includes("qwen_image_vae.safetensors"),
  "edge 音色来自 CLI": html.includes("zh-CN-XiaoxiaoNeural"),
  "OpenAI TTS 模型可选": html.includes("gpt-4o-mini-tts"),
  "agnes 模型来自 /models": html.includes("agnes-image-2.1-flash"),
  "文案模型来自 /models": html.includes("gpt-4o-mini"),
  "接口格式可选": html.includes('id="f-text-chat_llm-api_format"') && html.includes("Anthropic Messages（/v1/messages）"),
  "whisper 预置模型可选": html.includes("large-v3-turbo"),
  "当前值不在候选里也保留": html.includes("用引擎默认工作流"),
  "密钥都是密码框": count(/type="password"/g) === 4,
  "候选来源标注出来": html.includes("候选来源"),
  "非法 tab 回退 runtime": (state.settingsTab = "bogus", renderSettings().includes('id="panel-runtime-runtime"')),
  "没有残留模板占位": !html.includes("${")
};
const failed = Object.entries(checks).filter(([, pass]) => !pass).map(([name]) => name);
console.log(JSON.stringify({ failed, total: Object.keys(checks).length }));
process.exit(failed.length ? 1 : 0);
"""


def build_harness() -> str | None:
    source = APP.read_text(encoding="utf-8")
    if START not in source or END not in source:
        return None
    shared_start, shared_end = SHARED
    shared = source[source.index(shared_start): source.index(shared_end)]
    return STUBS + shared + source[source.index(START): source.index(END)] + CHECKS


class SettingsRenderTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "需要 node 才能跑前端渲染冒烟测试")
    def test_settings_renders_every_engine_panel(self):
        harness = build_harness()
        self.assertIsNotNone(harness, "app.js 里找不到设置页渲染段落，测试锚点需要更新")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings_check.js"
            path.write_text(harness, encoding="utf-8")
            result = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, f"设置页渲染失败：{result.stdout}{result.stderr}")
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["failed"], [], f"未通过的检查：{payload['failed']}")
        self.assertEqual(payload["total"], 36)


if __name__ == "__main__":
    unittest.main()
