"""
Test script: transcribe and summarize a single video file.
Run: python test_single.py
"""
import os
import sys
import json
import time
import subprocess
import traceback
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

# Add imageio_ffmpeg to PATH so whisper can find ffmpeg
import imageio_ffmpeg
_ffmpeg_dir = os.path.dirname(imageio_ffmpeg.get_ffmpeg_exe())
os.environ["PATH"] = _ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

VIDEO_PATH = r"E:\BaiduNetdiskDownload\图灵 JAVA+AI大模型智能应用开发\0、SpringAI1.0入门到实战到原理源码全套完整系列课\1.课程介绍.mp4"

def step(msg):
    print(f"\n{'='*60}")
    print(f"  {msg}")
    print(f"{'='*60}")

def timed(func, *args, **kwargs):
    t0 = time.time()
    result = func(*args, **kwargs)
    elapsed = time.time() - t0
    print(f"  ⏱ 耗时: {elapsed:.1f}秒")
    return result

# ── Step 1: Check video file ──
step("Step 1: 检查视频文件")
if not os.path.isfile(VIDEO_PATH):
    print(f"  ❌ 文件不存在: {VIDEO_PATH}")
    sys.exit(1)
size_mb = os.path.getsize(VIDEO_PATH) / (1024*1024)
print(f"  ✅ 文件存在: {size_mb:.1f} MB")

# ── Step 2: Extract audio with FFmpeg ──
step("Step 2: 提取音频 (FFmpeg)")
audio_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_audio.wav")
try:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    print(f"  FFmpeg: {ffmpeg_exe}")
    cmd = [ffmpeg_exe, "-i", VIDEO_PATH, "-vn", "-acodec", "pcm_s16le",
           "-ar", "16000", "-ac", "1", "-y", audio_path]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True)
    print(f"  ⏱ 耗时: {time.time()-t0:.1f}秒")
    if proc.returncode != 0:
        print(f"  ❌ FFmpeg 失败 (exit {proc.returncode})")
        sys.exit(1)
    audio_size = os.path.getsize(audio_path) / (1024*1024)
    print(f"  ✅ 音频提取完成: {audio_size:.1f} MB")
except FileNotFoundError:
    print("  ❌ FFmpeg 未找到")
    sys.exit(1)

# ── Step 3: Load Whisper model ──
step("Step 3: 加载 Whisper 模型 (openai-whisper + PyTorch)")
import torch
import whisper

device_used = "cuda" if torch.cuda.is_available() else "cpu"
print(f"  设备: {device_used}")
if device_used == "cuda":
    print(f"  GPU: {torch.cuda.get_device_name(0)}")
    print(f"  显存: {torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} GB")

t0 = time.time()
model = whisper.load_model("medium", device=device_used)
print(f"  ✅ 模型加载成功! 耗时: {time.time()-t0:.1f}秒")

# ── Step 4: Transcribe ──
step(f"Step 4: 语音转录 (device={device_used})")
t0 = time.time()
import numpy as np
import wave
print("  加载音频数据...")
with wave.open(audio_path, "rb") as wf:
    frames = wf.readframes(wf.getnframes())
    audio_data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
print(f"  音频时长: {len(audio_data)/16000:.0f}秒")
result = whisper.transcribe(model, audio_data, language="zh", verbose=True)
elapsed = time.time() - t0

segments = []
for seg in result["segments"]:
    segments.append({
        "start": round(seg["start"], 2),
        "end": round(seg["end"], 2),
        "text": seg["text"].strip(),
    })

full_text = "\n".join(s["text"] for s in segments)
duration = segments[-1]["end"] if segments else 0
print(f"\n  ✅ 转录完成! {len(segments)} 段, {len(full_text)} 字符, 耗时 {elapsed:.1f}秒")

# Save transcript
transcript_path = os.path.join(os.path.dirname(__file__), "test_transcript.json")
with open(transcript_path, "w", encoding="utf-8") as f:
    json.dump({"text": full_text, "segments": segments, "duration": duration}, f, ensure_ascii=False, indent=2)
print(f"  💾 转录文本已保存: {transcript_path}")

# Print first 500 chars of transcript
print(f"\n  --- 转录预览 (前500字) ---")
print(f"  {full_text[:500]}")

# ── Step 5: Summarize with Ollama ──
step("Step 5: 调用 Ollama 生成总结")
import httpx

# Check Ollama
try:
    resp = httpx.get("http://localhost:11434/api/tags", timeout=5)
    models = [m["name"] for m in resp.json().get("models", [])]
    print(f"  ✅ Ollama 已连接, 可用模型: {models}")
except Exception as e:
    print(f"  ❌ Ollama 未连接: {e}")
    print("  跳过总结步骤，但转录已完成。")
    sys.exit(0)

# Pick model
llm_model = None
for preferred in ["qwen2.5:14b", "qwen2.5:7b", "qwen2.5:32b", "qwen3:8b", "qwen2.5:latest"]:
    if preferred in models:
        llm_model = preferred
        break
if not llm_model and models:
    llm_model = models[0]
if not llm_model:
    print("  ❌ 没有可用的模型，请先 ollama pull qwen2.5:7b")
    sys.exit(0)

print(f"  使用模型: {llm_model}")

system_prompt = """你是一个专业的视频内容分析助手，擅长对技术开发类视频进行总结。请按照以下格式对视频转录文本进行总结：

## 📝 视频摘要
用2-3句话概括视频的核心内容。

## 🎯 关键要点
列出视频中的5-10个关键要点，每个要点用简短的一句话描述。

## 📋 详细笔记
按照视频的逻辑顺序，分章节整理详细内容。

## 💡 重要概念
列出视频中提到的重要技术概念、工具或框架。

## ✅ 总结与行动项
总结视频的核心价值，以及观众可以采取的行动步骤。

注意：保持原文中的技术术语，不要随意翻译英文技术名词。使用 Markdown 格式输出。"""

user_msg = f"以下是视频「1.课程介绍.mp4」（时长: {int(duration//60)}分{int(duration%60)}秒）的转录文本，请对其进行全面总结：\n\n{full_text}"

print(f"  发送 {len(user_msg)} 字符到 LLM...")
t0 = time.time()

resp = httpx.post("http://localhost:11434/api/chat", json={
    "model": llm_model,
    "messages": [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg},
    ],
    "stream": False,
    "options": {"temperature": 0.3, "num_ctx": 32768},
}, timeout=600)

elapsed = time.time() - t0
summary = resp.json()["message"]["content"]
print(f"  ✅ 总结生成完成! 耗时 {elapsed:.1f}秒, {len(summary)} 字符")

# Save summary
summary_path = os.path.join(os.path.dirname(__file__), "test_summary.md")
with open(summary_path, "w", encoding="utf-8") as f:
    f.write(f"# 1.课程介绍.mp4\n\n---\n\n{summary}")
print(f"  💾 总结已保存: {summary_path}")
print(f"\n{'='*60}")
print(f"  🎉 全部完成!")
print(f"{'='*60}")

# Cleanup
if os.path.exists(audio_path):
    os.remove(audio_path)
print("  Done.")
