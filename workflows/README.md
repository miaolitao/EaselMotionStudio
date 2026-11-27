# ComfyUI 工作流约定

把 ComfyUI 导出的 **API 格式** JSON 放在这个目录，或在设置页填写绝对路径。

## 获取 API 格式

在 ComfyUI 中打开工作流，使用「Save (API Format)」导出。普通 workflow JSON 包含画布节点信息，服务无法直接提交给 `/prompt`。

## TTS 工作流

服务会：

1. 遍历所有节点，把 `inputs.text`、`inputs.prompt`、`inputs.string` 替换为当前分段文本。
2. 如果节点有 `voice` / `speaker` / `voice_name` 输入，写入项目音色。
3. 如果节点有 `speed` / `rate` 输入，写入项目语速。
4. 找到 `SaveAudio` 节点，下载输出音频。

最小节点要求：

```json
{
  "3": {
    "class_type": "SomeTTSNode",
    "inputs": {
      "text": "会被替换",
      "voice": "会被替换"
    }
  },
  "9": {
    "class_type": "SaveAudio",
    "inputs": {
      "audio": ["3", 0],
      "filename_prefix": "easel"
    }
  }
}
```

## 生图工作流

服务会：

1. 把 prompt 注入 `inputs.text`、`inputs.prompt`、`inputs.positive`、`inputs.string` 中第一个可写的字符串输入。
2. 把 `SaveImage` 节点的 `filename_prefix` 改成当前分段 ID。
3. 下载输出图片并转换为 PNG。

建议在正向提示词节点里只保留一个 `text` 输入，避免同时覆盖正向和负向提示词。

## 默认回退

工作流文件不存在、ComfyUI 未启动、节点输出缺失或请求超时，都会记录日志并回退到：

- TTS：系统语音 → Edge TTS → 静音占位
- 生图：程序化分镜卡

因此即使没有模型，项目也可以完整渲染、QC 和打包。
