# Easel Motion Studio

<p align="center"><img src="docs/screenshots/logo.png" width="140" alt="Easel Motion Studio"></p>

跨平台、本地优先的多类型视频制作工作台。它不是只服务睡前故事的脚本生成器，而是一个由模板、工作流和 Provider 驱动的视频生产台：从文案起草、配音、分镜生图，到 ffmpeg 逐帧渲染、质检、一键发布到各内容平台，全流程在本机完成。

| 工作台 | 发布中心 |
| --- | --- |
| ![项目工作台](docs/screenshots/workspace.png) | ![发布中心](docs/screenshots/publish.png) |

**功能亮点**

- 🎬 **全流程真实出片**：文稿分段 → 旁白合成（CosyVoice3 / Edge TTS / 系统语音）→ 分镜生图（ComfyUI / agnes / OpenAI / 程序化兜底）→ 时间轴 → ffmpeg 逐帧渲染 → 14+2 项 QC → 发布包
- 📺 **一键发布**：扫码登录小红书 / 快手 / 视频号 / 知乎 / B站 / 抖音，成片按平台真发，登录态存本机长期免登
- 🧩 **模板驱动**：7 种内容模板共享同一套 8 步生成管线，模板决定画布、Provider 偏好、画面风格与文案规则
- 🔁 **Provider 回退链**：每个能力（TTS / 生图 / 文案）都有本地兜底，断网也能出片
- 🖥️ **本地优先**：Python 标准库 API + SQLite + 静态 UI，无云端依赖、无账号体系，数据全在 `data/`，可配置迁移到任意目录
- 🧪 **322 项测试**：管线契约、并发安全、路径穿越、发布任务生命周期都有回归覆盖

当前版本是可直接运行的真实 MVP：

- Python 3.9+ 的本地 API（HTTP/SQLite 本身只用标准库）+ 静态桌面式 UI
- 睡前故事渲染额外依赖 Pillow / numpy（见 `requirements.txt`）
- SQLite 项目、任务、Provider 配置持久化
- 真实文稿分段、旁白合成、分镜卡、时间轴、ffmpeg 渲染、QC、发布包
- 支持 ComfyUI 本地工作流、OpenAI 云能力、系统语音和程序化离线回退
- macOS / Windows / Linux 共用同一套 API 和 UI

## 快速启动

前置条件：

- Python 3.9 或更高版本
- `ffmpeg` 与 `ffprobe` 在 PATH 中
- Pillow / numpy：`python3 -m pip install -r requirements.txt`
- macOS 可直接使用系统 `say`；Windows 使用 PowerShell SAPI；Linux 可选 `espeak-ng`

```bash
cd EaselMotionStudio
python3 -m pip install -r requirements.txt
python3 server/main.py
```

启动时会跑一次 `preflight`：缺 Pillow/numpy、ffmpeg 或内置字体时会打印可执行的修复提示，不会静默失败。

打开：

```text
http://127.0.0.1:8765
```

macOS 也可以双击 `start.command`（会自动补 Homebrew 的 PATH），Windows 可双击 `start.bat`。中文字体随仓库放在 `assets/fonts/`，不再依赖仓库外的绝对路径。

## 现在能做什么

1. 从模板创建项目：睡前故事、历史口播、书摘节奏片、短剧、产品宣传片、知识讲解、数据可视化。
2. 项目建好后直接进「项目工作台」：手写文案或让文案模型起草（每段 ≤150 字自动分段），旁白音色、语速、片头报题也在这里设置。
3. 文案保存后，「生成向导」才解锁；向导里只保留 8 个生成步骤，一次点一步。
4. 生成完成进入「成片时间轴 / 质量检测」，确认无误后到发布中心。
5. 发布前先到「账号登录」扫码登录各平台（登录态存本机，一次登录长期免登）；发布中心的标题、简介、标签由旧流程规则自动生成（`睡前故事篇之X分钟 + 动作 + 主题，钩子`，正文 ≤50 字，固定 5 个标签），点「按规则生成」可随时重算，改完生成发布包后可以直接「发布到已选平台」真发，也可以手动补记发布。

菜单只有三层：工作台（项目 / 模板库）、发布账号（账号登录）、成片与交付（成片时间轴 / 质量检测 / 发布中心）、系统（存储管理 / 设置）。
生成向导和时间轴、质检、发布都是「某个项目的视图」，只从项目里下钻，不占侧边栏一级菜单，避免点进去却不知道在操作哪个项目。

## 生成流程

整条链路是「项目 → 文案 → 生成 → 质检 → 发布」，每一步都在页面上点着走：

项目阶段（项目工作台，不进任务表）：`建项目` → `生成文案`（手写 / 文案模型起草）
生成阶段（后端流水线，7 个模板统一）：`opening → tts → scenes → timeline → render → mux → qc → publish_pack`
交付阶段（人工把关）：`成片时间轴` → `质量检测` → `生成发布包` → `发布到已登录平台`（或手动补记）

生成阶段的顺序由 `templates/registry.json` 的 `pipeline` 字段定义。文案没保存时，生成向导会拦回项目工作台。

生成向导一次只推进一个步骤：卡片上点「运行这一步」→ 后端执行 → 成功后自动跳到下一步；卡片内还有「上一步 / 下一步」可来回查看。向导页头有「← 项目工作台」可直接退回。
向导右上角的「全流程图」会打开 `app/flow.html`（内含可直接保存的 `app/flow-steps.png`）。
前序步骤没完成时，后面的步骤会被拒绝执行（HTTP 409 并提示缺哪一步）；重跑某一步会自动把下游步骤置回待运行，避免复用旧产物。

| 步骤 | 实际动作 |
| --- | --- |
| `opening` | 睡前故事：固定 0–8.36s 三段片头（原声口号/tag/报题）+ `opening_tracks.json`；其他模板：ffmpeg 片头卡 |
| `tts` | 按 Provider 链合成每段旁白并拼接 voiceover；睡前故事额外输出 `tts_report.json` 并做拼音 QC；短剧会先按说话人分配音色再合成 |
| `scenes` | 使用已有图片、agnes/ComfyUI/OpenAI 生图，或程序化分镜卡；短剧会先补角色表与角色卡 |
| `timeline` | 根据真实音频时长生成时间轴和字幕分页；睡前故事正文从 8.36s 起，句间 0.35s / 节间 1.5s / 结尾定格 12s |
| `render` | 睡前故事：播放器 UI 逐帧渲染（专辑卡/CD/标题/字幕/频谱/控制键/粒子）+ 场景交叉溶解；其他模板：分镜卡粗剪 |
| `mux` | 睡前故事：片头三段 + 旁白 + 转场音效 + BGM 的树状混流；其他模板：可选混入 `assets/bgm.*` |
| `qc` | 睡前故事：16 项 QC（14 项内容 + 2 项门禁）；其他模板：7 项结构 + 1 项门禁 |
| `publish_pack` | 睡前故事：双封面 + 平台文案 + AI 声明 + 合集说明；其他模板：单封面、文案、metadata 和 zip |

### 睡前故事专属产线

`sleep-story` 模板已复刻「晚风讲史·睡前栏目」的核心流程：

- 固定片头：`0.04s` 口号（gain 2.5）、`1.52s` 栏目 tag（gain 2.0）、`3.6s` 本期报题（gain 2.0），正文从 `8.36s` 起；报题在「旁白设置 → 片头报题」填写，留空则按项目名取题目——栏目后缀（`睡前历史人物志·`）和「X分钟带你看完…」包装都会被去掉，只念题目本身。
- 正文去重：文稿首段若是标题行（没有句末标点、带栏目/时长包装，如 `睡前历史人物志：二十六分钟带你看完…`）就不进配音，与报题重合的开头句也会被削掉；切片在所有步骤之前统一做，TTS 与时间轴口径一致，不会出现两句叠在一起。
- **报题单一来源**：去重比的是片头**实际念出来的那句**（`opening/opening_tracks.json` 的 `topic_text`），不是按当前设置重算。设置改过、片头没重做时会分叉，正文就会复读片头——现在以磁盘上实际口播的文本为准。
- 配音：模板级绑定 CosyVoice3，失败自动回退；每段 ≤150 字，逐段 QC 并写入 `tts_report.json`。
- 画面：播放器 UI 逐帧渲染，场景 0.5s 交叉溶解；支持 agnes 云端生图（`IMG_BASE_URL` / `IMG_MODEL` / `IMG_API_KEY`），未配置时回退程序化分镜。
- 发布：抖音两张（`cover_douyin.png` 竖 1080×1440 + `cover_douyin_4x3.png` 横 1440×1080）、快手 `cover_kuaishou.png`（960×540），标题/简介/5 标签按 `server/copywriter.py` 的规则从脚本自动生成（不手写、不用项目名顶替），附 AI 生成声明与合集说明。
- 封面版式（对齐旧栏目）：**文字整块压在下三分之一、底部留白 9%**，自上而下为「金色毛笔大字 → 钩子句 → 晚风讲史 · 睡前栏目」。大字只放主题（`东北王张作霖`），栏目前缀/时长不上封面；7 字以内排一行、8 字起按词组或均分排两行，**不会从词中间硬切、最多两行**（旧实现会把 14 字项目名切成三行压住脸）。抖音横版必须单独出图，否则平台会拿竖版裁 4:3、把底部的字裁掉一半。

每个项目的产物目录：

```text
data/projects/<project-id>/
  script.txt
  settings.json
  audio/              # 分段 wav、voiceover.wav、manifest.json
  cast/               # 角色表与角色卡（短剧）
  dialogue/           # 对白行与带说话人的分段（短剧）
  images/             # 用户图片（优先复用）
  images/generated/   # 模型生成图片
  scenes/             # 程序化分镜卡、片头
  render/             # 分镜片段与粗剪
  output/final.mp4
  qc/report.json
  publish/            # 封面、文案、metadata、发布包
  logs/               # 每个步骤的日志
```

## 账号登录与一键发布

账号页负责「扫码登录 → 本地保存登录态」，发布中心负责「按平台真发」。

| 平台 | 登录方式 | 一键发布 |
| --- | --- | --- |
| 小红书 | 扫码（Playwright） | 视频 |
| 快手 | 扫码 | 视频 |
| 微信视频号 | 扫码 | 视频 |
| 知乎 | 扫码 | 视频 |
| B站 | 扫码写 cookie | biliup 投稿 |
| 抖音 | 扫码 + 短信验证码 | 视频 |
| 微信公众号 | 后台会话扫码 | 仅登录（发图文稿，成片走视频号） |

登录与发布脚本随本仓库自带（`publish/shared/scripts/`），发布环境一条命令自举：

```bash
scripts/setup_publish.sh   # = python3 -m venv .venv + 装 requirements-publish.txt + playwright install chromium
```

不跑这条命令不影响生成主链路，只是「扫码登录 / 一键发布」不可用，启动 preflight 会给出提示。
浏览器 profile 默认在 `~/.easel-browser-profiles`，与旧项目共用，所以旧项目里登录过的账号，
这里打开就是「已登录」。可用环境变量覆盖：

```bash
EASEL_PUBLISH_SCRIPTS=/path/to/shared/scripts   # 登录/发布脚本目录（默认本仓库 publish/shared/scripts）
EASEL_PUBLISH_PYTHON=/path/to/python            # 带 playwright 的解释器（默认本仓库 .venv）
EASEL_BROWSER_PROFILES=/path/to/profiles        # 浏览器登录态根目录
EASEL_BILIUP=/path/to/biliup                    # B站投稿 CLI
EASEL_LEGACY_ROOT=/path/to/Easel                # 仅一次性迁移登录标记/cookie，及最后兜底
```

登录状态、二维码、日志在 `data/accounts/_login/`；发布任务在 `data/accounts/_publish/`，
每个任务的完整日志在项目的 `publish/publish-<平台>.log`。发布是后台任务，页面每 2 秒轮询进度；
抖音遇风控时会变成「待验证码」，在任务卡片里填手机验证码即可继续。

「发布到已选平台」是**真发**，内容会直接上线，撤回要去平台后台删；只想预览就下载发布包自己传。
平台只需勾一次：「一键发布到平台」里的这排勾选同时供**真发**和**手动补记**（记为已发布）使用，
下方「发布记录」只展示已发布的渠道/时间/备注，并提供撤回，不再重复一份渠道选择。

发布页的平台行和账号页一样带**身份**：已登录就显示头像 + 昵称，并直接在行内提供「校验」「退出」，
发之前能确认「发到哪个号」，不用跳回账号页。头像/昵称在**登录成功那一刻**自动抓取
（不用再点「校验账号」），并落盘到 `data/accounts/whoami.json`，服务重启后仍然显示；
「退出」会同时清掉身份缓存并取消该平台的勾选，避免拿未登录的号去发。

标题按平台上限自动裁剪：文案规则按 ≤50 字生成，但抖音只收 30 字、小红书 20 字（超一个字脚本直接
拒单，实测 `标题过长（41/30）`）。发命令前会按标点优先裁剪（`睡前故事篇之8分钟带你看完东北王张作霖的一生，…`
→ 抖音 22 字保主干），发布包里仍保留完整文案给人看。

## 产物存储位置

生成的成片、配音、分镜图、发布包都存在一个产物路径下，每个项目一个子文件夹。默认是
`data/projects`，在「设置 → 产物路径」里只有一个输入框，改完保存（或按回车）就按改后的来：

- 改完只是换**新产物**的落点，老项目留在原目录也能照常打开、统计、清理；
- 默认勾选「同时把现有项目搬过去」，保存时整目录迁移（同盘 rename，跨盘自动拷贝后删源），
  不勾则只换新产物的落点；有项目正在生成时会拒绝迁移；
- 不能把路径设在某个项目文件夹里面；目录不存在会自动创建，不可写会直接报错；
- `GET /api/storage/settings` 返回 `root` / `default_root` / `customized` / `legacy_projects`。

存储管理页每个分组右侧都有「打开文件夹」，直接在本机文件管理器里定位到
`output/`、`publish/` 这类目录（分组还没产物时退回到项目文件夹）；页头还有
「打开目录 / 更改路径」两个快捷入口。

## Provider 配置

「设置」页一个引擎一个面板：**候选都是本机实测出来的选项**，每个面板自带「测试连接」和「保存此引擎」，改一个不影响别的。全部改完再点「保存全部配置」也只是兜底。

生成时会优先使用当前 Provider；失败会自动回退，保证离线也能出片。

### 选项从哪来

`server/catalog.py` 负责探测本机（结果缓存 30 分钟，设置页有「重新探测本机模型」按钮强制刷新）：

| 面板 | 候选来源 |
| --- | --- |
| 系统语音音色 | `say -v ?`，只留中文音色 |
| CosyVoice 音色 / 模型版本 | ComfyUI `/object_info/FL_CosyVoice3_*` 的输入候选 |
| ComfyUI UNet / CLIP / VAE / Checkpoint | ComfyUI 各 Loader 节点的 `*_name` 候选 |
| 工作流 | `workflows/*.json` 文件名 |
| Edge TTS 音色 | `edge-tts --list-voices`（单独缓存 1 小时，那一趟最慢） |
| OpenAI TTS / GPT Image | 官方固定清单 |
| agnes-image / 文案模型 | 网关 `/models`，按模型名里有没有 `-image-` / `-video-` 分类 |
| whisper 模型 | `faster-whisper` 预置模型名（依赖没装会直接说明） |

拿不到候选时字段自动退回输入框，配置不会因此不可用。

### 测试只验证「通不通」

点「测试连接」只确认这条链路通：地址连得上、密钥认不认、模型/音色在本机或网关里存不存在、依赖装没装。**不会真的合成音频、也不会真的出图**——那是渲染阶段该付的代价，不是点一下测试该付的。

`POST /api/providers/check` 默认就是轻量模式；真要做「出声/出图」的深度自检，body 里给 `"deep": true`。

三层优先级：

1. 模板 `providers` 推荐（`templates/registry.json`）——只在全局还是初始值时生效
2. 全局 `active`（设置页每组的「默认引擎」）——用户显式选过就以此为准，模板不再覆盖
3. 项目级选择（生成向导里「生图引擎 / 配音引擎」下拉，落盘到 `settings.json` 的 `image_provider` / `tts_provider`）——最高优先级

项目级切换会立刻把对应步骤及其下游重置为等待，避免复用旧引擎的产物。

### TTS

- `system_tts`：系统语音兜底，macOS `say`、Windows SAPI、Linux espeak；项目默认引擎来自模板推荐（睡前故事为 CosyVoice3），可在设置页或项目里覆盖。全部引擎都失败时不会再产出静音占位，TTS 步骤会明确失败并提示修复配置。
- `local_cosyvoice3`：ComfyUI API 工作流。仓库自带 `workflows/cosyvoice3.json`（Fun-CosyVoice3-0.5B + `FL_CosyVoice3_SpeakerClone`），ComfyUI 装好节点即可用；音色写 `speaker_preset`（默认 `VoiceStudio_温情读书`），语速 `speed`。
- `edge_tts`：需要安装 `edge-tts` CLI。
- `cloud_tts`：OpenAI TTS。`auth` 可填 `env:OPENAI_API_KEY`，也可直接在设置页粘贴密钥。

ComfyUI TTS 工作流约定：

- 使用 ComfyUI 的 API prompt JSON，不是 UI 导出的普通 workflow JSON。
- 任意节点的 `inputs.text` / `inputs.prompt` / `inputs.string` 会接收当前分段文本。
- `SaveAudio` 节点会输出音频，服务自动下载并转成 wav。
- 可选 `voice` / `speaker` / `voice_name` / `speaker_preset` 与 `speed` / `rate` 输入会被项目设置覆盖；每段有独立稳定 seed。

音频自检与重录（CosyVoice 专用的两道闸）：

- **尾部残留裁剪**只剪「长静默（≥0.1s）之后爆出、且平均零交叉率 ≥2600Hz」的一段，必须同时满足
  「末尾有 ≥0.4s 连续响声」「响声前有静默」「是高频啸叫」三条。语音型的残留不剪波形，交给重录。
  旧实现按「最后一个低零交叉窗口」定位语音终点，中文清辅音（向、权、风）会被当成残留，
  实测把 s04 从 5.86s 剪到 3.15s、s02 从 8.86s 剪到 6.08s，听感就是「话没说完」。
- **吞字哨兵**：按去标点字数 ÷ 时长算语速，超过 `5.6 字/秒`（`speed` > 1 时按倍数放宽）判定合成不完整，
  换随机种子重录一次，两把都不合格取语速更接近正常的那把。同一句话这次 6.08s、下次 8.86s 就是它的典型症状。
- 断点续跑复用旧分段时也会过一遍上面两项自检：坏分段不会被当成「已完成」跳过，重跑即可修好。

### 出片门禁（硬闸口）

`server/gate.py` 把「必须永远成立」的判断从人工听片前移到流水线，三个闸口不通过就让任务失败、绝不进入下一步：

| 闸口 | 位置 | 判据 | 不通过时 |
| --- | --- | --- | --- |
| 文案 | `prepare_segments`（每个步骤开始前） | 正文开头两句与**片头实际报题**的重复度 ≥0.6（剥掉「今天咱们聊」「睡前人物志」「X分钟带你看完」后再比） | 先去重；削完还撞车就抛 `GateError`，要求改稿 |
| 旁白 | `tts` 结束后 | 逐段：文件在、文本与分段一致、无残留、语速 ≤5.6 字/秒（按 `speed`/`rate` 放宽）；且分段与音频一一对应 | 抛 `GateError`，提示重跑配音（坏段自动重录） |
| 成片 | `qc` | 同一套判据再验一次，写进 `qc/report.json` | QC 失败，`publish_pack` 无法继续 |

- 长句不算复读：正文里提到人名（`东北王张作霖，1883年生在奉天`）是正常叙述，只有「基本就是把题目再说一遍」才判重复。
- 时间轴步骤另有一道对应检查：任一分段没有音频就拒绝排时间轴（以前会退回「按字数估时长」，同一句话既有音频又排了时长，听起来就是两句叠在一起）。
- 判据只有一份：合成自检、断点复用、出片门禁都调 `audio.segment_defect` / `audio.cps_limit`，改一处三处同时生效。

### 生图

- `procedural_cards`：默认，无需模型，使用 ffmpeg 渐变卡。
- `local_qwen_image`：本地 ComfyUI。仓库自带 `workflows/qwen_image_2_1.json`（Qwen-Image 2.1 原生节点，UNet + qwen3vl TE + VAE），ComfyUI 跑在 `127.0.0.1:8188` 即可用。
- `agnes_image`：agnes 云端 API，OpenAI 兼容 `/images/generations`。三项配置在设置页「agnes-image（API）」面板里填：Base URL、模型、API Key；也可以写 `env:IMG_BASE_URL` / `env:IMG_MODEL` / `env:IMG_API_KEY` 从环境变量或项目根目录 `.env` 读取。
- `cloud_image`：OpenAI Images。需要 `OPENAI_API_KEY`。

### 文案模型

`chat_llm` 负责项目工作台里的「AI 起草」。它支持两种接口格式，在设置页「接口格式」里选：

| 接口格式 | 请求路径 | 鉴权 | 正文位置 |
| --- | --- | --- | --- |
| `openai`（默认） | `{base}/chat/completions` | `Authorization: Bearer` | `choices[0].message.content` |
| `anthropic` | `{base}/messages` | `x-api-key` + `anthropic-version`（401 时自动改用 Bearer 重试） | `content[]` 里 `type=text` 的块 |

几个实现细节，踩过才知道：

- Base URL 可以只写 `http://127.0.0.1:3425`，会自动补 `/v1`；已经带 `/v1` 或完整路径的保持原样（`providers.normalize_base`）。
- 推理型模型（DeepSeek / GLM / Hy4 等）会先返回 `reasoning_content` / `thinking` 块，正文可能为 `null`。代码只取正文，跳过 thinking，不会把思考过程写进文案。
- `max_tokens` 别调太小：思考也占额度，太小会导致正文为空，报「返回了空内容」。

本机 magpie 网关（`http://127.0.0.1:3425`，Key `magpie`）的可用模型会通过它的 `/models` 自动出现在模型下拉里；当前默认用 `workbuddy-ai/deepseek-v4.1-flash-sg` + Anthropic Messages 格式。

`agnes_image` 默认 1152×864（4:3）、3 并发生成；`local_qwen_image` 默认串行、960×720（与模板画布一致，渲染时无需裁切），工作流的 `width`/`height` 会被设置里的 `size` 覆盖。

ComfyUI 生图工作流约定：

- 使用 API prompt JSON。
- 文本输入键可以是 `text`、`prompt`、`positive` 或 `string`。
- `SaveImage` 节点会输出图片，服务下载后保存到 `images/generated/`，`filename_prefix` 会被改成 `easel_<分段ID>`。
- 每个分段会得到独立且稳定的 `seed`（由分段 ID 哈希而来），不会所有镜头长一样。
- 画面比例会按模板画布自动选择 OpenAI 尺寸；ComfyUI 工作流由设置里的 `size` 决定，渲染阶段会等比裁切。

示例说明见 [`workflows/README.md`](workflows/README.md)。

### ASR

`script_aligned` 是默认模式：文稿就是字幕来源，不需要识别音频。`local_whisper` 的健康检查与配置已预留，当前主流程不依赖 ASR。

## API

```text
GET    /api/health
GET    /api/system                     # 平台/数据目录；不再返回 Provider 密钥
GET    /api/templates
GET    /api/providers                  # 设置页用（含保存的配置）
POST   /api/providers
POST   /api/providers/provider         # 单引擎保存
GET    /api/providers/catalog          # 本机候选（?refresh=1 强制重探）
GET    /api/providers/check?capability=image&name=agnes_image
POST   /api/providers/check            # 用表单当前值试连通（默认轻量）
GET    /api/tts/preview.wav
POST   /api/tts/preview
POST   /api/storage/cleanup            # 全站清理
GET    /api/storage                    # 全站存储总览
GET    /api/storage/settings           # 产物根目录（当前 / 默认 / 是否自定义）
POST   /api/storage/settings           # {root, migrate} 保存路径，migrate 时搬走现有项目
POST   /api/storage/reveal             # {project_id,key} 或 {scope:"root"}：在文件管理器里打开
GET    /api/projects                    # 轻量列表（无 artifacts/timeline/qc，详情单拉）
POST   /api/projects
GET    /api/projects/{id}               # 全量详情
DELETE /api/projects/{id}[?force=1]
POST   /api/projects/{id}/script
POST   /api/projects/{id}/rename
POST   /api/projects/{id}/generate-script
POST   /api/projects/{id}/generate-script-stream   # NDJSON 流式起草
GET    /api/projects/{id}/settings
POST   /api/projects/{id}/settings
POST   /api/projects/{id}/provider
POST   /api/projects/{id}/auto-chain
POST   /api/projects/{id}/run
POST   /api/projects/{id}/run-all
POST   /api/projects/{id}/rerun
GET    /api/projects/{id}/narration
POST   /api/projects/{id}/narration/{segment_id}
GET    /api/projects/{id}/scenes
POST   /api/projects/{id}/scenes/{segment_id}/regenerate
GET    /api/projects/{id}/scenes/prompts
POST   /api/projects/{id}/scenes/prompts
GET    /api/projects/{id}/artifacts
GET    /api/projects/{id}/storage
POST   /api/projects/{id}/storage/cleanup
GET    /api/projects/{id}/timeline
GET    /api/projects/{id}/qc
POST   /api/projects/{id}/qc
GET    /api/projects/{id}/publish
POST   /api/projects/{id}/publish               # body.include_video 默认 false
POST   /api/projects/{id}/publish/run           # 一键发布到已登录平台（后台任务）
GET    /api/publish/tasks?project_id=...        # 发布任务进度（前端 2s 轮询）
POST   /api/publish/tasks/{task_id}/cancel      # 取消进行中的发布任务
POST   /api/publish/tasks/{task_id}/sms         # 抖音风控短信验证码回填
GET    /api/projects/{id}/release
POST   /api/projects/{id}/release
POST   /api/projects/{id}/unrelease
GET    /api/projects/{id}/logs?step=tts
GET    /api/projects/{id}/download
GET    /api/accounts                            # 平台清单 + 登录态 + 发布环境自检
GET    /api/accounts/qr/{platform}.png          # 登录二维码
GET    /api/accounts/{platform}/whoami          # 查询后台校验任务的状态/结果
POST   /api/accounts/{platform}/whoami          # 后台发起一次真校验（起浏览器）
POST   /api/login/{platform}                    # 开始扫码登录
POST   /api/login/{platform}/cancel             # 取消登录（保留登录态/profile）
GET    /api/login/{platform}/status             # 登录状态轮询
POST   /api/login/{platform}/sms                # 抖音登录短信验证码
POST   /api/accounts/{platform}/mp-login        # 公众号后台会话登录
POST   /api/logout/{platform}                   # 退出登录（有发布任务进行中会 409）
POST   /api/storage/reveal                      # 在系统文件管理器打开产物目录
GET    /media/{id}/...
```

写接口要求本机同源的 `HOST/Origin` 和 `Content-Type: application/json`，用来挡住跨站页面调用本地 API。媒体接口支持 `Range`、`HEAD`、`ETag/Last-Modified`，浏览器可以正常拖动预览视频，重复预览会走 304。

## 打包成桌面应用（macOS / Windows）

```bash
scripts/build_desktop.sh        # macOS：产出 dist/EaselMotionStudio.app + .dmg
```

- 原理：pywebview 原生窗口 + 同一进程里的本地 API（PyInstaller onedir），
  系统自带 WebView，不捆 Chromium；Windows 在 CI（`.github/workflows/desktop.yml`）
  或本机 `pyinstaller desktop.spec` 出包。
- 体积（实测 macOS arm64）：`.app` 142MB（ffmpeg 98MB 是大头），**ULMO dmg 51MB**；
  `_grade` 已改纯 PIL 实现，numpy 不再进包。
- 打包后用户数据在用户可见、升级不会碰的目录（macOS: `~/Downloads/EaselMotionStudio`，
  Windows: `C:\EaselMotionStudio`），与仓库/开发数据完全隔离；覆盖安装历史数据不丢。
  老版本的数据目录（`~/Library/Application Support` / `%APPDATA%`）首次启动自动整体迁移；
  便携/多实例可用环境变量 `EASEL_USER_ROOT` 指到任意目录。
- 不进安装包（保持首用安装）：playwright/Chromium（扫码登录用 `scripts/setup_publish.sh`）、
  faster-whisper 及模型。
- CI：`workflow_dispatch` 或推 `v*` tag 时自动出 macOS dmg + Windows zip 工件；
  推 tag（如 `git tag v0.1.0 && git push origin v0.1.0`）还会自动创建
  GitHub Release，并把 dmg/zip 安装包挂到 Release 页供下载。

## 跨平台约定

- 项目内路径使用相对路径；API 返回媒体 URL。
- 模型权重不随应用打包，ComfyUI 和模型由用户自行安装。
- ffmpeg/ffprobe 路径可在设置中配置，服务通过环境变量传给渲染模块。
- 中文字体优先使用 `assets/fonts/` 内置字体，再按 macOS、Windows、Linux 常见路径与 fontconfig 探测。
- 数据默认存放在项目目录的 `data/`；迁移项目时复制整个目录即可。

## 许可

MIT（见仓库根目录 `LICENSE`）。第三方模型、字体与平台脚本按各自的许可使用，不随本项目授权。

## 测试

```bash
PYTHONPYCACHEPREFIX=/tmp/easel-pycache python3 -m unittest discover -s tests -v
node --check app/app.js
```

## 当前限制

- 发布中心可以一键发到已登录平台，但依赖 Easel 旧项目的 Playwright 脚本与 `~/.easel-browser-profiles`；脚本缺失或解释器没有 playwright 时，账号页会直接给出原因和路径。
- 微信公众号只支持登录（发图文稿），成片请发「微信视频号」。
- 发布包默认不重复打包成片（避免 2× 磁盘占用）；需要单文件交付时在发布中心勾选「发布包包含成片」，否则用「下载成片」单独取。
- 生成完成 ≠ 已发布：流水线跑完只把项目标成「待发布」；`published` 状态与 `publish/release.json` 只由「发布到已选平台」成功或人工补记写入；「撤回发布」会把状态退回待发布并删掉记录。
- TTS 没有内置 ASR 时只校验每段音频时长，`tts_report.json` 的 `method` 为 `duration_only`，不会把「文字和自己比」伪装成发音通过。
- ComfyUI 适配器要求用户提供可用的 API 格式工作流；没有工作流时会回退程序化分镜。
- 当前 UI 是本地 Web 桌面式界面，尚未封装 Tauri/Electron 安装包；API 与 UI 已按桌面壳可嵌入的方式拆分。
- ASR 不是默认主流程的一部分，文稿对齐可避免额外模型依赖。
