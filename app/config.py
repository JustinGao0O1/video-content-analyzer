from __future__ import annotations

import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("GUANXI_DATA_DIR", BASE_DIR / "data")).resolve()
MEDIA_DIR = DATA_DIR / "media"
ARCHIVE_DIR = DATA_DIR / "archive"
BROWSER_DIR = DATA_DIR / "browser"
COOKIE_DIR = DATA_DIR / "cookies"
DOCUMENTS_DIR = DATA_DIR / "documents"
MODEL_DIR = Path(os.getenv("GUANXI_MODEL_DIR", BASE_DIR / "models")).resolve()
TOOLS_DIR = BASE_DIR / "tools"
STATIC_DIR = BASE_DIR / "app" / "static"
DB_PATH = DATA_DIR / "guanxi.db"

for _dir in (DATA_DIR, MEDIA_DIR, ARCHIVE_DIR, BROWSER_DIR, COOKIE_DIR, DOCUMENTS_DIR, MODEL_DIR, TOOLS_DIR):
    _dir.mkdir(parents=True, exist_ok=True)


def locate_ffmpeg() -> str:
    """Find a usable ffmpeg, preferring the bundled copy."""
    local = TOOLS_DIR / "ffmpeg.exe"
    if local.exists():
        return str(local)
    which = shutil.which("ffmpeg")
    if which:
        return which
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


FFMPEG = locate_ffmpeg()
APP_NAME = "观析 · 双平台视频内容工作台"
APP_VERSION = "1.6.3"
HOST = os.getenv("GUANXI_HOST", "127.0.0.1")
PORT = int(os.getenv("GUANXI_PORT", "8765"))
MAX_WORKERS = max(1, int(os.getenv("GUANXI_WORKERS", "2")))
MAX_MONITOR_CREATORS = 50

# Browser user agents are intentionally current desktop Edge strings. Some
# platforms gate anonymous media behind a browser fingerprint check.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)
