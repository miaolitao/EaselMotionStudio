const state = {
  templates: [],
  projects: [],
  jobs: [],
  selectedProject: null,
  providerConfig: null,
  providerHealth: [],
  providerResolved: {},
  providerCatalog: {},
  panelProbe: {},
  providersChecking: false,
  providersCheckTimer: null,
  system: null,
  templatesLoaded: false,
  systemLoaded: false,
  refreshPromise: null,
  refreshQueued: false,
  deferredRender: false,
  route: "projects",
  busy: false,
  activeJobId: null,
  scrollWizard: false,
  scriptDraft: null,
  scriptBrief: "",
  scriptTarget: 20,
  scriptGenerating: false,
  scriptError: "",
  scriptStreamController: null,
  viewSignature: null,
  wizardStep: null,
  logStep: null,
  logText: "",
  logLoading: false,
  sceneGrid: null,
  sceneLightbox: null,
  regenBusy: {},
  narration: null,
  narrationBusy: {},
  narrationAudio: null,
  narrationPlayingId: null,
  stepVideos: {},
  videoBust: {},
  storage: null,
  storageOverview: null,
  storageSettings: null,
  accounts: null,
  accountsLoading: false,
  accountWhoami: {},
  accountBusy: "",
  accountLogin: null,
  accountSms: "",
  accountSmsBusy: false,
  accountSmsError: "",
  accountPoll: null,
  publishTasks: [],
  publishPicked: [],
  publishPickedTouched: false,
  publishPoll: null,
  publishBusy: false,
  publishActive: false,
  publishRecorded: false,
  publishBatchIds: [],
  publishDraft: null,
  publishRule: null
};

const icons = {
  projects: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2 5.2A1.7 1.7 0 0 1 3.7 3.5h2.6l1.2 1.5h4.8A1.7 1.7 0 0 1 14 6.7v4.6a1.7 1.7 0 0 1-1.7 1.7H3.7A1.7 1.7 0 0 1 2 11.3z"/></svg>`,
  templates: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"><rect x="2.2" y="2.2" width="4.9" height="4.9" rx="1.2"/><rect x="8.9" y="2.2" width="4.9" height="4.9" rx="1.2"/><rect x="2.2" y="8.9" width="4.9" height="4.9" rx="1.2"/><rect x="8.9" y="8.9" width="4.9" height="4.9" rx="1.2"/></svg>`,
  script: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 2.6h6.2l3.4 3.4v7.4a.8.8 0 0 1-.8.8H3.2a.8.8 0 0 1-.8-.8V3.4a.8.8 0 0 1 .8-.8z"/><path d="M9.2 2.8v3.3h3.3M5.3 9h5.4M5.3 11.4h3.6"/></svg>`,
  generate: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.9l1.5 3.4L13 6.8l-3.5 1.5L8 11.7 6.5 8.3 3 6.8l3.5-1.5z"/><path d="M12.4 10.6l.7 1.5 1.5.7-1.5.7-.7 1.5-.7-1.5-1.5-.7 1.5-.7z"/></svg>`,
  timeline: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M2 4.2h8.2M2 8h11M2 11.8h5.8"/><circle cx="12.4" cy="4.2" r="1.1"/></svg>`,
  qc: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M8 1.9l5 1.9v3.9c0 3-2 5.4-5 6.4-3-1-5-3.4-5-6.4V3.8z"/><path d="M5.7 7.9l1.6 1.6 3-3.1"/></svg>`,
  publish: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M8 10.4V2.2M5.2 4.9L8 2.1l2.8 2.8"/><path d="M2.6 9.3v3.1a1.4 1.4 0 0 0 1.4 1.4h8a1.4 1.4 0 0 0 1.4-1.4V9.3"/></svg>`,
  account: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="5.3" r="2.6"/><path d="M2.9 13.4c.5-2.5 2.6-4 5.1-4s4.6 1.5 5.1 4"/></svg>`,
  settings: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M2.4 4.6h11.2M2.4 11.4h11.2"/><circle cx="5.7" cy="4.6" r="1.6" fill="#0b0e14"/><circle cx="10.3" cy="11.4" r="1.6" fill="#0b0e14"/></svg>`
};

const routes = {
  projects: { title: "项目", subtitle: "先建项目 · 在项目里生成文案 · 再进生成向导", icon: icons.projects },
  templates: { title: "模板库", subtitle: "按视频类型选择画幅、工作流与 QC 规则", icon: icons.templates },
  project: { title: "项目工作台", subtitle: "生成文案 · 旁白设置 · 进入生成向导", icon: icons.script },
  generate: { title: "生成向导", subtitle: "按步骤逐步生成 · 完成一步再进下一步", icon: icons.generate },
  timeline: { title: "成片时间轴", subtitle: "分镜 · 旁白 · 字幕 · 音频", icon: icons.timeline },
  qc: { title: "质量检查", subtitle: "逐项 QC · 失败原因 · 结果预览", icon: icons.qc },
  publish: { title: "发布中心", subtitle: "封面 · 文案 · 发布包 · 一键发布", icon: icons.publish },
  accounts: { title: "账号登录", subtitle: "扫码一次 · 登录态本地持久化 · 发布免登", icon: icons.account },
  storage: { title: "存储管理", subtitle: "最终产物 · 中间产物 · 临时缓存 分开查看与清理", icon: icons.qc },
  settings: { title: "设置", subtitle: "模型 · Provider · 运行时", icon: icons.settings }
};

/* 生成向导、时间轴、质检、发布都是「某个项目」的视图，必须带着项目进入，
   所以只在项目里下钻，不占侧边栏一级菜单。 */
const drillRoutes = new Set(["project", "generate", "timeline", "qc", "publish"]);

const navGroups = [
  { label: "工作台", keys: ["projects", "templates"] },
  { label: "发布账号", keys: ["accounts"] },
  { label: "成片与交付", keys: ["timeline", "qc", "publish"] },
  { label: "系统", keys: ["storage", "settings"] }
];

const stateLabels = {
  pending: "等待",
  running: "进行中",
  succeeded: "完成",
  failed: "失败"
};

const statusLabels = {
  draft: "草稿",
  in_progress: "制作中",
  running: "制作中",
  qc_ready: "待发布",
  published: "已发布",
  done: "已完成",
  failed: "失败"
};

const stepLabels = {
  script: "文稿准备",
  brief: "需求拆解",
  story_bible: "故事设定",
  dataset: "数据准备",
  opening: "片头",
  tts: "旁白",
  scenes: "分镜",
  cards: "信息卡",
  visual_pack: "视觉包",
  infographic: "信息图",
  charts: "图表",
  product_assets: "产品素材",
  shots: "镜头",
  motion: "动效",
  timeline: "时间轴",
  render: "画面渲染",
  mux: "音画封装",
  qc: "质量检查",
  publish_pack: "发布包",
  cast: "角色",
  dialogue: "对白"
};

function stepLabel(step) {
  return stepLabels[step] || step;
}

const stepGuides = {
  story_bible: {
    purpose: "把文稿拆成可配音的分段，作为后续所有步骤的输入。",
    outcome: "segments.json · 每段 ≤150 字",
    route: "project", routeLabel: "检查文稿"
  },
  brief: {
    purpose: "确认需求与素材，供后续步骤统一消费。",
    outcome: "segments.json · 结构化输入",
    route: "project", routeLabel: "检查文稿"
  },
  dataset: {
    purpose: "整理数据源，供图表和知识讲解使用。",
    outcome: "结构化数据输入",
    route: "project", routeLabel: "检查数据"
  },
  opening: {
    purpose: "生成片头。睡前故事会走固定 0–8.36s 三段片头，其他模板生成标题卡。",
    outcome: "片头素材与 opening_tracks.json / opening.png",
    route: "settings", routeLabel: "设置片头"
  },
  cast: {
    purpose: "从文稿提取说话人，生成角色表与角色卡。",
    outcome: "cast/cast.json · 角色卡",
    route: "project", routeLabel: "检查说话人"
  },
  dialogue: {
    purpose: "按角色标注对白，生成带说话人信息的分段。",
    outcome: "dialogue/dialogue.json",
    route: "project", routeLabel: "检查对白"
  },
  tts: {
    purpose: "按当前 Provider 合成每段旁白，并拼接 voiceover。",
    outcome: "audio/*.wav · manifest.json",
    route: "settings", routeLabel: "配置音色"
  },
  scenes: {
    purpose: "生成每段分镜画面；已有图片会优先复用。",
    outcome: "scenes/*.png · images/generated",
    route: "settings", routeLabel: "配置分镜"
  },
  cards: {
    purpose: "生成信息卡式画面。",
    outcome: "scenes/*.png",
    route: "settings", routeLabel: "配置画面"
  },
  visual_pack: {
    purpose: "生成整套视觉素材。",
    outcome: "scenes/*.png",
    route: "settings", routeLabel: "配置画面"
  },
  infographic: {
    purpose: "生成信息图画面。",
    outcome: "scenes/*.png",
    route: "settings", routeLabel: "配置画面"
  },
  charts: {
    purpose: "生成图表画面。",
    outcome: "scenes/*.png",
    route: "settings", routeLabel: "配置画面"
  },
  product_assets: {
    purpose: "生成产品素材画面。",
    outcome: "scenes/*.png",
    route: "settings", routeLabel: "配置素材"
  },
  shots: {
    purpose: "生成镜头分镜。",
    outcome: "scenes/*.png",
    route: "settings", routeLabel: "配置分镜"
  },
  motion: {
    purpose: "生成动效素材。",
    outcome: "scenes/*.png",
    route: "settings", routeLabel: "配置动效"
  },
  timeline: {
    purpose: "用真实音频时长生成时间轴、字幕分页与场景轮换。",
    outcome: "timeline.json",
    route: "timeline", routeLabel: "查看时间轴"
  },
  render: {
    purpose: "渲染画面与字幕，输出粗剪。",
    outcome: "render/rough.mp4",
    route: "timeline", routeLabel: "预览分镜"
  },
  mux: {
    purpose: "封装音画，输出可播放的 final.mp4。",
    outcome: "output/final.mp4",
    route: "timeline", routeLabel: "看粗剪"
  },
  qc: {
    purpose: "检查视频流、音频流、时长、分辨率与内容级指标。",
    outcome: "qc/report.json",
    route: "qc", routeLabel: "看质检"
  },
  publish_pack: {
    purpose: "生成封面、文案、metadata 与本地发布包。",
    outcome: "publish/publish_pack.zip",
    route: "publish", routeLabel: "去发布中心"
  }
};

const templateVisuals = {
  "sleep-story": { glyph: "眠", ratio: "4:3" },
  "history-narration": { glyph: "史", ratio: "16:9" },
  "book-excerpt-rhythm": { glyph: "书", ratio: "3:4" },
  "short-drama": { glyph: "剧", ratio: "9:16" },
  "product-promo": { glyph: "品", ratio: "16:9" },
  "explainer": { glyph: "知", ratio: "16:9" },
  "data-visualization": { glyph: "数", ratio: "16:9" }
};

const providerLabels = {
  system_tts: "系统语音（本机）",
  local_cosyvoice3: "CosyVoice3（本地）",
  cosyvoice3: "CosyVoice3",
  omnivoice: "OmniVoice",
  edge_tts: "Edge TTS",
  cloud_tts: "OpenAI TTS",
  procedural_cards: "程序化分镜卡",
  local_qwen_image: "Qwen-Image 2.1（本地）",
  qwen_image_2_1: "Qwen-Image 2.1",
  agnes_image: "agnes-image（API）",
  sdxl: "SDXL",
  cloud_image: "GPT Image",
  script_aligned: "脚本对齐（无需 ASR）",
  local_whisper: "Whisper（本地）",
  whisper_int8: "Whisper INT8",
  cloud_whisper: "Whisper API",
  chat_llm: "文案模型（OpenAI 兼容）"
};

const runtimeShortLabels = {
  system_tts: "系统语音",
  local_cosyvoice3: "CosyVoice3",
  edge_tts: "Edge TTS",
  cloud_tts: "OpenAI TTS",
  procedural_cards: "程序化卡",
  local_qwen_image: "Qwen-Image",
  cloud_image: "GPT Image",
  script_aligned: "脚本对齐",
  local_whisper: "Whisper"
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options
  });
  if (!response.ok) {
    const raw = await response.text();
    let detail = raw;
    try {
      const parsed = JSON.parse(raw);
      detail = parsed.error || parsed.message || raw;
    } catch (error) {
      detail = raw;
    }
    throw new Error(detail || `HTTP ${response.status}`);
  }
  return response.json();
}

function canReplaceView() {
  const active = document.activeElement;
  if (active && active.closest && active.closest("#view")) {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(active.tagName) || active.isContentEditable) return false;
  }
  for (const el of document.querySelectorAll("#view video, #view audio")) {
    if (!el.paused) return false;
  }
  return true;
}

function syncProgressDom() {
  state.jobs.filter(job => job.state === "running").forEach(job => {
    const card = document.querySelector(`.step-card[data-job="${job.id}"]`);
    if (!card) return;
    const percent = Math.max(0, Math.min(100, Number(job.progress) || 0));
    const stateEl = card.querySelector(".step-state");
    if (stateEl) stateEl.textContent = `进行中 ${percent}%`;
    const bar = card.querySelector(".step-progress i");
    if (bar) bar.style.width = `${Math.max(2, percent)}%`;
    const run = card.querySelector(".step-run");
    if (run && run.textContent.startsWith("执行中")) run.textContent = `执行中 ${percent}%`;
    const hint = card.querySelector(".step-hint");
    if (hint && job.message) hint.textContent = job.message;
  });
}

function flushDeferredRender() {
  if (!state.deferredRender || !canReplaceView()) return;
  state.deferredRender = false;
  render();
}

document.addEventListener("focusout", () => setTimeout(flushDeferredRender, 0));
document.addEventListener("pause", flushDeferredRender, true);
document.addEventListener("ended", flushDeferredRender, true);

async function refresh(options = {}) {
  const { silent = false } = options;
  // 单飞：定时器、手动刷新和动作回调不能并发跑同一组请求，否则旧响应会覆盖新状态。
  if (state.refreshPromise) {
    state.refreshQueued = true;
    return state.refreshPromise;
  }
  state.refreshPromise = (async () => {
    try {
      const [health, projects, jobs] = await Promise.all([
        api("/api/health"), api("/api/projects"), api("/api/jobs")
      ]);
      const extras = [];
      if (!state.templatesLoaded) {
        extras.push(api("/api/templates").then(result => {
          state.templates = result.templates || [];
          state.templatesLoaded = true;
        }).catch(() => null));
      }
      if (!state.systemLoaded) {
        extras.push(api("/api/system").then(result => {
          state.system = result;
          state.systemLoaded = true;
        }).catch(() => null));
      }
      state.projects = projects.projects;
      state.jobs = jobs.jobs;
      await Promise.all(extras);
      if (state.activeJobId) {
        const active = state.jobs.find(job => job.id === state.activeJobId);
        if (active && (active.state === "succeeded" || active.state === "failed")) {
          const siblings = state.jobs.filter(job => job.project_id === active.project_id);
          const at = siblings.findIndex(job => job.id === active.id);
          if (active.state === "succeeded") {
            // 分镜类步骤出新图后，旧的预览缓存就过期了。
            if (PARALLEL_LANE_STEPS[active.step] === "image") state.sceneGrid = null;
            // 渲染/封装出新片后，步骤预览的视频缓存也过期了。
            if (active.step === "render" || active.step === "mux") delete state.stepVideos[active.project_id];
            const next = siblings[at + 1];
            state.wizardStep = next ? next.step : null;
            state.scrollWizard = true;
            showToast(next ? `${stepLabel(active.step)} 完成 · 进入第 ${at + 2} 步` : "全部步骤已完成");
          } else {
            state.wizardStep = active.step;
            showToast(`${stepLabel(active.step)} 失败，可以重试这一步`);
          }
          state.activeJobId = null;
        }
      }
      if (!state.selectedProject || !state.projects.some(project => project.id === state.selectedProject.id)) {
        state.selectedProject = state.projects[0] || null;
      } else {
        state.selectedProject = state.projects.find(project => project.id === state.selectedProject.id);
      }
      // 列表是轻量视图（没有 artifacts/timeline/qc 等大块）；选中项目单拉一份全量详情。
      if (state.selectedProject) {
        const detail = await api(`/api/projects/${state.selectedProject.id}`).catch(() => null);
        if (detail) {
          state.selectedProject = detail;
          const index = state.projects.findIndex(project => project.id === detail.id);
          if (index >= 0) state.projects[index] = detail;
        }
      }
      document.getElementById("runtimeStatus").textContent =
        `${health.status === "ok" ? "服务正常" : health.status} · API ${location.port || 8765} · ${state.projects.length} 个项目`;
      const signature = viewSignature();
      if (signature !== state.viewSignature) {
        // 用户正在输入或视频正在播放时，不要整页替换 DOM；进度先用定点更新。
        if (canReplaceView()) render();
        else {
          state.deferredRender = true;
          syncProgressDom();
        }
      } else {
        syncProgressDom();
      }
      return true;
    } catch (error) {
      state.viewSignature = null;
      if (silent) return false;
      document.getElementById("runtimeStatus").textContent = "API 未连接";
      document.getElementById("view").innerHTML =
        `<div class="empty"><strong>无法连接本地服务</strong><span>${escapeHtml(error.message)}</span><span>请确认 python3 server/main.py 正在运行。</span></div>`;
      return false;
    } finally {
      state.refreshPromise = null;
      if (state.refreshQueued) {
        state.refreshQueued = false;
        setTimeout(() => refresh({ silent: true }), 0);
      }
    }
  })();
  return state.refreshPromise;
}

async function manualRefresh(button) {
  // 顶栏的「刷新」按钮：带反馈的手动刷新——轮询 refresh 是静默的，直接绑它会像没反应。
  const label = button ? button.textContent : "";
  if (button) {
    button.disabled = true;
    button.textContent = "刷新中…";
  }
  state.sceneGrid = null; // 分镜预览强制重取
  state.stepVideos = {}; // 渲染/封装预览强制重取
  const ok = await refresh();
  if (ok) {
    render(); // signature 没变也重画一遍，保证产物/预览都吃到最新数据
    showToast("已刷新");
  } else {
    showToast("刷新失败：本地服务未连接");
  }
  if (button) {
    button.disabled = false;
    button.textContent = label || "刷新";
  }
}

function viewSignature() {
  const project = state.selectedProject;
  return JSON.stringify({
    route: state.route,
    selected: project ? [
      project.id,
      project.status,
      Boolean(project.running),
      project.progress?.completed,
      String(project.script || "").length,
      project.output?.video_url || "",
      project.output?.cover_url || "",
      project.output?.publish?.pack_url || "",
      project.output?.publish?.title || "",
      project.output?.publish?.description || "",
      (project.output?.publish?.tags || []).join("|"),
      project.output?.qc?.status || "",
      project.output?.qc?.duration || "",
      project.output?.release?.released_at || "",
      project.settings?.tts_provider || "",
      project.settings?.image_provider || "",
      project.settings?.voice || "",
      project.settings?.rate,
      project.settings?.pause_ms,
      project.providers?.tts || "",
      project.providers?.image || ""
    ] : null,
    jobs: state.jobs.map(job => [job.id, job.state]),
    projects: state.projects.map(item => [item.id, item.name, item.status]),
    templates: state.templates.length,
    log: [state.logStep, state.logLoading, state.logText.length]
  });
}

function pendingRelease(project) {
  return project?.status === "published" || Boolean(project?.output?.release);
}

/* 项目导航态的等待数：方便在侧边栏一眼看到待发布的项目 */
function deliveryCounts() {
  return {
    projects: state.projects.length,
    publish: state.projects.filter(project => project.output?.publish?.pack_url && !pendingRelease(project)).length
  };
}

function renderNav() {
  const counts = deliveryCounts();
  const projectId = state.selectedProject?.id || "";
  document.getElementById("nav").innerHTML = navGroups.map(group => `
    <div class="nav-group">
      <div class="nav-label">${group.label}</div>
      ${group.keys.map(key => {
        const route = routes[key];
        const count = counts[key];
        const locked = drillRoutes.has(key) && !projectId;
        return `<button class="nav-item ${state.route === key ? "active" : ""} ${locked ? "locked" : ""}"
          onclick="setRoute('${key}')"
          title="${locked ? "先在项目列表里选一个项目" : escapeHtml(route.title)}">
          <span class="nav-icon">${route.icon}</span>
          <span>${route.title}</span>
          ${count ? `<span class="nav-count">${count}</span>` : ""}
        </button>`;
      }).join("")}
    </div>`).join("");
}

function hasScript(project) {
  return Boolean(project && String(project.script || "").trim());
}

function setRoute(route) {
  if (!routes[route]) return;
  let target = route;
  if (drillRoutes.has(route) && !state.selectedProject) {
    showToast("先在项目列表里选一个项目");
    target = "projects";
  }
  if (target === "generate" && state.selectedProject && !hasScript(state.selectedProject)) {
    showToast("这个项目还没有文案，先在工作台生成文案");
    target = "project";
  }
  state.route = target;
  if (location.hash !== `#${target}`) history.replaceState(null, "", `#${target}`);
  render();
  ensureRouteData(target);
  document.getElementById("view").scrollTop = 0;
  window.scrollTo({ top: 0 });
}

function render() {
  renderNav();
  syncRuntimeLabels();
  const route = routes[state.route];
  const project = state.selectedProject;
  const inProject = drillRoutes.has(state.route) && project;
  document.getElementById("crumb").textContent = inProject ? `项目 / ${project.name}` : route.title;
  document.getElementById("pageTitle").textContent = route.title;
  document.getElementById("pageSubtitle").textContent = inProject
    ? `${project.name} · ${project.template_name}`
    : route.subtitle;
  const views = {
    projects: renderProjects,
    templates: renderTemplates,
    project: renderProject,
    generate: renderGenerate,
    timeline: renderTimeline,
    qc: renderQC,
    publish: renderPublish,
    accounts: renderAccounts,
    storage: renderStorage,
    settings: renderSettings
  };
  const view = views[state.route] || renderProjects;
  document.getElementById("view").innerHTML = view();
  state.viewSignature = viewSignature();
  if (state.scrollWizard) {
    state.scrollWizard = false;
    if (state.route === "generate") {
      const card = document.querySelector(".step-card.selected");
      if (card) card.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }
}

function syncRuntimeLabels() {
  const rows = document.querySelectorAll(".runtime-row");
  if (rows.length < 3) return;
  const providers = state.providerConfig?.providers || {};
  const values = [
    providers.tts?.active,
    providers.image?.active,
    providers.asr?.active
  ];
  rows.forEach((row, index) => {
    const label = row.querySelector("em");
    const value = values[index];
    if (label && value) label.textContent = runtimeShortLabels[value] || providerLabel(value);
  });
}

/* ---------- shared：设置页和项目页都要用的下拉工具 ---------- */
/* 纯函数，两个页面共用；改这里要同时跑 test_settings_render 和 test_ia_render。 */

// 按编辑器实际内容统计：字数（去空白）+ 空行分段数。AI 起草后未保存也能正确显示。
function scriptCountInfo(content) {
  const text = String(content || "");
  const chars = text.replace(/\s/g, "").length;
  const paras = text.split(/\n\s*\n/).map(part => part.trim()).filter(Boolean).length;
  return `${chars} 字 · 当前 ${paras} 段`;
}

// 分道并行：与 server/pipeline.py 的 step_lane 保持一致。
// audio 道（旁白/片头）与 image 道（分镜生图）互不依赖，可同时跑；其余步骤独占。
const PARALLEL_LANE_STEPS = {
  audio: new Set(["opening", "tts"]),
  image: new Set(["scenes", "cards", "visual_pack", "infographic", "charts", "product_assets", "shots", "motion"]),
};

function stepLane(step) {
  for (const [lane, steps] of Object.entries(PARALLEL_LANE_STEPS)) {
    if (steps.has(step)) return lane;
  }
  return "exclusive";
}

function lanesParallel(left, right) {
  return left !== "exclusive" && right !== "exclusive" && left !== right;
}

function providerCatalog(capability, name) {
  return ((state.providerCatalog || {})[capability] || {})[name] || {};
}

function asOptions(list) {
  return (list || [])
    .map(item => (typeof item === "string"
      ? { value: item, label: item }
      : { value: String(item.value ?? ""), label: item.label || String(item.value ?? "") }))
    .filter(item => item.value);
}

/* 一个下拉：选项来自本机实测清单，当前值不在候选里也保留（标出来），不静默改写配置。 */
function buildSelect(attrs, options, currentValue, emptyLabel) {
  const current = String(currentValue ?? "");
  const list = [...options];
  const exact = list.some(item => item.value === current);
  // say 这类引擎接受简称：配置里写 "Tingting"，清单里是 "Tingting (中文（中国大陆）)"。
  const alias = exact || !current ? null : list.find(item => item.value.startsWith(`${current} (`));
  let selected = exact ? current : (alias ? alias.value : "");
  if (current && !exact && !alias) {
    // 配置里写的是 env:XXX 引用时，别让人以为它就是个模型名。
    const suffix = current.startsWith("env:") ? "环境变量引用" : "当前值";
    list.unshift({ value: current, label: `${current}（${suffix}）` });
    selected = current;
  }
  const empty = emptyLabel ? `<option value="" ${selected ? "" : "selected"}>${escapeHtml(emptyLabel)}</option>` : "";
  return `<select ${attrs}>${empty}${list.map(item => (
    `<option value="${escapeHtml(item.value)}" ${selected === item.value ? "selected" : ""}>${escapeHtml(item.label)}</option>`
  )).join("")}</select>`;
}

/* ---------- projects ---------- */
function renderProjects() {
  const totalJobs = state.jobs.length;
  const doneJobs = state.jobs.filter(job => job.state === "succeeded").length;
  const waitingJobs = state.jobs.filter(job => job.state === "pending" || job.state === "running").length;
  const activeProjects = state.projects.filter(project =>
    ["draft", "in_progress", "running"].includes(project.status)
  ).length;
  const typeCount = new Set(state.projects.map(project => project.template_id)).size;
  const providersOk = state.providerHealth.filter(item => item.ok).length;
  const providersTotal = state.providerHealth.length;

  const stats = `
    <div class="stats">
      <div class="stat">
        <div class="stat-label">项目总数</div>
        <div class="stat-value">${state.projects.length}</div>
        <div class="stat-sub">覆盖 ${typeCount} 种视频类型</div>
      </div>
      <div class="stat">
        <div class="stat-label">生产进度</div>
        <div class="stat-value">${doneJobs}<small>/ ${totalJobs} 步</small></div>
        <div class="stat-sub">完成率 <em>${totalJobs ? Math.round(doneJobs / totalJobs * 100) : 0}%</em></div>
      </div>
      <div class="stat">
        <div class="stat-label">待执行步骤</div>
        <div class="stat-value">${waitingJobs}</div>
        <div class="stat-sub">${activeProjects} 个项目推进中</div>
      </div>
      <div class="stat">
        <div class="stat-label">Provider</div>
        <div class="stat-value">${providersTotal ? `${providersOk}<small>/ ${providersTotal}</small>` : "—"}</div>
        <div class="stat-sub">${providersTotal ? `${providersOk} / ${providersTotal} 项可用` : "尚未检查运行时"}</div>
      </div>
    </div>`;

  const projectCards = state.projects.length ? `
    <div class="project-grid">
      ${state.projects.map(project => projectCard(project)).join("")}
    </div>` : `
    <div class="empty">
      <strong>还没有项目</strong>
      <span>从模板库选一种视频类型，或直接新建项目开始。</span>
      <button class="primary" onclick="showCreate()">新建第一个项目</button>
    </div>`;

  const recent = [...state.jobs]
    .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))
    .slice(0, 8);
  const tasks = recent.length ? recent.map(job => {
    const project = state.projects.find(item => item.id === job.project_id);
    return `<div class="task-row">
      <span class="circle ${circleClass(job.state)}"></span>
      <span class="task-main">
        <span class="task-step">${escapeHtml(stepLabel(job.step))}</span>
        <span class="task-project">${escapeHtml(project?.name || job.project_id)}</span>
      </span>
      <span class="badge ${job.state}">${stateLabels[job.state] || job.state}</span>
      <span class="task-time">${formatTime(job.updated_at)}</span>
    </div>`;
  }).join("") : `<div class="task-row"><span class="circle"></span><span class="task-main muted">暂无任务记录</span><span></span><span></span></div>`;

  return `${stats}
    <div class="section-head">
      <h2>全部项目</h2>
      <span class="sub">${state.projects.length} 个项目 · 按最近更新排序</span>
    </div>
    ${projectCards}
    <div class="section-head">
      <h2>最近任务</h2>
      <span class="sub">最近 ${recent.length} 条执行记录</span>
    </div>
    <div class="panel task-panel"><div class="task-list">${tasks}</div></div>`;
}

function projectNextAction(project) {
  const total = project.progress?.total || 0;
  const completed = project.progress?.completed || 0;
  const output = project.output || {};
  if (!hasScript(project)) return { route: "project", label: "写文案", title: "进入项目工作台生成制作文案" };
  if (!total || completed < total) {
    return {
      route: "generate",
      label: completed ? `继续生成 ${completed}/${total}` : "进入生成向导",
      title: "按步骤逐步生成"
    };
  }
  if (output.release) return { route: "publish", label: "查看发布", title: "查看发布记录" };
  if (output.publish?.pack_url) return { route: "publish", label: "去发布", title: "去发布中心人工发布" };
  return { route: "qc", label: "去质检", title: "成片已生成，先跑质量检查" };
}

function projectCard(project) {
  const visual = templateVisual(project);
  const status = statusLabels[project.status] || project.status;
  const statusClass = ["done", "published", "qc_ready"].includes(project.status)
    ? "done"
    : project.status === "failed"
      ? "failed"
      : project.status === "running" || project.status === "in_progress"
        ? "running"
        : "draft";
  const selected = state.selectedProject?.id === project.id;
  const cover = project.output?.thumbnail_url || project.output?.cover_url;
  const video = project.output?.video_url;
  const next = projectNextAction(project);
  const coverStyle = cover
    ? ` style="background-image:linear-gradient(180deg, rgba(6,9,14,.12), rgba(6,9,14,.72)), url('${escapeHtml(cover)}')"`
    : "";
  return `<article class="project-card ${selected ? "selected" : ""}">
    <div class="project-cover cover-${escapeHtml(project.template_id)} ${cover ? "has-cover" : ""}"${coverStyle}
      onclick="openProject('${project.id}')">
      <span class="cover-chip">${escapeHtml(project.template_name)}</span>
      <span class="cover-ratio">${visual.ratio}</span>
      <span class="cover-glyph">${visual.glyph}</span>
      ${video ? `<span class="cover-live">成片</span>` : ""}
    </div>
    <div class="project-body">
      <div class="project-title-row">
        <h3 onclick="openProject('${project.id}')" title="${escapeHtml(project.name)}">${escapeHtml(project.name)}</h3>
        <span class="badge ${statusClass}">${status}</span>
      </div>
      <div class="project-meta">更新于 ${formatTime(project.updated_at)}</div>
      <div class="progress"><div class="bar" style="width:${progressPercent(project)}%"></div></div>
      <div class="project-foot">
        <span class="step-text">${project.progress.completed}/${project.progress.total} 生成步骤 · ${progressPercent(project)}%</span>
        <div class="card-actions">
          <button class="primary btn-sm" title="${escapeHtml(next.title)}"
            onclick="openProject('${project.id}','${next.route}')">${escapeHtml(next.label)}</button>
          <button class="ghost btn-sm icon-btn" title="删除" onclick="removeProject('${project.id}')">×</button>
        </div>
      </div>
    </div>
  </article>`;
}

function templateVisual(project) {
  return templateVisuals[project.template_id] || {
    glyph: (project.template_name || "影").slice(0, 1),
    ratio: "16:9"
  };
}

function progressPercent(project) {
  return project.progress.total ? Math.round(project.progress.completed / project.progress.total * 100) : 0;
}

function circleClass(jobState) {
  if (jobState === "succeeded") return "done";
  if (jobState === "running") return "running";
  if (jobState === "failed") return "fail";
  return "";
}

function formatTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const pad = number => String(number).padStart(2, "0");
  return `${date.getMonth() + 1}月${date.getDate()}日 ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function formatDuration(value) {
  const total = Math.max(0, Math.round(Number(value) || 0));
  const pad = number => String(number).padStart(2, "0");
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  return hours ? `${hours}:${pad(minutes)}:${pad(seconds)}` : `${pad(minutes)}:${pad(seconds)}`;
}

function formatBytes(value) {
  const size = Number(value) || 0;
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  if (size < 1024 * 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`;
  return `${(size / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

function isDeliverableArtifact(item) {
  const path = String(item?.path || "");
  const exact = new Set([
    "output/final.mp4",
    "publish/cover.png",
    "publish/publish_pack.zip",
    "publish/metadata.json",
    "publish/copy.md",
    "timeline.json",
    "qc/report.json",
    "audio/voiceover.wav",
    "audio/manifest.json"
  ]);
  if (exact.has(path)) return true;
  return /^scenes\/[^/]+\.png$/.test(path)
    || /^images\/(?:generated\/)?[^/]+\.(png|jpe?g|webp)$/i.test(path);
}

function mediaUrlForProject(projectId, relative) {
  if (!projectId || !relative) return null;
  const path = String(relative).replace(/\\/g, "/").replace(/^\/+/, "");
  return `/media/${encodeURIComponent(projectId)}/${path.split("/").map(encodeURIComponent).join("/")}`;
}

function truncate(value, length = 36) {
  const text = String(value || "").replace(/\s+/g, " ").trim();
  return text.length > length ? `${text.slice(0, length)}…` : text;
}

function updatePlayhead(video) {
  const playhead = document.getElementById("playhead");
  if (!playhead || !video.duration) return;
  const percent = Math.max(0, Math.min(100, video.currentTime / video.duration * 100));
  playhead.style.left = `${percent}%`;
}

function seekTimeline(event) {
  const video = document.getElementById("timelineVideo");
  if (!video || !video.duration) return;
  const track = event.currentTarget;
  const rect = track.getBoundingClientRect();
  const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
  video.currentTime = ratio * video.duration;
  updatePlayhead(video);
}

/* ---------- templates ---------- */
function renderTemplates() {
  return `<div class="section-head">
      <h2>视频类型</h2>
      <span class="sub">模板决定画幅、工作流与默认 Provider</span>
    </div>
    <div class="template-grid">
      ${state.templates.map(template => {
        const visual = templateVisuals[template.id] || { glyph: template.name.slice(0, 1), ratio: template.canvas.ratio };
        return `<article class="card template-card">
          <div class="template-preview cover-${escapeHtml(template.id)}">
            <span class="ratio-chip">${template.canvas.width}×${template.canvas.height} · ${template.canvas.ratio}</span>
            <span class="cover-glyph">${visual.glyph}</span>
            <span class="duration">${escapeHtml(template.duration_hint)}</span>
          </div>
          <div class="template-body">
            <h3>${escapeHtml(template.name)}</h3>
            <p>${escapeHtml(template.description)}</p>
            <div class="pills">${template.workflow.slice(0, 5).map(step => `<span class="pill">${escapeHtml(stepLabel(step))}</span>`).join("")}</div>
            <div class="template-actions">
              <button class="primary btn-sm" onclick="createFromTemplate('${escapeHtml(template.id)}')">用此模板新建</button>
            </div>
          </div>
        </article>`;
      }).join("")}
    </div>`;
}

/* ---------- project：文案 → 生成向导 → 质检 → 发布 ---------- */
function renderProject() {
  if (!state.selectedProject) return emptyProject("请先在项目列表里选择一个项目。");
  const project = state.selectedProject;
  const segments = project.segments || [];
  const settings = project.settings || {};
  const jobs = state.jobs.filter(job => job.project_id === project.id);
  const doneJobs = jobs.filter(job => job.state === "succeeded").length;
  const totalJobs = jobs.length;
  const chars = String(project.script || "").replace(/\s/g, "").length;
  const scripted = hasScript(project);
  const allDone = totalJobs > 0 && doneJobs === totalJobs;
  const video = project.output?.video_url;
  const qc = project.output?.qc;
  const pack = project.output?.publish?.pack_url;
  const release = project.output?.release;
  const ttsActive = project.providers?.tts || state.providerConfig?.providers?.tts?.active;

  const nodes = [
    {
      key: "script", label: "生成文案", done: scripted,
      hint: scripted ? `${chars} 字 · ${segments.length} 段` : "还没有文案",
      locked: false, action: "focusScriptEditor()"
    },
    {
      key: "generate", label: "生成向导", done: allDone,
      hint: allDone ? `${totalJobs} 步已完成` : `${doneJobs}/${totalJobs || 0} 步`,
      locked: !scripted, action: "enterWizard()"
    },
    {
      key: "qc", label: "质量检测", done: Boolean(qc && qc.status === "pass"),
      hint: qc ? (qc.status === "pass" ? "全部通过" : "未通过") : "未检测",
      locked: !video, action: "goDelivery('qc')"
    },
    {
      key: "publish", label: "发布中心", done: Boolean(release),
      hint: release ? "已发布" : pack ? "待人工发布" : "未打包",
      locked: !video, action: "goDelivery('publish')"
    }
  ];
  const currentIndex = nodes.findIndex(node => !node.done);
  const pipeline = nodes.map((node, index) => {
    const tone = node.done
      ? "done"
      : node.locked
        ? "locked"
        : index === currentIndex
          ? "current"
          : "todo";
    return `<button class="pipeline-node ${tone}" onclick="${node.action}"
        title="${node.locked ? "先完成前面的步骤" : escapeHtml(node.label)}">
        <i>${node.done ? "✓" : index + 1}</i>
        <strong>${escapeHtml(node.label)}</strong>
        <small>${escapeHtml(node.hint)}</small>
      </button>${index < nodes.length - 1 ? `<span class="pipeline-arrow ${node.done ? "done" : ""}">→</span>` : ""}`;
  }).join("");

  return `<div class="project-hero">
      <div class="project-hero-main">
        <h2>${escapeHtml(project.name)}<span class="badge ${statusPillTone(project.status)}">${statusLabels[project.status] || project.status}</span></h2>
        <p class="sub">${escapeHtml(project.template_name)} · ${segments.length} 段 · ${chars} 字 · 更新于 ${formatTime(project.updated_at)}</p>
      </div>
      <div class="project-hero-actions">
        <button class="ghost btn-sm" onclick="renameProject()">重命名</button>
        <button class="ghost btn-sm" onclick="setRoute('projects')">全部项目</button>
      </div>
    </div>
    <div class="pipeline">${pipeline}</div>
    ${!scripted
      ? `<div class="flow-banner warn">
          <span>先在本页把制作文案写好：文案保存并分段后，「生成向导」才会解锁。</span>
        </div>`
      : allDone && !release
        ? `<div class="flow-banner done">
            <span>${totalJobs} 个生成步骤全部完成，成片与发布包已就绪。下一步：质量检测 → 发布中心人工发布。</span>
            <button class="ghost btn-sm" onclick="goDelivery('qc')">去质量检测</button>
          </div>`
        : ""}
    <div class="project-work">
      <div class="project-work-main">
        <div class="panel">
          <div class="panel-head">
            <h3>制作文案</h3>
            <span class="sub">AI 起草或手动写 · 每段 ≤150 字</span>
          </div>
          ${scriptComposer(project)}
          <textarea class="editor" id="scriptEditor" spellcheck="false"
            oninput="onScriptEditorInput(this)" ${state.scriptGenerating ? "disabled" : ""}
            placeholder="写本期要讲的内容，每段用空行分开；单段不超过 150 字。">${escapeHtml(state.scriptDraft ?? project.script)}</textarea>
          <div class="editor-foot">
            <span class="muted" id="scriptEditorCount">${scriptCountInfo(state.scriptDraft ?? project.script)}</span>
            <button class="ghost" onclick="saveScript()">保存文案</button>
            <button class="primary" onclick="saveAndWizard()" ${scripted ? "" : "disabled"}>
              ${scripted ? "保存并进入生成向导" : "保存后进入生成向导"}
            </button>
          </div>
          <p class="hint">文案是整条流水线的输入：配音、分镜、字幕都从这份文案逐段取材；改文案会清空已生成的音频与成片。</p>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>分段</h3><span class="sub">保存后自动切分 · 每段 ≤150 字</span></div>
          <div class="list">
            ${segments.map((segment, index) => `
              <div class="item ${index === 0 ? "selected" : ""}">
                <strong>${String(index + 1).padStart(2, "0")} · ${segment.character_count} 字</strong>
                <small>${escapeHtml(segment.warning || segment.text.slice(0, 30) + "…")}</small>
              </div>`).join("") || `<div class="item"><strong>暂无分段</strong><small>保存文案后自动分段</small></div>`}
          </div>
        </div>
      </div>
      <aside class="project-work-side">
        <div class="panel">
          <div class="panel-head"><h3>本项目引擎</h3><span class="sub">只影响这个项目</span></div>
          ${stepProviderPicker("script", project)}
          ${stepProviderPicker("tts", project)}
          ${stepProviderPicker("scenes", project)}
          <p class="hint">不选就是跟随全局默认（设置页）。配音引擎选好后，音色在下面「旁白与片头」里挑。</p>
        </div>
        <div class="panel">
          <div class="panel-head">
            <h3>旁白与片头</h3>
            <span class="sub">${escapeHtml(providerLabel(ttsActive || "—"))}</span>
          </div>
          <div class="properties">
            <div class="row"><span>音色</span><div class="voice-line">${voiceControl(ttsActive, settings)}<button type="button" class="ghost voice-preview" onclick="previewVoice('${ttsActive || ""}')">试听</button></div></div>
            <div class="row"><span>语速</span><input id="scriptRate" type="number" min="0" max="400" step="0.01" value="${settings.rate || ""}" placeholder="${escapeHtml(voiceRatePlaceholder(ttsActive))}"></div>
            <div class="row"><span>字幕字数</span><input id="scriptSubtitleChars" type="number" min="0" max="80" value="${settings.subtitle_chars || ""}" placeholder="自动"></div>
            <div class="row"><span>字幕行数</span><select id="scriptSubtitleLines">${[1, 2, 3, 4].map(line => `<option value="${line}" ${Number(settings.subtitle_lines || 2) === line ? "selected" : ""}>${line} 行</option>`).join("")}</select></div>
            <div class="row"><span>段间停顿</span><input id="scriptPauseMs" type="number" min="0" max="3000" step="50" value="${settings.pause_ms ?? 250}"></div>
            <div class="row"><span>片头时长</span><input id="scriptOpeningSeconds" type="number" min="0.5" max="15" step="0.5" value="${settings.opening_seconds ?? 3}"></div>
            <div class="row"><span>片头报题</span><input id="scriptOpeningTopic" value="${escapeHtml(settings.opening_topic || "")}" placeholder="睡前故事报题，如：今天咱们聊，……"></div>
          </div>
          ${voiceMismatchNote(ttsActive, settings)}
          <p class="hint">这些设置作用于整个项目。保存后已生成的音频与成片会失效，需要重新运行。</p>
          <button class="primary" onclick="saveProjectSettings()">保存旁白设置</button>
        </div>
        ${renderStoragePanel(project)}
      </aside>
    </div>`;
}

/* 音色候选跟着「这个项目实际用哪个 TTS 引擎」走：
   系统语音取 say 清单，CosyVoice 取节点里的 speaker preset，API 取固定音色表。 */
const VOICE_SOURCES = {
  system_tts: () => asOptions(providerCatalog("tts", "system_tts").voices),
  local_cosyvoice3: () => asOptions(providerCatalog("tts", "local_cosyvoice3").speakers),
  edge_tts: () => asOptions(providerCatalog("tts", "edge_tts").voices),
  cloud_tts: () => asOptions(providerCatalog("tts", "cloud_tts").voices),
};

function voiceOptionsFor(engine) {
  const source = VOICE_SOURCES[engine];
  return source ? source() : [];
}

function voiceControl(engine, settings) {
  const current = String(settings.voice || "");
  const options = voiceOptionsFor(engine);
  if (!options.length) {
    return `<input id="scriptVoice" value="${escapeHtml(current)}" placeholder="留空使用引擎默认音色">`;
  }
  return buildSelect('id="scriptVoice"', options, current, "留空使用引擎默认音色");
}

/* 当前填的音色不属于这个引擎时，明确提示一句，别等生成才发现跑不通。 */
function voiceMismatchNote(engine, settings) {
  const current = String(settings.voice || "").trim();
  if (!current) return "";
  const options = voiceOptionsFor(engine);
  if (!options.length) return "";
  const matched = options.some(item => item.value === current || item.value.startsWith(`${current} (`));
  if (matched) return "";
  return `<p class="hint">「${escapeHtml(current)}」不在 ${escapeHtml(providerLabel(engine || "当前引擎"))} 的音色清单里，建议重选或留空。</p>`;
}

function voiceRatePlaceholder(engine) {
  return engine === "system_tts" ? "默认 170（越大越快）" : "默认 1.0（0.5–2）";
}

/* 音色试听：用当前引擎 + 当前音色合成一小段并播放。
   服务端只走指定引擎、不回退——试听到什么音色，生成时就是什么音色。 */
async function previewVoice(engine) {
  if (!engine) return showToast("先选配音引擎，再试听音色");
  const button = document.querySelector(".voice-preview");
  const voice = document.getElementById("scriptVoice")?.value?.trim() || "";
  const rate = document.getElementById("scriptRate")?.value?.trim() || "";
  if (button) { button.disabled = true; button.textContent = "合成中…"; }
  try {
    const response = await fetch("/api/tts/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ engine, voice, rate }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "试听失败");
    await new Audio(`${data.audio_url}?t=${Date.now()}`).play();
    showToast(`试听 ${data.voice || voice || "引擎默认音色"}（${Math.round(data.duration)}s）`);
  } catch (error) {
    showToast(`试听失败：${error.message}`);
  } finally {
    if (button) { button.disabled = false; button.textContent = "试听"; }
  }
}

function statusPillTone(status) {
  if (status === "published" || status === "qc_ready" || status === "done") return "done";
  if (status === "failed") return "failed";
  if (status === "running" || status === "in_progress") return "running";
  return "";
}

function focusScriptEditor() {
  const editor = document.getElementById("scriptEditor");
  if (!editor) return;
  editor.scrollIntoView({ block: "center", behavior: "smooth" });
  editor.focus();
}

function enterWizard() {
  const project = state.selectedProject;
  if (!project) return setRoute("projects");
  if (!hasScript(project)) {
    showToast("先写好文案：保存后才会解锁生成向导");
    focusScriptEditor();
    return;
  }
  setRoute("generate");
}

function goDelivery(route) {
  const project = state.selectedProject;
  if (!project) return setRoute("projects");
  if (!project.output?.video_url) {
    showToast("还没有成片，先把生成向导走完");
    return;
  }
  setRoute(route);
}

/* ---------- generate：八步生成向导（只认已写好文案的项目） ---------- */
const stepSummaries = {
  opening: "固定 8.36s 片头：口号 · 栏目标签 · 本期报题",
  tts: "逐段合成旁白并做发音质检",
  scenes: "按段落生成场景画面",
  timeline: "旁白时长 → 时间轴 / 字幕 / 场景轮换",
  render: "逐帧渲染画面、字幕与播放器 UI",
  mux: "片头 + 旁白 + 音效混流封装成片",
  qc: "自动质检画面、音频与时长",
  publish_pack: "封面、文案与平台发布包"
};

/* 步骤级引擎切换：文稿走 text，配音走 tts，生图走 image */
const stepProviderFields = {
  script: { capability: "text", field: "text_provider", label: "文案模型" },
  tts: { capability: "tts", field: "tts_provider", label: "配音引擎" },
  scenes: { capability: "image", field: "image_provider", label: "生图引擎" }
};

function providerKindLabel(key, provider) {
  const type = provider?.type || "";
  if (type === "agnes" || type === "api") return "API";
  if (type === "system") return "本机";
  if (type === "procedural") return "本机";
  return "本地";
}

function stepProviderPicker(step, project) {
  const spec = stepProviderFields[step];
  if (!spec) return "";
  const section = state.providerConfig?.providers?.[spec.capability] || {};
  const current = String(project?.settings?.[spec.field] || "");
  const effective = project?.providers?.[spec.capability] || section.active || "";
  const options = Object.keys(section)
    .filter(key => key !== "active")
    .map(key => {
      const provider = section[key] || {};
      const kind = providerKindLabel(key, provider);
      const label = providerLabel(key);
      // 标签里已经写了「（本地）」「（API）」的，别再套一层「本地 · 」
      const text = label.includes(kind) ? label : `${kind} · ${label}`;
      return `<option value="${key}" ${current === key ? "selected" : ""}>${escapeHtml(text)}</option>`;
    })
    .join("");
  const follow = "跟随项目默认";
  const resetNote = spec.field === "text_provider"
    ? "只影响下一次起草"
    : "会重置此步及之后";
  return `<div class="step-provider">
      <label class="step-provider-row">
        <span>${escapeHtml(spec.label)}</span>
        <select onchange="setStepProvider('${spec.field}', this.value)">
          <option value="" ${current ? "" : "selected"}>${escapeHtml(follow)}</option>
          ${options}
        </select>
      </label>
      <p class="step-provider-hint">${current
        ? `当前固定用 <strong>${escapeHtml(providerLabel(effective))}</strong>`
        : `当前跟随默认：<strong>${escapeHtml(providerLabel(effective))}</strong>`} · ${resetNote}</p>
    </div>`;
}

function wizardActionableIndex(jobs) {
  const actionable = jobs.findIndex((job, index) =>
    ["pending", "failed"].includes(job.state) &&
    jobs.slice(0, index).every(item =>
      item.state === "succeeded" || lanesParallel(stepLane(item.step), stepLane(job.step))
    )
  );
  if (actionable >= 0) return actionable;
  // 没有立即可跑的步骤时，指向「正在卡住大家的那一步」：优先正在运行的，其次失败的。
  const running = jobs.findIndex(job => job.state === "running");
  if (running >= 0) return running;
  const failed = jobs.findIndex(job => job.state === "failed");
  if (failed >= 0) return failed;
  return jobs.length - 1;
}

function stepGuide(step, project, template) {
  const base = stepGuides[step] || {
    purpose: "执行该工作流步骤。",
    outcome: "对应工作流产物",
    route: "generate", routeLabel: "留在向导"
  };
  if (step === "opening" && project?.template_id === "sleep-story") {
    return { ...base, tips: "报题在「项目工作台 → 旁白与片头 → 片头报题」里填写；口号与栏目标签直接使用原声素材。" };
  }
  if (step === "tts") {
    return { ...base, tips: project?.template_id === "short-drama"
      ? "短剧会先按说话人分配音色，再逐段合成。"
      : "这一步可以直接切换配音引擎（本地 CosyVoice3 / 系统语音 / API）；音色、语速在「项目工作台 → 旁白与片头」里设置。" };
  }
  if (step === "scenes") {
    return { ...base, tips: "这一步可以直接选生图引擎：本地 ComfyUI（Qwen-Image）或 agnes / OpenAI API；都不可用时自动回退程序化分镜。" };
  }
  if (step === "timeline" && project?.template_id === "sleep-story") {
    return { ...base, tips: "正文固定从 8.36s 起；句间 0.35s、节间 1.5s、结尾定格 12s。" };
  }
  return base;
}

function scriptComposer(project) {
  const model = project?.providers?.text || "";
  const detail = state.providerResolved?.text?.model || "";
  const label = model
    ? `${providerLabel(model)}${detail ? ` · ${detail}` : ""}`
    : "未配置文案模型";
  const generating = state.scriptGenerating;
  return `<div class="script-ai">
      <div class="script-ai-head">
        <span class="script-ai-title">用 AI 起草</span>
        <span class="script-ai-model" title="${escapeHtml(label)}">${escapeHtml(label)}</span>
      </div>
      <input id="scriptBrief" class="script-ai-brief" autocomplete="off"
        value="${escapeHtml(state.scriptBrief)}"
        placeholder="一句话说清本期讲什么，例如：苏轼被贬黄州那年写下的《定风波》"
        oninput="onScriptBriefInput(this)">
      <div class="script-ai-foot">
        <label class="script-ai-target"><span>大约</span>
          <input id="scriptTarget" type="number" min="1" max="60" step="1"
            value="${escapeHtml(state.scriptTarget)}" oninput="onScriptTargetInput(this)"><span>分钟</span>
        </label>
        <button class="ghost script-ai-run" onclick="generateScriptDraft()" ${generating ? "disabled" : ""}>
          ${generating ? "生成中…" : "AI 起草"}
        </button>
        <button class="link-btn" onclick="setRoute('settings')">切换文案模型</button>
      </div>
      ${state.scriptError ? `<p class="script-ai-error">${escapeHtml(state.scriptError)}</p>` : ""}
    </div>`;
}

function onScriptBriefInput(el) {
  state.scriptBrief = el.value;
}

function onScriptTargetInput(el) {
  // 单位是分钟；发给后端时换算成秒。
  state.scriptTarget = Number(el.value) || 20;
}

async function generateScriptDraft() {
  const project = state.selectedProject;
  if (!project) return;
  if (state.scriptGenerating) return;
  if (project.running) {
    showToast("项目正在运行，请等当前任务结束再起草");
    return;
  }
  if (state.scriptStreamController) state.scriptStreamController.abort();
  const controller = new AbortController();
  state.scriptStreamController = controller;
  const sameProject = () => state.selectedProject?.id === project.id && state.scriptStreamController === controller;
  const brief = (document.getElementById("scriptBrief")?.value || state.scriptBrief || "").trim();
  const targetMinutes = Number(document.getElementById("scriptTarget")?.value) || state.scriptTarget || 20;
  state.scriptBrief = brief;
  state.scriptTarget = targetMinutes;
  state.scriptGenerating = true;
  state.scriptError = "";
  state.scriptDraft = ""; // 每次起草都从空稿开始，不能把上一轮/别的项目的草稿接上
  render();
  const editor = document.getElementById("scriptEditor");
  const counter = document.getElementById("scriptEditorCount");
  try {
    // 流式起草：NDJSON 逐块推送，边生成边往编辑器里打字，不再像卡住一样干等。
    const response = await fetch(`/api/projects/${project.id}/generate-script-stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ brief, target_seconds: Math.round(targetMinutes * 60) }),
      signal: controller.signal,
    });
    if (!response.ok || !response.body) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.error || `HTTP ${response.status}`);
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let done = false;
    while (!done) {
      const { value, done: finished } = await reader.read();
      if (finished) break;
      if (!sameProject()) {
        controller.abort();
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        if (!line.trim()) continue;
        let event;
        try { event = JSON.parse(line); } catch { continue; }
        if (!sameProject()) break;
        if (event.type === "delta") {
          state.scriptDraft = (state.scriptDraft ?? "") + event.text;
          if (editor) editor.value = state.scriptDraft;
          if (counter) { delete counter.dataset.thinking; counter.textContent = scriptCountInfo(state.scriptDraft); }
        } else if (event.type === "thinking") {
          // 推理模型的思考阶段：没有正文增量，明确告诉用户在干活，不像卡住。
          if (counter && !counter.dataset.thinking) {
            counter.dataset.thinking = "1";
            counter.textContent = "模型思考中…（推理型模型会先思考几十秒再动笔）";
          }
        } else if (event.type === "done") {
          done = true;
          state.scriptGenerating = false;
          state.scriptDraft = event.script;
          state.scriptError = "";
          render();
          showToast(`已生成 ${event.chars} 字 / ${event.segments} 段，确认后保存`);
        } else if (event.type === "error") {
          done = true;
          state.scriptGenerating = false;
          state.scriptError = event.message || "生成失败";
          render();
        }
      }
    }
  } catch (error) {
    if (error?.name === "AbortError") return;
    if (!sameProject()) return;
    state.scriptGenerating = false;
    state.scriptError = error.message || "生成失败";
    render();
  } finally {
    if (state.scriptStreamController === controller) state.scriptStreamController = null;
  }
  if (state.scriptGenerating && sameProject()) {
    state.scriptGenerating = false;
    state.scriptError = "生成连接提前结束，请重试";
    render();
  }
}

function stepTone(job, index, current, hasScript) {
  if (job.state === "succeeded") return "done";
  if (job.state === "failed") return "failed";
  if (job.state === "running") return "running";
  if (index === current && hasScript) return "current";
  return "queued";
}

function wizardStepCard(job, index, ctx) {
  const { project, template, jobs, total, offset, selected, current, running, hasScript } = ctx;
  const guide = stepGuide(job.step, project, template);
  const done = job.state === "succeeded";
  const failed = job.state === "failed";
  const isRunning = job.state === "running";
  const lane = stepLane(job.step);
  // 平行道（audio/image）互不阻塞：旁白在跑时分镜照样可以启动，反之亦然。
  const runningJob = jobs.find(item => item.state === "running");
  const laneBusy = Boolean(runningJob) && !lanesParallel(stepLane(runningJob.step), lane);
  const parallelWith = runningJob && !laneBusy && runningJob.step !== job.step ? runningJob : null;
  const ready = index === 0 || jobs.slice(0, index).every(item =>
    item.state === "succeeded" || lanesParallel(stepLane(item.step), lane)
  );
  const canRun = hasScript && ready && !laneBusy && (job.state === "pending" || failed);
  const percent = Math.max(0, Math.min(100, Number(job.progress) || 0));
  const tone = stepTone(job, index, ctx.jobIndex, hasScript);
  const number = offset + index + 1;
  const stateText = done ? "已完成" : failed ? "失败" : isRunning ? `进行中 ${percent}%` : current ? "待运行" : "未开始";
  const blocker = jobs[ctx.jobIndex];
  const blockerRunning = blocker && blocker.state === "running";
  const blockerText = blockerRunning
    ? `第 ${ctx.currentJobNumber} 步「${stepLabel(blocker.step)}」正在运行，完成后这一步解锁`
    : `先完成第 ${ctx.currentJobNumber} 步「${stepLabel(blocker ? blocker.step : "")}」`;
  const hint = done
    ? (job.message || "该步骤已完成")
    : failed
      ? (job.message || "执行失败，可以重试这一步")
      : isRunning
        ? (job.message || "正在执行，完成后自动进入下一步")
        : laneBusy || !ready
          ? blockerText
          : parallelWith
            ? `可与「${stepLabel(parallelWith.step)}」并行执行，直接点「运行这一步」省时间`
            : (stepSummaries[job.step] || guide.purpose);
  const action = isRunning
    ? `<button class="primary step-run" disabled>执行中 ${percent}%</button>`
    : canRun
      ? `<button class="primary step-run" onclick="runJob('${job.id}')">${failed ? "重试这一步" : "运行这一步"}</button>`
      : done
        ? ""
        : `<button class="primary step-run" disabled>${laneBusy ? "等当前任务完成" : "先完成前序步骤"}</button>`;

  return `<article class="step-card ${tone}${selected ? " selected" : ""}" data-job="${job.id}">
    <button class="step-head" onclick="selectWizardStep('${job.step}')">
      <span class="step-dot">${done ? "✓" : failed ? "!" : number}</span>
      <span class="step-head-text">
        <span class="step-title">${escapeHtml(stepLabel(job.step))}<em>第 ${number} / ${total} 步</em>${lane === "image" && project.style_state?.style_label ? `<em class="step-style-tag" title="当前画面风格（在「看 / 改提示词」里改）">${escapeHtml(project.style_state.style_label)}</em>` : ""}</span>
        <span class="step-hint" title="${escapeHtml(hint)}">${escapeHtml(hint)}</span>
      </span>
      <span class="step-state ${tone}">${stateText}</span>
    </button>
    ${selected ? `<div class="step-body">
      <p class="step-purpose">${escapeHtml(guide.purpose)}</p>
      <div class="step-facts">
        <div class="step-fact"><span>本步产出</span><strong>${escapeHtml(guide.outcome)}</strong></div>
        <div class="step-fact"><span>画幅 / 帧率</span><strong>${template ? `${template.canvas.width}×${template.canvas.height} · ${template.canvas.fps}fps` : "—"}</strong></div>
      </div>
      ${guide.tips ? `<p class="step-tip">${escapeHtml(guide.tips)}</p>` : ""}
      ${stepProviderPicker(job.step, project)}
      ${lane === "image" ? (done || isRunning ? renderScenePreview(project, job) : renderPromptHint(project)) : ""}
      ${job.step === "tts" && done ? renderNarrationPanel(project) : ""}
      ${job.step === "render" && (done || isRunning) ? renderVideoPreview(project, job, "render") : ""}
      ${job.step === "mux" && (done || isRunning) ? renderVideoPreview(project, job, "mux") : ""}
      ${isRunning ? `<div class="step-progress"><i style="width:${Math.max(2, percent)}%"></i></div>` : ""}
      <div class="step-actions">
        <button class="ghost step-nav" onclick="wizardNav(-1)" ${number === 1 ? "disabled" : ""}>上一步</button>
        ${action}
        <button class="ghost step-nav" onclick="wizardNav(1)" ${number === total ? "disabled" : ""}>下一步</button>
      </div>
      <div class="step-links">
        <button class="link-btn${state.logStep === job.step ? " active" : ""}" onclick="openLog('${job.step}')">执行日志</button>
        <button class="link-btn" onclick="setRoute('${guide.route}')">${escapeHtml(guide.routeLabel)}</button>
      </div>
    </div>` : ""}
  </article>`;
}

function stepConnector(previousDone, active) {
  const tone = previousDone ? "done" : active ? "active" : "";
  return `<div class="step-link ${tone}">
    <span class="step-link-mark"></span>
    <span class="step-link-label">${active ? "下一步" : ""}</span>
  </div>`;
}

function flowMap(items) {
  return `<div class="flow-map">${items.map((item, index) => `
    <button class="flow-map-item ${item.tone}" onclick="selectWizardStep('${item.key}')" title="${escapeHtml(item.label)}">
      <i>${item.done ? "✓" : index + 1}</i>${escapeHtml(item.label)}
    </button>${index < items.length - 1 ? `<span class="flow-map-arrow">→</span>` : ""}`).join("")}</div>`;
}

function wizardKeys(jobs) {
  return jobs.map(job => job.step);
}

function selectWizardStep(key) {
  state.wizardStep = key;
  render();
}

async function toggleAutoChain(enabled) {
  const project = state.selectedProject;
  if (!project) return;
  try {
    const data = await api(`/api/projects/${project.id}/auto-chain`, {
      method: "POST", body: JSON.stringify({ enabled })
    });
    if (data.project) Object.assign(project, data.project);
    showToast(enabled ? "已开启自动连跑：每步完成自动继续，挂机也能跑完全流程" : "已关闭自动连跑");
    render();
  } catch (error) {
    apiError(error, "切换失败");
    render();
  }
}

function wizardNav(delta) {
  if (!state.selectedProject) return;
  const project = state.selectedProject;
  const jobs = state.jobs.filter(job => job.project_id === project.id);
  const keys = wizardKeys(jobs);
  const at = keys.indexOf(state.wizardStep);
  const base = at >= 0 ? at : wizardActionableIndex(jobs);
  const next = keys[base + delta];
  if (!next) return;
  state.wizardStep = next;
  render();
  const card = document.querySelector(".step-card.selected");
  if (card) card.scrollIntoView({ block: "center", behavior: "smooth" });
}

/* 分镜预览：向导里直接看每一镜的图，不满意的单张重新生成。 */

function ensureSceneGrid(projectId) {
  if (state.sceneGrid && state.sceneGrid.projectId === projectId) return;
  loadSceneGrid(projectId);
}

async function loadSceneGrid(projectId) {
  state.sceneGrid = { projectId, scenes: null, loading: true, error: "" };
  try {
    const data = await api(`/api/projects/${projectId}/scenes`);
    if (!state.sceneGrid || state.sceneGrid.projectId !== projectId) return;
    state.sceneGrid = { projectId, scenes: data.scenes || [], loading: false, error: "" };
  } catch (error) {
    if (!state.sceneGrid || state.sceneGrid.projectId !== projectId) return;
    state.sceneGrid = { projectId, scenes: [], loading: false, error: error.message };
  }
  render();
}

function sceneEntry(id) {
  const grid = state.sceneGrid;
  return grid && Array.isArray(grid.scenes) ? grid.scenes.find(item => item.id === id) : null;
}

/* 分镜还没跑：也先给一个提示词入口，跑之前就能看/改，而不是等出图了才找得到。 */
function styleChip(project) {
  const info = project?.style_state || {};
  if (!info.style_label) return "";
  const tone = info.custom ? " is-custom" : "";
  return `<span class="style-chip${tone}" title="当前这套配方的风格和来源">
    <i class="style-dot"></i>风格：${escapeHtml(info.style_label)}<em>${info.custom ? "本项目改过" : "模板默认"}</em>
  </span>`;
}

function renderPromptHint(project) {
  return `<div class="scene-preview prompt-hint-bar">
    <div class="scene-preview-head">
      <span class="sub">这一步会按「画面配方（风格 / 构图 / 负面词）+ 旁白」给每一镜生图 · 跑之前先看一眼，不满意直接改</span>
      <span class="scene-head-actions">
        ${styleChip(project)}
        <button class="ghost btn-sm scene-prompt-btn" onclick="openPromptEditor('${project.id}')" title="查看并修改每张分镜图的生成提示词">✎ 看 / 改提示词</button>
      </span>
    </div>
  </div>`;
}

function renderScenePreview(project, job) {
  ensureSceneGrid(project.id);
  const grid = state.sceneGrid;
  if (!grid || grid.projectId !== project.id || grid.loading) {
    return `<div class="scene-preview"><p class="hint">正在加载分镜预览…</p></div>`;
  }
  if (grid.error) {
    return `<div class="scene-preview"><p class="hint">分镜预览加载失败：${escapeHtml(grid.error)}</p></div>`;
  }
  const scenes = grid.scenes || [];
  if (!scenes.length) return "";
  const withImage = scenes.filter(item => item.image_url).length;
  const stateText = withImage
    ? `已生成 ${withImage} / ${scenes.length} 张 · 点图看大图，不满意的点「重新生成」单张重出`
    : job.state === "running"
      ? "正在按当前提示词生成分镜图…"
      : "还没有分镜图 · 生成前先看一眼每张图用的提示词，不满意可以先改";
  return `<div class="scene-preview">
    <div class="scene-preview-head">
      <span class="sub">${stateText}</span>
      <span class="scene-head-actions">
        ${styleChip(project)}
        <button class="ghost btn-sm scene-prompt-btn" onclick="openPromptEditor('${project.id}')" title="查看并修改每张分镜图的生成提示词（风格/构图/负面词 + 单镜）">✎ 提示词</button>
        <button class="ghost btn-sm" onclick="loadSceneGrid('${project.id}')">刷新预览</button>
      </span>
    </div>
    ${withImage ? `<div class="scene-grid">${scenes.map(sceneThumb).join("")}</div>` : ""}
  </div>`;
}

function sceneThumb(item) {
  const busy = Boolean(state.regenBusy[item.id]);
  const text = escapeHtml(String(item.text || "").slice(0, 80));
  const source = item.source === "user" ? "手动导入" : item.source === "procedural" ? "程序化卡" : "AI 生图";
  const customTag = item.custom_prompt ? '<em class="scene-custom-tag">自定义词</em>' : "";
  return `<figure class="scene-thumb${item.image_url ? "" : " missing"}" title="${text}">
    ${item.image_url
      ? `<img src="${escapeHtml(item.image_url)}" loading="lazy" alt="分镜 ${item.index}" onclick="openSceneLightbox('${item.id}')">`
      : `<div class="scene-thumb-empty" onclick="openSceneLightbox('${item.id}')">未生成</div>`}
    <figcaption>
      <span class="scene-no">#${item.index}<em>${source}</em>${customTag}</span>
      <button class="scene-regen" onclick="regenerateScene('${item.id}')" ${busy || item.source === "user" ? "disabled" : ""}
        title="${item.source === "user" ? "手动导入的图片不会被覆盖" : "用当前生图引擎重出这一张"}">${busy ? "生成中…" : "↻ 重生成"}</button>
    </figcaption>
  </figure>`;
}

/* ===== 渲染 / 封装步骤视频预览 ===== */

const stepVideoTargets = {
  render: { path: "render/rough.mp4", label: "粗剪 rough.mp4" },
  mux: { path: "output/final.mp4", label: "成片 final.mp4" }
};

function ensureStepVideos(projectId) {
  const cache = state.stepVideos[projectId];
  if (cache && (cache.loading || Date.now() - cache.at < 5000)) return;
  loadStepVideos(projectId);
}

async function loadStepVideos(projectId) {
  state.stepVideos[projectId] = { loading: true, error: "", files: [], at: Date.now() };
  render();
  try {
    const data = await api(`/api/projects/${projectId}/artifacts`);
    const cache = state.stepVideos[projectId];
    if (!cache) return;
    state.stepVideos[projectId] = { loading: false, error: "", files: data.artifacts || [], at: Date.now() };
  } catch (error) {
    const cache = state.stepVideos[projectId];
    if (!cache) return;
    state.stepVideos[projectId] = { loading: false, error: error.message, files: [], at: Date.now() };
  }
  render();
}

// 「刷新」按钮入口：绕过一切缓存与 TTL，强制重取产物列表，
// 并给视频地址加递增的 r= 参数，让播放器连字节都重新拉一遍。
async function refreshStepVideos(projectId) {
  state.videoBust[projectId] = (state.videoBust[projectId] || 0) + 1;
  delete state.stepVideos[projectId];
  await loadStepVideos(projectId);
  const cache = state.stepVideos[projectId];
  if (cache && cache.error) showToast(`刷新失败：${cache.error}`);
  else showToast("预览已强制重取");
}

function fmtArtifactTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = value => String(value).padStart(2, "0");
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function fmtArtifactSize(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.round(bytes / 1024)} KB`;
}

function stepVideoNewerFiles(kind, entry, files) {
  if (!entry) return false;
  if (kind === "mux") {
    const rough = files.find(item => item.path === "render/rough.mp4");
    return Boolean(rough && rough.mtime > entry.mtime);
  }
  return files.some(item =>
    entry.path !== item.path
    && item.mtime > entry.mtime
    && (item.path.startsWith("images/") || item.path.startsWith("audio/"))
  );
}

function renderVideoPreview(project, job, kind) {
  ensureStepVideos(project.id);
  const target = stepVideoTargets[kind];
  const cache = state.stepVideos[project.id];
  if (!cache || cache.loading) {
    return `<div class="video-preview"><p class="hint">正在检查${target.label}…</p></div>`;
  }
  if (cache.error) {
    return `<div class="video-preview"><p class="hint">预览信息加载失败：${escapeHtml(cache.error)}</p></div>`;
  }
  const entry = (cache.files || []).find(item => item.path === target.path) || null;
  if (job.state === "running") {
    return `<div class="video-preview"><p class="hint">${entry
      ? `上一次的${target.label}还在，本步执行完成后会覆盖更新。`
      : `本步执行中，完成后这里可以直接播放${target.label}。`}</p></div>`;
  }
  if (!entry) {
    return `<div class="video-preview"><p class="hint">还没有 ${escapeHtml(target.path)}，运行这一步后生成。</p></div>`;
  }
  const bust = state.videoBust[project.id] || 0;
  const url = `${mediaUrlForProject(project.id, target.path)}?v=${encodeURIComponent(entry.mtime || "")}&r=${bust}`;
  const stale = stepVideoNewerFiles(kind, entry, cache.files || []);
  const staleHint = kind === "mux"
    ? "粗剪比成片新，改完画面/字幕了建议重新封装"
    : "分镜图或旁白在渲染后有更新，粗剪可能已过期";
  const extraActions = kind === "render"
    ? `<button class="ghost btn-sm" onclick="openPromptEditor('${project.id}')" title="检查每张分镜图的生成提示词">✎ 分镜提示词</button>
       <button class="ghost btn-sm" onclick="selectWizardStep('tts')">▸ 旁白试听</button>`
    : `<button class="ghost btn-sm" onclick="selectWizardStep('qc')">质检报告</button>`;
  return `<div class="video-preview">
    <div class="video-preview-head">
      <span class="sub">${escapeHtml(target.path)} · 生成于 ${escapeHtml(fmtArtifactTime(entry.mtime))}${fmtArtifactSize(entry.size) ? ` · ${fmtArtifactSize(entry.size)}` : ""}</span>
      <span class="scene-head-actions">
        <button class="ghost btn-sm" onclick="refreshStepVideos('${project.id}')" title="绕过缓存，重新拉取产物列表并重新加载视频">强制刷新</button>
        <button class="ghost btn-sm" onclick="runJob('${job.id}')" title="发现画面问题，改完上游后重新执行本步">↻ 重跑这一步</button>
      </span>
    </div>
    ${stale ? `<p class="video-stale">⚠ ${staleHint}</p>` : ""}
    <video class="video-player" controls preload="metadata" src="${escapeHtml(url)}"></video>
    <div class="video-preview-quick">
      ${extraActions}
    </div>
    <p class="hint video-preview-tip">发现问题就地上修：改分镜词 / 改旁白后回渲染步骤重跑，字幕和配音问题重跑封装即可。</p>
  </div>`;
}

/* ===== 旁白分段试听与单段修改 ===== */

function ensureNarration(projectId) {
  if (state.narration && state.narration.projectId === projectId) return;
  loadNarration(projectId);
}

async function loadNarration(projectId) {
  state.narration = { projectId, segments: null, loading: true, error: "" };
  render();
  try {
    const data = await api(`/api/projects/${projectId}/narration`);
    if (!state.narration || state.narration.projectId !== projectId) return;
    state.narration = { projectId, segments: data.segments || [], loading: false, error: "" };
  } catch (error) {
    if (!state.narration || state.narration.projectId !== projectId) return;
    state.narration = { projectId, segments: [], loading: false, error: error.message };
  }
  render();
}

/* ===== 存储管理：最终产物 / 中间产物分组查看与清理 ===== */
function ensureStorage(projectId) {
  if (state.storage && state.storage.projectId === projectId) return;
  loadStorage(projectId);
}

async function loadStorage(projectId) {
  state.storage = { projectId, groups: null, loading: true, error: "" };
  render();
  try {
    const data = await api(`/api/projects/${projectId}/storage`);
    if (!state.storage || state.storage.projectId !== projectId) return;
    state.storage = { projectId, groups: data.groups || [], loading: false, error: "" };
  } catch (error) {
    if (!state.storage || state.storage.projectId !== projectId) return;
    state.storage = { projectId, groups: [], loading: false, error: error.message };
  }
  render();
}

async function cleanupStorage(projectId, keys, label) {
  if (!(await appConfirm(`确定清理「${label}」？文件会移入系统回收站（可恢复），对应步骤会标记为待重跑。`, { title: "清理产物", danger: true, confirmText: "清理" }))) return;
  try {
    const data = await api(`/api/projects/${projectId}/storage/cleanup`, {
      method: "POST",
      body: JSON.stringify({ targets: keys })
    });
    const freed = (data.cleaned || []).reduce((sum, item) => sum + (item.freed_bytes || 0), 0);
    showToast(`已清理${label}，释放 ${fmtArtifactSize(freed)}`);
    state.storage = null;
    state.storageOverview = null;
    await refresh();
  } catch (error) {
    apiError(error, "清理失败");
  }
}

function storageGroupRow(project, group) {
  const meta = STORAGE_CATEGORIES[group.category] || STORAGE_CATEGORIES.intermediate;
  const isFinal = group.category === "final";
  const size = group.files ? `${group.files} 个文件 · ${fmtArtifactSize(group.bytes)}` : "空";
  const badge = `<em class="storage-badge ${meta.tone}">${meta.label}</em>`;
  return `<div class="storage-row ${meta.tone}">
    <div class="storage-info">
      <div class="storage-title"><strong>${escapeHtml(group.label)}</strong>${badge}</div>
      <small>${escapeHtml(size)} · ${escapeHtml(group.hint)}</small>
    </div>
    <div class="storage-actions">
      <button class="ghost btn-sm" onclick="revealStorage('${project.id}', '${group.key}', '${escapeHtml(group.label)}')">打开文件夹</button>
      <button class="ghost btn-sm storage-clean" ${group.files ? "" : "disabled"}
        onclick="cleanupStorage('${project.id}', ['${group.key}'], '${escapeHtml(group.label)}')">
        ${isFinal ? "删除" : "清理"}
      </button>
    </div>
  </div>`;
}

function renderStoragePanel(project) {
  ensureStorage(project.id);
  const panel = state.storage && state.storage.projectId === project.id ? state.storage : null;
  let body;
  if (!panel || panel.loading) {
    body = `<p class="muted">统计中…</p>`;
  } else if (panel.error) {
    body = `<p class="muted">加载失败：${escapeHtml(panel.error)}</p>`;
  } else {
    const groups = panel.groups || [];
    const intermediates = groups.filter(group => group.category === "intermediate" && group.files);
    const totalBytes = groups.reduce((sum, group) => sum + (group.bytes || 0), 0);
    body = `${groups.map(group => storageGroupRow(project, group)).join("")}
      <div class="storage-foot">
        <span>总占用 ${fmtArtifactSize(totalBytes)}</span>
        <button class="ghost btn-sm danger" ${intermediates.length ? "" : "disabled"}
          onclick="cleanupStorage('${project.id}', ${jsKeyList(intermediates.map(group => group.key))}, '全部中间产物')">
          一键清理全部中间产物
        </button>
      </div>`;
  }
  return `<div class="panel">
    <div class="panel-head">
      <h3>存储管理</h3>
      <button class="ghost btn-sm" onclick="revealStorage('${project.id}', 'project', '项目文件夹')">打开项目文件夹</button>
    </div>
    ${body}
    <p class="hint">中间产物都能从文稿重新生成，不占着不用的可以随时清；删除的文件进系统回收站，误删可恢复。</p>
  </div>`;
}

/* ===== 全站存储总览：跨项目看「最终产物 / 中间产物 / 临时缓存」，支持全局清理 ===== */
const STORAGE_CATEGORIES = {
  final: { label: "最终产物", note: "要交付的成片与发布包，删掉就得重新生成", tone: "final" },
  intermediate: { label: "中间产物", note: "能从文稿重跑出来，但重跑要花时间与额度", tone: "intermediate" },
  junk: { label: "临时缓存", note: "渲染帧、抽帧、临时音轨，随手可删，不影响成片", tone: "junk" }
};

function loadStorageOverview() {
  state.storageOverview = { data: null, loading: true, error: "" };
  render();
  api("/api/storage")
    .then(data => {
      state.storageOverview = { data, loading: false, error: "" };
      render();
    })
    .catch(error => {
      state.storageOverview = { data: null, loading: false, error: error.message };
      render();
    });
}

async function cleanupStorageGlobal(targets, label, projectId) {
  const scope = projectId ? "这个项目的" : "所有项目的";
  const junkOnly = targets.every(key => ["frames", "temp"].includes(key));
  const warn = targets.includes("output") || targets.includes("publish")
    ? "这会删掉最终产物，成片/发布包删除后需要重新生成。"
    : junkOnly
      ? "只删临时缓存，不影响成片和任何已完成步骤。"
      : "删掉后对应步骤会标记为待重跑。";
  if (!(await appConfirm(`确定清理${scope}「${label}」？${warn}文件会移入系统回收站（可恢复）。`, {
    title: "清理存储", danger: true, confirmText: "清理"
  }))) return;
  try {
    const data = await api("/api/storage/cleanup", {
      method: "POST",
      body: JSON.stringify({ targets, project_id: projectId || null })
    });
    const freed = (data.cleaned || []).reduce(
      (sum, project) => sum + (project.cleaned || []).reduce((sub, item) => sub + (item.freed_bytes || 0), 0), 0);
    const skipped = (data.skipped || []).length;
    showToast(`已清理 ${label}，释放 ${fmtArtifactSize(freed)}${skipped ? ` · ${skipped} 个运行中项目已跳过` : ""}`);
    state.storage = null;
    await refresh();
    loadStorageOverview();
  } catch (error) {
    apiError(error, "清理失败");
  }
}

/* 生成内联 onclick 用的数组字面量：必须用单引号，
   JSON.stringify 会产出双引号，塞进 onclick="..." 里会把属性提前截断，点了没反应。 */
function jsKeyList(keys) {
  return `['${keys.join("','")}']`;
}

function storageOverviewRow(project, group) {
  const meta = STORAGE_CATEGORIES[group.category] || STORAGE_CATEGORIES.intermediate;
  const size = group.files ? `${group.files} 个文件 · ${fmtArtifactSize(group.bytes)}` : "空";
  return `<div class="storage-row ${meta.tone}">
    <div class="storage-info">
      <div class="storage-title"><strong>${escapeHtml(group.label)}</strong><em class="storage-badge ${meta.tone}">${meta.label}</em></div>
      <small>${escapeHtml(size)} · ${escapeHtml(group.hint)}</small>
    </div>
    <div class="storage-actions">
      <button class="ghost btn-sm" onclick="revealStorage('${project.id}', '${group.key}', '${escapeHtml(group.label)}')">打开文件夹</button>
      <button class="ghost btn-sm storage-clean" ${group.files ? "" : "disabled"}
        onclick="cleanupStorageGlobal(['${group.key}'], '${escapeHtml(group.label)}', '${project.id}')">清理</button>
    </div>
  </div>`;
}

function renderStorage() {
  if (!state.storageOverview) {
    loadStorageOverview();
    return `<p class="muted">统计中…</p>`;
  }
  if (state.storageOverview.loading) return `<p class="muted">统计中…</p>`;
  if (state.storageOverview.error) {
    return `<p class="muted">加载失败：${escapeHtml(state.storageOverview.error)}<br><button class="ghost btn-sm" onclick="loadStorageOverview()">重试</button></p>`;
  }
  const data = state.storageOverview.data || {};
  const categories = data.categories || [];
  const cards = Object.keys(STORAGE_CATEGORIES).map(key => {
    const meta = STORAGE_CATEGORIES[key];
    const item = categories.find(cat => cat.key === key) || { files: 0, bytes: 0 };
    return `<div class="storage-card ${meta.tone}">
      <span class="storage-card-label">${meta.label}</span>
      <strong>${fmtArtifactSize(item.bytes)}</strong>
      <small>${item.files} 个文件 · ${meta.note}</small>
    </div>`;
  }).join("");

  const junkKeys = ["frames", "temp"];
  const intermediateKeys = ["render", "scenes", "audio", "opening", "qc"];
  const settings = state.storageSettings || {};
  const storageRootLine = settings.root ? `<div class="storage-root-line">
      <span>产物路径 <code>${escapeHtml(settings.root)}</code>${settings.customized ? "（自定义）" : "（默认）"}</span>
      <span class="storage-project-actions">
        <button class="ghost btn-sm" onclick="revealStorageRoot()">打开目录</button>
        <button class="ghost btn-sm" onclick="setRoute('settings')">更改路径</button>
      </span>
    </div>` : "";
  const projects = (data.projects || []).filter(project => project.groups.some(group => group.files));
  const projectPanels = projects.map(project => {
    const total = project.groups.reduce((sum, group) => sum + (group.bytes || 0), 0);
    const rows = project.groups.filter(group => group.files).map(group => storageOverviewRow(project, group)).join("");
    return `<div class="panel storage-project">
      <div class="storage-project-head">
        <div>
          <strong>${escapeHtml(project.name)}</strong>
          <small>${escapeHtml(project.template_name || "")} · 共 ${fmtArtifactSize(total)}</small>
        </div>
        <div class="storage-project-actions">
          <button class="ghost btn-sm" onclick="revealStorage('${project.id}', 'project', '项目文件夹')">打开文件夹</button>
          <button class="ghost btn-sm" onclick="cleanupStorageGlobal(${jsKeyList(junkKeys)}, '临时缓存', '${project.id}')">清缓存</button>
          <button class="ghost btn-sm danger" onclick="cleanupStorageGlobal(${jsKeyList(intermediateKeys)}, '中间产物', '${project.id}')">清中间产物</button>
        </div>
      </div>
      <div class="storage-group-list">${rows || `<p class="muted">没有产物</p>`}</div>
    </div>`;
  }).join("");

  return `<div class="section-head">
      <h2>存储管理</h2>
      <span class="sub">中间产物和临时缓存都能从文稿重新生成 · 删除的文件进系统回收站，误删可恢复</span>
    </div>
    ${storageRootLine}
    <div class="storage-cards">${cards}</div>
    <div class="storage-global-actions">
      <div>
        <strong>可回收 ${fmtArtifactSize(data.reclaimable_bytes || 0)}</strong>
        <small>清理不会动最终产物；正在生成的项目会自动跳过</small>
      </div>
      <div class="storage-project-actions">
        <button class="ghost" onclick="revealStorageRoot()">打开产物目录</button>
        <button class="ghost" onclick="cleanupStorageGlobal(${jsKeyList(junkKeys)}, '临时缓存')">清理全部临时缓存</button>
        <button class="ghost danger" onclick="cleanupStorageGlobal(${jsKeyList(intermediateKeys)}, '中间产物')">清理全部中间产物</button>
      </div>
    </div>
    ${projectPanels ? `<div class="storage-projects">${projectPanels}</div>` : `<div class="panel"><p class="muted">还没有项目产物</p></div>`}`;
}

/* ===== 在系统文件管理器里打开产物目录 ===== */
async function revealStorage(projectId, key, label) {
  try {
    const data = await api("/api/storage/reveal", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, key })
    });
    showToast(`已在文件夹中打开：${label || data.path}`);
  } catch (error) {
    apiError(error, "打开文件夹失败");
  }
}

async function revealStorageRoot() {
  try {
    const data = await api("/api/storage/reveal", {
      method: "POST",
      body: JSON.stringify({ scope: "root" })
    });
    showToast(`已打开产物目录：${data.path}`);
  } catch (error) {
    apiError(error, "打开文件夹失败");
  }
}

/* ===== 产物存储位置：默认 data/projects，可改到外置盘 ===== */
function loadStorageSettings() {
  if (state.storageSettings && state.storageSettings.loading) return;
  state.storageSettings = { ...(state.storageSettings || {}), loading: true, error: "" };
  render();
  api("/api/storage/settings")
    .then(data => {
      state.storageSettings = { ...data, loading: false, error: "" };
      render();
    })
    .catch(error => {
      state.storageSettings = { loading: false, error: error.message };
      render();
    });
}

/* 一键回到默认路径：先填回输入框再走同一条保存流程，避免出现两套写入口。 */
async function useDefaultStorageRoot() {
  const input = document.getElementById("projects-root-input");
  const fallback = (state.storageSettings && state.storageSettings.default_root) || "";
  if (!input) return;
  input.value = fallback;
  await saveStorageRoot();
}

async function saveStorageRoot() {
  const input = document.getElementById("projects-root-input");
  const root = (input ? input.value : "").trim();
  const migrateNode = document.getElementById("projects-root-migrate");
  const migrate = !!(migrateNode && migrateNode.checked);
  const current = (state.storageSettings && state.storageSettings.root) || "";
  const legacyCount = ((state.storageSettings && state.storageSettings.legacy_projects) || []).length;
  // 路径没变、也没有留在旧目录的项目要搬 —— 那就真的没事可做
  if (root === current && (!migrate || !legacyCount)) {
    showToast("路径没有变化");
    return;
  }
  if (migrate) {
    const ok = await appConfirm(`把现有项目整体搬到「${root || "默认目录"}」？文件多的话要等一会儿，迁移中别关窗口。`, {
      title: "迁移产物目录"
    });
    if (!ok) return;
  }
  try {
    const data = await api("/api/storage/settings", {
      method: "POST",
      body: JSON.stringify({ root, migrate })
    });
    state.storageSettings = { ...data, loading: false, error: "" };
    state.storage = null;
    state.storageOverview = null;
    const failed = (data.failed || []).length;
    const skipped = (data.skipped || []).length;
    const detail = [
      migrate ? `迁移 ${(data.moved || []).length} 个项目` : "路径已保存",
      failed ? `${failed} 个迁移失败` : "",
      migrate && skipped ? `${skipped} 个跳过` : ""
    ].filter(Boolean).join(" · ");
    showToast(`${detail}，新产物将写入 ${data.root}`);
    await refresh();
    if (state.route === "storage") loadStorageOverview();
  } catch (error) {
    apiError(error, "保存产物路径失败");
  }
  render();
}

function toggleNarration(projectId) {
  stopNarrationAudio();
  if (state.narration && state.narration.projectId === projectId && state.narration.expanded) {
    state.narration.expanded = false;
    render();
    return;
  }
  if (!state.narration || state.narration.projectId !== projectId) {
    loadNarration(projectId).then(() => {
      if (state.narration) state.narration.expanded = true;
      render();
    });
    return;
  }
  state.narration.expanded = true;
  render();
}

function stopNarrationAudio() {
  if (state.narrationAudio) {
    try { state.narrationAudio.pause(); } catch (_) { /* 已停止 */ }
    state.narrationAudio = null;
  }
  state.narrationPlayingId = null;
  // 手动停掉后清掉所有播放标记，否则旧段按钮会一直显示「暂停/继续」
  const busy = state.narrationBusy || {};
  const active = Object.keys(busy).filter(id => busy[id] === "playing" || busy[id] === "paused");
  if (active.length) {
    const next = { ...busy };
    active.forEach(id => { next[id] = false; });
    state.narrationBusy = next;
  }
}

function renderNarrationPanel(project) {
  ensureNarration(project.id);
  const panel = state.narration;
  const expanded = Boolean(panel && panel.projectId === project.id && panel.expanded);
  let body = "";
  if (!panel || panel.projectId !== project.id || panel.loading) {
    body = `<p class="hint">正在加载分段旁白…</p>`;
  } else if (panel.error) {
    body = `<p class="hint">分段旁白加载失败：${escapeHtml(panel.error)}</p>`;
  } else {
    const items = panel.segments || [];
    const ready = items.filter(item => item.audio_url).length;
    const staleCount = items.filter(item => item.stale).length;
    const staleNote = staleCount ? ` · <em class="narration-stale-note">${staleCount} 段文案已改待重录</em>` : "";
    body = `<div class="narration-list">${items.map(narrationRow).join("")}</div>
      <p class="hint">共 ${items.length} 段 · 可试听 ${ready} 段${staleNote} · 点「改词」修改一段后自动重录，时间轴之后会重新生成</p>`;
  }
  return `<div class="narration-panel">
    <div class="narration-head">
      <button class="ghost btn-sm" onclick="toggleNarration('${project.id}')">${expanded ? "▾ 收起分段" : "▸ 分段试听与修改"}</button>
      ${expanded ? `<button class="ghost btn-sm" onclick="loadNarration('${project.id}')">刷新</button>` : ""}
    </div>
    ${expanded ? body : ""}
  </div>`;
}

function narrationRow(item) {
  const busy = state.narrationBusy[item.id];
  const active = busy === "playing" || busy === "paused";
  const text = escapeHtml(String(item.text || ""));
  const staleTag = item.stale ? '<em class="scene-custom-tag">文案已改</em>' : "";
  const duration = item.duration ? `${item.duration.toFixed(1)}s` : "—";
  return `<div class="narration-row${item.stale ? " stale" : ""}" data-seg="${item.id}">
    <span class="narration-no">#${item.index}</span>
    <span class="narration-text" title="${text}">${text}</span>
    <span class="narration-meta">${active
      ? `<span class="narr-progress" onclick="seekNarration(event, '${item.id}')" title="点击跳转进度"><i></i></span><em class="narr-time">${busy === "paused" ? "已暂停" : ""}</em>`
      : `${staleTag}<em>${duration}</em>`}</span>
    <span class="narration-actions">
      ${item.audio_url
        ? `<button class="ghost btn-sm" onclick="toggleNarrationPlay('${item.id}', '${escapeHtml(item.audio_url)}')">${busy === "playing" ? "⏸ 暂停" : busy === "paused" ? "▶ 继续" : "▶ 试听"}</button>${active
          ? `<button class="ghost btn-sm" onclick="stopNarrationRow('${item.id}')" title="停止并回到开头">⏹</button>`
          : ""}`
        : `<button class="ghost btn-sm" disabled title="这段还没有音频">▶ 试听</button>`}
      <button class="ghost btn-sm" onclick="editNarrationSegment('${item.id}')" ${busy ? "disabled" : ""}>${busy === "regen" ? "重录中…" : "✎ 改词"}</button>
    </span>
  </div>`;
}

function playNarrationSegment(segmentId, url) {
  toggleNarrationPlay(segmentId, url);
}

function fmtNarrTime(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const total = Math.floor(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

function updateNarrProgress(segmentId, audio) {
  const row = document.querySelector(`.narration-row[data-seg="${segmentId}"]`);
  if (!row) return;
  const fill = row.querySelector(".narr-progress i");
  const label = row.querySelector(".narr-time");
  if (fill) fill.style.width = `${audio.duration ? Math.min(100, (audio.currentTime / audio.duration) * 100) : 0}%`;
  if (label) label.textContent = `${fmtNarrTime(audio.currentTime)} / ${fmtNarrTime(audio.duration)}`;
}

// 试听按钮三态：播放中点「暂停」就地停住（保留进度）；暂停中点「继续」从原位置接着读；
// 换段/新开一段才重新创建 Audio 从头播。
function toggleNarrationPlay(segmentId, url) {
  const audio = state.narrationAudio;
  const busy = state.narrationBusy[segmentId];
  if (busy === "playing" && audio) {
    audio.pause();
    state.narrationBusy = { ...state.narrationBusy, [segmentId]: "paused" };
    render();
    return;
  }
  if (busy === "paused" && audio) {
    if (audio.ended) audio.currentTime = 0;
    state.narrationBusy = { ...state.narrationBusy, [segmentId]: "playing" };
    render();
    audio.play().catch(() => {
      state.narrationBusy = { ...state.narrationBusy, [segmentId]: false };
      render();
      showToast("这段音频播放失败，试着重录一次");
    });
    return;
  }
  // 播别的段或本段已完全停止：先清干净再从头播
  stopNarrationAudio();
  render();
  const fresh = new Audio(url);
  state.narrationAudio = fresh;
  state.narrationPlayingId = segmentId;
  state.narrationBusy = { ...state.narrationBusy, [segmentId]: "playing" };
  render();
  fresh.ontimeupdate = () => updateNarrProgress(segmentId, fresh);
  fresh.onended = () => {
    if (state.narrationPlayingId === segmentId) {
      stopNarrationAudio();
      render();
    }
  };
  fresh.onerror = () => {
    stopNarrationAudio();
    render();
    showToast("这段音频播放失败，试着重录一次");
  };
  fresh.play().catch(() => {
    stopNarrationAudio();
    render();
    showToast("这段音频播放失败，试着重录一次");
  });
}

function stopNarrationRow() {
  stopNarrationAudio();
  render();
}

function seekNarration(event, segmentId) {
  const audio = state.narrationAudio;
  if (!audio || state.narrationPlayingId !== segmentId || !Number.isFinite(audio.duration)) return;
  const rect = event.currentTarget.getBoundingClientRect();
  const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
  audio.currentTime = ratio * audio.duration;
  updateNarrProgress(segmentId, audio);
}

function editNarrationSegment(segmentId) {
  const panel = state.narration;
  const item = panel && Array.isArray(panel.segments) ? panel.segments.find(row => row.id === segmentId) : null;
  if (!item) return;
  stopNarrationAudio();
  const overlay = document.createElement("div");
  overlay.className = "app-dialog-overlay";
  overlay.innerHTML = `
    <div class="app-dialog narration-edit-dialog" role="dialog" aria-modal="true">
      <h3 class="app-dialog-title">修改第 ${item.index} 段旁白</h3>
      <textarea class="app-dialog-textarea" spellcheck="false" maxlength="150">${escapeHtml(item.text || "")}</textarea>
      <p class="hint">单段不超过 150 字；保存后立即用当前音色重录这一段，时间轴之后的步骤会标记为待重跑。</p>
      <div class="app-dialog-actions">
        <button class="ghost" data-role="cancel">取消</button>
        <button class="ghost" data-role="rerecord" title="不改文案，只重新合成这一段">仅重录不改词</button>
        <button class="primary" data-role="ok">保存并重录</button>
      </div>
    </div>`;
  let close;
  const onKey = event => { if (event.key === "Escape") close(); };
  close = () => {
    document.removeEventListener("keydown", onKey);
    overlay.remove();
  };
  overlay.addEventListener("click", event => {
    if (event.target === overlay) return close();
    const role = event.target.closest("[data-role]")?.dataset.role;
    if (!role) return;
    if (role === "cancel") return close();
    const text = role === "ok" ? overlay.querySelector("textarea").value.trim() : "";
    if (role === "ok" && !text) return showToast("文案不能为空");
    if (role === "ok" && text === (item.text || "").trim()) return showToast("文案没有变化，可点「仅重录不改词」");
    close();
    saveNarrationSegment(segmentId, role === "ok" ? text : null);
  });
  document.addEventListener("keydown", onKey);
  document.body.appendChild(overlay);
  const field = overlay.querySelector("textarea");
  field.focus();
  field.setSelectionRange(field.value.length, field.value.length);
}

async function saveNarrationSegment(segmentId, text) {
  const project = state.selectedProject;
  if (!project || state.narrationBusy[segmentId]) return;
  state.narrationBusy = { ...state.narrationBusy, [segmentId]: "regen" };
  render();
  const body = text === null ? "{}" : JSON.stringify({ text });
  try {
    const data = await api(`/api/projects/${project.id}/narration/${segmentId}`, { method: "POST", body });
    state.narrationBusy = { ...state.narrationBusy, [segmentId]: false };
    const panel = state.narration;
    if (panel && panel.projectId === project.id && Array.isArray(panel.segments)) {
      state.narration = { ...panel, segments: panel.segments.map(row => (row.id === segmentId ? data.segment : row)) };
    }
    render();
    showToast(text === null ? `第 ${data.segment?.index} 段已重录` : `第 ${data.segment?.index} 段文案已保存并重录`);
  } catch (error) {
    state.narrationBusy = { ...state.narrationBusy, [segmentId]: false };
    render();
    apiError(error, "重录失败");
  }
}

function openSceneLightbox(id) {
  state.sceneLightbox = id;
  render();
}

function closeSceneLightbox() {
  state.sceneLightbox = null;
  render();
}

function sceneLightboxNav(delta) {
  const grid = state.sceneGrid;
  if (!grid || !Array.isArray(grid.scenes)) return;
  const ids = grid.scenes.map(item => item.id);
  const at = ids.indexOf(state.sceneLightbox);
  const next = ids[at + delta];
  if (!next) return;
  state.sceneLightbox = next;
  render();
}

function renderSceneLightbox(project) {
  if (!state.sceneLightbox || state.sceneGrid?.projectId !== project.id) return "";
  const item = sceneEntry(state.sceneLightbox);
  if (!item) return "";
  const ids = state.sceneGrid.scenes.map(scene => scene.id);
  const at = ids.indexOf(item.id);
  const busy = Boolean(state.regenBusy[item.id]);
  return `<div class="scene-lightbox" onclick="if(event.target===this)closeSceneLightbox()">
    <div class="scene-lightbox-card">
      <div class="scene-lightbox-media">
        ${item.image_url
          ? `<img src="${escapeHtml(item.image_url)}" alt="分镜 ${item.index}">`
          : `<div class="scene-thumb-empty big">该分镜还没有图片</div>`}
      </div>
      <div class="scene-lightbox-info">
        <p class="scene-lightbox-text"><b>#${item.index}</b> ${escapeHtml(item.text || "")}</p>
        ${item.prompt ? `<p class="scene-lightbox-prompt" title="生成这张图用的提示词">🎨 ${escapeHtml(item.prompt)}${item.custom_prompt ? "（已手动改）" : ""}</p>` : ""}
        <div class="scene-lightbox-actions">
          <button class="ghost btn-sm" onclick="sceneLightboxNav(-1)" ${at <= 0 ? "disabled" : ""}>← 上一张</button>
          <button class="primary btn-sm" onclick="regenerateScene('${item.id}')" ${busy ? "disabled" : ""}>${busy ? "正在重新生成…" : "↻ 重新生成这张"}</button>
          <button class="ghost btn-sm" onclick="openPromptEditor('${project.id}', '${item.id}')" title="查看并修改这张图的提示词">✎ 改提示词</button>
          <button class="ghost btn-sm" onclick="sceneLightboxNav(1)" ${at >= ids.length - 1 ? "disabled" : ""}>下一张 →</button>
          <button class="ghost btn-sm" onclick="closeSceneLightbox()">关闭</button>
        </div>
      </div>
    </div>
  </div>`;
}

async function regenerateScene(segmentId) {
  const project = state.selectedProject;
  if (!project || state.regenBusy[segmentId]) return;
  state.regenBusy = { ...state.regenBusy, [segmentId]: true };
  render();
  try {
    await api(`/api/projects/${project.id}/scenes/${segmentId}/regenerate`, { method: "POST", body: "{}" });
    showToast(`分镜 ${segmentId} 已重新生成`);
    await loadSceneGrid(project.id);
  } catch (error) {
    apiError(error, "重新生成失败");
  }
  state.regenBusy = { ...state.regenBusy, [segmentId]: false };
  render();
}

/* 分镜提示词面板：画面配方（风格/构图/负面词）+ 单镜提示词，看得见也改得动。 */
async function openPromptEditor(projectId, focusId = "") {
  let data;
  try {
    data = await api(`/api/projects/${projectId}/scenes/prompts`);
  } catch (error) {
    apiError(error, "加载提示词失败");
    return;
  }
  const prompts = data.prompts || [];
  const parts = data.parts || {};
  const template = data.template || {
    style: data.template_style || "",
    compose: "",
    negative: "",
  };
  const presets = data.presets || [];
  const recipeState = data.state || {};
  const normText = text => String(text || "").replace(/\s+/g, "");
  const customCount = prompts.filter(item => item.custom).length;
  const rows = prompts.map(item => {
    const text = escapeHtml(String(item.text || "").trim());
    return `<div class="prompt-row${item.custom ? " is-custom" : ""}" data-id="${item.id}">
      <div class="prompt-row-head">
        <b>#${item.index}</b>
        <span class="prompt-row-text" title="${text}">${text}</span>
        ${item.custom ? '<em class="scene-custom-tag" title="这一镜你手动改过，不再跟着配方变">已手动改</em>' : ""}
        <button type="button" class="ghost btn-sm prompt-row-reset" data-role="reset-row"
          title="丢弃这一镜的手动修改，改回「配方 + 这句旁白」自动拼出来的提示词">恢复自动</button>
      </div>
      <textarea class="prompt-row-input" rows="2" spellcheck="false"
        placeholder="这一镜的画面提示词，改这里只影响这一张图">${escapeHtml(item.prompt || "")}</textarea>
    </div>`;
  }).join("");
  const overlay = document.createElement("div");
  overlay.className = "app-dialog-overlay prompt-editor-overlay";
  overlay.innerHTML = `
    <div class="app-dialog prompt-editor" role="dialog" aria-modal="true">
      <div class="prompt-editor-head">
        <div class="prompt-editor-title">
          <h3 class="app-dialog-title">分镜提示词</h3>
          <small>共 ${prompts.length} 镜 · 每张图 = 画面配方 + 这一镜旁白里的一小段画面</small>
        </div>
        <span class="prompt-style-pill" data-role="style-pill" title="当前这套配方的风格和来源">
          <i class="style-dot"></i>
          <b data-role="style-name">${escapeHtml(recipeState.style_label || "自定义风格")}</b>
          <em data-role="style-src">${escapeHtml(recipeState.source_label || "")}</em>
        </span>
        <span class="prompt-editor-badge">${customCount ? `手动改 ${customCount} 镜` : "全部跟随配方"}</span>
        <button type="button" class="prompt-editor-close" data-role="cancel" title="关闭（Esc）">✕</button>
      </div>
      <div class="prompt-editor-body">
        <details class="prompt-style-block" open>
          <summary class="prompt-block-head">
            <span class="prompt-block-title">画面配方（全片统一）</span>
            <span class="prompt-block-sub">风格 / 构图 / 负面词，改一次全片生效</span>
            <span class="prompt-block-fold"></span>
          </summary>
          <div class="style-preset-row">
            <span class="style-preset-label">风格预设</span>
            ${presets.map(preset => `<button type="button"
              class="style-preset${preset.id === recipeState.preset ? " is-active" : ""}"
              data-preset="${preset.id}" title="${escapeHtml(preset.desc || "")}">${escapeHtml(preset.name)}</button>`).join("")}
            <span class="style-preset-hint">点一下把这套配方填进下面三栏，保存后生效</span>
          </div>
          <div class="prompt-formula">
            <label class="prompt-field prompt-field-wide"><span>视觉风格 · 决定整片色调与质地</span>
              <textarea id="prompt-style-input" rows="2" spellcheck="false"
                placeholder="例：中国水墨奇幻插画，深蓝宝石色夜空，金色月光，厚涂插画质感，非写实照片">${escapeHtml(data.style || parts.style || "")}</textarea>
            </label>
            <label class="prompt-field"><span>构图约束 · 决定主体位置与留白</span>
              <textarea id="prompt-compose-input" rows="2" spellcheck="false"
                placeholder="例：特写人像，人脸位于画面中下部，上方三分之一留作夜空，不要出现文字">${escapeHtml(data.compose || parts.compose || "")}</textarea>
            </label>
            <label class="prompt-field"><span>负面词 · 不要出现的东西</span>
              <textarea id="prompt-negative-input" rows="2" spellcheck="false"
                placeholder="例：文字，水印，灰白，模糊，畸形，现代物品，写实照片">${escapeHtml(data.negative || parts.negative || "")}</textarea>
            </label>
          </div>
          <div class="prompt-block-foot">
            <small class="prompt-effective-hint">以上就是现在真正发给模型的配方；清空某一栏就回到模板默认值。</small>
            <button type="button" class="ghost btn-sm" data-role="use-template" title="把三栏填回模板自带的配方">恢复模板默认</button>
          </div>
        </details>
        <div class="prompt-rows-head">
          <strong>分镜 · ${prompts.length} 镜</strong>
          <span class="sub">点文本框直接改只影响这一镜（记为「已手动改」）；「恢复自动」改回配方拼的那版</span>
        </div>
        <div class="prompt-jump">${prompts.map(item => `<button type="button" class="prompt-jump-chip${item.custom ? " is-custom" : ""}" data-jump="${item.id}">#${item.index}</button>`).join("")}</div>
        <div class="prompt-rows">${rows}</div>
      </div>
      <div class="app-dialog-actions prompt-editor-actions">
        <span class="prompt-editor-tip">文本框右下角可拖高 · ⌘/Ctrl + Enter 保存</span>
        <button class="ghost" data-role="cancel">取消</button>
        <button class="primary" data-role="save">保存提示词</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  const finish = () => {
    overlay.remove();
    document.removeEventListener("keydown", onKey);
  };
  const saveButton = overlay.querySelector('[data-role="save"]');
  const onKey = event => {
    if (event.key === "Escape") { finish(); return; }
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      saveButton.click();
    }
  };
  overlay.addEventListener("click", event => { if (event.target === overlay) finish(); });
  overlay.querySelectorAll('[data-role="cancel"]').forEach(btn => btn.addEventListener("click", finish));

  /* 文本框跟着内容长高：24 镜一屏内尽量都看全，不用在框里再滚一层 */
  const autoGrow = area => {
    area.style.height = "auto";
    area.style.height = `${Math.min(Math.max(area.scrollHeight, 56), 260)}px`;
  };
  overlay.querySelectorAll("textarea").forEach(area => {
    autoGrow(area);
    area.addEventListener("input", () => autoGrow(area));
  });

  overlay.querySelectorAll("[data-jump]").forEach(chip => {
    chip.addEventListener("click", () => {
      const row = overlay.querySelector(`.prompt-row[data-id="${chip.dataset.jump}"]`);
      if (!row) return;
      row.scrollIntoView({ block: "center", behavior: "smooth" });
      row.classList.add("is-focus");
      setTimeout(() => row.classList.remove("is-focus"), 1800);
      const area = row.querySelector("textarea");
      if (area) area.focus({ preventScroll: true });
    });
  });

  /* 顶部「当前风格」实时回显：认得出预设就报名字，跟模板不一致就标「本项目改过」 */
  const styleArea = overlay.querySelector("#prompt-style-input");
  const composeArea = overlay.querySelector("#prompt-compose-input");
  const negativeArea = overlay.querySelector("#prompt-negative-input");
  const pill = overlay.querySelector('[data-role="style-pill"]');
  const nameEl = overlay.querySelector('[data-role="style-name"]');
  const srcEl = overlay.querySelector('[data-role="style-src"]');
  const initial = {
    style: styleArea.value,
    compose: composeArea.value,
    negative: negativeArea.value,
  };
  const updateStylePill = () => {
    const matched = presets.find(preset => normText(preset.style) === normText(styleArea.value)) || null;
    const matchesTemplate = ["style", "compose", "negative"].every(key => {
      const area = key === "style" ? styleArea : key === "compose" ? composeArea : negativeArea;
      return normText(area.value) === normText(template[key] || "");
    });
    const dirty = ["style", "compose", "negative"].some(key => {
      const area = key === "style" ? styleArea : key === "compose" ? composeArea : negativeArea;
      return normText(area.value) !== normText(initial[key]);
    });
    const label = matched ? matched.name : "自定义风格";
    nameEl.textContent = label;
    srcEl.textContent = `${dirty ? "未保存 · " : ""}${matchesTemplate ? "模板默认" : "本项目改过"}`;
    pill.classList.toggle("is-custom", !matched || !matchesTemplate);
    overlay.querySelectorAll("[data-preset]").forEach(chip => {
      chip.classList.toggle("is-active", Boolean(matched) && chip.dataset.preset === matched.id);
    });
  };
  [styleArea, composeArea, negativeArea].forEach(area => {
    autoGrow(area);
    area.addEventListener("input", () => { autoGrow(area); updateStylePill(); });
  });
  overlay.querySelectorAll("[data-preset]").forEach(chip => {
    chip.addEventListener("click", () => {
      const preset = presets.find(item => item.id === chip.dataset.preset);
      if (!preset) return;
      styleArea.value = preset.style || "";
      composeArea.value = preset.compose || "";
      negativeArea.value = preset.negative || "";
      [styleArea, composeArea, negativeArea].forEach(autoGrow);
      updateStylePill();
      showToast(`已填入「${preset.name}」，点保存生效`);
    });
  });
  updateStylePill();

  const rowList = Array.from(overlay.querySelectorAll(".prompt-row"));
  rowList.forEach(row => {
    const item = prompts.find(entry => entry.id === row.dataset.id) || {};
    row.dataset.original = String(item.prompt || "");
    row.dataset.auto = String(item.auto_prompt || "");
    row.dataset.reset = "";
    const area = row.querySelector("textarea");
    area.addEventListener("input", () => {
      row.dataset.reset = "";
      row.classList.add("is-dirty");
      row.classList.toggle("is-custom", area.value.trim() !== row.dataset.original.trim());
    });
    row.querySelector('[data-role="reset-row"]').addEventListener("click", () => {
      area.value = row.dataset.auto || "";
      row.dataset.reset = "1";
      row.classList.add("is-dirty");
      row.classList.remove("is-custom");
      row.classList.add("is-reset");
      autoGrow(area);
      showToast(`#${item.index || ""} 已恢复自动：回到「配方 + 旁白」拼出来的版本，记得点保存`);
    });
  });

  overlay.querySelector('[data-role="use-template"]').addEventListener("click", () => {
    overlay.querySelector("#prompt-style-input").value = template.style || "";
    overlay.querySelector("#prompt-compose-input").value = template.compose || "";
    overlay.querySelector("#prompt-negative-input").value = template.negative || "";
    [styleArea, composeArea, negativeArea].forEach(autoGrow);
    updateStylePill();
    showToast("已填回模板默认配方，保存后生效");
  });

  overlay.querySelector('[data-role="save"]').addEventListener("click", async () => {
    const overrides = {};
    const reset = [];
    overlay.querySelectorAll(".prompt-row.is-dirty").forEach(row => {
      const value = row.querySelector("textarea").value.trim();
      if (!value || row.dataset.reset === "1") {
        reset.push(row.dataset.id);
      } else {
        overrides[row.dataset.id] = value;
      }
    });
    const payload = {
      style: overlay.querySelector("#prompt-style-input").value.trim(),
      compose: overlay.querySelector("#prompt-compose-input").value.trim(),
      negative: overlay.querySelector("#prompt-negative-input").value.trim(),
      overrides,
      reset,
    };
    saveButton.disabled = true;
    saveButton.textContent = "保存中…";
    try {
      await api(`/api/projects/${projectId}/scenes/prompts`, { method: "POST", body: JSON.stringify(payload) });
      finish();
      const changed = Object.keys(overrides).length;
      showToast(`提示词已保存${changed ? `（含 ${changed} 个分镜修改）` : ""}${reset.length ? `，${reset.length} 镜回到自动` : ""}`);
      if (state.selectedProject?.id === projectId) await loadSceneGrid(projectId);
    } catch (error) {
      saveButton.disabled = false;
      saveButton.textContent = "保存提示词";
      apiError(error, "保存提示词失败");
    }
  });
  if (focusId) {
    const row = overlay.querySelector(`.prompt-row[data-id="${focusId}"]`);
    if (row) {
      row.scrollIntoView({ block: "center" });
      row.classList.add("is-focus");
      setTimeout(() => row.classList.remove("is-focus"), 2400);
    }
  }
}

function renderGenerate() {
  if (!state.selectedProject) {
    return emptyProject("生成向导只能从项目里进入：先在项目列表中选一个项目。");
  }
  const project = state.selectedProject;
  if (!hasScript(project)) {
    return `<div class="empty">
      <strong>这个项目还没有文案</strong>
      <span>生成向导按文案逐段生成配音与分镜，先去项目工作台把制作文案写好。</span>
      <button class="primary" onclick="setRoute('project')">去写文案</button>
    </div>`;
  }
  const jobs = state.jobs.filter(job => job.project_id === project.id);
  if (!jobs.length) return emptyProject("该项目没有工作流步骤。");
  const template = state.templates.find(item => item.id === project.template_id);
  const total = jobs.length;
  const running = Boolean(project.running) || jobs.some(job => job.state === "running");
  const jobCurrent = wizardActionableIndex(jobs);
  const currentIndex = jobCurrent;
  const keys = wizardKeys(jobs);
  let selectedIndex = state.wizardStep ? keys.indexOf(state.wizardStep) : -1;
  if (selectedIndex < 0) {
    state.wizardStep = null;
    selectedIndex = currentIndex;
  }
  const done = jobs.filter(job => job.state === "succeeded").length;
  const allDone = total > 0 && done === total;
  const percent = Math.round(done / total * 100);

  const banner = allDone
    ? `<div class="flow-banner done">
        <span>${total} 个生成步骤全部完成。下一步：质量检测确认无误，再到发布中心人工点「发布视频」。</span>
        <button class="ghost btn-sm" onclick="setRoute('qc')">去质量检测</button>
      </div>`
    : running
      ? `<div class="flow-banner running">正在执行：${jobs.filter(job => job.state === "running").map(job => `「${escapeHtml(stepLabel(job.step))}」`).join("、")}${jobs.filter(job => job.state === "running").length > 1 ? "（并行中）" : ""}，完成后会自动跳到下一步。</div>`
      : `<div class="flow-banner">下一步是第 ${currentIndex + 1} 步「${escapeHtml(stepLabel(jobs[currentIndex].step))}」，展开卡片后点「运行这一步」。</div>`;

  const mapItems = jobs.map((job, index) => ({
    key: job.step,
    label: stepLabel(job.step),
    done: job.state === "succeeded",
    tone: stepTone(job, index, jobCurrent, true)
  }));

  const ctxBase = { project, template, jobs, total, running, hasScript: true, jobIndex: jobCurrent, currentJobNumber: jobCurrent + 1 };

  const jobCards = jobs.map((job, index) => {
    const card = wizardStepCard(job, index, {
      ...ctxBase,
      offset: 0,
      selected: selectedIndex === index,
      current: jobCurrent === index
    });
    const last = index === jobs.length - 1;
    return card + (last ? "" : stepConnector(job.state === "succeeded", jobCurrent === index && !allDone));
  }).join("");

  return `
    <div class="flow-head">
      <div class="flow-head-main">
        <button class="link-btn back-link" onclick="setRoute('project')">← 项目工作台</button>
        <h2>${escapeHtml(project.name)}<a class="flow-help" href="/flow.html" target="_blank" rel="noreferrer">全流程图</a></h2>
        <span class="sub">${escapeHtml(project.template_name)}${template ? ` · ${template.canvas.ratio} · ${template.canvas.width}×${template.canvas.height}` : ""} · 共 ${total} 步</span>
      </div>
      <div class="flow-head-side">
        <div class="flow-meter">
          <span>第 ${allDone ? total : currentIndex + 1} 步 / ${total} · 已完成 ${done}</span>
          <div class="progress"><div class="bar" style="width:${percent}%"></div></div>
        </div>
      </div>
    </div>
    ${banner}
    <div class="auto-chain-row">
      <label class="auto-chain-toggle">
        <input type="checkbox" ${project.settings?.auto_chain ? "checked" : ""} onchange="toggleAutoChain(this.checked)">
        <span><strong>自动连跑</strong>：每步成功后自动开始下一步，失败即停（发布始终手动）</span>
      </label>
    </div>
    ${flowMap(mapItems)}
    <div class="step-list">
      <div class="step-group"><span>生成阶段 · ${total} 步</span></div>
      ${jobCards}
    </div>
    ${renderLogPanel()}
    ${allDone ? `<div class="flow-done">
      <button class="primary" onclick="setRoute('qc')">去质量检测</button>
      <button class="ghost" onclick="setRoute('publish')">去发布中心</button>
      <button class="ghost" onclick="setRoute('timeline')">看成片时间轴</button>
    </div>` : ""}
    ${renderOutputPanel(project)}
    ${renderSceneLightbox(project)}`;
}


function renderOutputPanel(project) {
  const output = project.output || {};
  const video = output.video_url;
  const cover = output.cover_url;
  const pack = output.publish?.pack_url;
  const audio = output.audio || {};
  const artifacts = (Array.isArray(output.artifacts) ? output.artifacts : []).filter(isDeliverableArtifact);
  if (!video && !cover && !pack && !artifacts.length) {
    return `<div class="panel output-panel" style="margin-top:14px">
      <div class="panel-head"><h3>成片与产物</h3><span class="sub">等待生成</span></div>
      <div class="empty compact"><strong>还没有产物</strong><span>按步骤执行完成后，这里会出现可播放的成片、封面和发布包。</span><button class="primary btn-sm" onclick="setRoute('generate')">去生成向导</button></div>
    </div>`;
  }
  return `<div class="panel output-panel" style="margin-top:14px">
    <div class="panel-head"><h3>成片与产物</h3><span class="sub">${artifacts.length} 个文件</span></div>
    ${video ? `<video class="video-player" controls preload="metadata" ${output.thumbnail_url || output.cover_url ? `poster="${escapeHtml(output.thumbnail_url || output.cover_url)}"` : ""} src="${escapeHtml(video)}"></video>` : ""}
    ${video ? "" : `<div class="empty compact output-empty"><strong>成片尚未生成</strong><span>当前已有中间产物，但还没有 output/final.mp4。回到生成向导继续下一步。</span><button class="primary btn-sm" onclick="setRoute('generate')">去生成向导</button></div>`}
    ${audio.provider ? `<p class="hint">旁白引擎：${escapeHtml(providerLabel(audio.provider))} · ${formatDuration(audio.total_duration)}${audio.fallback ? " · 已自动回退" : ""}${audio.message ? ` · ${escapeHtml(audio.message)}` : ""}</p>` : ""}
    <div class="output-links">
      ${video ? `<a class="btn-link primary" href="${escapeHtml(video)}" download>下载成片</a>` : ""}
      ${cover ? `<a class="btn-link ghost" href="${escapeHtml(cover)}" download>下载封面</a>` : ""}
      ${pack ? `<a class="btn-link ghost" href="${escapeHtml(pack)}" download>下载发布包</a>` : ""}
      ${video ? `<button class="ghost btn-sm" onclick="rerunProject()" ${project.running ? "disabled" : ""}>重新生成全部</button>` : ""}
      <button class="ghost btn-sm" onclick="refresh()">刷新产物</button>
    </div>
    ${artifacts.length ? `<div class="artifact-list">
      ${artifacts.map(item => `<div class="artifact-row">
        <span class="artifact-kind">${escapeHtml(item.kind)}</span>
        <span class="artifact-name" title="${escapeHtml(item.path)}">${escapeHtml(item.path)}</span>
        <span class="artifact-size">${formatBytes(item.size)}</span>
        <a class="artifact-link" href="${escapeHtml(item.url)}" target="_blank" rel="noreferrer">打开</a>
      </div>`).join("")}
    </div>` : ""}
  </div>`;
}

function renderLogPanel() {
  if (!state.logStep) return "";
  return `<div class="panel log-panel" style="margin-top:14px">
    <div class="panel-head">
      <h3>步骤日志 · ${escapeHtml(stepLabel(state.logStep))}</h3>
      <button class="ghost btn-sm" onclick="closeLog()">关闭</button>
    </div>
    <pre class="log">${state.logLoading ? "加载中…" : escapeHtml(state.logText || "暂无日志")}</pre>
  </div>`;
}

/* ---------- timeline ---------- */
function renderTimeline() {
  if (!state.selectedProject) return emptyProject("请先创建项目，再查看时间轴。");
  const project = state.selectedProject;
  const timeline = project.output?.timeline;
  if (!timeline || !Array.isArray(timeline.segments) || !timeline.segments.length) {
    return `${deliveryBar("timeline")}
      <div class="empty">
        <strong>还没有时间轴</strong>
        <span>先运行生成流程；旁白时长、分镜和字幕轨道会在这里出现。</span>
        <div style="display:flex;gap:8px">
          <button class="primary" onclick="setRoute('generate')" ${project.running ? "disabled" : ""}>${project.running ? "运行中…" : "去生成向导"}</button>
          <button class="ghost" onclick="setRoute('project')">回项目工作台</button>
        </div>
      </div>`;
  }
  const duration = Math.max(1, Number(timeline.duration) || 1);
  const segments = timeline.segments;
  const percent = value => Math.max(0, Math.min(100, Number(value || 0) / duration * 100));
  const width = segment => Math.max(0.8, percent(segment.end) - percent(segment.start));
  const opening = timeline.opening;
  const block = (segment, className) => `<div class="block ${className}" title="${escapeHtml(segment.text || "")}" style="left:${percent(segment.start)}%;width:${width(segment)}%"></div>`;
  const openingBlock = opening ? `<div class="block green" title="片头" style="left:0%;width:${percent(opening.end)}%"></div>` : "";
  const ruler = Array.from({ length: 5 }, (_, index) => `<span>${formatDuration(duration * index / 4)}</span>`).join("");
  const frames = [
    opening ? { time: 0, label: "片头", image: opening.image_url, text: project.name } : null,
    ...segments.slice(0, 6).map(segment => ({
      time: segment.start,
      label: `场景 ${segment.index}`,
      image: segment.image_url,
      text: segment.text
    }))
  ].filter(Boolean).map(item => `<div class="frame scene-frame">
      ${item.image ? `<img src="${escapeHtml(item.image)}" alt="" loading="lazy">` : ""}
      <span class="frame-time">${formatDuration(item.time)}</span>
      <span class="frame-caption">${escapeHtml(item.label)} · ${escapeHtml(truncate(item.text, 34))}</span>
    </div>`).join("");
  return `${deliveryBar("timeline")}
    <div class="section-head">
      <h2>${escapeHtml(project.name)}</h2>
      <span class="sub">${segments.length} 个分镜 · ${formatDuration(duration)} · ${timeline.width || "—"}×${timeline.height || "—"} · ${timeline.fps || "—"}fps</span>
    </div>
    <div class="panel">
      <div class="panel-head"><h3>分镜与轨道</h3><span class="sub">真实旁白时长</span></div>
      ${project.output?.video_url ? `<video class="video-player timeline-video" id="timelineVideo" controls preload="metadata" ${timeline.opening?.image_url || project.output?.thumbnail_url ? `poster="${escapeHtml(timeline.opening?.image_url || project.output.thumbnail_url)}"` : ""} src="${escapeHtml(project.output.video_url)}" ontimeupdate="updatePlayhead(this)"></video>` : ""}
      <div class="timeline">
        <div class="ruler">${ruler}</div>
        <div class="track-row"><span class="track-name">旁白</span><div class="track" onclick="seekTimeline(event)">${openingBlock}${segments.map(segment => block(segment, "")).join("")}</div></div>
        <div class="track-row"><span class="track-name">画面</span><div class="track" onclick="seekTimeline(event)">${openingBlock}${segments.map(segment => block(segment, "purple")).join("")}</div></div>
        <div class="track-row"><span class="track-name">字幕</span><div class="track" onclick="seekTimeline(event)">${openingBlock}${segments.map(segment => block(segment, "yellow")).join("")}</div></div>
        <div class="playhead" id="playhead"></div>
      </div>
      <div class="frames">${frames}</div>
    </div>`;
}

/* ---------- 交付阶段公用导航：时间轴 → 质检 → 发布 ---------- */
const deliveryRoutes = [
  { key: "timeline", label: "成片时间轴", hint: "分镜 · 旁白 · 字幕" },
  { key: "qc", label: "质量检测", hint: "自动质检报告" },
  { key: "publish", label: "发布中心", hint: "打包 · 人工发布" }
];

function deliveryBar(current) {
  const project = state.selectedProject;
  if (!project) return "";
  return `<div class="delivery-head">
      <button class="link-btn back-link" onclick="setRoute('project')">← ${escapeHtml(project.name)}</button>
      <div class="delivery-bar">
        ${deliveryRoutes.map((item, index) => `
          <button class="delivery-node ${item.key === current ? "current" : ""}" onclick="setRoute('${item.key}')">
            <strong>${escapeHtml(item.label)}</strong><small>${escapeHtml(item.hint)}</small>
          </button>${index < deliveryRoutes.length - 1 ? `<span class="delivery-arrow">→</span>` : ""}`).join("")}
      </div>
    </div>`;
}

async function toggleAsrQc(enabled) {
  const project = state.selectedProject;
  if (!project) return;
  try {
    const data = await api(`/api/projects/${project.id}/asr-qc`, {
      method: "POST", body: JSON.stringify({ enabled })
    });
    if (data.project) Object.assign(project, data.project);
    showToast(enabled ? "已开启 ASR 文字级 QC：下次 QC 会转写旁白与文稿比对" : "已关闭 ASR 文字级 QC");
    render();
  } catch (error) {
    apiError(error, "切换失败");
    render();
  }
}

// B8 可选项开关：默认关；开启需要本机装 faster-whisper，缺依赖时 QC 会明确报错而不是静默跳过。
function asrQcToggle(project) {
  const on = Boolean(project.settings?.asr_qc);
  return `<div class="auto-chain-row">
    <label class="auto-chain-toggle">
      <input type="checkbox" ${on ? "checked" : ""} onchange="toggleAsrQc(this.checked)">
      <span><strong>ASR 文字级质检</strong>：QC 时用语音识别转写旁白、与文稿逐段比对（可选，需本机安装 faster-whisper）</span>
    </label>
  </div>`;
}

/* ---------- qc ---------- */
function renderQC() {
  if (!state.selectedProject) return emptyProject("请先创建项目，再运行质量检查。");
  const project = state.selectedProject;
  const report = project.output?.qc;
  const video = project.output?.video_url;
  if (!report) {
    return `${deliveryBar("qc")}
      ${asrQcToggle(project)}
      <div class="empty">
        <strong>还没有 QC 报告</strong>
        <span>需要先生成成片。QC 会检查视频流、音频流、时长、分辨率和静音问题。</span>
        <div style="display:flex;gap:8px">
          <button class="primary" onclick="runQc()" ${video ? "" : "disabled"}>${video ? "运行 QC" : "先生成成片"}</button>
          <button class="ghost" onclick="setRoute('project')">回项目工作台</button>
        </div>
      </div>`;
  }
  const passed = report.status === "pass";
  const released = pendingRelease(project);
  const qcAction = released
    ? `<span class="badge done">已发布</span>`
    : `<button class="primary" onclick="setRoute('publish')">去发布中心</button>`;
  return `${deliveryBar("qc")}
    ${asrQcToggle(project)}
    <div class="qc-layout">
      <div class="panel">
        <div class="panel-head">
          <h3>QC 报告</h3>
          <div style="display:flex;gap:8px;align-items:center">
            <span class="badge ${passed ? "done" : "failed"}">${passed ? "全部通过" : "未通过"}</span>
            <button class="ghost btn-sm" onclick="runQc()" ${video ? "" : "disabled"}>重新运行 QC</button>
          </div>
        </div>
        <div class="qc-summary">
          <div><span>状态</span><strong class="${passed ? "ok" : "bad"}">${passed ? "PASS" : "FAIL"}</strong></div>
          <div><span>时长</span><strong>${formatDuration(report.duration)}</strong></div>
          <div><span>分辨率</span><strong>${report.width || "—"} × ${report.height || "—"}</strong></div>
        </div>
        <div class="report">
          ${(report.checks || []).map(check => `<div class="check">
            <span class="check-icon ${check.ok ? "ok" : "bad"}">${check.ok ? "✓" : "!"}</span>
            <span class="check-copy"><strong>${escapeHtml(check.label)}</strong><small>${escapeHtml(check.detail || "")}</small></span>
            <span class="badge ${check.ok ? "done" : "failed"}">${check.ok ? "通过" : "失败"}</span>
          </div>`).join("") || `<div class="muted">报告中没有检查项</div>`}
        </div>
      </div>
      <div class="panel">
        <div class="panel-head"><h3>结果预览</h3><span class="sub">${video ? "output/final.mp4" : "尚未生成"}</span></div>
        ${video ? `<video class="video-player" controls preload="metadata" ${project.output?.thumbnail_url ? `poster="${escapeHtml(project.output.thumbnail_url)}"` : ""} src="${escapeHtml(video)}"></video>` : `<div class="cover wide">成片预览将在这里播放</div>`}
        <div class="properties" style="margin-top:14px">
          <div class="row"><span>分辨率</span><input value="${report.width || "—"} × ${report.height || "—"}" readonly></div>
          <div class="row"><span>时长</span><input value="${formatDuration(report.duration)}" readonly></div>
          <div class="row"><span>成片</span><input value="${video ? "已生成" : "未生成"}" readonly></div>
        </div>
      </div>
    </div>
    <div class="handoff">
      <span class="muted">${passed ? "质检通过，可以人工发布。" : "质检未通过，建议回到生成向导重跑失败步骤。"}</span>
      ${passed ? qcAction : `<button class="ghost" onclick="setRoute('generate')">回生成向导</button>`}
    </div>`;
}

/* ---------- publish ---------- */
/* ---------- publish：平台选择与一键发布 ---------- */

// 抖音、快手是主阵地：排最前，且默认就勾上；其他平台默认不勾。
const DEFAULT_PUBLISH_PLATFORMS = ["douyin", "kuaishou"];
const PUBLISH_PLATFORM_ORDER = [...DEFAULT_PUBLISH_PLATFORMS, "xiaohongshu", "weixin-channels", "zhihu", "bilibili", "wechat-oa"];

function byPublishOrder(a, b) {
  const ia = PUBLISH_PLATFORM_ORDER.indexOf(a.platform ?? a);
  const ib = PUBLISH_PLATFORM_ORDER.indexOf(b.platform ?? b);
  return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
}

function defaultPublishPicked(accounts) {
  /* 默认只勾抖音、快手；其余平台要用户自己勾，没登录的更不必预选。 */
  const usable = new Set((accounts || [])
    .filter(item => item.publish === "video" && item.publish_supported && item.loggedIn)
    .map(item => item.platform));
  return DEFAULT_PUBLISH_PLATFORMS.filter(key => usable.has(key));
}

function renderPublishPlatforms() {
  const accounts = state.accounts?.accounts || [];
  const list = accounts.filter(item => item.publish === "video").sort(byPublishOrder);
  if (!list.length) {
    return `<p class="hint">还没读到平台清单。确认服务在跑，或去「账号登录」页刷新一次。</p>`;
  }
  /* 这里也带身份：头像 + 昵称 + 校验/退出。发布前得先确认「发到哪个号」，
     不该为了看一眼头像再跳回账号页。 */
  return `<div class="publish-platforms">
    ${list.map(item => {
      const logged = accountLogged(item.platform);
      const picked = state.publishPicked.includes(item.platform);
      const verifying = state.accountWhoami[item.platform] === "loading";
      const nick = accountIdentity(item.platform)?.name || (logged ? "已登录" : "未登录");
      return `<div class="publish-platform ${logged ? "" : "off"} ${picked ? "picked" : ""}">
        <label class="pp-main">
          <input type="checkbox" ${picked ? "checked" : ""} ${logged ? "" : "disabled"}
            onchange="togglePublishPlatform('${item.platform}', this.checked)">
          ${logged && accountIdentity(item.platform)?.name
            ? `<span class="pp-avatar">${renderAccountAvatar(item.platform, item.name)}</span>` : ""}
          <span class="pp-text">
            <strong class="pp-name">${escapeHtml(item.name)}</strong>
            <small>${escapeHtml(verifying ? "校验中…" : nick)}</small>
          </span>
        </label>
        ${logged
          ? `<span class="pp-tools">
              <button class="ghost btn-xs" onclick="verifyAccount('${item.platform}')"
                ${verifying ? "disabled" : ""}>校验</button>
              <button class="ghost btn-xs danger-text" onclick="logoutAccount('${item.platform}')">退出</button>
            </span>`
          : `<span class="badge">未登录</span>`}
      </div>`;
    }).join("")}
  </div>
  <p class="hint">只列能发成片的平台；没登录的先去「账号登录」扫码。公众号发图文稿，成片请走视频号。
    抖音标题上限 30 字、小红书 20 字，超了会按标点自动裁剪（发布包里仍是完整文案）。</p>`;
}

function capturePublishDraft() {
  const title = document.getElementById("publishTitle");
  const description = document.getElementById("publishDescription");
  const tags = document.getElementById("publishTags");
  const note = document.getElementById("releaseNote");
  if (!title && !description && !tags && !note) return;
  state.publishDraft = {
    title: title ? title.value : undefined,
    description: description ? description.value : undefined,
    tags: tags ? tags.value : undefined,
    releaseNote: note ? note.value : undefined
  };
}

function togglePublishPlatform(platform, checked) {
  capturePublishDraft();
  state.publishPickedTouched = true;
  const picked = new Set(state.publishPicked);
  if (checked) picked.add(platform); else picked.delete(platform);
  state.publishPicked = [...picked].sort((a, b) => byPublishOrder(a, b));
  if (state.route === "publish") render();
}

function renderPublishTasks() {
  const tasks = state.publishTasks || [];
  if (!tasks.length) return "";
  return `<div class="publish-tasks">
    <div class="publish-tasks-head">
      <h4>发布进度</h4>
      <span class="sub">${state.publishActive ? "进行中…" : "已结束"}</span>
    </div>
    ${tasks.map(task => {
      const stateText = PUBLISH_STATE_LABEL[task.state] || task.state;
      const badgeClass = task.state === "success" ? "done"
        : task.state === "failed" || task.state === "cancelled" ? "failed" : "running";
      const cancellable = ["starting", "running", "sms_required"].includes(task.state);
      return `<div class="publish-task ${escapeHtml(task.state)}">
        <div class="publish-task-head">
          <strong>${escapeHtml(task.platform_name || platformLabel(task.platform))}</strong>
          <span class="badge ${badgeClass}">${escapeHtml(stateText)}</span>
          <span class="publish-task-time">${escapeHtml(formatTime(task.started_at))}</span>
          ${cancellable ? `<button class="ghost btn-sm" onclick="cancelPublishTask('${task.id}')">取消</button>` : ""}
        </div>
        <p class="publish-task-msg">${escapeHtml(task.message || "")}</p>
        ${task.state === "success" && task.work_url ? `<div class="publish-task-link">
          <a href="${escapeHtml(task.work_url)}" target="_blank" rel="noopener noreferrer">打开作品 ↗</a>
        </div>` : ""}
        ${task.state === "sms_required" ? `<div class="publish-task-sms">
          <input id="publishSms-${task.id}" inputmode="numeric" maxlength="8" placeholder="短信验证码">
          <button class="primary" onclick="submitPublishSms('${task.id}')">提交验证码</button>
        </div>` : ""}
        ${task.state === "failed" && task.relogin ? `<div class="publish-task-sms">
          <button class="primary" onclick="setRoute('accounts')">去「账号登录」重新扫码</button>
        </div>` : ""}
        ${task.log ? `<details class="publish-task-log"><summary>查看日志</summary><pre>${escapeHtml(task.log)}</pre></details>` : ""}
      </div>`;
    }).join("")}
  </div>`;
}

async function cancelPublishTask(taskId) {
  const task = (state.publishTasks || []).find(item => item.id === taskId);
  const name = task?.platform_name || platformLabel(task?.platform || "");
  if (!(await appConfirm(`确认取消「${name}」的发布任务？若平台页面已经提交过，请到平台后台确认/删除。`, {
    title: "取消发布", danger: true, confirmText: "取消任务"
  }))) return;
  try {
    await api(`/api/publish/tasks/${taskId}/cancel`, { method: "POST", body: JSON.stringify({}) });
    showToast("已取消发布任务");
    pollPublishTasks();
  } catch (error) {
    apiError(error, "取消失败");
  }
}

function paintPublishTasks() {
  const box = document.getElementById("publishTasksBox");
  if (box) box.innerHTML = renderPublishTasks();
}

async function loadPublishTasks(projectId) {
  if (!projectId) return;
  try {
    const data = await api(`/api/projects/${projectId}/publish/tasks`);
    state.publishTasks = data.tasks || [];
    state.publishActive = Boolean(data.active);
    if (state.publishActive) schedulePublishPoll();
    paintPublishTasks();
  } catch (error) {
    // 首次进入没有任务时也可能失败，保持静默
  }
}

function schedulePublishPoll() {
  if (state.publishPoll) return;
  state.publishPoll = setInterval(pollPublishTasks, 2000);
}

function stopPublishPoll() {
  if (state.publishPoll) {
    clearInterval(state.publishPoll);
    state.publishPoll = null;
  }
}

async function pollPublishTasks() {
  const project = state.selectedProject;
  if (!project || state.route !== "publish") { stopPublishPoll(); return; }
  try {
    const data = await api(`/api/projects/${project.id}/publish/tasks`);
    state.publishTasks = data.tasks || [];
    state.publishActive = Boolean(data.active);
    paintPublishTasks();
    if (!state.publishActive) {
      stopPublishPoll();
      await finalizePublish(project);
    }
  } catch (error) {
    // 下一轮再试
  }
}

async function finalizePublish(project) {
  if (state.publishRecorded) return;
  const batch = new Set(state.publishBatchIds || []);
  const tasks = (state.publishTasks || []).filter(task => !batch.size || batch.has(task.id));
  const success = tasks.filter(task => task.state === "success");
  const cancelled = tasks.filter(task => task.state === "cancelled").length;
  if (!success.length) {
    const failed = tasks.filter(task => task.state === "failed").length;
    if (cancelled) showToast(`已取消发布（${cancelled} 个平台）${failed ? `，另有 ${failed} 个失败` : ""}`);
    else if (failed) showToast(`发布失败：${failed} 个平台，展开日志看原因`);
    return;
  }
  state.publishRecorded = true;
  const failed = tasks.filter(task => task.state === "failed").length;
  const cancelledNote = cancelled ? `，取消 ${cancelled}` : "";
  const channels = success.map(task => task.platform_name || platformLabel(task.platform));
  const userNote = (document.getElementById("releaseNote")?.value
    || state.publishDraft?.releaseNote || "").trim();
  const autoNote = failed || cancelled ? `一键发布：成功 ${success.length}${failed ? `，失败 ${failed}` : ""}${cancelled ? `，取消 ${cancelled}` : ""}` : "一键发布";
  try {
    await api(`/api/projects/${project.id}/release`, {
      method: "POST",
      body: JSON.stringify({
        channels,
        note: [userNote, autoNote].filter(Boolean).join(" · ")
      })
    });
    showToast(`发布完成：成功 ${success.length} 个平台${failed ? `，失败 ${failed} 个` : ""}${cancelledNote}`);
    await refresh({ silent: true });
    if (state.route === "publish") render();
  } catch (error) {
    showToast(`平台已发布，但记录发布状态失败：${error.message || error}`);
  }
}

async function runPublish() {
  const project = state.selectedProject;
  if (!project) return;
  const picked = [...state.publishPicked];
  if (!picked.length) { showToast("先勾选至少一个平台"); return; }
  const names = picked.map(platformLabel).join("、");
  if (!(await appConfirm(`确认把成片发布到：${names}？\n发布后平台侧会直接上线，撤回只能去平台后台删。`, {
    title: "确认发布", danger: true, confirmText: "确认发布"
  }))) return;
  capturePublishDraft();
  const title = document.getElementById("publishTitle")?.value?.trim() || project.name;
  const description = document.getElementById("publishDescription")?.value || "";
  const tags = document.getElementById("publishTags")?.value || "";
  state.publishBusy = true;
  state.publishRecorded = false;
  if (state.route === "publish") render();
  try {
    const result = await api(`/api/projects/${project.id}/publish/run`, {
      method: "POST",
      body: JSON.stringify({ platforms: picked, title, description, tags })
    });
    state.publishTasks = [...(result.tasks || []), ...(state.publishTasks || [])];
    state.publishBatchIds = (result.tasks || []).map(task => task.id);
    state.publishActive = true;
    state.publishBusy = false;
    showToast("已开始发布，进度在下面");
    schedulePublishPoll();
    if (state.route === "publish") render();
  } catch (error) {
    state.publishBusy = false;
    apiError(error, "发布失败");
    if (state.route === "publish") render();
  }
}

async function submitPublishSms(taskId) {
  const input = document.getElementById(`publishSms-${taskId}`);
  const code = (input?.value || "").replace(/\D/g, "");
  if (code.length < 4) { showToast("请输入手机收到的验证码"); return; }
  try {
    await api(`/api/publish/tasks/${taskId}/sms`, { method: "POST", body: JSON.stringify({ code }) });
    showToast("验证码已提交，等待平台确认");
    pollPublishTasks();
  } catch (error) {
    apiError(error, "提交验证码失败");
  }
}

function renderPublish() {
  if (!state.selectedProject) return emptyProject("请先创建项目，再生成发布包。");
  const project = state.selectedProject;
  const output = project.output || {};
  const published = output.publish;
  const release = output.release;
  const video = output.video_url;
  const qc = output.qc;
  const artifacts = Array.isArray(output.artifacts) ? output.artifacts : [];
  const publishCover = artifacts.find(item => item.path === "publish/cover.png")?.url;
  const cover = publishCover || output.cover_url || mediaUrlForProject(project.id, published?.cover);
  const rule = state.publishRule?.projectId === project.id ? state.publishRule : null;
  const tags = published?.tags?.length ? published.tags : (rule?.tags?.length ? rule.tags : [project.template_name, "Easel Motion"]);
  const description = published?.description || rule?.description || `${project.template_name} · 由 Easel Motion Studio 生成`;
  const copyArtifact = artifacts.find(item => item.path === "publish/copy.md");
  const packReady = Boolean(published?.pack_url);
  // 勾选平台会触发整页重绘，先用草稿把用户正在编辑的文案接住，别让输入白费
  const draft = state.publishDraft || {};
  const draftTitle = draft.title ?? published?.title ?? rule?.title ?? project.name;
  const draftDescription = draft.description ?? description;
  const draftTags = draft.tags ?? tags.join(", ");
  const draftNote = draft.releaseNote ?? "";
  const ruleHint = rule
    ? `规则：${rule.rule.template}，正文 ≤${rule.rule.title_limit} 字；标签 ${rule.tags.length} 个（${rule.tags.join("、")}）`
    : "规则：睡前故事篇之 X 分钟 + 动作 + 主题 + 钩子，正文 ≤50 字；5 个标签";
  const releaseBlock = release
    ? `<div class="release-done">
        <div class="release-stamp"><span class="badge done">已发布</span><strong>${formatTime(release.released_at)}</strong></div>
        <div class="release-meta">
          <div><span>渠道</span><strong>${escapeHtml((release.channels || []).join(" · ") || "—")}</strong></div>
          <div><span>标题</span><strong>${escapeHtml(release.title || project.name)}</strong></div>
          <div><span>时长</span><strong>${formatDuration(release.duration)}</strong></div>
          ${release.note ? `<div><span>备注</span><strong>${escapeHtml(release.note)}</strong></div>` : ""}
        </div>
        <div class="output-links">
          <button class="ghost" onclick="revokeRelease()">撤回发布</button>
          <a class="btn-link ghost" href="${escapeHtml(video)}" download>下载成片</a>
        </div>
        <p class="hint">撤回只清掉发布记录，成片与发布包都保留，方便改完再发一次。</p>
      </div>`
    : "";
  return `${deliveryBar("publish")}
    <div class="publish-layout">
      <div class="panel">
        <div class="panel-head"><h3>发布文案</h3><span class="sub">保存后写入发布包</span></div>
        <div class="copy-rule">
          <span class="copy-rule-text">${escapeHtml(ruleHint)}</span>
          <button class="ghost small" onclick="regenerateCopy()">按规则生成</button>
        </div>
        <div class="publish-form">
          <label class="copy-title-field">
            <span class="copy-title-head">标题<span class="copy-count" id="publishTitleCount">${draftTitle.length}/50</span></span>
            <input id="publishTitle" maxlength="120" value="${escapeHtml(draftTitle)}" oninput="updateTitleCount()">
          </label>
          <label>描述<textarea id="publishDescription" rows="5">${escapeHtml(draftDescription)}</textarea></label>
          <label>标签（逗号分隔，固定 5 个）<input id="publishTags" value="${escapeHtml(draftTags)}"></label>
          <label class="check-inline"><input type="checkbox" id="publishIncludeVideo" ${published?.include_video ? "checked" : ""}> 发布包包含成片（会多占一份视频体积）</label>
        </div>
        <div class="tags" id="publishTagPreview">${tags.map(tag => `<span class="tag">#${escapeHtml(tag)}</span>`).join("")}</div>
        <div class="output-links" style="margin-top:14px">
          <button class="primary" onclick="buildPublish()" ${video ? "" : "disabled"}>${packReady ? "重新生成发布包" : "生成发布包"}</button>
          <button class="ghost" onclick="copyPublishCopy()">复制文案</button>
          ${video ? `<a class="btn-link ghost" href="${escapeHtml(video)}" download>下载成片</a>` : ""}
          ${packReady ? `<a class="btn-link ghost" href="${escapeHtml(published.pack_url)}" download>下载发布包</a>` : ""}
        </div>
        ${video ? "" : `<p class="hint">还没有成片。先把生成向导走完，才能打包发布。</p>`}
      </div>
      <div class="panel">
        <div class="panel-head"><h3>交付状态</h3><span class="sub">${packReady ? "发布包已生成" : "未生成"}</span></div>
        <div class="cover-frame">
          ${cover ? `<img src="${escapeHtml(cover)}" alt="封面">` : `<div class="cover-placeholder">封面将在发布包生成时创建</div>`}
        </div>
        <div class="publish-status">
          <div><span>成片</span><strong class="${video ? "ok" : ""}">${video ? "已生成" : "未生成"}</strong></div>
          <div><span>质检</span><strong class="${qc?.status === "pass" ? "ok" : ""}">${qc ? (qc.status === "pass" ? "通过" : "未通过") : "未检测"}</strong></div>
          <div><span>发布包</span><strong class="${packReady ? "ok" : ""}">${packReady ? "可下载" : "未生成"}</strong></div>
          <div><span>发布</span><strong class="${release ? "ok" : ""}">${release ? "已发布" : "待人工发布"}</strong></div>
        </div>
        <div class="board" style="margin-top:14px">
          <div class="job"><span class="circle ${video ? "done" : ""}"></span><span class="job-name">output/final.mp4</span><span class="badge ${video ? "done" : ""}">${video ? "就绪" : "等待"}</span></div>
          <div class="job"><span class="circle ${cover ? "done" : ""}"></span><span class="job-name">publish/cover.png</span><span class="badge ${cover ? "done" : ""}">${cover ? "就绪" : "等待"}</span></div>
          <div class="job"><span class="circle ${packReady ? "done" : ""}"></span><span class="job-name">publish/publish_pack.zip</span><span class="badge ${packReady ? "done" : ""}">${packReady ? "就绪" : "等待"}</span></div>
        </div>
      </div>
    </div>
    <div class="panel publish-distribute">
      <div class="panel-head">
        <h3>一键发布到平台</h3>
        <span class="sub">${state.publishActive ? "有任务在跑" : "勾一次平台，真发或手动补记都用它"}</span>
      </div>
      ${renderPublishPlatforms()}
      <div class="row release-note-row"><span>备注</span>
        <input id="releaseNote" maxlength="200" value="${escapeHtml(draftNote)}" oninput="capturePublishDraft()"
          placeholder="可选：例如 晚 8 点档，标题已按平台改过">
      </div>
      <div class="output-links" style="margin-top:12px">
        <button class="primary" onclick="runPublish()"
          ${(!packReady || state.publishBusy || state.publishActive) ? "disabled" : ""}>
          ${state.publishBusy ? "提交中…" : state.publishActive ? "发布中…" : "发布到已选平台"}</button>
        <button class="ghost" onclick="releaseVideo()" ${packReady ? "" : "disabled"}>记为已发布</button>
        <button class="ghost" onclick="setRoute('accounts')">管理账号</button>
        ${qc?.status === "pass" ? `<span class="badge done">质检已通过</span>` : ""}
      </div>
      <p class="hint">「发布到已选平台」会真发并自动记一条记录；如果你是在平台后台手动发的，勾好平台点「记为已发布」补记（不会真发）。发布后内容会直接上线，撤回只能去平台后台删。</p>
      <div id="publishTasksBox">${renderPublishTasks()}</div>
    </div>
    ${release ? `<div class="panel release-panel">
      <div class="panel-head">
        <h3>发布记录</h3>
        <span class="badge done">已发布</span>
      </div>
      ${releaseBlock}
    </div>` : ""}`;
}

/* ---------- accounts：多平台账号登录 ---------- */
/* 登录本身由后端复用 Playwright 脚本完成；这里只做「卡片 + 二维码弹窗 + 轮询」。
   登录态和旧项目共用 ~/.easel-browser-profiles，所以旧项目登录过的账号这里直接是已登录。 */

const ACCOUNT_STATE_LABEL = {
  starting: "正在启动浏览器…",
  qr_ready: "请用手机 App 扫码",
  scanned: "扫码成功，请在手机上确认",
  sms_required: "平台要求短信验证",
  verifying: "正在验证…",
  success: "登录成功",
  expired: "二维码已过期",
  error: "登录出错",
  unknown: "等待中…"
};

const PUBLISH_STATE_LABEL = {
  running: "发布中",
  sms_required: "待验证码",
  success: "成功",
  failed: "失败",
  starting: "启动中",
  cancelled: "已取消"
};

const PLATFORM_LABELS = {
  xiaohongshu: "小红书",
  kuaishou: "快手",
  "weixin-channels": "微信视频号",
  zhihu: "知乎",
  bilibili: "B站",
  douyin: "抖音",
  "wechat-oa": "微信公众号"
};

let accountModalSig = "";
let accountVerifySeq = {};

function platformLabel(key) {
  return PLATFORM_LABELS[key] || key;
}

function accountOf(platform) {
  return (state.accounts?.accounts || []).find(item => item.platform === platform) || null;
}

function accountLogged(platform) {
  const who = state.accountWhoami[platform];
  if (who && who !== "loading") return Boolean(who.loggedIn);
  return Boolean(accountOf(platform)?.loggedIn);
}

function accountIdentity(platform) {
  const who = state.accountWhoami[platform];
  return who && who !== "loading" ? who : null;
}

function renderAccountBadge(platform) {
  if (state.accountWhoami[platform] === "loading") return `<span class="badge">校验中…</span>`;
  if (accountLogged(platform)) return `<span class="badge done">✓ 已登录</span>`;
  return `<span class="badge">未登录</span>`;
}

function renderAccountAvatar(platform, fallbackName) {
  const info = accountIdentity(platform);
  const name = info?.name || fallbackName || "";
  if (info?.avatar) {
    return `<img class="account-avatar" src="${escapeHtml(info.avatar)}" alt="" referrerpolicy="no-referrer"
      onerror="this.classList.add('broken')">`;
  }
  return `<div class="account-avatar fallback">${escapeHtml((name || "?").trim().charAt(0))}</div>`;
}

function renderAccounts() {
  if (!state.accounts) {
    loadAccounts();
    return `<div class="panel accounts-loading"><span class="dot-pulse"></span>正在读取账号状态…</div>`;
  }
  const accounts = state.accounts.accounts || [];
  const health = state.accounts.health || {};
  const loggedCount = accounts.filter(item => accountLogged(item.platform)).length;
  const healthBanner = health.ok ? "" : `<div class="account-alert">
      <strong>登录环境不完整</strong>
      <p>${escapeHtml(health.reason || "缺少发布脚本或浏览器运行时")}</p>
      <p class="mono">脚本：${escapeHtml(health.scripts_root || "—")}<br>解释器：${escapeHtml(health.python || "—")}</p>
      <p>用环境变量 <code>EASEL_PUBLISH_SCRIPTS</code> / <code>EASEL_PUBLISH_PYTHON</code> 指向可用的目录和解释器后重启。</p>
    </div>`;
  return `<div class="accounts-page">
    <div class="panel account-intro">
      <div>
        <h3>扫码登录一次，之后发布免登</h3>
        <p class="hint">登录态保存在本机浏览器 profile（${escapeHtml(health.profile_base || "~/.easel-browser-profiles")}），不上传任何服务器。
          已登录 ${loggedCount} / ${accounts.length} 个平台。</p>
        <p class="hint">平台可能对机房 / 代理 IP 判风险导致二维码弹不出，遇到就换家宽网络重扫。</p>
      </div>
      <button class="ghost" onclick="refreshAccounts(this)">⟳ 刷新状态</button>
    </div>
    ${healthBanner}
    <div class="accounts-grid">
      ${accounts.map(account => {
        const logged = accountLogged(account.platform);
        const info = accountIdentity(account.platform);
        const busy = state.accountBusy === account.platform;
        const canPublish = account.publish === "video" && account.publish_supported;
        return `<div class="account-card ${logged ? "in" : ""}">
          <div class="account-card-head">
            <div class="account-title">
              <strong>${escapeHtml(account.name)}</strong>
              <small>${canPublish ? "可一键发布成片" : (account.publish === "article" ? "账号登录（图文稿）" : "仅登录")}</small>
            </div>
            ${renderAccountBadge(account.platform)}
          </div>
          <div class="account-identity">
            ${logged
              ? `${renderAccountAvatar(account.platform, account.name)}
                 <div class="account-nick"><strong>${escapeHtml(info?.name || "已登录")}</strong>
                 <small>${escapeHtml(account.profile || "本机登录态")}</small></div>`
              : `<p class="account-note">${escapeHtml(account.note || "")}</p>`}
          </div>
          <div class="account-actions">
            ${logged
              ? `<button class="ghost" onclick="verifyAccount('${account.platform}')"
                   ${state.accountWhoami[account.platform] === "loading" ? "disabled" : ""}>
                   ${state.accountWhoami[account.platform] === "loading" ? "校验中…" : "校验账号"}</button>
                 <button class="ghost danger-text" onclick="logoutAccount('${account.platform}')">退出登录</button>`
              : `<button class="primary" onclick="startAccountLogin('${account.platform}')"
                   ${!account.supported || busy ? "disabled" : ""}>
                   ${busy ? "启动中…" : "登录"}</button>`}
          </div>
        </div>`;
      }).join("")}
    </div>
    <div class="panel account-env">
      <div class="panel-head"><h3>运行环境</h3><span class="sub">发布脚本与浏览器</span></div>
      <div class="account-env-grid">
        <div><span>发布脚本</span><strong class="mono">${escapeHtml(health.scripts_root || "—")}</strong></div>
        <div><span>浏览器解释器</span><strong class="mono">${escapeHtml(health.python || "—")}</strong></div>
        <div><span>Playwright</span><strong class="${health.playwright ? "ok" : "bad"}">${health.playwright ? "可用" : "缺失"}</strong></div>
        <div><span>B站投稿</span><strong class="${health.biliup ? "ok" : "bad"}">${health.biliup ? "biliup 可用" : "未安装 biliup"}</strong></div>
      </div>
    </div>
  </div>`;
}

let accountIdentityBackfillTimer = null;

async function loadAccounts(refresh = false) {
  if (state.accountsLoading) return;
  state.accountsLoading = true;
  try {
    const data = await api(`/api/accounts${refresh ? "?refresh=1" : ""}`);
    state.accounts = data;
    if (data.whoami && typeof data.whoami === "object") {
      // 后端缓存过昵称/头像就直接用，刷新页面不用再起一遍浏览器
      Object.assign(state.accountWhoami, data.whoami);
    }
    if (!state.publishPicked.length && !state.publishPickedTouched) {
      state.publishPicked = defaultPublishPicked(data.accounts);
    }
    if (state.route === "accounts" || state.route === "publish") render();
    scheduleIdentityBackfill(data.accounts || []);
  } catch (error) {
    if (state.route === "accounts") showToast(`读取账号状态失败：${error.message || error}`);
  } finally {
    state.accountsLoading = false;
  }
}

function scheduleIdentityBackfill(accounts) {
  // 已登录但还没有头像/昵称的平台：后端收到 /api/accounts 时会自己补抓
  // （起后台 whoami，参考旧项目 verifyStale 的开页自愈）。
  // 前端隔 3 秒静默重拉一次，抓到就上卡片，用户不用点「校验账号」。
  const missing = accounts.filter(item => item.loggedIn && !accountIdentity(item.platform)?.name).map(item => item.platform);
  if (accountIdentityBackfillTimer) {
    clearTimeout(accountIdentityBackfillTimer);
    accountIdentityBackfillTimer = null;
  }
  if (!missing.length) return;
  accountIdentityBackfillTimer = setTimeout(async () => {
    accountIdentityBackfillTimer = null;
    if (state.route !== "accounts" && state.route !== "publish") return;
    // 只在有身份落地的平台重拉，不无限轮询：4 秒后仍缺就停，等下次进页面再补
    await loadAccounts().catch(() => {});
    const still = (state.accounts?.accounts || []).filter(item =>
      item.loggedIn && !accountIdentity(item.platform)?.name).map(item => item.platform);
    if (still.length && still.length < missing.length) scheduleIdentityBackfill(state.accounts.accounts);
  }, 3000);
}

async function refreshAccounts(button) {
  if (button) button.disabled = true;
  try {
    // 只重读「上次登录成功」的快速状态，不在刷新时并发起多个浏览器；要真校验点卡片上的「校验账号」
    await loadAccounts(true);
    showToast("账号状态已刷新");
  } finally {
    if (button) button.disabled = false;
  }
}

async function verifyAccount(platform, silent = false) {
  // 校验要起浏览器（几十秒）：后端改成后台任务，这里 POST 启动后每 2 秒轮询结果。
  capturePublishDraft(); // 发布页也会重绘，先把正在编辑的文案存草稿
  const sequence = (accountVerifySeq[platform] || 0) + 1;
  accountVerifySeq[platform] = sequence;
  state.accountWhoami[platform] = "loading";
  const repaint = () => {
    if (state.route === "accounts" || state.route === "publish") render();
  };
  repaint();
  const apply = info => {
    state.accountWhoami[platform] = info;
    const account = accountOf(platform);
    if (account) account.loggedIn = Boolean(info.loggedIn);
    if (!silent) showToast(info.loggedIn
      ? `${platformLabel(platform)} 已登录${info.name ? "：" + info.name : ""}`
      : `${platformLabel(platform)} 当前未登录`);
  };
  try {
    await api(`/api/accounts/${platform}/whoami`, { method: "POST", body: JSON.stringify({}) });
  } catch (error) {
    if (accountVerifySeq[platform] !== sequence) return;
    delete state.accountWhoami[platform];
    if (!silent) apiError(error, "校验失败");
    repaint();
    return;
  }
  for (let attempt = 0; attempt < 60; attempt += 1) {
    await new Promise(resolve => setTimeout(resolve, 2000));
    if (accountVerifySeq[platform] !== sequence) return; // 用户又点了别的校验
    let task;
    try {
      task = await api(`/api/accounts/${platform}/whoami`);
    } catch (error) {
      continue; // 网络抖动下一轮再取
    }
    if (task.state === "running") continue;
    if (accountVerifySeq[platform] !== sequence) return;
    if (task.state === "done") {
      apply(task.result || { loggedIn: false, name: "", avatar: "" });
    } else {
      delete state.accountWhoami[platform];
      if (!silent) apiError(new Error(task.error || "校验失败"), "校验失败");
    }
    repaint();
    return;
  }
  // 轮询超时（两分钟）：后端任务还在跑就让它跑完，这里先放开按钮
  if (accountVerifySeq[platform] === sequence) {
    delete state.accountWhoami[platform];
    repaint();
  }
}

async function logoutAccount(platform) {
  const name = platformLabel(platform);
  if (!(await appConfirm(`退出「${name}」会删掉本机浏览器登录态，下次发布需要重新扫码。`, {
    title: "退出登录", danger: true, confirmText: "退出"
  }))) return;
  capturePublishDraft();
  try {
    await api(`/api/logout/${platform}`, { method: "POST", body: "{}" });
    delete state.accountWhoami[platform];
    // 退出后不能再留着勾选：否则「发布到已选平台」会拿一个未登录的平台去发
    if (state.publishPicked.includes(platform)) {
      state.publishPicked = state.publishPicked.filter(item => item !== platform);
    }
    showToast(`已退出${name}`);
    await loadAccounts(true);
    if (state.route === "publish") render();
  } catch (error) {
    apiError(error, "退出失败");
  }
}

async function startAccountLogin(platform) {
  const name = platformLabel(platform);
  stopAccountPoll();
  state.accountSms = "";
  state.accountSmsError = "";
  state.accountBusy = platform;
  state.accountLogin = { platform, name, state: "starting", message: "正在启动浏览器并准备二维码…", qr: "" };
  accountModalSig = "";
  renderAccountModal();
  if (state.route === "accounts") render();
  try {
    const result = await api(`/api/login/${platform}`, { method: "POST", body: "{}" });
    state.accountBusy = "";
    state.accountLogin = {
      platform, name,
      state: result.state || "starting",
      message: result.message || "",
      qr: result.qr || "",
      qrTs: result.qrTs || 0
    };
    renderAccountModal();
    startAccountPoll(platform);
  } catch (error) {
    state.accountBusy = "";
    state.accountLogin = { platform, name, state: "error", message: error.message || "启动登录失败", qr: "" };
    renderAccountModal();
  } finally {
    if (state.route === "accounts") render();
  }
}

function startAccountPoll(platform) {
  stopAccountPoll();
  const startedAt = Date.now();
  state.accountPoll = setInterval(async () => {
    const login = state.accountLogin;
    if (!login || login.platform !== platform) { stopAccountPoll(); return; }
    if (Date.now() - startedAt > 360000) {
      state.accountLogin = { ...login, state: "expired", message: "登录等待超时，请关闭后重新登录", qr: "" };
      stopAccountPoll();
      renderAccountModal();
      return;
    }
    try {
      const status = await api(`/api/login/${platform}/status`);
      if (!state.accountLogin || state.accountLogin.platform !== platform) return;
      state.accountLogin = { ...state.accountLogin, ...status, qr: status.qr || "", qrTs: status.qrTs || 0 };
      renderAccountModal();
      if (["success", "expired", "error"].includes(status.state)) {
        stopAccountPoll();
        if (status.state === "success") {
          showToast(`${platformLabel(platform)} 登录成功`);
          state.accountSms = "";
          await loadAccounts(true);
          // 等登录浏览器退出（释放 profile 锁）再真校验一次，顺手把昵称头像带出来
          setTimeout(() => verifyAccount(platform, true), 5000);
        }
      }
    } catch (error) {
      // 单次轮询失败不打断，等下一轮
    }
  }, 1500);
}

function stopAccountPoll() {
  if (state.accountPoll) {
    clearInterval(state.accountPoll);
    state.accountPoll = null;
  }
}

function setAccountSms(value) {
  state.accountSms = String(value || "").replace(/\D/g, "").slice(0, 8);
}

async function submitAccountSms() {
  const login = state.accountLogin;
  if (!login) return;
  if (state.accountSms.length < 4) {
    state.accountSmsError = "请输入手机上收到的验证码";
    renderAccountModal();
    return;
  }
  state.accountSmsBusy = true;
  state.accountSmsError = "";
  renderAccountModal();
  try {
    await api(`/api/login/${login.platform}/sms`, {
      method: "POST", body: JSON.stringify({ code: state.accountSms })
    });
    state.accountLogin = { ...login, state: "verifying", message: "验证码已提交，正在登录…" };
    state.accountSms = "";
  } catch (error) {
    state.accountSmsError = error.message || "提交验证码失败";
  } finally {
    state.accountSmsBusy = false;
    renderAccountModal();
  }
}

function closeAccountLogin() {
  const login = state.accountLogin;
  // 还停在扫码/验证阶段就顺手停掉后台登录进程，别让浏览器一直挂着等超时
  if (login && ["starting", "qr_ready", "scanned", "sms_required", "verifying", "unknown"].includes(login.state)) {
    api(`/api/login/${login.platform}/cancel`, { method: "POST", body: "{}" }).catch(() => {});
  }
  stopAccountPoll();
  state.accountLogin = null;
  state.accountSms = "";
  state.accountSmsError = "";
  state.accountSmsBusy = false;
  accountModalSig = "";
  renderAccountModal();
  if (state.route === "accounts") render();
}

function renderAccountModal() {
  const host = document.getElementById("accountModal");
  if (!host) return;
  const login = state.accountLogin;
  if (!login) {
    host.hidden = true;
    host.innerHTML = "";
    accountModalSig = "";
    return;
  }
  host.hidden = false;
  const stateLabel = ACCOUNT_STATE_LABEL[login.state] || login.state;
  const signature = [login.platform, login.state, login.qr, login.qrTs, login.message,
    state.accountSmsBusy, state.accountSmsError].join("|");
  if (signature === accountModalSig) return;
  accountModalSig = signature;
  let body = "";
  if (login.state === "qr_ready" && login.qr) {
    body = `<img class="login-qr" src="${escapeHtml(login.qr)}?v=${encodeURIComponent(login.qrTs || Date.now())}" alt="登录二维码">
      <p class="login-tip">二维码 ${login.qrTs ? "会自动刷新" : ""}，过期就关掉重开</p>`;
  } else if (login.state === "sms_required") {
    body = `<p class="login-tip">${escapeHtml(login.message || "平台风控要求短信验证，验证码已发到你手机")}</p>
      <input class="login-sms" id="loginSmsInput" inputmode="numeric" maxlength="8" autocomplete="one-time-code"
        placeholder="短信验证码" value="${escapeHtml(state.accountSms)}" oninput="setAccountSms(this.value)"
        onkeydown="if(event.key==='Enter')submitAccountSms()">
      ${state.accountSmsError ? `<p class="login-error">${escapeHtml(state.accountSmsError)}</p>` : ""}
      <button class="primary login-submit" onclick="submitAccountSms()" ${state.accountSmsBusy ? "disabled" : ""}>
        ${state.accountSmsBusy ? "提交中…" : "提交验证码"}</button>`;
  } else if (login.state === "success") {
    body = `<div class="login-success">✅</div><p class="login-tip">${escapeHtml(login.name)} 已登录</p>`;
  } else if (["error", "expired"].includes(login.state)) {
    body = `<p class="login-error">${escapeHtml(login.message || stateLabel)}</p>
      <p class="login-tip">可以关掉重试；日志在 data/accounts/_login/ 下</p>`;
  } else {
    body = `<div class="login-wait"><span class="dot-pulse"></span>${escapeHtml(login.message || stateLabel)}</div>`;
  }
  host.innerHTML = `<div class="login-modal" onclick="event.stopPropagation()">
    <div class="login-head">
      <h3>登录 ${escapeHtml(login.name)}</h3>
      <button class="icon-btn" onclick="closeAccountLogin()" title="关闭">✕</button>
    </div>
    <div class="login-state ${escapeHtml(login.state)}">${escapeHtml(stateLabel)}</div>
    ${body}
    <div class="login-foot">
      ${["error", "expired"].includes(login.state)
        ? `<button class="ghost" onclick="startAccountLogin('${login.platform}')">重新登录</button>`
        : ""}
      <button class="ghost" onclick="closeAccountLogin()">${login.state === "success" ? "完成" : "关闭"}</button>
    </div>
  </div>`;
  if (login.state === "sms_required") {
    const input = document.getElementById("loginSmsInput");
    if (input) setTimeout(() => input.focus(), 30);
  }
}

/* ---------- settings ---------- */
/* 一个引擎一个面板：字段能列成选项的，候选都来自 /api/providers/catalog（本机实测）；
   每个面板自带「测试连接」和「保存此引擎」，改一个不影响别的。 */

const COMMON_IMAGE_SIZES = [
  "1152x768", "1024x1024", "768x1152",
  "1280x720", "720x1280", "1536x1024", "1024x1536"
];

const PANEL_SPECS = [
  {
    capability: "runtime",
    name: "runtime",
    title: "本地运行时",
    fields: [
      { key: "ffmpeg_path", label: "FFmpeg", placeholder: "ffmpeg", hint: "只写命令名就走 PATH" },
      { key: "ffprobe_path", label: "FFprobe", placeholder: "自动从 FFmpeg 目录查找" },
      {
        key: "video_encoder",
        label: "视频编码器",
        kind: "select",
        empty: "",
        placeholder: "libx264",
        options: () => [
          { value: "libx264", label: "libx264（默认，画质稳定）" },
          { value: "h264_videotoolbox", label: "h264_videotoolbox（Mac 硬件编码，快 3-5 倍）" },
          { value: "auto", label: "auto（Mac 上自动用硬件编码）" }
        ]
      }
    ],
    readonly: [
      { label: "数据目录", value: () => state.system?.projects_dir || "data/projects" },
      { label: "执行方式", value: () => "顺序执行 · 单项目锁" }
    ],
    hint: "拼接、转码、时长探测都靠这两个二进制。只在本机生效，不涉及密钥。"
  },
  {
    capability: "tts",
    name: "system_tts",
    title: "系统语音（本机）",
    catalogNote: () => providerCatalog("tts", "system_tts").source,
    fields: [
      { key: "voice", label: "音色", kind: "select", empty: "系统默认",
        options: () => asOptions(providerCatalog("tts", "system_tts").voices) },
      { key: "rate", label: "语速", kind: "number", min: 80, max: 320, step: 5 }
    ],
    hint: "走 macOS 的 <code>say</code>，不联网、不要密钥；下面列的就是本机装好的中文音色。"
  },
  {
    capability: "tts",
    name: "local_cosyvoice3",
    title: "CosyVoice3（本地 ComfyUI）",
    catalogNote: () => {
      const info = providerCatalog("tts", "local_cosyvoice3");
      return info.source ? `${info.source} · ${info.online ? "在线" : (info.note || "未连接")}` : "";
    },
    fields: [
      { key: "endpoint", label: "ComfyUI", placeholder: "http://127.0.0.1:8188" },
      { key: "workflow_path", label: "工作流", kind: "select", empty: "用引擎默认工作流",
        options: () => asOptions(providerCatalog("tts", "local_cosyvoice3").workflows)
          .filter(item => /cosy|tts|voice/i.test(item.value))
          .map(item => ({ value: `workflows/${item.value}.json`, label: `${item.value}.json` })) },
      { key: "voice", label: "音色", kind: "select", empty: "工作流里写死",
        options: () => asOptions(providerCatalog("tts", "local_cosyvoice3").speakers) },
      { key: "model_version", label: "模型版本", kind: "select", empty: "工作流里写死",
        options: () => asOptions(providerCatalog("tts", "local_cosyvoice3").models) },
      { key: "speed", label: "语速", kind: "number", min: 0.5, max: 2, step: 0.01 }
    ],
    hint: "音色与模型版本通过 <code>/object_info</code> 从 ComfyUI 节点里读出来，只有装了才会出现在选项里。"
  },
  {
    capability: "tts",
    name: "edge_tts",
    title: "Edge TTS（在线）",
    catalogNote: () => providerCatalog("tts", "edge_tts").source,
    fields: [
      { key: "voice", label: "音色", kind: "select", empty: "zh-CN-XiaoxiaoNeural",
        options: () => asOptions(providerCatalog("tts", "edge_tts").voices) }
    ],
    hint: "需要本机装 <code>edge-tts</code> CLI 且能联网，免密钥。"
  },
  {
    capability: "tts",
    name: "cloud_tts",
    title: "OpenAI TTS（API）",
    fields: [
      { key: "endpoint", label: "Base URL", placeholder: "https://api.openai.com/v1" },
      { key: "model", label: "模型", kind: "select", empty: "tts-1",
        options: () => asOptions(providerCatalog("tts", "cloud_tts").models) },
      { key: "voice", label: "音色", kind: "select", empty: "alloy",
        options: () => asOptions(providerCatalog("tts", "cloud_tts").voices) },
      { key: "speed", label: "语速", kind: "number", min: 0.25, max: 4, step: 0.05 },
      { key: "auth", label: "API Key", kind: "password", placeholder: "sk-… 或 env:OPENAI_API_KEY" }
    ],
    hint: "兼容 OpenAI 的 <code>/audio/speech</code>。把任何 OpenAI 兼容网关的 Base URL 填进来也能用。"
  },
  {
    capability: "image",
    name: "procedural_cards",
    title: "程序化分镜卡（内置）",
    fields: [
      { key: "theme", label: "配色", kind: "select", empty: "自动",
        options: () => asOptions(providerCatalog("image", "procedural_cards").themes) }
    ],
    hint: "不调任何模型，按口播稿直接排版分镜卡，离线即时出图，适合先跑通流程。"
  },
  {
    capability: "image",
    name: "local_qwen_image",
    title: "Qwen-Image（本地 ComfyUI）",
    catalogNote: () => {
      const info = providerCatalog("image", "local_qwen_image");
      return info.source ? `${info.source} · ${info.online ? "在线" : (info.note || "未连接")}` : "";
    },
    fields: [
      { key: "endpoint", label: "ComfyUI", placeholder: "http://127.0.0.1:8188" },
      { key: "workflow_path", label: "工作流", kind: "select", empty: "用引擎默认工作流",
        options: () => asOptions(providerCatalog("image", "local_qwen_image").workflows)
          .filter(item => !/cosy|tts|voice/i.test(item.value))
          .map(item => ({ value: `workflows/${item.value}.json`, label: `${item.value}.json` })) },
      { key: "unet", label: "UNet", kind: "select", empty: "用工作流自带",
        options: () => asOptions(providerCatalog("image", "local_qwen_image").unets) },
      { key: "clip", label: "CLIP", kind: "select", empty: "用工作流自带",
        options: () => asOptions(providerCatalog("image", "local_qwen_image").clips) },
      { key: "vae", label: "VAE", kind: "select", empty: "用工作流自带",
        options: () => asOptions(providerCatalog("image", "local_qwen_image").vaes) },
      { key: "checkpoint", label: "Checkpoint", kind: "select", empty: "用工作流自带",
        when: () => asOptions(providerCatalog("image", "local_qwen_image").checkpoints).length > 0,
        options: () => asOptions(providerCatalog("image", "local_qwen_image").checkpoints) },
      { key: "prompt_suffix", label: "画面风格", placeholder: "例如：柔和逆光、电影胶片" },
      { key: "concurrency", label: "并发生数", kind: "number", min: 1, max: 8, step: 1 }
    ],
    hint: "UNet / CLIP / VAE 留空就用工作流里写死的那个；只有 ComfyUI 里真的存在才会出现在下拉里。"
  },
  {
    capability: "image",
    name: "agnes_image",
    title: "agnes-image（API）",
    catalogNote: () => {
      const info = providerCatalog("image", "agnes_image");
      return info.source ? `${info.source} · ${info.note || ""}` : "";
    },
    fields: [
      { key: "endpoint", label: "Base URL", placeholder: "https://apihub.agnes-ai.com/v1" },
      { key: "model", label: "模型", kind: "select", empty: "填写模型名",
        options: () => asOptions(providerCatalog("image", "agnes_image").image_models
          || providerCatalog("image", "agnes_image").models) },
      { key: "size", label: "尺寸", kind: "datalist", options: () => asOptions(COMMON_IMAGE_SIZES),
        placeholder: "1152x768" },
      { key: "workers", label: "并发生数", kind: "number", min: 1, max: 8, step: 1 },
      { key: "auth", label: "API Key", kind: "password", placeholder: "sk-… 或 env:IMG_API_KEY" }
    ],
    hint: "兼容 OpenAI 的 <code>/images/generations</code>。模型列表是从网关的 <code>/models</code> 里按名字筛出来的；尺寸可下拉挑常见画幅，也能直接填 <code>WxH</code>。"
  },
  {
    capability: "image",
    name: "cloud_image",
    title: "GPT Image（OpenAI）",
    fields: [
      { key: "endpoint", label: "Base URL", placeholder: "https://api.openai.com/v1" },
      { key: "model", label: "模型", kind: "select", empty: "gpt-image-1",
        options: () => asOptions(providerCatalog("image", "cloud_image").models) },
      { key: "size", label: "尺寸", kind: "datalist", options: () => asOptions(COMMON_IMAGE_SIZES),
        placeholder: "留空按画幅自动匹配" },
      { key: "auth", label: "API Key", kind: "password", placeholder: "sk-… 或 env:OPENAI_API_KEY" }
    ],
    hint: "兼容 OpenAI 的 <code>/images/generations</code>。尺寸留空就按画幅自动匹配，下拉里是常见画幅，也能直接填 <code>WxH</code>。"
  },
  {
    capability: "text",
    name: "chat_llm",
    title: "文案模型（OpenAI 兼容）",
    catalogNote: () => {
      const info = providerCatalog("text", "chat_llm");
      return info.source ? `${info.source} · ${info.note || ""}` : "";
    },
    fields: [
      { key: "endpoint", label: "Base URL", placeholder: "https://api.openai.com/v1" },
      { key: "api_format", label: "接口格式", kind: "select",
        options: () => [
          { value: "openai", label: "OpenAI Chat（/v1/chat/completions）" },
          { value: "anthropic", label: "Anthropic Messages（/v1/messages）" }
        ] },
      { key: "model", label: "模型", kind: "select", empty: "填写模型名",
        options: () => asOptions(providerCatalog("text", "chat_llm").text_models
          || providerCatalog("text", "chat_llm").models) },
      { key: "auth", label: "API Key", kind: "password", placeholder: "sk-… 或 env:LLM_API_KEY" },
      { key: "temperature", label: "温度", kind: "number", min: 0, max: 2, step: 0.1 },
      { key: "max_tokens", label: "最大 tokens", kind: "number", min: 256, max: 8192, step: 128 },
      { key: "system_prompt", label: "额外要求", placeholder: "例如：用四川话的语气写，口语化" }
    ],
    hint: "项目工作台的「AI 起草」用它写口播稿。接口格式选 <code>OpenAI Chat</code> 走 <code>/chat/completions</code>，选 <code>Anthropic Messages</code> 走 <code>/v1/messages</code>（本地网关 magpie 等都支持）。"
  },
  {
    capability: "asr",
    name: "script_aligned",
    title: "脚本对齐（无需 ASR）",
    fields: [],
    hint: "口播稿是已知的，直接按脚本文本切时间轴，不跑识别，最省时间。"
  },
  {
    capability: "asr",
    name: "local_whisper",
    title: "faster-whisper（本地）",
    catalogNote: () => {
      const info = providerCatalog("asr", "local_whisper");
      if (!info.source) return "";
      return `${info.source}${info.installed ? " · 依赖已装" : " · 未装依赖（可选，主流程用不到）"}`;
    },
    fields: [
      { key: "model", label: "模型", kind: "select", empty: "large-v3-turbo",
        options: () => asOptions(providerCatalog("asr", "local_whisper").models) },
      { key: "device", label: "设备", kind: "select", empty: "cpu",
        options: () => asOptions(["cpu", "cuda", "auto"]) },
      { key: "compute_type", label: "精度", kind: "select", empty: "int8",
        options: () => asOptions(["int8", "int8_float16", "float16", "float32"]) }
    ],
    hint: "只有旁白和脚本对不上时才需要它。模型名是 faster-whisper 的预置名，第一次用会自动下载。"
  }
];

const PANEL_INDEX = PANEL_SPECS.reduce((acc, spec) => {
  acc[`${spec.capability}:${spec.name}`] = spec;
  return acc;
}, {});

const PROVIDER_GROUPS = [
  { capability: "runtime", title: "本地运行时", sub: "ffmpeg / ffprobe，负责拼接、转码与时长探测", panels: ["runtime"] },
  { capability: "tts", title: "旁白 TTS", sub: "四种发声方式；「默认引擎」决定不指定项目时用哪个", panels: ["system_tts", "local_cosyvoice3", "edge_tts", "cloud_tts"] },
  { capability: "image", title: "生图", sub: "本地 ComfyUI 或 API，生成向导里还能按项目单独切换", panels: ["procedural_cards", "local_qwen_image", "agnes_image", "cloud_image"] },
  { capability: "text", title: "文案模型", sub: "项目工作台里 AI 起草口播稿用它", panels: ["chat_llm"] },
  { capability: "asr", title: "字幕转写 ASR", sub: "只在对不上脚本时才需要真转写", panels: ["script_aligned", "local_whisper"] }
];

function storageSettingsSection() {
  const data = state.storageSettings;
  if (!data || (data.loading && !data.root)) {
    if (!data) loadStorageSettings();
    return `<section class="settings-group">
      <div class="group-head"><div><h3>产物存储位置</h3><p class="group-sub">读取中…</p></div></div>
    </section>`;
  }
  if (!data.root) {
    return `<section class="settings-group">
      <div class="group-head"><div><h3>产物存储位置</h3><p class="group-sub">读取失败：${escapeHtml(data.error || "未知错误")}</p></div></div>
      <div class="panel-foot"><button class="ghost btn-sm" onclick="state.storageSettings=null;render()">重试</button></div>
    </section>`;
  }
  const legacy = (data.legacy_projects || []).length;
  const stateText = data.exists
    ? (data.writable ? "目录可写" : "目录不可写，换一个位置")
    : "目录还不存在，保存时自动创建";
  const stateTone = data.exists && !data.writable ? "bad" : (data.exists ? "ok" : "warn");
  const defaultRoot = data.default_root || "";
  const isDefault = !data.customized;
  return `<section class="settings-group">
      <div class="group-head">
        <div><h3>产物路径</h3><p class="group-sub">成片、配音、分镜图、发布包全部写进这个路径，每个项目一个子文件夹；可改到外置盘或大容量磁盘</p></div>
        <div class="group-active"><span>${isDefault ? "默认位置" : "自定义位置"}</span></div>
      </div>
      <div class="panel-grid single">
        <div class="panel">
          <div class="properties">
            <div class="row"><span>产物路径</span>
              <input id="projects-root-input" value="${escapeHtml(data.root)}" placeholder="${escapeHtml(defaultRoot)}"
                spellcheck="false" autocomplete="off"
                onkeydown="if(event.key==='Enter'){event.preventDefault();saveStorageRoot();}">
            </div>
          </div>
          <p class="hint">直接改成新路径，点「保存」（或按回车）就按改后的来——之后生成的视频和产物都落到这里，已有的不算。默认路径是 <code>${escapeHtml(defaultRoot)}</code>。</p>
          <div class="panel-foot">
            <button class="primary" onclick="saveStorageRoot()">保存</button>
            <button class="ghost" onclick="revealStorageRoot()">打开目录</button>
            ${isDefault ? "" : `<button class="ghost" onclick="useDefaultStorageRoot()">恢复默认</button>`}
            <label class="panel-flag"><input type="checkbox" id="projects-root-migrate" checked><span>同时把现有 ${data.projects || 0} 个项目搬过去</span></label>
            <span class="panel-probe ${stateTone}">${stateText}</span>
          </div>
          ${legacy ? `<p class="hint">还有 ${legacy} 个项目留在默认目录里，没有迁过来——它们照样能打开、能清理，但不会自动搬到新位置。</p>` : ""}
        </div>
      </div>
    </section>`;
}

/* 设置页按类别拆成 tab；一次只渲染一个 tab，页面不再一长到底。 */
const SETTINGS_TABS = [
  { key: "runtime", label: "运行时与存储", sub: "ffmpeg / 编码器 / 产物路径 / 体检结果" },
  { key: "tts", label: "旁白 TTS", sub: "四种发声方式；「默认引擎」决定不指定项目时用哪个" },
  { key: "image", label: "生图", sub: "本地 ComfyUI 或 API，生成向导里还能按项目单独切换" },
  { key: "text", label: "文案模型", sub: "项目工作台里 AI 起草口播稿用它" },
  { key: "asr", label: "字幕转写 ASR", sub: "只在对不上脚本时才需要真转写" }
];

function settingsTab() {
  const current = state.settingsTab || "runtime";
  return SETTINGS_TABS.some(tab => tab.key === current) ? current : "runtime";
}

function setSettingsTab(key) {
  if (settingsTab() === key) return;
  state.settingsTab = key;
  render();
  const view = document.getElementById("view");
  if (view) view.scrollTop = 0;
}

function renderSettings() {
  const catalog = state.providerCatalog || {};
  const stamp = catalog.generated_at
    ? new Date(catalog.generated_at).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })
    : "";
  const catalogLine = stamp
    ? `候选清单生成于 ${escapeHtml(stamp)} · 共 ${PANEL_SPECS.length} 个引擎`
    : `正在探测本机模型…（先按当前值显示，探测完会变成下拉）`;
  const checkingLine = state.providersChecking
    ? `<span class="badge running">后台体检中…（文案模型那一步要真发一次对话，稍等会自动刷新）</span>`
    : "";
  const tab = settingsTab();
  const tabMeta = SETTINGS_TABS.find(item => item.key === tab);
  const tabBody = tab === "runtime"
    ? `${storageSettingsSection()}
       ${providerGroup(PROVIDER_GROUPS.find(group => group.capability === "runtime"))}
       ${settingsHealthBoard()}`
    : providerGroup(PROVIDER_GROUPS.find(group => group.capability === tab));
  return `<div class="section-head">
      <h2>运行时与模型</h2>
      <span class="sub">候选都来自本机实测 · 每个引擎单独测试、单独保存 · 生成时还能按项目切换</span>
    </div>
    <div class="settings-toolbar">
      <button class="ghost" onclick="refreshCatalog()">重新探测本机模型</button>
      <button class="ghost" onclick="checkProviders()">全部体检</button>
      ${checkingLine}
      <span class="muted">${catalogLine} · 测试只验证连通：地址、密钥、模型名能不能对上，不会真的出声出图</span>
    </div>
    <div class="settings-tabs">
      ${SETTINGS_TABS.map(item => `<button type="button" class="settings-tab ${item.key === tab ? "active" : ""}" onclick="setSettingsTab('${item.key}')">${escapeHtml(item.label)}</button>`).join("")}
    </div>
    <p class="settings-tab-sub">${escapeHtml(tabMeta.sub)}</p>
    ${tabBody}
    ${tab === "runtime" ? `<div class="output-links" style="margin-top:14px">
      <button class="primary" onclick="saveProviders()">保存全部配置</button>
      <span class="muted">日常改一个引擎用面板里的「保存此引擎」；这一颗是兜底，会把所有面板的值一起提交</span>
    </div>` : ""}`;
}

function settingsHealthBoard() {
  return `<div class="panel" style="margin-top:18px">
      <div class="panel-head"><h3>全部体检结果</h3><span class="sub">正在使用的引擎 + 运行时</span></div>
      <div class="board">
        ${(state.providerHealth || []).map(item => `
          <div class="job">
            <span class="circle ${item.ok ? "done" : "fail"}"></span>
            <span class="job-name">${escapeHtml(item.capability)} · ${escapeHtml(providerLabel(item.name))} <span class="job-meta">${escapeHtml(providerMessage(item))}</span></span>
            <span class="badge ${item.ok ? "done" : "failed"}">${item.ok ? "可用" : "异常"}</span>
          </div>`).join("") || `<div class="muted">尚未体检</div>`}
      </div>
    </div>`;
}

function providerGroup(group) {
  const providers = (state.providerConfig || {}).providers || {};
  const section = group.capability === "runtime" ? null : (providers[group.capability] || {});
  const activeSelect = section ? `
      <div class="group-active">
        <span>默认引擎</span>
        <select id="active-${group.capability}" onchange="activateProvider('${group.capability}', this.value)">${providerOptions(section)}</select>
      </div>` : "";
  return `<section class="settings-group">
      <div class="group-head">
        <div><h3>${escapeHtml(group.title)}</h3><p class="group-sub">${escapeHtml(group.sub)}</p></div>
        ${activeSelect}
      </div>
      <div class="panel-grid${group.panels.length === 1 ? " single" : ""}">${group.panels.map(name => providerPanel(group.capability, name)).join("")}</div>
    </section>`;
}

function providerPanel(capability, name) {
  const spec = PANEL_INDEX[`${capability}:${name}`];
  if (!spec) return "";
  const config = state.providerConfig || {};
  const provider = capability === "runtime"
    ? (config.runtime || {})
    : (((config.providers || {})[capability] || {})[name] || {});
  const isActive = capability !== "runtime" && ((config.providers || {})[capability] || {}).active === name;
  const status = panelStatus(capability, name) || preflightStatus(capability, name);
  const noteSource = spec.catalogNote ? spec.catalogNote() : "";
  const badgeText = capability === "runtime" ? "本机" : (isActive ? "默认" : "备选");
  const rows = (spec.fields || [])
    .filter(field => !field.when || field.when())
    .map(field => `<div class="row"><span>${escapeHtml(field.label)}</span>${fieldControl(capability, name, field, provider)}</div>`)
    .join("");
  const readonlyRows = (spec.readonly || [])
    .map(item => `<div class="row"><span>${escapeHtml(item.label)}</span><input value="${escapeHtml(String(item.value()))}" readonly></div>`)
    .join("");
  const flag = capability === "runtime" ? "" : `
      <label class="panel-flag"><input type="checkbox" id="active-${capability}-${name}" ${isActive ? "checked disabled" : ""}><span>${isActive ? "当前默认" : "存完设为默认"}</span></label>`;
  const hasFields = (spec.fields || []).length > 0 || capability === "runtime";
  const probe = status ? escapeHtml(status.message || (status.ok ? "可用" : "不可用")) : "未测试";
  return `<div class="panel provider-panel" id="panel-${capability}-${name}">
      <div class="panel-head">
        <h3>${escapeHtml(spec.title)}</h3>
        <span class="badge ${isActive || capability === "runtime" ? "done" : ""}">${badgeText}</span>
      </div>
      <div class="properties">${rows}${readonlyRows}</div>
      ${spec.hint ? `<p class="hint">${spec.hint}</p>` : ""}
      ${noteSource ? `<p class="panel-source">候选来源：${escapeHtml(noteSource)}</p>` : ""}
      <div class="panel-foot">
        <button class="ghost" id="btn-${capability}-${name}" onclick="testPanel('${capability}','${name}')">测试连接</button>
        ${hasFields ? `<button class="ghost" onclick="savePanel('${capability}','${name}')">保存此引擎</button>` : ""}
        ${flag}
        <span class="panel-probe ${probeTone(status)}" id="probe-${capability}-${name}">${probe}</span>
      </div>
    </div>`;
}

function fieldControl(capability, name, field, provider) {
  const id = `f-${capability}-${name}-${field.key}`;
  const current = provider[field.key] === undefined || provider[field.key] === null ? "" : String(provider[field.key]);
  const attrs = `id="${id}" data-field="${field.key}"`;
  const placeholder = escapeHtml(field.placeholder || "");
  if (field.kind === "select") {
    const options = field.options ? field.options() : [];
    if (!options.length) {
      return `<input ${attrs} value="${escapeHtml(current)}" placeholder="${field.placeholder ? placeholder : "未探测到候选，可直接填"}">`;
    }
    return buildSelect(attrs, options, current, field.empty || "");
  }
  if (field.kind === "datalist") {
    const listId = `${id}-list`;
    const options = field.options ? field.options() : [];
    return `<input ${attrs} list="${listId}" value="${escapeHtml(current)}" placeholder="${placeholder}"><datalist id="${listId}">${
      options.map(item => `<option value="${escapeHtml(item.value)}"></option>`).join("")
    }</datalist>`;
  }
  if (field.kind === "password") {
    // 后端不回传真实密钥（用哨兵占位）：哨兵渲染成空输入 + "已保存"提示，留空保存 = 保持不变。
    const saved = current === "__EASEL_SAVED__";
    return `<input ${attrs} type="password" value="${saved ? "" : escapeHtml(current)}"
      placeholder="${saved ? "已保存 · 留空保持不变" : placeholder}" autocomplete="off">`;
  }
  if (field.kind === "number") {
    const min = field.min === undefined ? "" : `min="${field.min}"`;
    const max = field.max === undefined ? "" : `max="${field.max}"`;
    const step = field.step === undefined ? "" : `step="${field.step}"`;
    return `<input ${attrs} type="number" ${min} ${max} ${step} value="${escapeHtml(current)}">`;
  }
  return `<input ${attrs} value="${escapeHtml(current)}" placeholder="${placeholder}">`;
}

/* 单个面板的状态：优先用本页刚测出来的结果，其次用全局体检里的那一条。 */
/* 还没测过的可选引擎，先把「为什么跑不起来」写在状态位上，别只显示"未测试"。 */
function preflightStatus(capability, name) {
  if (capability === "asr" && name === "local_whisper"
      && providerCatalog("asr", "local_whisper").installed === false) {
    return { ok: false, warn: true, message: "未安装 faster-whisper（可选，不影响出片）" };
  }
  return null;
}

function probeTone(status) {
  if (!status) return "";
  if (status.warn) return "warn";
  return status.ok ? "ok" : "bad";
}

function panelStatus(capability, name) {
  const local = (state.panelProbe || {})[`${capability}:${name}`];
  if (local) return local;
  if (capability === "runtime") {
    const items = (state.providerHealth || []).filter(item => item.capability === "render");
    if (!items.length) return null;
    const ok = items.every(item => item.ok);
    return { ok, message: ok ? "ffmpeg · ffprobe 可用" : items.filter(item => !item.ok).map(item => item.message).join(" · ") };
  }
  const item = (state.providerHealth || []).find(entry => entry.capability === capability && entry.name === name);
  return item ? { ok: item.ok, message: providerMessage(item) } : null;
}

function panelValues(capability, name) {
  const root = document.getElementById(`panel-${capability}-${name}`);
  const values = {};
  if (!root) return values;
  root.querySelectorAll("[data-field]").forEach(node => {
    const key = node.dataset.field;
    if (!key) return;
    if (node.type === "number") {
      const raw = node.value;
      if (raw === "") return;
      const num = Number(raw);
      if (!Number.isFinite(num)) return;
      const min = Number(node.min);
      const max = Number(node.max);
      values[key] = Math.min(Number.isFinite(max) ? max : num, Math.max(Number.isFinite(min) ? min : num, num));
      return;
    }
    values[key] = String(node.value ?? "").trim();
  });
  return values;
}

function renderProbe(capability, name, result) {
  state.panelProbe = state.panelProbe || {};
  state.panelProbe[`${capability}:${name}`] = result;
  const node = document.getElementById(`probe-${capability}-${name}`);
  if (node) {
    node.className = `panel-probe ${probeTone(result)}`;
    node.textContent = result.message || (result.ok ? "可用" : "不可用");
  }
  const button = document.getElementById(`btn-${capability}-${name}`);
  if (button) {
    button.disabled = false;
    button.textContent = "测试连接";
  }
}

function busyProbe(capability, name) {
  const button = document.getElementById(`btn-${capability}-${name}`);
  if (button) {
    button.disabled = true;
    button.textContent = "测试中…";
  }
  const node = document.getElementById(`probe-${capability}-${name}`);
  if (node) {
    node.className = "panel-probe pending";
    node.textContent = "正在验证是否连通…";
  }
}

function providerOptions(capability) {
  if (!capability) return "";
  return Object.keys(capability).filter(key => key !== "active").map(key => (
    `<option value="${key}" ${capability.active === key ? "selected" : ""}>${providerLabel(key)}</option>`
  )).join("");
}

function providerLabel(key) {
  return providerLabels[key] || key;
}

function providerMessage(item) {
  const message = item.message || "";
  if (/unreachable|connection refused/i.test(message)) return "ComfyUI 未连接";
  if (/no module named/i.test(message)) return "未安装 faster-whisper（可选组件，不影响出片）";
  if (/ffmpeg version/i.test(message)) return message.split(" Copyright")[0];
  if (/^edge-tts edge-tts/i.test(message)) return message.replace(/^edge-tts edge-tts/i, "edge-tts");
  return message;
}

function emptyProject(message) {
  return `<div class="empty">
    <strong>还没有选中项目</strong>
    <span>${message}</span>
    <button class="primary" onclick="setRoute('projects')">返回项目</button>
  </div>`;
}

function selectProject(id) {
  state.selectedProject = state.projects.find(project => project.id === id) || null;
  state.wizardStep = null;
  state.scriptDraft = null;
  // 切项目必须停掉上一个项目的流式起草，否则新项目编辑器会被旧项目的结果覆盖。
  if (state.scriptStreamController) state.scriptStreamController.abort();
  state.scriptStreamController = null;
  state.scriptGenerating = false;
  state.logStep = null;
  state.logText = "";
  state.logLoading = false;
  state.narration = null;
  state.storage = null;
  state.publishRule = null;
  stopNarrationAudio();
  render();
  // 列表里是轻量数据（view === "light"，没有 artifacts/timeline/qc）；项目内页面需要全量详情，后台补一份再重画。
  if (state.selectedProject && state.selectedProject.view === "light") {
    api(`/api/projects/${id}`).then(detail => {
      if (state.selectedProject?.id !== id) return;
      state.selectedProject = detail;
      const index = state.projects.findIndex(project => project.id === id);
      if (index >= 0) state.projects[index] = detail;
      render();
    }).catch(() => {});
  }
}

/* 进入某个页面时补齐它要的数据：设置页需要引擎配置和本机候选清单。 */
function ensureRouteData(route) {
  if (route === "storage") {
    loadStorageOverview();
    if (!state.storageSettings) loadStorageSettings();
  }
  if (route === "settings" && !state.storageSettings) loadStorageSettings();
  if (route === "accounts") loadAccounts();
  if (route === "publish") {
    loadAccounts();
    if (state.selectedProject) {
      loadPublishTasks(state.selectedProject.id);
      loadPublishRule(state.selectedProject.id);
    }
  }
  if (route !== "settings" && route !== "project") return;
  if (!state.providerConfig) loadProviders();
  // 项目页的「音色」下拉也要候选清单，没探测过就顺手拉一份
  if (!state.providerCatalog?.generated_at) refreshCatalog();
}

/* 项目卡/列表统一入口：选中项目并进入项目的某个视图（默认项目工作台）。 */
function openProject(id, route = "project") {
  selectProject(id);
  setRoute(route);
}

async function removeProject(id) {
  if (!(await appConfirm("确定删除这个项目？任务记录也会一并删除。", { title: "删除项目", danger: true, confirmText: "删除" }))) return;
  let deleted = false;
  try {
    await api(`/api/projects/${id}`, { method: "DELETE" });
    deleted = true;
  } catch (error) {
    // 还有任务在跑时后端会拒绝：允许用户强制停止并删除，否则这个项目永远删不掉。
    if (String(error.message || "").includes("正在运行")) {
      if (!(await appConfirm("这个项目还有任务在运行。强制删除会立刻停止它并清掉项目与任务记录，确定？", {
        title: "强制删除", danger: true, confirmText: "强制删除"
      }))) return;
      try {
        await api(`/api/projects/${id}?force=1`, { method: "DELETE" });
        deleted = true;
      } catch (forced) {
        apiError(forced, "删除失败");
        return;
      }
    } else {
      apiError(error, "删除失败");
      return;
    }
  }
  if (!deleted) return;
  // 后端删完记录就返回（文件在后台清理），这里立刻把卡片和任务从本地摘掉，
  // 不等下一次列表刷新——避免「点完删除，项目/任务还挂在那儿」。
  state.projects = state.projects.filter(item => item.id !== id);
  state.jobs = (state.jobs || []).filter(job => job.project_id !== id);
  if (state.selectedProject && state.selectedProject.id === id) {
    state.selectedProject = state.projects[0] || null;
    if (!state.selectedProject && drillRoutes.has(state.route)) state.route = "projects";
  }
  if (state.stepVideos) delete state.stepVideos[id];
  if (state.sceneGrid && state.sceneGrid.projectId === id) state.sceneGrid = null;
  state.viewSignature = null;
  render();
  showToast("项目已删除，文件已移入回收站（可恢复）");
  refresh({ silent: true });
}

async function renameProject() {
  if (!state.selectedProject) return;
  const name = await appPrompt("重命名项目", state.selectedProject.name, { message: "新的项目名称", confirmText: "保存" });
  if (!name || !name.trim() || name.trim() === state.selectedProject.name) return;
  const hasVideo = Boolean(state.selectedProject.output?.video_url);
  if (hasVideo && !(await appConfirm("重命名不会自动重做已有成片，视频中的旧标题会保留。继续？", { title: "重命名提示" }))) return;
  try {
    const project = await api(`/api/projects/${state.selectedProject.id}/rename`, {
      method: "POST", body: JSON.stringify({ name: name.trim() })
    });
    const index = state.projects.findIndex(item => item.id === project.id);
    if (index >= 0) state.projects[index] = project;
    state.selectedProject = project;
    await refresh({ silent: true });
    showToast(hasVideo ? "项目已重命名；如需更新成片标题，请重新生成" : "项目已重命名");
  } catch (error) {
    apiError(error, "重命名失败");
  }
}

function onScriptEditorInput(el) {
  state.scriptDraft = el.value;
  const count = document.getElementById("scriptEditorCount");
  if (!count) return;
  count.textContent = `${scriptCountInfo(el.value)} · 保存后自动重新分段`;
}

async function saveScript() {
  if (!state.selectedProject) return false;
  const projectId = state.selectedProject.id;
  const el = document.getElementById("scriptEditor");
  if (!el) return false;
  if (!el.value.trim()) {
    showToast("文案还是空的，先写点内容或用 AI 起草");
    return false;
  }
  const hasArtifacts = Boolean(state.selectedProject.output?.video_url) ||
    state.jobs.some(job => job.project_id === projectId && job.state === "succeeded");
  if (hasArtifacts && !(await appConfirm("保存文案会清空已生成的旁白、分镜、成片、质检和发布包，并需要重新生成。继续？", { title: "保存文案", danger: true }))) return false;
  try {
    const project = await api(`/api/projects/${projectId}/script`, {
      method: "POST", body: JSON.stringify({ script: el.value })
    });
    if (state.selectedProject?.id === projectId) {
      state.scriptDraft = null;
      const index = state.projects.findIndex(item => item.id === project.id);
      if (index >= 0) state.projects[index] = project;
      state.selectedProject = project;
    }
    await refresh({ silent: true });
    showToast("文案已保存并重新分段");
    return true;
  } catch (error) {
    apiError(error, "保存失败");
    return false;
  }
}

async function saveProjectSettings() {
  if (!state.selectedProject) return;
  const projectId = state.selectedProject.id;
  const hasArtifacts = Boolean(state.selectedProject.output?.video_url) ||
    state.jobs.some(job => job.project_id === projectId && job.state === "succeeded");
  if (hasArtifacts && !(await appConfirm("保存旁白设置会清空已生成的成片、质检和发布包，并需要重新生成。继续？", { title: "保存旁白设置", danger: true }))) return;
  const numberValue = id => {
    const raw = document.getElementById(id)?.value;
    return raw === "" || raw == null ? 0 : Number(raw);
  };
  const payload = {
    voice: document.getElementById("scriptVoice")?.value?.trim() || "",
    rate: numberValue("scriptRate"),
    subtitle_chars: numberValue("scriptSubtitleChars"),
    subtitle_lines: numberValue("scriptSubtitleLines") || 2,
    pause_ms: numberValue("scriptPauseMs"),
    opening_seconds: numberValue("scriptOpeningSeconds") || 3,
    opening_topic: document.getElementById("scriptOpeningTopic")?.value?.trim() || ""
  };
  try {
    const result = await api(`/api/projects/${projectId}/settings`, {
      method: "POST", body: JSON.stringify(payload)
    });
    if (state.selectedProject?.id !== projectId) {
      await refresh({ silent: true });
      return;
    }
    const project = result.project;
    const index = state.projects.findIndex(item => item.id === project.id);
    if (index >= 0) state.projects[index] = project;
    state.selectedProject = project;
    await refresh({ silent: true });
    showToast(result.reset_jobs ? "旁白设置已保存，工作流已标记为待重新生成" : "设置没有变化");
  } catch (error) {
    apiError(error, "保存设置失败");
  }
}

async function setStepProvider(field, value) {
  if (!state.selectedProject) return;
  const project = state.selectedProject;
  const projectId = project.id;
  if (project.running) {
    showToast("项目正在运行，请等当前任务结束再切换引擎");
    render();
    return;
  }
  const current = project.settings?.[field] || "";
  if (current === value) {
    render();
    return;
  }
  const affected = field === "tts_provider" ? "tts" : field === "image_provider" ? "scenes" : null;
  if (affected && state.jobs.some(job => job.project_id === projectId && job.state === "succeeded")) {
    if (!(await appConfirm("切换引擎会把该步骤及后续步骤标记为待重跑，已生成的相关产物会失效。继续？", {
      title: "切换生成引擎", danger: true
    }))) {
      render();
      return;
    }
  }
  try {
    const result = await api(`/api/projects/${projectId}/provider`, {
      method: "POST", body: JSON.stringify({ [field]: value })
    });
    if (state.selectedProject?.id !== projectId) return;
    state.selectedProject = result.project;
    const index = state.projects.findIndex(item => item.id === result.project.id);
    if (index >= 0) state.projects[index] = result.project;
    await refresh({ silent: true });
    showToast(value ? `已切换：${providerLabel(value)}` : "已恢复项目默认引擎");
  } catch (error) {
    apiError(error, "切换引擎失败");
    render();
  }
}

async function saveAndWizard() {
  const ok = await saveScript();
  if (ok === false) return;
  enterWizard();
}

async function runJob(jobId) {
  if (!state.selectedProject) return;
  const projectId = state.selectedProject.id;
  const job = state.jobs.find(item => item.id === jobId);
  const previous = job ? { state: job.state, message: job.message, progress: job.progress } : null;
  state.activeJobId = jobId;
  state.wizardStep = job ? job.step : state.wizardStep;
  if (job) {
    job.state = "running";
    job.progress = Math.max(2, job.progress || 0);
    job.message = "正在启动";
  }
  state.selectedProject.running = true;
  render();
  try {
    // force：已完成的步骤也允许重跑（「↻ 重跑这一步」的语义），后端会把本步和下游一起重置
    await api(`/api/projects/${projectId}/run`, {
      method: "POST", body: JSON.stringify({ job_id: jobId, force: true })
    });
    await refresh({ silent: true });
  } catch (error) {
    state.activeJobId = null;
    if (job && previous) {
      job.state = previous.state;
      job.message = previous.message;
      job.progress = previous.progress;
    }
    if (state.selectedProject) state.selectedProject.running = false;
    render();
    apiError(error, "运行失败");
  }
}

async function rerunProject() {
  if (!state.selectedProject) return;
  if (state.selectedProject.running) {
    showToast("当前项目正在运行，请等待完成");
    return;
  }
  if (!(await appConfirm("重新生成会清空当前成片、封面和发布包，然后按工作流完整重跑。继续？", { title: "重新生成全部", danger: true }))) return;
  try {
    state.selectedProject.running = true;
    render();
    await api(`/api/projects/${state.selectedProject.id}/rerun`, {
      method: "POST", body: JSON.stringify({})
    });
    await refresh({ silent: true });
    showToast("已开始完整重新生成");
  } catch (error) {
    state.selectedProject.running = false;
    render();
    apiError(error, "重新生成失败");
  }
}

async function runQc() {
  if (!state.selectedProject) return;
  try {
    await api(`/api/projects/${state.selectedProject.id}/qc`, { method: "POST", body: "{}" });
    await refresh({ silent: true });
    showToast("QC 已完成");
  } catch (error) {
    apiError(error, "QC 失败");
  }
}

async function loadPublishRule(projectId) {
  if (!projectId || state.publishRule?.projectId === projectId) return;
  try {
    const data = await api(`/api/projects/${projectId}/publish/copy`);
    state.publishRule = { projectId, ...data };
    if (state.route === "publish" && state.selectedProject?.id === projectId) render();
  } catch (error) {
    // 规则接口不可用不阻塞发布页，退回项目名显示即可
    state.publishRule = null;
  }
}

/* 按旧流程规则重算标题/简介/标签，覆盖输入框（不动后端，直到点生成发布包） */
async function regenerateCopy() {
  const project = state.selectedProject;
  if (!project) return;
  try {
    const data = await api(`/api/projects/${project.id}/publish/copy`);
    state.publishRule = { projectId: project.id, ...data };
    const title = document.getElementById("publishTitle");
    const description = document.getElementById("publishDescription");
    const tags = document.getElementById("publishTags");
    if (title) title.value = data.title;
    if (description) description.value = data.description;
    if (tags) tags.value = data.tags.join(", ");
    state.publishDraft = { title: data.title, description: data.description, tags: data.tags.join(", ") };
    updateTitleCount();
    const preview = document.getElementById("publishTagPreview");
    if (preview) preview.innerHTML = data.tags.map(tag => `<span class="tag">#${escapeHtml(tag)}</span>`).join("");
    showToast(`已按规则生成：${data.title.length} 字 · ${data.tags.length} 个标签`);
  } catch (error) {
    apiError(error, "规则生成失败");
  }
}

function updateTitleCount() {
  const input = document.getElementById("publishTitle");
  const label = document.getElementById("publishTitleCount");
  if (!input || !label) return;
  const length = input.value.trim().length;
  label.textContent = `${length}/50`;
  label.classList.toggle("over", length > 50);
}

async function buildPublish() {
  if (!state.selectedProject) return;
  const title = document.getElementById("publishTitle")?.value?.trim();
  const description = document.getElementById("publishDescription")?.value?.trim();
  const tags = (document.getElementById("publishTags")?.value || "")
    .split(/[,，]/)
    .map(tag => tag.trim().replace(/^#/, ""))
    .filter(Boolean);
  const includeVideo = Boolean(document.getElementById("publishIncludeVideo")?.checked);
  if (!title) {
    showToast("标题不能为空，可以点「按规则生成」");
    return;
  }
  if (title.length > 50) {
    if (!(await appConfirm(`标题 ${title.length} 字，超过平台规则上限 50 字，会被截断。仍然继续？`, {
      title: "标题超长", danger: true, confirmText: "继续"
    }))) return;
  }
  try {
    await api(`/api/projects/${state.selectedProject.id}/publish`, {
      method: "POST",
      body: JSON.stringify({ title, description, tags, include_video: includeVideo })
    });
    await refresh({ silent: true });
    state.publishDraft = null;
    showToast("发布包已生成");
  } catch (error) {
    apiError(error, "生成失败");
  }
}

async function releaseVideo() {
  /* 手动补记：平台沿用「一键发布」那排勾选，不再单独维护一套渠道列表。 */
  const project = state.selectedProject;
  if (!project) return;
  if (!state.publishPicked.length) {
    showToast("先在上面勾选至少一个平台");
    return;
  }
  const channels = state.publishPicked.map(platformLabel);
  const note = document.getElementById("releaseNote")?.value?.trim() || "";
  if (project.output?.qc?.status !== "pass" && !(await appConfirm("质检还没通过，仍然要登记为已发布吗？", { title: "质检未通过", danger: true, confirmText: "仍然登记" }))) return;
  if (!(await appConfirm(`确认《${project.output?.publish?.title || project.name}》已经发到：${channels.join(" / ")}？\n这里只写发布记录，不会真的发到平台。`, { title: "登记已发布", confirmText: "登记" }))) return;
  try {
    const result = await api(`/api/projects/${project.id}/release`, {
      method: "POST", body: JSON.stringify({ channels, note })
    });
    const updated = result.project;
    const index = state.projects.findIndex(item => item.id === updated.id);
    if (index >= 0) state.projects[index] = updated;
    state.selectedProject = updated;
    await refresh({ silent: true });
    showToast("已登记发布记录，闭环完成");
  } catch (error) {
    apiError(error, "登记失败");
  }
}

async function revokeRelease() {
  const project = state.selectedProject;
  if (!project) return;
  if (!(await appConfirm("撤回发布只清掉发布记录，成片和发布包都保留。继续？", { title: "撤回发布", danger: true, confirmText: "撤回" }))) return;
  try {
    const result = await api(`/api/projects/${project.id}/unrelease`, { method: "POST", body: "{}" });
    const updated = result.project;
    const index = state.projects.findIndex(item => item.id === updated.id);
    if (index >= 0) state.projects[index] = updated;
    state.selectedProject = updated;
    await refresh({ silent: true });
    showToast("已撤回发布");
  } catch (error) {
    apiError(error, "撤回失败");
  }
}

async function copyPublishCopy() {
  if (!state.selectedProject) return;
  const title = document.getElementById("publishTitle")?.value?.trim() || state.selectedProject.name;
  const description = document.getElementById("publishDescription")?.value?.trim() || "";
  const tags = (document.getElementById("publishTags")?.value || "")
    .split(/[,，]/)
    .map(tag => tag.trim().replace(/^#/, ""))
    .filter(Boolean)
    .map(tag => `#${tag}`)
    .join(" ");
  const text = [title, description, tags].filter(Boolean).join("\n\n");
  try {
    await navigator.clipboard.writeText(text);
    showToast("发布文案已复制");
  } catch (error) {
    showToast("剪贴板不可用，请手动复制");
  }
}

async function openLog(step) {
  if (!state.selectedProject) return;
  state.logStep = step;
  state.logLoading = true;
  state.logText = "";
  render();
  scrollLogPanel();
  try {
    const data = await api(`/api/projects/${state.selectedProject.id}/logs?step=${encodeURIComponent(step)}`);
    state.logText = data.log || "暂无日志";
  } catch (error) {
    state.logText = `读取日志失败：${error.message}`;
  } finally {
    state.logLoading = false;
    render();
    scrollLogPanel();
  }
}

function scrollLogPanel() {
  // 日志面板紧跟在步骤列表后面；打开后必须滚过去，否则长页面里看起来像没反应。
  requestAnimationFrame(() => {
    const panel = document.querySelector(".log-panel");
    if (panel) panel.scrollIntoView({ block: "start", behavior: "smooth" });
  });
}

function closeLog() {
  state.logStep = null;
  state.logText = "";
  render();
}

async function refreshCatalog() {
  try {
    state.providerCatalog = await api("/api/providers/catalog?refresh=1");
    render();
    showToast("已重新探测本机模型");
  } catch (error) {
    apiError(error, "探测失败");
  }
}

async function testPanel(capability, name) {
  busyProbe(capability, name);
  try {
    const values = panelValues(capability, name);
    const result = await api("/api/providers/check", {
      method: "POST",
      body: JSON.stringify({ capability, name, values })
    });
    if (capability === "runtime") {
      state.providerHealth = [
        ...(state.providerHealth || []).filter(item => item.capability !== "render"),
        ...(result.items || [])
      ];
      renderProbe(capability, name, { ok: result.ok, message: result.message || "" });
    } else {
      state.providerHealth = [
        ...(state.providerHealth || []).filter(item => !(item.capability === capability && item.name === name)),
        result
      ];
      renderProbe(capability, name, { ok: result.ok, message: providerMessage(result) });
    }
    showToast(result.ok ? `${PANEL_INDEX[`${capability}:${name}`].title} 可用` : `${PANEL_INDEX[`${capability}:${name}`].title}：${providerMessage(result)}`);
  } catch (error) {
    renderProbe(capability, name, { ok: false, message: error.message || "测试失败" });
    apiError(error, "测试失败");
  }
}

function mergeHealth(items) {
  const list = [...(state.providerHealth || [])];
  (items || []).forEach(item => {
    const index = list.findIndex(entry => entry.capability === item.capability && entry.name === item.name);
    if (index >= 0) list[index] = item;
    else list.push(item);
  });
  state.providerHealth = list;
}

function runtimeProbe(spec, items) {
  const ok = items.length > 0 && items.every(item => item.ok);
  return {
    ok,
    message: ok ? "ffmpeg · ffprobe 可用" : items.filter(item => !item.ok).map(item => item.message).join(" · ")
  };
}

async function savePanel(capability, name) {
  const values = panelValues(capability, name);
  const activate = capability !== "runtime"
    && Boolean(document.getElementById(`active-${capability}-${name}`)?.checked);
  const spec = PANEL_INDEX[`${capability}:${name}`];
  try {
    const result = await api("/api/providers/provider", {
      method: "POST",
      body: JSON.stringify({ capability, name, values, activate })
    });
    state.providerConfig = result.config;
    state.providerResolved = result.resolved || {};
    mergeHealth(result.items);
    const items = result.items || [];
    state.panelProbe = state.panelProbe || {};
    state.panelProbe[`${capability}:${name}`] = capability === "runtime"
      ? runtimeProbe(spec, items)
      : { ok: Boolean(result.provider?.ok), message: providerMessage(result.provider || {}) };
    render();
    showToast(`${spec.title} 已保存${activate ? " · 已设为默认" : ""}`);
  } catch (error) {
    apiError(error, "保存失败");
  }
}

async function activateProvider(capability, name) {
  if (!name) return;
  try {
    const result = await api("/api/providers/provider", {
      method: "POST",
      body: JSON.stringify({ capability, name, values: {}, activate: true })
    });
    state.providerConfig = result.config;
    state.providerResolved = result.resolved || {};
    mergeHealth(result.items);
    render();
    showToast(`${providerLabel(name)} 已设为默认引擎`);
  } catch (error) {
    apiError(error, "切换失败");
  }
}

function writePanelValues(config, capability, name, values) {
  if (capability === "runtime") {
    config.runtime = { ...(config.runtime || {}), ...values };
    return;
  }
  config.providers = config.providers || {};
  config.providers[capability] = config.providers[capability] || {};
  const section = config.providers[capability];
  section[name] = { ...(section[name] || {}), ...values };
}

async function saveProviders() {
  if (!state.providerConfig) {
    showToast("配置还没加载完成，稍等一下再保存");
    return;
  }
  const config = JSON.parse(JSON.stringify(state.providerConfig || {}));
  PANEL_SPECS.forEach(spec => {
    writePanelValues(config, spec.capability, spec.name, panelValues(spec.capability, spec.name));
  });
  PROVIDER_GROUPS.forEach(group => {
    if (group.capability === "runtime") return;
    const select = document.getElementById(`active-${group.capability}`);
    if (select && select.value) {
      config.providers = config.providers || {};
      config.providers[group.capability] = config.providers[group.capability] || {};
      config.providers[group.capability].active = select.value;
    }
  });
  try {
    const result = await api("/api/providers", { method: "POST", body: JSON.stringify({ config }) });
    state.providerConfig = result.config;
    state.providerHealth = result.health || [];
    state.providerResolved = result.resolved || {};
    state.panelProbe = {};
    state.providerCatalog = {};
    state.providersChecking = Boolean(result.checking);
    if (state.providersChecking && !state.providersCheckTimer) {
      state.providersCheckTimer = setTimeout(() => {
        state.providersCheckTimer = null;
        if (state.route === "settings") loadProviders();
      }, 2500);
    }
    render();
    showToast(result.checking ? "全部配置已保存，后台体检中…" : "全部配置已保存");
    refreshCatalog();
  } catch (error) {
    apiError(error, "保存失败");
  }
}

/* 引擎配置单独加载：要联网体检，不跟首屏抢时间。 */
async function loadProviders() {
  try {
    const result = await api("/api/providers");
    state.providerConfig = result.config;
    state.providerHealth = result.health || [];
    state.providerResolved = result.resolved || {};
    // 体检改成了后台线程：首页立即返回（可能还没结果），设置页每 2.5 秒跟一次直到出结果。
    state.providersChecking = Boolean(result.checking);
    if (state.providersChecking && state.route === "settings" && !state.providersCheckTimer) {
      state.providersCheckTimer = setTimeout(() => {
        state.providersCheckTimer = null;
        if (state.route === "settings") loadProviders();
      }, 2500);
    }
    render();
    return result;
  } catch (error) {
    return null;
  }
}

async function checkProviders() {
  const result = await loadProviders();
  if (!result) return apiError(new Error("接口没有响应"), "检查失败");
  state.panelProbe = {};
  render();
  showToast(result.checking ? "后台体检已启动，出结果会自动刷新" : "体检完成");
}

function createFromTemplate(templateId) {
  showCreate(templateId);
}

function showCreate(templateId = null) {
  const select = document.getElementById("templateSelect");
  select.innerHTML = state.templates.map(template => `<option value="${escapeHtml(template.id)}">${escapeHtml(template.name)}</option>`).join("");
  const selectedId = templateId || state.templates[0]?.id || "";
  if (selectedId) select.value = selectedId;
  const nameInput = document.getElementById("projectName");
  const template = state.templates.find(item => item.id === select.value);
  const defaultName = template ? `${template.name} · 新项目` : "";
  nameInput.value = defaultName;
  nameInput.dataset.defaultValue = defaultName;
  select.onchange = () => {
    const next = state.templates.find(item => item.id === select.value);
    if (!nameInput.value.trim() || nameInput.value === nameInput.dataset.defaultValue) {
      const nextDefault = next ? `${next.name} · 新项目` : "";
      nameInput.value = nextDefault;
      nameInput.dataset.defaultValue = nextDefault;
    }
  };
  document.getElementById("createDialog").showModal();
}

function closeCreate() {
  document.getElementById("createDialog").close();
}

function showToast(message) {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove("show"), 2400);
}

/* 应用内弹窗：替代浏览器原生 prompt/confirm，样式与主题一致。 */
function buildAppDialog({ title, message = "", value = "", input = false, confirmText = "确定", danger = false }) {
  return new Promise(resolve => {
    const overlay = document.createElement("div");
    overlay.className = "app-dialog-overlay";
    overlay.innerHTML = `
      <div class="app-dialog" role="dialog" aria-modal="true">
        <h3 class="app-dialog-title">${escapeHtml(title)}</h3>
        ${message ? `<p class="app-dialog-message">${escapeHtml(message)}</p>` : ""}
        ${input ? `<input class="app-dialog-input" value="${escapeHtml(value)}" spellcheck="false">` : ""}
        <div class="app-dialog-actions">
          <button class="ghost" data-role="cancel">取消</button>
          <button class="${danger ? "danger" : "primary"}" data-role="ok">${escapeHtml(confirmText)}</button>
        </div>
      </div>`;
    let finished = false;
    const finish = result => {
      if (finished) return;
      finished = true;
      overlay.remove();
      document.removeEventListener("keydown", onKey);
      resolve(result);
    };
    const submit = () => finish(input ? overlay.querySelector("input").value : true);
    const cancel = () => finish(input ? null : false);
    overlay.addEventListener("click", event => {
      if (event.target === overlay) return cancel();
      const role = event.target.closest("[data-role]")?.dataset.role;
      if (role === "ok") submit();
      if (role === "cancel") cancel();
    });
    const onKey = event => {
      if (event.key === "Escape") cancel();
      if (event.key === "Enter") {
        event.preventDefault();
        submit();
      }
    };
    document.addEventListener("keydown", onKey);
    document.body.appendChild(overlay);
    const field = overlay.querySelector("input");
    if (field) {
      field.focus();
      field.select();
    } else {
      overlay.querySelector("[data-role='ok']")?.focus();
    }
  });
}

function appConfirm(message, { title = "请确认", danger = false, confirmText = "确定" } = {}) {
  return buildAppDialog({ title, message, danger, confirmText }).then(result => result === true);
}

function appPrompt(title, value = "", { message = "", confirmText = "确定" } = {}) {
  return buildAppDialog({ title, message, value, input: true, confirmText })
    .then(result => (result === null ? null : String(result)));
}

function apiError(error, prefix = "请求失败") {
  showToast(`${prefix}：${error?.message || "未知错误"}`);
}

document.getElementById("createForm").addEventListener("submit", async event => {
  event.preventDefault();
  if (state.busy) return;
  state.busy = true;
  const submit = event.target.querySelector('button[type="submit"]');
  if (submit) submit.disabled = true;
  const form = new FormData(event.target);
  try {
    const project = await api("/api/projects", {
      method: "POST", body: JSON.stringify({ name: form.get("name"), template_id: form.get("template_id") })
    });
    state.projects.push(project);
    state.selectedProject = project;
    closeCreate();
    await refresh();
    state.wizardStep = null;
    state.scriptDraft = null;
    setRoute("project");
    showToast("项目已创建，先在这儿生成制作文案");
  } catch (error) {
    apiError(error, "创建失败");
  } finally {
    state.busy = false;
    if (submit) submit.disabled = false;
  }
});

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

/* 刷新/直链进入时，只恢复「不依赖项目」的页面；项目内视图（向导、时间轴、
   质检、发布）必须由人在项目里点进去，否则会拿错项目。 */
const initialRoute = location.hash.replace(/^#/, "");
if (routes[initialRoute] && !drillRoutes.has(initialRoute)) {
  state.route = initialRoute;
  ensureRouteData(initialRoute);
}
window.addEventListener("hashchange", () => {
  const route = location.hash.replace(/^#/, "");
  if (!routes[route]) return;
  if (drillRoutes.has(route) && !state.selectedProject) {
    setRoute("projects");
    return;
  }
  if (route !== state.route) {
    state.route = route;
    ensureRouteData(route);
    render();
  }
});

refresh();
// 引擎配置要联网体检（文案模型那一步尤其慢），别让它挡住首屏。
loadProviders();
setInterval(() => {
  if (document.hidden) return;
  const project = state.selectedProject;
  const busy = Boolean(project?.running) || state.jobs.some(job => job.state === "running");
  const liveRoutes = ["timeline", "qc", "publish"];
  const alwaysLive = ["projects", "project", "generate"];
  if (alwaysLive.includes(state.route) || (busy && liveRoutes.includes(state.route))) {
    refresh({ silent: true });
  }
}, 2000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh({ silent: true });
});
