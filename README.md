# NoteGPT Local - 本地视频总结工具

类似 [notegpt.io](https://notegpt.io/video-summarizer) 的本地视频总结工具，使用 Whisper 进行语音识别，Qwen2.5 进行智能总结。

## 功能特性

- 📁 扫描本地视频目录，支持常见视频格式（mp4, mkv, avi, mov 等）
- 🎙️ 使用 faster-whisper 进行高质量中文语音转录（GPU 加速）
- 🤖 使用 Qwen2.5 本地大模型生成结构化视频总结
- 📝 总结包含：视频摘要、关键要点、详细笔记、重要概念、行动项
- 💾 转录文本和总结自动保存为本地文件
- 🔄 支持断点续传（已处理的视频自动跳过）
- 🌐 现代化 Web 界面，实时查看处理进度

## 系统要求

- **GPU**: NVIDIA 显卡，8GB+ 显存（推荐，也支持 CPU 模式）
- **内存**: 16GB+（推荐 32GB+）
- **Python**: 3.10+
- **FFmpeg**: 需要安装并加入 PATH
- **Ollama**: 需要安装并运行

## 安装步骤

### 1. 安装 FFmpeg

从 [FFmpeg 官网](https://ffmpeg.org/download.html) 下载并安装，确保 `ffmpeg` 命令可用：
```bash
ffmpeg -version
```

### 2. 安装 Ollama

从 [Ollama 官网](https://ollama.com) 下载安装，然后拉取推荐模型：
```bash
# 拉取 Qwen2.5 14B 模型（推荐，约 9GB）
ollama pull qwen2.5:14b

# 或者使用 7B 模型（更快，约 4.7GB）
ollama pull qwen2.5:7b
```

### 3. 安装 CUDA 工具包（GPU 用户）

如果使用 GPU 加速，需要安装 [CUDA Toolkit](https://developer.nvidia.com/cuda-downloads) 和 [cuDNN](https://developer.nvidia.com/cudnn)。

### 4. 安装 Python 依赖

```bash
# 建议使用虚拟环境
python -m venv venv
venv\Scripts\activate  # Windows
# source venv/bin/activate  # Linux/Mac

pip install -r requirements.txt
```

### 5. 启动服务

```bash
python run.py
```

打开浏览器访问 http://localhost:8765

## 使用说明

1. 在 Web 界面输入视频目录路径（如 `D:\Videos\教程`）
2. 点击「扫描目录」查看所有视频文件
3. 根据需要调整模型设置：
   - **Whisper 模型**: `large-v3` 效果最好，`medium` 速度更快
   - **计算设备**: 有 GPU 选 CUDA，否则选 CPU
   - **精度**: GPU 用 float16，CPU 用 float32，显存不足可用 int8
   - **LLM 模型**: `qwen2.5:14b` 效果最好
4. 点击「开始批量总结」
5. 等待处理完成，点击「查看」按钮阅读总结

## 输出文件

对于每个视频文件，会在同目录下生成：
- `视频名_transcript.json` - 带时间戳的转录文本
- `视频名_summary.md` - Markdown 格式的视频总结

## 技术架构

```
视频文件 → FFmpeg(提取音频) → faster-whisper(语音转文字) → Qwen2.5(智能总结) → Markdown文件
```

- **后端**: FastAPI (Python)
- **语音识别**: faster-whisper (基于 CTranslate2，GPU 加速)
- **文本总结**: Ollama + Qwen2.5
- **前端**: TailwindCSS + Vanilla JS
