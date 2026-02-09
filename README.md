# NoteGPT Local - 本地视频总结工具

类似 [notegpt.io](https://notegpt.io/video-summarizer) 的本地视频总结工具，使用 OpenAI Whisper 进行语音识别，阿里云百炼 DashScope API 进行智能总结。

## 功能特性

- **视频扫描** — 扫描本地目录，支持 mp4、mkv、avi、mov、webm、ts、flv、wmv 等格式
- **语音转录** — 使用 openai-whisper (PyTorch) 进行中文语音转录，支持 CUDA GPU 加速
- **AI 总结** — 通过阿里云百炼 DashScope API (qwen-plus/qwen-turbo/qwen-max) 生成结构化中文总结
- **播放器** — 内置视频播放页面：左侧播放视频 + 转录时间轴，右侧显示总结内容，点击时间轴自动跳转
- **H.265 支持** — 自动检测视频编码，H.265 (HEVC) 视频实时流式转码为 H.264 供浏览器播放
- **可配置输出** — 总结 `.md` 文件输出到指定目录，转录 `.json` 文件保留在视频旁
- **断点续传** — 已处理的视频自动跳过，支持增量处理
- **Web 界面** — 现代化深色主题 UI，实时查看处理进度

## 系统要求

- **Python**: 3.10+
- **GPU**: NVIDIA 显卡 + CUDA（推荐，Whisper 转录速度提升 10 倍以上）
- **内存**: 16GB+
- **DashScope API Key**: [阿里云百炼](https://bailian.console.aliyun.com/) 申请

> FFmpeg 无需单独安装，项目通过 `imageio-ffmpeg` 包自带。

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

如需 GPU 加速，确保已安装 [CUDA Toolkit](https://developer.nvidia.com/cuda-downloads) 和对应版本的 PyTorch。

### 2. 配置

复制示例配置文件并填写你的 API Key：

```bash
cp config.yml.example config.yml
```

编辑 `config.yml`：

```yaml
key: your-dashscope-api-key
output_dir: D:\VideoSummaries
```

| 配置项 | 说明 |
|--------|------|
| `key` | 阿里云百炼 DashScope API Key |
| `output_dir` | 总结文件的默认输出目录 |

### 3. 启动

```bash
python run.py
```

浏览器访问 **http://localhost:8765**

## 使用说明

1. 输入视频目录路径和输出目录
2. 点击「扫描目录」查看视频列表
3. 勾选需要总结的视频，选择 DashScope 模型（默认 `qwen-plus`）
4. 点击「开始批量总结」
5. 处理完成后，点击「查看」阅读总结，或点击「播放」打开播放器

### 播放器页面

点击已总结视频的「播放」按钮，打开独立播放页面：

- **左上** — 视频播放器（H.265 自动实时转码）
- **左下** — 转录时间轴（点击跳转，当前片段自动高亮）
- **右侧** — Markdown 总结内容

## 输出文件

| 文件 | 位置 | 说明 |
|------|------|------|
| `视频名_transcript.json` | 视频同目录 | 带时间戳的转录文本（含 segments） |
| `视频名_summary.md` | 配置的输出目录 | Markdown 格式的结构化总结 |

## 技术架构

```
视频文件 → imageio-ffmpeg(提取音频) → openai-whisper(语音转文字) → DashScope API(智能总结) → Markdown
```

- **后端**: FastAPI + Uvicorn
- **语音识别**: openai-whisper (PyTorch, CUDA 加速)
- **文本总结**: 阿里云百炼 DashScope API (OpenAI 兼容接口)
- **视频播放**: ffmpeg 实时流式转码 (H.265 → H.264)
- **前端**: TailwindCSS + Vanilla JS
