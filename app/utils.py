from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

INVALID_PATH = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SPACE = re.compile(r"\s+")


def safe_component(value: str | None, fallback: str = "未命名", limit: int = 54) -> str:
    value = (value or "").strip()
    value = INVALID_PATH.sub(" ", value)
    value = SPACE.sub(" ", value).strip(" .")
    value = value[:limit].strip(" .")
    return value or fallback


def clean_url(url: str) -> str:
    return url.strip().strip("，。；;、!！?？）)】]}>\"'")


def fmt_duration(seconds: float | int | None) -> str:
    if not seconds or seconds <= 0:
        return "--:--"
    seconds = int(round(float(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_ts(seconds: float | int | None) -> str:
    if seconds is None:
        return "00:00"
    seconds = max(0, int(float(seconds)))
    m, s = divmod(seconds, 60)
    return f"{m:02d}:{s:02d}"


def fmt_datetime(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except Exception:
        return value[:16]


def human_size(num: int | float | None) -> str:
    if not num:
        return "0 B"
    units = ["B", "KB", "MB", "GB"]
    n = float(num)
    for unit in units:
        if n < 1024 or unit == units[-1]:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} GB"


def sha256_file(path: str | Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data:
                break
            h.update(data)
    return h.hexdigest()


def write_json(path: str | Path, data: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def read_json(value: str | None, default: Any) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return default


def run_cmd(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def ffmpeg_probe(path: str | Path) -> dict[str, Any]:
    from .config import FFMPEG

    proc = run_cmd([FFMPEG, "-hide_banner", "-i", str(path)], timeout=60)
    text = proc.stderr.decode("utf-8", errors="ignore")
    info: dict[str, Any] = {"duration": 0.0, "width": 0, "height": 0, "has_audio": False, "has_video": False}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        info["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", text, re.S)
    if m:
        info["has_video"] = True
        info["width"], info["height"] = int(m.group(1)), int(m.group(2))
    if re.search(r"Audio:\s", text):
        info["has_audio"] = True
    return info


def extract_json_object(text: str) -> dict:
    """Extract the first balanced JSON object from an LLM response."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except Exception:
        pass
    start = text.find("{")
    if start < 0:
        return {}
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    value = json.loads(text[start : i + 1])
                    return value if isinstance(value, dict) else {}
                except Exception:
                    return {}
    return {}


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - len(suffix))] + suffix


def markdown_escape(text: str) -> str:
    return (text or "").replace("|", "\\|")
