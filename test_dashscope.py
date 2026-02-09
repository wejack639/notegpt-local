"""
Test script: call DashScope (百炼) API to summarize a video transcript.
Run: python test_dashscope.py
"""
import json
import time
import yaml
import httpx

# ── Load config ──
with open("config.yml", "r", encoding="utf-8") as f:
    config = yaml.safe_load(f)
API_KEY = config["key"]
print(f"API Key: {API_KEY[:8]}...{API_KEY[-4:]}")

# ── Load transcript ──
TRANSCRIPT_PATH = r"E:\BaiduNetdiskDownload\图灵 JAVA+AI大模型智能应用开发\0、SpringAI1.0入门到实战到原理源码全套完整系列课\47.《航空智能客服项目实战》记忆对话和日志记录_transcript.json"

with open(TRANSCRIPT_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)

text = data["text"]
duration = data.get("duration", 0)
print(f"Transcript: {len(text)} chars, duration: {int(duration//60)}m{int(duration%60)}s")
print(f"Preview: {text[:200]}...")

# ── DashScope API call ──
DASHSCOPE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
MODEL = "qwen-plus"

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

重要要求：
1. **必须使用中文输出**，所有总结内容都要用中文撰写
2. 保持原文中的技术术语（如 Spring AI、RAG、Tools、MCP 等），不要翻译英文技术名词
3. 总结要全面但精炼，抓住重点
4. 使用 Markdown 格式输出"""

video_name = "47.《航空智能客服项目实战》记忆对话和日志记录.mp4"
duration_str = f"（时长: {int(duration//60)}分{int(duration%60)}秒）"
user_msg = f"以下是视频「{video_name}」{duration_str}的转录文本，请对其进行全面总结：\n\n{text}"

payload = {
    "model": MODEL,
    "messages": [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_msg},
    ],
    "temperature": 0.3,
    "max_tokens": 4096,
}

headers = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json; charset=utf-8",
}

# Explicitly encode as UTF-8
body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

print(f"\nCalling DashScope API ({MODEL})...")
print(f"Request body: {len(body)} bytes")
t0 = time.time()

try:
    resp = httpx.post(DASHSCOPE_URL, content=body, headers=headers, timeout=300)
    print(f"Status: {resp.status_code}")
    
    if resp.status_code != 200:
        print(f"Error response: {resp.text[:500]}")
    else:
        result = resp.json()
        summary = result["choices"][0]["message"]["content"]
        elapsed = time.time() - t0
        print(f"✅ Success! {len(summary)} chars, {elapsed:.1f}s")
        print(f"\n{'='*60}")
        print(summary)
        print(f"{'='*60}")
        
        # Save
        out_path = "test_dashscope_summary.md"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(f"# {video_name}\n\n---\n\n{summary}")
        print(f"\n💾 Saved to {out_path}")

except Exception as e:
    print(f"❌ Error: {e}")
