#!/usr/bin/env python3
"""Smoke-test the generate-wizard renderer by executing it in Node.

The wizard is plain string templating, so it can be rendered outside a browser
with a small stub environment. This catches template regressions (leaked
project/script preparation steps, wrong step count, missing per-step engine
picker) that the Python tests cannot see.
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
SHARED_START = "/* ---------- shared：设置页和项目页都要用的下拉工具 ---------- */"
START = "/* ---------- generate：八步生成向导（只认已写好文案的项目） ---------- */"
END = "function renderOutputPanel(project) {"

STUBS = """
const stepGuides = {};
const state = {
  selectedProject: {
    id: "demo", name: "测试项目", template_name: "睡前故事", template_id: "sleep-story",
    script: "第一段内容。\\n\\n第二段内容。", segments: [], running: false, status: "draft",
    output: {}, progress: { completed: 0, total: 8 },
    settings: { tts_provider: "", image_provider: "", text_provider: "" },
    providers: { text: "chat_llm", tts: "local_cosyvoice3", image: "agnes_image", asr: "local_whisper" }
  },
  projects: [{ id: "demo", name: "测试项目" }],
  jobs: ["opening","tts","scenes","timeline","render","mux","qc","publish_pack"].map((step, i) => ({
    id: "j" + i, project_id: "demo", step, state: "pending", progress: 0, message: ""
  })),
  templates: [{ id: "sleep-story", name: "睡前故事", canvas: { width: 960, height: 720, fps: 30, ratio: "4:3" } }],
  providerConfig: {
    providers: {
      tts: { active: "system_tts", system_tts: { type: "system" }, local_cosyvoice3: { type: "comfyui" } },
      image: {
        active: "procedural_cards",
        procedural_cards: { type: "procedural" },
        local_qwen_image: { type: "comfyui" },
        agnes_image: { type: "agnes" }
      },
      text: { active: "chat_llm", chat_llm: { type: "llm" } }
    }
  },
  scriptBrief: "",
  scriptTarget: 20,
  scriptGenerating: false,
  scriptError: "",
  wizardStep: null,
  scriptDraft: null,
  scrollWizard: false
};
function stepLabel(step) { return step; }
function hasScript(project) { return Boolean(project && String(project.script || "").trim()); }
function providerLabel(key) { return key; }
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
}
function renderOutputPanel() { return ""; }
function renderLogPanel() { return ""; }
function setRoute() {}
function showCreate() {}
function selectProject() {}
function runJob() {}
function setStepProvider() {}
function openLog() {}
function render() {}
const document = { querySelector: () => null, getElementById: () => null };
"""

CHECKS = """
const html = renderGenerate();
state.wizardStep = "scenes";
const scenes = renderGenerate();
state.wizardStep = "tts";
const tts = renderGenerate();
state.wizardStep = "scenes";
state.jobs.forEach((job, i) => { job.state = i === 1 ? "running" : "pending"; });
const parallel = renderGenerate();
state.wizardStep = "timeline";
const parallelTl = renderGenerate();
state.jobs.forEach((job) => { job.state = "pending"; });
state.jobs.forEach((job, i) => { job.state = "succeeded"; });
const done = renderGenerate();
state.selectedProject.script = "   ";
const noScript = renderGenerate();
const checks = {
  "共 8 步": html.includes("共 8 步"),
  "不再有准备阶段": !html.includes("准备阶段") && !html.includes("建项目"),
  "不再内嵌文案编辑器": !html.includes('id="wizardScript"'),
  "不再内嵌 AI 起草": !html.includes('id="scriptBrief"'),
  "有项目工作台返回入口": html.includes("setRoute('project')"),
  "第 1 步是片头": html.includes("第 1 / 8 步"),
  "生图步骤可选引擎": scenes.includes("setStepProvider('image_provider'"),
  "配音步骤可选引擎": tts.includes("setStepProvider('tts_provider'"),
  "引擎选项含 API 与本地": scenes.includes("agnes_image") && scenes.includes("local_qwen_image"),
  "全部完成引导去质检": done.includes("去质量检测") && done.includes("去发布中心"),
  "无文案不发向导": noScript.includes("这个项目还没有文案"),
  "旁白进行时分镜可并行启动": parallel.includes("并行执行") && parallel.includes("runJob('j2')"),
  "旁白进行时时间轴仍锁定": parallelTl.includes("等当前任务完成")
};
const failed = Object.entries(checks).filter(([, pass]) => !pass).map(([name]) => name);
console.log(JSON.stringify({ failed, total: Object.keys(checks).length }));
process.exit(failed.length ? 1 : 0);
"""


def build_harness() -> str | None:
    source = APP.read_text(encoding="utf-8")
    if START not in source or END not in source or SHARED_START not in source:
        return None
    shared_start = source.index(SHARED_START)
    shared_end = source.index("/* ----------", shared_start + 10)
    shared = source[shared_start:shared_end]
    section = source[source.index(START): source.index(END)]
    return STUBS + shared + section + CHECKS


class WizardRenderTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "需要 node 才能跑前端渲染冒烟测试")
    def test_wizard_only_contains_generation_steps(self):
        harness = build_harness()
        self.assertIsNotNone(harness, "app.js 里找不到向导渲染段落，测试锚点需要更新")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wizard_check.js"
            path.write_text(harness, encoding="utf-8")
            result = subprocess.run(
                ["node", str(path)], capture_output=True, text=True, timeout=30
            )
        self.assertEqual(result.returncode, 0, f"渲染检查失败：{result.stdout}{result.stderr}")
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["failed"], [], f"未通过的检查：{payload['failed']}")
        self.assertEqual(payload["total"], 13)


if __name__ == "__main__":
    unittest.main()
