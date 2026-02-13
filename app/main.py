"""
NoteGPT Local - Local Video Summarizer
FastAPI backend for video transcription and summarization.
"""
import os
import re
import json
import asyncio
import subprocess
import logging
from typing import Optional
from datetime import datetime

import imageio_ffmpeg
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, StreamingResponse
from pydantic import BaseModel

from app.transcriber import transcribe_video
from app.summarizer import summarize_transcript, is_dashscope_configured

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# ── Load config.yml ──
_PROJECT_DIR = os.path.dirname(os.path.dirname(__file__))
_app_config: dict = {}

try:
    import yaml
    _cfg_path = os.path.join(_PROJECT_DIR, "config.yml")
    if os.path.exists(_cfg_path):
        with open(_cfg_path, "r", encoding="utf-8") as _f:
            _app_config = yaml.safe_load(_f) or {}
        if _app_config.get("key"):
            os.environ["DASHSCOPE_API_KEY"] = str(_app_config["key"])
            logger.info("DashScope API Key loaded from config.yml")
        if _app_config.get("output_dir"):
            logger.info(f"Output dir: {_app_config['output_dir']}")
except Exception as e:
    logger.warning(f"Could not load config.yml: {e}")

# Default output directory
OUTPUT_DIR: str = _app_config.get("output_dir", "")

app = FastAPI(title="NoteGPT Local", version="1.0.0")

# Serve static files
STATIC_DIR = os.path.join(_PROJECT_DIR, "static")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Video file extensions
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".ts", ".rmvb"}

# Task tracking
tasks: dict[str, dict] = {}


class ScanRequest(BaseModel):
    directory: str
    output_dir: str = ""


class SummarizeRequest(BaseModel):
    video_paths: list[str]
    whisper_model: str = "medium"
    llm_model: str = "qwen-plus"
    output_dir: str = ""
    concurrency: int = 2  # Number of concurrent DashScope API calls


class TaskStatus(BaseModel):
    task_id: str


@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve the main page."""
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/player", response_class=HTMLResponse)
async def player_page():
    """Serve the player page."""
    return FileResponse(os.path.join(STATIC_DIR, "player.html"))


# ── Video codec helpers ──
_ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

# Cache codec detection results: video_path -> codec_name
_codec_cache: dict[str, str] = {}


def _get_video_codec(video_path: str) -> str:
    """Detect the video codec of a file using ffmpeg -i."""
    if video_path in _codec_cache:
        return _codec_cache[video_path]
    try:
        cmd = [_ffmpeg_exe, "-i", video_path]
        result = subprocess.run(
            cmd, capture_output=True, timeout=15,
            encoding="utf-8", errors="replace",
        )
        for line in result.stderr.split("\n"):
            if "Video:" in line:
                codec_part = line.split("Video:")[1].strip().split()
                if codec_part:
                    codec = codec_part[0].strip(",").lower()
                    logger.info(f"Detected video codec: {codec} for {os.path.basename(video_path)}")
                    _codec_cache[video_path] = codec
                    return codec
    except Exception as e:
        logger.warning(f"Could not detect codec for {video_path}: {e}")
    return "unknown"


def _is_browser_compatible(codec: str) -> bool:
    """Check if the video codec is natively supported in browsers."""
    return codec in ("h264", "vp8", "vp9", "av1", "theora")


def _stream_transcode(video_path: str):
    """Generator: real-time transcode video to H.264 fragmented MP4 via ffmpeg stdout."""
    cmd = [
        _ffmpeg_exe,
        "-i", video_path,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-f", "mp4",
        "-movflags", "frag_keyframe+empty_moov+default_base_moof",
        "-y", "pipe:1",
    ]
    logger.info(f"Stream-transcoding H.265→H.264: {os.path.basename(video_path)}")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        while True:
            chunk = proc.stdout.read(64 * 1024)  # 64 KB chunks
            if not chunk:
                break
            yield chunk
    finally:
        proc.stdout.close()
        proc.wait()


@app.get("/api/video")
async def serve_video(path: str):
    """Serve a video file. Auto stream-transcodes H.265 to H.264."""
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="视频文件不存在")

    codec = await asyncio.to_thread(_get_video_codec, path)
    if _is_browser_compatible(codec):
        return FileResponse(path, media_type="video/mp4",
                            filename=os.path.basename(path))

    # H.265 or other incompatible codec → stream-transcode on the fly
    from urllib.parse import quote
    safe_name = quote(os.path.basename(path))
    return StreamingResponse(
        _stream_transcode(path),
        media_type="video/mp4",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{safe_name}"},
    )


@app.get("/api/transcript")
async def get_transcript(path: str):
    """Get transcript JSON for a video."""
    transcript_path = _get_transcript_path(path)
    if not os.path.exists(transcript_path):
        raise HTTPException(status_code=404, detail="转录文件不存在")
    with open(transcript_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data


@app.get("/api/health")
async def health_check():
    """Check service health and dependencies."""
    return {
        "status": "ok",
        "dashscope_configured": is_dashscope_configured(),
        "output_dir": OUTPUT_DIR,
    }


@app.post("/api/scan")
async def scan_directory(req: ScanRequest):
    """Scan a directory for video files."""
    directory = req.directory.strip()
    if not os.path.isdir(directory):
        raise HTTPException(status_code=400, detail=f"目录不存在: {directory}")

    videos = []
    for root, dirs, files in os.walk(directory):
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext in VIDEO_EXTENSIONS:
                full_path = os.path.join(root, f)
                size_mb = os.path.getsize(full_path) / (1024 * 1024)
                # Check if summary already exists (in output dir)
                scan_output_dir = req.output_dir.strip() or OUTPUT_DIR
                existing = _find_existing_summary(full_path, scan_output_dir)
                videos.append({
                    "path": full_path,
                    "name": f,
                    "size_mb": round(size_mb, 2),
                    "relative_path": os.path.relpath(full_path, directory),
                    "has_summary": existing is not None,
                    "summary_path": existing,
                })

    # Natural sort by filename (1, 2, 3... not 1, 10, 11...)
    videos.sort(key=lambda v: _natural_sort_key(v["name"]))

    return {"directory": directory, "videos": videos, "count": len(videos)}


@app.post("/api/summarize")
async def start_summarize(req: SummarizeRequest, background_tasks: BackgroundTasks):
    """Start batch video summarization task."""
    if not is_dashscope_configured():
        raise HTTPException(status_code=400, detail="请先在 config.yml 中配置百炼 API Key")

    # Use request output_dir or fall back to config
    output_dir = req.output_dir.strip() or OUTPUT_DIR
    if not output_dir:
        raise HTTPException(status_code=400, detail="请设置输出目录")

    # Ensure output dir exists
    os.makedirs(output_dir, exist_ok=True)

    videos = [p for p in req.video_paths if os.path.isfile(p)]
    if not videos:
        raise HTTPException(status_code=400, detail="没有有效的视频文件")

    task_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    tasks[task_id] = {
        "id": task_id,
        "status": "running",
        "total": len(videos),
        "completed": 0,
        "current_file": "",
        "current_step": "",
        "results": [],
        "errors": [],
        "logs": [],
    }

    concurrency = max(1, min(req.concurrency, 8))  # Clamp 1-8

    background_tasks.add_task(
        _process_videos, task_id, videos,
        req.whisper_model, req.llm_model, output_dir, concurrency
    )

    return {"task_id": task_id, "total_videos": len(videos)}


@app.get("/api/task/{task_id}")
async def get_task_status(task_id: str):
    """Get the status of a summarization task."""
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="任务不存在")
    return tasks[task_id]


@app.get("/api/summary")
async def get_summary(path: str, output_dir: str = ""):
    """Read a saved summary file."""
    summary_path = _find_existing_summary(path, output_dir.strip() or OUTPUT_DIR)
    if not summary_path:
        raise HTTPException(status_code=404, detail="总结文件不存在")
    with open(summary_path, "r", encoding="utf-8") as f:
        content = f.read()
    return {"path": summary_path, "content": content}


def _natural_sort_key(s: str):
    """Generate a sort key for natural sorting (1, 2, 3... not 1, 10, 11...)."""
    return [int(c) if c.isdigit() else c.lower() for c in re.split(r'(\d+)', s)]


def _get_summary_path(video_path: str, output_dir: str = "") -> str:
    """Get the target summary path for writing.
    Summary goes to output_dir if set, otherwise next to the video.
    """
    video_name = os.path.splitext(os.path.basename(video_path))[0]
    if output_dir:
        return os.path.join(output_dir, video_name + "_summary.md")
    return os.path.splitext(video_path)[0] + "_summary.md"


def _find_existing_summary(video_path: str, output_dir: str = "") -> Optional[str]:
    """Find an existing summary file, checking output_dir first then next to video."""
    video_name = os.path.splitext(os.path.basename(video_path))[0]
    # Check output_dir first
    if output_dir:
        p = os.path.join(output_dir, video_name + "_summary.md")
        if os.path.exists(p):
            return p
    # Check next to the video
    p = os.path.splitext(video_path)[0] + "_summary.md"
    if os.path.exists(p):
        return p
    return None


def _get_transcript_path(video_path: str) -> str:
    """Get the transcript file path for a video (always next to source video)."""
    base = os.path.splitext(video_path)[0]
    return base + "_transcript.json"


async def _process_videos(task_id: str, videos: list[str],
                          whisper_model: str, llm_model: str,
                          output_dir: str, concurrency: int = 2):
    """Background task: sequential transcription + concurrent summarization pipeline."""
    task = tasks[task_id]
    summarize_sem = asyncio.Semaphore(concurrency)
    pending_tasks: list[asyncio.Task] = []
    completed_count = 0  # Tracks fully-finished videos (transcribe+summarize or skip)

    def add_log(msg: str):
        """Add a log entry with timestamp to the task."""
        ts = datetime.now().strftime("%H:%M:%S")
        entry = f"[{ts}] {msg}"
        task["logs"].append(entry)
        if len(task["logs"]) > 200:
            task["logs"] = task["logs"][-200:]

    def mark_completed():
        nonlocal completed_count
        completed_count += 1
        task["completed"] = completed_count

    add_log(f"📁 输出目录: {output_dir}  |  并发总结数: {concurrency}")

    async def _do_summarize(video_path: str, video_name: str,
                            transcript_data: dict, idx: int):
        """Summarize a single video (runs concurrently, gated by semaphore)."""
        summary_path = _get_summary_path(video_path, output_dir)
        async with summarize_sem:
            try:
                if not transcript_data.get("text", "").strip():
                    add_log(f"⚠️ [{idx+1}/{len(videos)}] {video_name} 转录为空，跳过总结")
                    mark_completed()
                    task["results"].append({
                        "video": video_name, "status": "skipped",
                        "message": "转录文本为空",
                    })
                    return
                add_log(f"🤖 [{idx+1}/{len(videos)}] {video_name} 正在生成总结 ({llm_model})...")
                logger.info(f"[{idx+1}/{len(videos)}] Summarizing: {video_name}")
                summary = await summarize_transcript(
                    transcript_data["text"],
                    video_name,
                    duration=transcript_data.get("duration", 0),
                    model=llm_model,
                )

                header = (
                    f"# {video_name}\n\n"
                    f"> 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                    f"> 视频路径: `{video_path}`\n"
                )
                if transcript_data.get("duration"):
                    d = transcript_data["duration"]
                    header += f"> 视频时长: {int(d//60)}分{int(d%60)}秒\n"
                header += "\n---\n\n"

                with open(summary_path, "w", encoding="utf-8") as f:
                    f.write(header + summary)

                logger.info(f"Summary saved: {summary_path}")
                add_log(f"✅ [{idx+1}/{len(videos)}] {video_name} 总结完成")
                mark_completed()
                task["results"].append({
                    "video": video_name,
                    "status": "success",
                    "summary_path": summary_path,
                })
            except Exception as e:
                logger.error(f"Summarize error {video_name}: {e}", exc_info=True)
                add_log(f"❌ [{idx+1}/{len(videos)}] {video_name} 总结失败: {str(e)}")
                mark_completed()
                task["errors"].append({"video": video_name, "error": str(e)})
                task["results"].append({
                    "video": video_name, "status": "error", "error": str(e),
                })

    # ── Main pipeline: transcribe sequentially, summarize concurrently ──
    for i, video_path in enumerate(videos):
        video_name = os.path.basename(video_path)
        summary_path = _get_summary_path(video_path, output_dir)

        # Skip if already summarized
        if os.path.exists(summary_path):
            add_log(f"✅ [{i+1}/{len(videos)}] {video_name} - 已存在总结，跳过")
            mark_completed()
            task["results"].append({
                "video": video_name, "status": "skipped",
                "summary_path": summary_path,
                "message": "已存在总结文件，跳过",
            })
            continue

        try:
            # Step 1: Transcribe (sequential — GPU bound)
            task["current_file"] = video_name
            task["current_step"] = f"正在转录 ({i+1}/{len(videos)})"
            add_log(f"▶️ [{i+1}/{len(videos)}] 开始转录: {video_name}")
            logger.info(f"[{i+1}/{len(videos)}] Transcribing: {video_name}")

            transcript_path = _get_transcript_path(video_path)

            if os.path.exists(transcript_path):
                with open(transcript_path, "r", encoding="utf-8") as f:
                    transcript_data = json.load(f)
                add_log(f"ℹ️ [{i+1}/{len(videos)}] 已有转录文件，跳过转录")
                logger.info(f"Loaded existing transcript: {transcript_path}")
            else:
                transcript_data = await asyncio.to_thread(
                    transcribe_video, video_path, whisper_model,
                    on_log=add_log
                )
                with open(transcript_path, "w", encoding="utf-8") as f:
                    json.dump(transcript_data, f, ensure_ascii=False, indent=2)
                add_log(f"✅ [{i+1}/{len(videos)}] 转录完成，已保存")
                logger.info(f"Transcript saved: {transcript_path}")

            # Step 2: Fire off summarization concurrently (don't await here)
            t = asyncio.create_task(
                _do_summarize(video_path, video_name, transcript_data, i)
            )
            pending_tasks.append(t)

        except Exception as e:
            logger.error(f"Transcribe error {video_name}: {e}", exc_info=True)
            add_log(f"❌ [{i+1}/{len(videos)}] {video_name} 转录失败: {str(e)}")
            mark_completed()
            task["errors"].append({"video": video_name, "error": str(e)})
            task["results"].append({
                "video": video_name, "status": "error", "error": str(e),
            })

    # Wait for all pending summarization tasks to finish
    if pending_tasks:
        task["current_file"] = ""
        task["current_step"] = f"等待 {len(pending_tasks)} 个总结任务完成..."
        await asyncio.gather(*pending_tasks, return_exceptions=True)

    task["status"] = "completed"
    task["current_file"] = ""
    task["current_step"] = "全部完成"
    add_log(f"🎉 全部处理完成: {completed_count}/{task['total']} 个视频")
    logger.info(f"Task {task_id} completed: {completed_count}/{task['total']} videos processed")
