# Easel Motion Studio · Requirements

## 定位

跨平台、本地优先的多类型视频生产工作台。模板不是内容题材本身，而是一套可执行的制作契约：

- 画布、帧率与时长提示
- 工作流步骤
- 默认 Provider 偏好
- QC 规则
- 发布元数据

## 已实现的 MVP 范围

1. 项目列表、模板选择、项目重命名与删除
2. 文稿工作台、150 字以内自动分段、项目级旁白设置
3. 工作流 DAG、单步执行、运行全部、完整重跑
4. 真实步骤日志与 Provider 健康检查
5. 真实 TTS、分镜、时间轴、ffmpeg 渲染、QC
6. 成片预览、产物列表、封面、发布包下载
7. SQLite 持久化与本地媒体 Range 服务
8. macOS / Windows / Linux 共用 API 与 UI

## 生成契约

每个项目必须产出：

```text
audio/manifest.json
timeline.json
output/final.mp4
qc/report.json
publish/metadata.json
publish/cover.png
publish/copy.md
publish/publish_pack.zip
```

如果某个 Provider 不可用，工作流必须记录回退原因并继续产出可用成片。

## 项目级旁白设置

```json
{
  "voice": "",
  "rate": 0,
  "pause_ms": 250,
  "subtitle_chars": 0,
  "subtitle_lines": 2,
  "opening_seconds": 3.0
}
```

- `voice` 为空时使用 Provider 默认音色。
- `rate` 为 0 时使用 Provider 默认语速。
- `pause_ms` 同时作用于音频拼接和时间轴间隙。
- `subtitle_chars` 为 0 时按画布宽度自动计算。
- 修改设置会清空已生成产物并将工作流重置为待执行。

## Provider 契约

能力分为：

- `tts`：`system_tts`、`local_cosyvoice3`、`edge_tts`、`cloud_tts`
- `image`：`procedural_cards`、`local_qwen_image`、`cloud_image`
- `asr`：`script_aligned`、`local_whisper`
- `render`：`ffmpeg`、`ffprobe`

所有 Provider 配置必须可序列化到 SQLite；密钥只允许通过 `env:VAR` 引用，不得写入数据库。

## 跨平台规则

- 项目 manifest 使用相对路径，API 返回媒体 URL。
- 模型权重不随应用打包。
- ffmpeg/ffprobe 路径可通过设置配置。
- 中文字体按 macOS、Windows、Linux 常见路径自动探测。
- 音频合成按平台选择 `say`、SAPI 或 espeak。
- Windows 与 macOS 共用同一套 UI、API 和项目数据格式。

## 当前非目标

- 直接调用短视频平台发布 API
- 云端同步与多人协作
- 安装包内的模型权重分发
- 依赖 ASR 的音频导入主流程
- Tauri/Electron 桌面壳（UI 已按可嵌入方式拆分）
