import os
os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

import sys
import traceback

# Check CUDA info
print("=== Environment ===")
try:
    import torch
    print(f"PyTorch: {torch.__version__}, CUDA available: {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"CUDA device: {torch.cuda.get_device_name(0)}")
        print(f"CUDA version (torch): {torch.version.cuda}")
except ImportError:
    print("PyTorch not installed")

import ctranslate2
print(f"CTranslate2: {ctranslate2.__version__}")
print(f"CT2 CUDA compute types: {ctranslate2.get_supported_compute_types('cuda')}")

# Test CPU first (safe)
print("\n=== Testing CPU (int8) ===")
from faster_whisper import WhisperModel
try:
    m = WhisperModel("medium", device="cpu", compute_type="int8")
    print("CPU OK!")
    # Quick test transcription
    print("Model loaded, CPU mode works.")
except Exception as e:
    print(f"CPU FAIL: {e}")
    traceback.print_exc()
