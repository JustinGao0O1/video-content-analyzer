from __future__ import annotations

import base64
import mimetypes
import threading
from pathlib import Path
from typing import Any

import httpx

from ..db import get_setting

_ocr_lock = threading.Lock()
_ocr_engine = None


def get_ocr():
    global _ocr_engine
    with _ocr_lock:
        if _ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR

            _ocr_engine = RapidOCR()
        return _ocr_engine


def ocr_image(path: str | Path) -> dict:
    """Read on-screen text/OCR from an actual extracted video frame."""
    path = Path(path)
    try:
        engine = get_ocr()
        result, elapsed = engine(str(path))
        items = []
        for row in result or []:
            try:
                box, text, score = row[0], row[1], row[2]
                if text and float(score) > 0.45:
                    items.append({"text": str(text).strip(), "score": round(float(score), 3)})
            except Exception:
                continue
        if isinstance(elapsed, (list, tuple)):
            elapsed_seconds = sum(float(x) for x in elapsed if isinstance(x, (int, float)))
        else:
            try:
                elapsed_seconds = float(elapsed or 0)
            except Exception:
                elapsed_seconds = 0.0
        return {
            "file": path.name,
            "text": " / ".join(i["text"] for i in items),
            "items": items,
            "elapsed": round(elapsed_seconds, 2),
        }
    except Exception as exc:
        return {"file": path.name, "text": "", "items": [], "error": str(exc)[:220]}


def ocr_frames(paths: list[str | Path]) -> list[dict]:
    """OCR keyframes in parallel. ONNX sessions are read-only here and this
    reduces a typical 10-frame video from ~30-40s to ~10-12s on CPU."""
    paths = list(paths)
    if len(paths) <= 1:
        return [ocr_image(p) for p in paths]
    try:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=min(4, len(paths))) as pool:
            results = list(pool.map(ocr_image, paths))
        if any(r.get("error") for r in results):
            # A transient ONNX/thread issue: retry sequentially rather than
            # silently dropping a frame.
            return [ocr_image(p) for p in paths]
        return results
    except Exception:
        return [ocr_image(p) for p in paths]


def vision_ready() -> bool:
    return bool(get_setting("vision_enabled")) and bool(get_setting("vision_api_key")) and bool(get_setting("vision_model"))


def _b64_image(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def describe_frames(frames: list[str | Path], context: str = "") -> dict[str, Any] | None:
    """Ask an optional vision-capable OpenAI-compatible model to inspect the
    extracted frames. Returns None when no vision model is configured."""
    if not vision_ready():
        return None
    base_url = str(get_setting("vision_base_url", "")).rstrip("/")
    key = str(get_setting("vision_api_key", ""))
    model = str(get_setting("vision_model", ""))
    max_frames = max(1, min(int(get_setting("vision_max_frames", 6) or 6), len(frames)))
    selected = [Path(p) for p in frames[:max_frames]]
    content: list[dict] = [
        {
            "type": "text",
            "text": (
                "这是从同一条短视频中按时间抽取的真实画面。请只描述你实际看到的内容，"
                "不要根据标题猜测。逐帧说明：人物/场景、动作、商品、画面中的文字、镜头类型。"
                "最后总结视频的视觉主题和可能的口播辅助信息。用简体中文回答。"
                + (f"\n视频元数据（仅作背景，不可当作画面证据）：{context[:800]}" if context else "")
            ),
        }
    ]
    for p in selected:
        content.append({"type": "image_url", "image_url": {"url": _b64_image(p), "detail": "low"}})
    url = base_url + "/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.1,
        "max_tokens": 1600,
    }
    try:
        with httpx.Client(timeout=int(get_setting("llm_timeout", 180))) as client:
            resp = client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"]
            return {"text": text, "model": model, "frames": [p.name for p in selected]}
    except Exception as exc:
        return {"text": "", "error": str(exc)[:300], "model": model, "frames": [p.name for p in selected]}
