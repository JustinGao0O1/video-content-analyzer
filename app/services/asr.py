from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable

from ..config import MODEL_DIR
from ..db import get_setting
from ..utils import ffmpeg_probe

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_model_lock = threading.Lock()
_models: dict[tuple[str, str, str], object] = {}

MODEL_LABELS = {
    "tiny": "Tiny · 最快（约 75 MB）",
    "base": "Base · 推荐（约 145 MB）",
    "small": "Small · 更准，需下载（约 480 MB）",
    "medium": "Medium · 高精度（约 1.5 GB）",
}


def model_installed(name: str) -> bool:
    if not name:
        return False
    candidate = MODEL_DIR / name
    if candidate.exists() and any(candidate.iterdir()):
        return True
    cache = MODEL_DIR / f"models--Systran--faster-whisper-{name}"
    return cache.exists()


def available_models() -> list[dict]:
    return [
        {"name": key, "label": label, "installed": model_installed(key)}
        for key, label in MODEL_LABELS.items()
    ]


def _load(model_name: str, device: str, compute_type: str):
    key = (model_name, device, compute_type)
    with _model_lock:
        if key in _models:
            return _models[key]
        from faster_whisper import WhisperModel

        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        try:
            model = WhisperModel(
                model_name,
                device=device,
                compute_type=compute_type,
                download_root=str(MODEL_DIR),
                local_files_only=model_installed(model_name),
            )
        except Exception:
            raise
        _models[key] = model
        return model


def transcribe(
    audio_path: str | Path,
    progress: Callable[[int, str], None] | None = None,
    language: str | None = None,
    context_terms: str = "",
    fast: bool = False,
) -> dict:
    """Transcribe real audio with faster-whisper.

    The caller must pass audio extracted from the downloaded video; no title or
    description is ever used to fabricate a transcript.
    """
    audio_path = Path(audio_path)
    if not audio_path.exists() or audio_path.stat().st_size < 1024:
        raise RuntimeError("音频文件不存在或为空，无法进行语音转写")

    model_name = str(get_setting("asr_model", "base"))
    if fast:
        # Base is bundled with the installer; it is noticeably faster than
        # small/medium while staying more accurate than tiny for Chinese.
        model_name = "base" if model_installed("base") else model_name
    device = str(get_setting("asr_device", "cpu"))
    compute_type = str(get_setting("asr_compute_type", "int8"))
    lang = language or str(get_setting("asr_language", "zh") or "zh")
    if progress:
        progress(4, f"加载本地语音模型 {model_name}")
    t0 = time.time()
    model = _load(model_name, device, compute_type)
    probe = ffmpeg_probe(audio_path)
    total = float(probe.get("duration") or 0)
    if progress:
        progress(10, "聆听音轨，识别口播内容")

    audio_input = _read_pcm_wav(audio_path)
    hotwords = str(get_setting("asr_hotwords", "") or "").strip()
    zh_prompt = (
        "以下是短视频中文口播，可能包含：完播率、前三秒、短视频、口播、涨粉、"
        "转化率、小红书、抖音。请用简体中文并添加标点。"
    )
    if hotwords:
        zh_prompt += " 可能出现的专业术语/品牌名：" + hotwords[:220] + "。"
    if context_terms:
        # This is a decoding hint only. The transcript still comes from the
        # actual audio; the title is never used as content evidence.
        zh_prompt += " 本视频标题/主题提示（仅用于识别专有名词）：" + context_terms[:180] + "。"
    segments_iter, info = model.transcribe(
        audio_input,
        language=None if lang in {"", "auto"} else lang,
        beam_size=1 if fast else max(1, min(int(get_setting("asr_beam_size", 3) or 3), 5)),
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 350},
        condition_on_previous_text=False,
        initial_prompt=zh_prompt if (lang or "").startswith("zh") else None,
    )
    segments: list[dict] = []
    texts: list[str] = []
    last_report = 0
    for seg in segments_iter:
        text = _clean_asr_text(seg.text or "")
        if not text:
            continue
        segments.append(
            {
                "start": round(float(seg.start), 2),
                "end": round(float(seg.end), 2),
                "text": text,
            }
        )
        texts.append(text)
        if progress and total > 0:
            pct = min(98, int(float(seg.end) / total * 100))
            if pct >= last_report + 5:
                last_report = pct
                progress(pct, f"已听 {int(seg.end)} 秒 / 共 {int(total)} 秒")
    text = "".join(texts).strip()
    duration = total or (segments[-1]["end"] if segments else 0)
    return {
        "text": text,
        "segments": segments,
        "language": getattr(info, "language", lang),
        "language_probability": round(float(getattr(info, "language_probability", 0) or 0), 3),
        "duration": round(duration, 2),
        "model": model_name,
        "fast": bool(fast),
        "device": device,
        "elapsed": round(time.time() - t0, 1),
        "char_count": len(text),
    }


_opencc = None


def _clean_asr_text(text: str) -> str:
    """Normalize ASR output to Simplified Chinese and Chinese punctuation.

    This only normalizes characters; it never adds or rewrites content.
    """
    global _opencc
    text = (text or "").strip()
    if not text:
        return ""
    try:
        if _opencc is None:
            from opencc import OpenCC

            _opencc = OpenCC("t2s")
        text = _opencc.convert(text)
    except Exception:
        pass
    # Prefer Chinese punctuation in Chinese text. Keep the words untouched.
    if any("\u4e00" <= ch <= "\u9fff" for ch in text):
        text = text.replace(",", "，").replace("?", "？").replace("!", "！").replace(";", "；")
    return text.strip()


def _read_pcm_wav(audio_path: Path):
    """Decode our 16 kHz mono PCM WAV ourselves.

    Newer PyAV releases removed the `metadata_errors` kwarg that some
    faster-whisper versions still pass to `av.open`. Handing Whisper a float32
    numpy array avoids the version-specific container decoder entirely.
    """
    import wave

    import numpy as np

    try:
        with wave.open(str(audio_path), "rb") as wf:
            if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
                raise ValueError("expected mono 16-bit PCM")
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
        arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if rate != 16000:
            # The extraction step always writes 16 kHz; this is a defensive
            # resample fallback using linear interpolation.
            import numpy as _np

            duration = len(arr) / rate
            target = max(1, int(duration * 16000))
            arr = _np.interp(
                _np.linspace(0, len(arr) - 1, target),
                _np.arange(len(arr)),
                arr,
            ).astype(_np.float32)
        return arr
    except Exception:
        # Fall back to letting faster-whisper decode the file.
        return str(audio_path)


def model_status() -> dict:
    return {
        "default": str(get_setting("asr_model", "base")),
        "installed": [m["name"] for m in available_models() if m["installed"]],
        "models": available_models(),
        "ready": any(m["installed"] for m in available_models()),
    }
