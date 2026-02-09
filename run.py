"""
Entry point for NoteGPT Local server.
"""
import os

# Set HuggingFace mirror for faster model downloads in China
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

# Load DashScope API key from config.yml if available
try:
    import yaml
    _cfg_path = os.path.join(os.path.dirname(__file__), "config.yml")
    if os.path.exists(_cfg_path):
        with open(_cfg_path, "r", encoding="utf-8") as _f:
            _cfg = yaml.safe_load(_f)
        if _cfg and _cfg.get("key"):
            os.environ["DASHSCOPE_API_KEY"] = str(_cfg["key"])
            print(f"[config] DashScope API Key loaded from config.yml")
except Exception as e:
    print(f"[config] Warning: could not load config.yml: {e}")

import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8765, reload=True)
