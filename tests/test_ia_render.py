#!/usr/bin/env python3
"""信息架构回归测试：项目 → 文案 → 生成向导 → 质检 → 人工发布。

三件事必须守住：
1. 侧边栏没有「生成向导」，因为它属于某个项目，不能脱离项目进入；
2. 项目工作台是生成文案的地方，文案没保存前进不了生成向导；
3. 发布由人确认：可以在发布中心一键发到已登录平台，也可以手动补记「已发布」。
"""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "app.js"

PROJECT = ("/* ---------- project：文案 → 生成向导 → 质检 → 发布 ---------- */",
           "/* ---------- generate：")
GENERATE = ("/* ---------- generate：八步生成向导（只认已写好文案的项目） ---------- */",
            "function renderOutputPanel(project) {")
DELIVERY = ("/* ---------- 交付阶段公用导航：时间轴 → 质检 → 发布 ---------- */",
            "/* ---------- qc ---------- */")
PUBLISH = ("/* ---------- publish ---------- */", "/* ---------- settings ---------- */")
SHARED = ("/* ---------- shared：", "/* ---------- projects ---------- */")

STUBS = """
const stateLabels = { pending: "等待", running: "进行中", succeeded: "完成", failed: "失败" };
const statusLabels = { draft: "草稿", in_progress: "制作中", running: "制作中", qc_ready: "待发布", published: "已发布", done: "已完成", failed: "失败" };
const state = {
  selectedProject: null,
  projects: [],
  jobs: [],
  templates: [{ id: "sleep-story", name: "睡前故事", canvas: { width: 960, height: 720, fps: 30, ratio: "4:3" } }],
  providerConfig: {
    providers: {
      tts: { active: "system_tts", system_tts: { type: "system" }, local_cosyvoice3: { type: "comfyui" } },
      image: { active: "procedural_cards", procedural_cards: { type: "procedural" }, agnes_image: { type: "agnes" } },
      text: { active: "chat_llm", chat_llm: { type: "llm" } }
    }
  },
  providerResolved: { text: { model: "agnes-3.0-flash" } },
  providerCatalog: {
    tts: {
      system_tts: { voices: [{ value: "Tingting", label: "Tingting · zh_CN" }] },
      local_cosyvoice3: { speakers: ["VoiceStudio_温情读书", "中文女"], models: [], workflows: [] },
      edge_tts: { voices: [] },
      cloud_tts: { models: [], voices: [] }
    }
  },
  providerHealth: [],
  accounts: { accounts: [
    { platform: "douyin", name: "抖音", publish: "video", logged_in: true },
    { platform: "xiaohongshu", name: "小红书", publish: "video", logged_in: true },
    { platform: "bilibili", name: "B站", publish: "video", logged_in: false }
  ] },
  accountWhoami: { douyin: { loggedIn: true }, xiaohongshu: { loggedIn: true }, bilibili: { loggedIn: false } },
  publishPicked: ["douyin"],
  scriptBrief: "", scriptTarget: 20, scriptGenerating: false, scriptError: "",
  scriptDraft: null, wizardStep: null, scrollWizard: false
};
state.jobs = ["opening", "tts", "scenes", "timeline", "render", "mux", "qc", "publish_pack"].map((step, i) => ({
  id: "j" + i, project_id: "p1", step, state: "pending", progress: 0, message: ""
}));
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
}
function stepLabel(step) { return step; }
function providerLabel(key) { return key; }
function hasScript(project) { return Boolean(project && String(project.script || "").trim()); }
function pendingRelease(project) { return project?.status === "published" || Boolean(project?.output?.release); }
function formatTime() { return "3月2日 10:00"; }
function formatDuration(value) { return `${Math.round(Number(value) || 0)}s`; }
function mediaUrlForProject() { return ""; }
function statusPillTone(status) {
  if (["published", "qc_ready", "done"].includes(status)) return "done";
  if (status === "failed") return "failed";
  return "";
}
function setRoute() {}
function showToast() {}
function showCreate() {}
function selectProject() {}
function runJob() {}
function setStepProvider() {}
function openLog() {}
function render() {}
function refresh() {}
function api() { return Promise.resolve({}); }
function renderOutputPanel() { return ""; }
function renderLogPanel() { return ""; }
const document = { querySelector: () => null, getElementById: () => null };
"""

CHECKS = """
function project(overrides) {
  return Object.assign({
    id: "p1", name: "测试项目", template_name: "睡前故事", template_id: "sleep-story",
    script: "", segments: [], running: false, status: "draft",
    settings: { tts_provider: "", image_provider: "", text_provider: "" },
    providers: { text: "chat_llm", tts: "local_cosyvoice3", image: "agnes_image", asr: "local_whisper" },
    output: {}, progress: { completed: 0, total: 8 },
    updated_at: "2026-03-02T10:00:00Z"
  }, overrides || {});
}
state.selectedProject = project();
const blank = renderProject();
const filled = renderProject.call(null) && (() => {
  state.selectedProject = project({ script: "第一段。\\\\n\\\\n第二段。", segments: [{ character_count: 8, text: "第一段。" }, { character_count: 8, text: "第二段。" }] });
  return renderProject();
})();
const voiceWarn = (() => {
  state.selectedProject = project({
    script: "第一段。",
    settings: { tts_provider: "", image_provider: "", text_provider: "", voice: "Tingting" }
  });
  return renderProject();
})();
state.selectedProject = project({ script: "第一段。", output: { video_url: "/v.mp4", qc: { status: "pass" }, publish: { pack_url: "/p.zip", title: "标题" } }, status: "qc_ready", progress: { completed: 8, total: 8 } });
const publishPending = renderPublish();
state.selectedProject = project({ script: "第一段。", output: { video_url: "/v.mp4", qc: { status: "pass" }, publish: { pack_url: "/p.zip", title: "标题" }, release: { released_at: "2026-03-02T10:00:00Z", channels: ["抖音"], title: "标题", duration: 61 } }, status: "published", progress: { completed: 8, total: 8 } });
const publishDone = renderPublish();
const checks = {
  "项目工作台有文案编辑器": blank.includes('id="scriptEditor"'),
  "项目工作台有 AI 起草": blank.includes('id="scriptBrief"') && blank.includes("generateScriptDraft()"),
  "无文案时进向导按钮禁用": /disabled>\\s*保存后进入生成向导/.test(blank),
  "有文案时可进向导": filled.includes("保存并进入生成向导") && !/disabled>\\s*保存并进入生成向导/.test(filled),
  "流水线四段": ["生成文案", "生成向导", "质量检测", "发布中心"].every(label => filled.includes(label)),
  "有文案时提示生成向导进度": filled.includes("0/8 步"),
  "项目内可切引擎": blank.includes("setStepProvider('text_provider'") && blank.includes("setStepProvider('tts_provider'") && blank.includes("setStepProvider('image_provider'"),
  "交付导航含三段": publishPending.includes("成片时间轴") && publishPending.includes("质量检测") && publishPending.includes("发布中心"),
  "待发布时可一键发布到平台": publishPending.includes("runPublish()") && publishPending.includes("发布到已选平台"),
  "发布页有平台分发与账号入口": publishPending.includes("一键发布到平台") && publishPending.includes("账号登录"),
  "手动发布可补记": publishPending.includes("releaseVideo()") && publishPending.includes("记为已发布"),
  "发布需选渠道": publishPending.includes('id="releaseNote"') && !publishPending.includes("release-channel") && publishPending.includes("抖音"),
  "抖音快手排前两且默认勾选": (() => {
    const accounts = [
      { platform: "xiaohongshu", name: "小红书", publish: "video", publish_supported: true, loggedIn: true },
      { platform: "bilibili", name: "B站", publish: "video", publish_supported: true, loggedIn: true },
      { platform: "douyin", name: "抖音", publish: "video", publish_supported: true, loggedIn: true },
      { platform: "kuaishou", name: "快手", publish: "video", publish_supported: true, loggedIn: true }
    ];
    const saved = state.accounts;
    state.accounts = { accounts };
    const html = renderPublishPlatforms();
    state.accounts = saved;
    const order = [...html.matchAll(/pp-name">([^<]+)</g)].map(match => match[1]);
    const picked = defaultPublishPicked(accounts);
    return order[0] === "抖音" && order[1] === "快手" && order.length === 4
      && picked.length === 2 && picked.includes("douyin") && picked.includes("kuaishou");
  })(),
  "发布页也能看账号身份并校验退出": (() => {
    const accounts = [
      { platform: "douyin", name: "抖音", publish: "video", publish_supported: true, loggedIn: true },
      { platform: "kuaishou", name: "快手", publish: "video", publish_supported: true, loggedIn: false }
    ];
    const saved = state.accounts;
    const savedWho = state.accountWhoami;
    state.accounts = { accounts };
    state.accountWhoami = { douyin: { loggedIn: true, name: "晚风讲史", avatar: "" } };
    const html = renderPublishPlatforms();
    state.accounts = saved;
    state.accountWhoami = savedWho;
    return html.includes("晚风讲史")
      && html.includes("verifyAccount('douyin')") && html.includes("logoutAccount('douyin')")
      && !html.includes("verifyAccount('kuaishou')")
      && html.includes("未登录");
  })(),
  "已发布可撤回": publishDone.includes("revokeRelease()") && publishDone.includes("撤回发布"),
  "已发布显示时间": publishDone.includes("已发布"),
  "音色是下拉且来自引擎清单": blank.includes('<select id="scriptVoice">') && blank.includes("VoiceStudio_温情读书"),
  "音色与引擎不匹配会提示": voiceWarn.includes("不在") && voiceWarn.includes("Tingting")
};
const failed = Object.entries(checks).filter(([, pass]) => !pass).map(([name]) => name);
console.log(JSON.stringify({ failed, total: Object.keys(checks).length }));
process.exit(failed.length ? 1 : 0);
"""


def section(source: str, anchor: tuple[str, str]) -> str:
    start, end = anchor
    if start not in source or end not in source:
        raise AssertionError(f"找不到测试锚点：{start}")
    return source[source.index(start): source.index(end)]


def build_harness() -> str:
    source = APP.read_text(encoding="utf-8")
    return (
        STUBS
        + section(source, SHARED)
        + section(source, PROJECT)
        + section(source, GENERATE)
        + section(source, DELIVERY)
        + section(source, PUBLISH)
        + CHECKS
    )


class InformationArchitectureTests(unittest.TestCase):
    def test_sidebar_keeps_wizard_out(self):
        source = APP.read_text(encoding="utf-8")
        block = source[source.index("const navGroups = ["): ]
        block = block[: block.index("];") + 2]
        self.assertNotIn("generate", block, "生成向导不该出现在侧边栏一级菜单")
        self.assertIn("timeline", block)
        self.assertIn("publish", block)

    def test_wizard_requires_project_and_script(self):
        source = APP.read_text(encoding="utf-8")
        guard = source[source.index("function setRoute(route) {"): ]
        guard = guard[: guard.index("\n}\n") + 3]
        self.assertIn("drillRoutes.has(route)", guard, "下钻路由必须校验已选项目")
        self.assertIn('target === "generate"', guard, "生成向导必须校验文案")
        self.assertTrue(re.search(r"setRoute\('script'\)|setRoute\(\"script\"\)", source) is None,
                        "旧的 script 路由已经并入项目工作台，不应再被引用")

    @unittest.skipUnless(shutil.which("node"), "需要 node 才能跑前端渲染冒烟测试")
    def test_project_and_publish_render(self):
        harness = build_harness()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ia_check.js"
            path.write_text(harness, encoding="utf-8")
            result = subprocess.run(["node", str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, f"渲染检查失败：{result.stdout}{result.stderr}")
        payload = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["failed"], [], f"未通过的检查：{payload['failed']}")
        self.assertEqual(payload["total"], 18)


if __name__ == "__main__":
    unittest.main()
