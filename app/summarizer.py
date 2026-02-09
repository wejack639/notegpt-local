"""
Video transcript summarization module using DashScope (阿里云百炼) cloud API.
"""
import os
import json
import logging
import httpx

logger = logging.getLogger(__name__)

# DashScope (阿里云百炼) OpenAI-compatible endpoint
DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

SYSTEM_PROMPT = """你是一个专业的视频内容分析助手，擅长对技术开发类视频进行总结。请按照以下格式对视频转录文本进行总结：

## 📝 视频摘要
用2-3句话概括视频的核心内容。

## 🎯 关键要点
列出视频中的5-10个关键要点，每个要点用简短的一句话描述。

## 📋 详细笔记
按照视频的逻辑顺序，分章节整理详细内容。每个章节包含：
- 章节标题
- 关键内容描述
- 如果涉及代码，请用代码块标注

## 💡 重要概念
列出视频中提到的重要技术概念、工具或框架。

## ✅ 总结与行动项
总结视频的核心价值，以及观众可以采取的行动步骤。

重要要求：
1. **必须使用中文输出**，所有总结内容都要用中文撰写
2. 保持原文中的技术术语（如 Spring AI、RAG、Tools、MCP 等），不要翻译英文技术名词
3. 如果转录文本中有代码片段，尽量还原代码
4. 总结要全面但精炼，抓住重点
5. 使用 Markdown 格式输出"""


def is_dashscope_configured() -> bool:
    """Check if DashScope API key is configured."""
    key = os.environ.get("DASHSCOPE_API_KEY", "")
    return bool(key and len(key) > 10)


def _split_text_into_chunks(text: str, max_chars: int = 8000) -> list[str]:
    """Split long text into manageable chunks for the LLM."""
    if len(text) <= max_chars:
        return [text]

    chunks = []
    lines = text.split("\n")
    current_chunk = []
    current_len = 0

    for line in lines:
        line_len = len(line) + 1
        if current_len + line_len > max_chars and current_chunk:
            chunks.append("\n".join(current_chunk))
            current_chunk = []
            current_len = 0
        current_chunk.append(line)
        current_len += line_len

    if current_chunk:
        chunks.append("\n".join(current_chunk))

    return chunks


async def summarize_transcript(transcript: str, video_name: str,
                                duration: float = 0,
                                model: str = "qwen-plus") -> str:
    """
    Summarize a video transcript using DashScope cloud API.
    """
    if not transcript.strip():
        return "⚠️ 转录文本为空，无法生成总结。"

    duration_str = ""
    if duration > 0:
        minutes = int(duration // 60)
        seconds = int(duration % 60)
        duration_str = f"（时长: {minutes}分{seconds}秒）"

    chunks = _split_text_into_chunks(transcript, max_chars=8000)

    if len(chunks) == 1:
        # Single chunk - direct summarization
        user_msg = f"以下是视频「{video_name}」{duration_str}的转录文本，请对其进行全面总结：\n\n{transcript}"
        summary = await _call_dashscope(model, SYSTEM_PROMPT, user_msg)
        return summary
    else:
        # Multiple chunks - summarize each then consolidate
        logger.info(f"Long transcript ({len(transcript)} chars), split into {len(chunks)} chunks")
        chunk_summaries = []
        for i, chunk in enumerate(chunks):
            user_msg = (
                f"以下是视频「{video_name}」{duration_str}的转录文本的第 {i+1}/{len(chunks)} 部分，"
                f"请提取其中的关键信息和要点：\n\n{chunk}"
            )
            chunk_summary = await _call_dashscope(model, SYSTEM_PROMPT, user_msg)
            chunk_summaries.append(chunk_summary)
            logger.info(f"Chunk {i+1}/{len(chunks)} summarized")

        # Consolidate all chunk summaries
        combined = "\n\n---\n\n".join(
            [f"### 第{i+1}部分摘要\n{s}" for i, s in enumerate(chunk_summaries)]
        )
        consolidate_msg = (
            f"以下是视频「{video_name}」{duration_str}各部分的摘要。"
            f"请将这些摘要整合为一份完整的视频总结，按照标准格式输出：\n\n{combined}"
        )
        final_summary = await _call_dashscope(model, SYSTEM_PROMPT, consolidate_msg)
        return final_summary


async def _call_dashscope(model: str, system: str, user: str) -> str:
    """Call DashScope (阿里云百炼) OpenAI-compatible API."""
    api_key = os.environ.get("DASHSCOPE_API_KEY", "")
    if not api_key:
        raise RuntimeError("DASHSCOPE_API_KEY 未配置，请在 config.yml 中设置 key")

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.3,
        "max_tokens": 4096,
    }

    # Explicitly encode JSON as UTF-8 to avoid ASCII codec errors on Windows
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json; charset=utf-8",
    }

    async with httpx.AsyncClient(timeout=300) as client:
        resp = await client.post(
            f"{DASHSCOPE_BASE_URL}/chat/completions",
            content=body, headers=headers
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]
