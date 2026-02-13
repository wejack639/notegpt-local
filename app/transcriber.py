"""
Video transcription module using openai-whisper (PyTorch).
Extracts audio from video files and transcribes them to text.
"""
import os
import wave
import subprocess
import tempfile
import logging
import time
import numpy as np
from typing import Optional, Callable

import torch
import whisper
import imageio_ffmpeg

logger = logging.getLogger(__name__)

# Global model instance (lazy loaded)
_model = None
_model_size: Optional[str] = None


def _get_ffmpeg() -> str:
    """Get the FFmpeg executable path from imageio_ffmpeg."""
    return imageio_ffmpeg.get_ffmpeg_exe()


def get_model(model_size: str = "medium", on_log: Optional[Callable] = None):
    """Get or create the Whisper model instance."""
    global _model, _model_size
    if _model is None or _model_size != model_size:
        device = "cuda" if torch.cuda.is_available() else "cpu"
        msg = f"正在加载 Whisper 模型 {model_size} ({device})..."
        logger.info(msg)
        if on_log:
            on_log(msg)
        _model = whisper.load_model(model_size, device=device)
        _model_size = model_size
        logger.info("Whisper model loaded successfully")
        if on_log:
            on_log(f"模型加载完成 ✅ ({device})")
    return _model


def extract_audio(video_path: str, audio_path: str, on_log: Optional[Callable] = None) -> str:
    """Extract audio from video file using FFmpeg."""
    ffmpeg_exe = _get_ffmpeg()
    cmd = [
        ffmpeg_exe, "-i", video_path,
        "-vn",                    # No video
        "-acodec", "pcm_s16le",   # PCM 16-bit
        "-ar", "16000",           # 16kHz sample rate (optimal for Whisper)
        "-ac", "1",               # Mono
        "-y",                     # Overwrite
        audio_path
    ]
    if on_log:
        on_log("正在提取音频...")
    logger.info(f"Extracting audio: {video_path}")
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed (exit code {result.returncode})")
    size_mb = round(os.path.getsize(audio_path) / (1024*1024), 1)
    if on_log:
        on_log(f"音频提取完成 ({size_mb} MB)")
    return audio_path


def _load_wav(audio_path: str) -> np.ndarray:
    """Load a 16kHz mono PCM WAV file as float32 numpy array."""
    with wave.open(audio_path, "rb") as wf:
        frames = wf.readframes(wf.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe_video(video_path: str, model_size: str = "medium",
                     on_log: Optional[Callable] = None) -> dict:
    """
    Transcribe a video file to text with timestamps.
    
    Returns:
        dict with keys: 'text' (full transcript), 'segments' (list of segments with timestamps)
    """
    def _log(msg):
        if on_log:
            on_log(msg)

    model = get_model(model_size, on_log=_log)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    _log(f"模型已就绪: {model_size} ({device})")

    # Extract audio to a temp file
    temp_dir = tempfile.mkdtemp()
    audio_path = os.path.join(temp_dir, "audio.wav")

    try:
        extract_audio(video_path, audio_path, on_log)

        # Load audio as numpy array (avoids whisper calling ffmpeg internally)
        _log("加载音频数据...")
        audio_data = _load_wav(audio_path)
        duration = len(audio_data) / 16000.0

        # Guard: empty or extremely short audio causes Whisper reshape crash
        if len(audio_data) == 0:
            _log("⚠️ 视频无音频轨道，跳过转录")
            logger.warning(f"No audio data in {video_path}")
            return {"text": "", "segments": [], "language": "zh", "duration": 0}
        if duration < 1.0:
            # Pad to 1 second of silence so Whisper can process it
            _log(f"⚠️ 音频过短 ({duration:.2f}s)，补齐至1秒")
            pad_len = 16000 - len(audio_data)
            audio_data = np.concatenate([audio_data, np.zeros(pad_len, dtype=np.float32)])
            duration = 1.0

        duration_str = f"{int(duration//60)}分{int(duration%60)}秒"
        _log(f"音频时长: {duration_str}，开始语音识别...")

        logger.info(f"Transcribing: {video_path} ({duration_str})")
        t0 = time.time()
        try:
            result = whisper.transcribe(model, audio_data, language="zh", verbose=False)
        except RuntimeError as e:
            if "reshape" in str(e):
                _log(f"⚠️ Whisper 无法处理此音频（reshape 错误），返回空转录")
                logger.warning(f"Whisper reshape error for {video_path}: {e}")
                return {"text": "", "segments": [], "language": "zh", "duration": duration}
            raise
        elapsed = time.time() - t0

        segments = []
        full_text_parts = []
        for seg in result["segments"]:
            seg_data = {
                "start": round(seg["start"], 2),
                "end": round(seg["end"], 2),
                "text": seg["text"].strip(),
            }
            segments.append(seg_data)
            full_text_parts.append(seg["text"].strip())

        full_text = "\n".join(full_text_parts)
        logger.info(f"Transcription complete: {len(segments)} segments, {len(full_text)} chars, {elapsed:.1f}s")
        _log(f"转录完成: 共 {len(segments)} 段, {len(full_text)} 字符, 耗时 {elapsed:.0f}秒")

        return {
            "text": full_text,
            "segments": segments,
            "language": result.get("language", "zh"),
            "duration": duration,
        }
    finally:
        # Cleanup temp audio file
        if os.path.exists(audio_path):
            os.remove(audio_path)
        if os.path.exists(temp_dir):
            os.rmdir(temp_dir)
