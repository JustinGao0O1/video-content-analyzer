from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw, ImageOps

from ..config import FFMPEG, MEDIA_DIR, USER_AGENT
from ..utils import ffmpeg_probe, fmt_ts, run_cmd, safe_component


def video_workspace(platform: str, video_id: str) -> Path:
    path = MEDIA_DIR / platform / safe_component(video_id, "video", 40)
    path.mkdir(parents=True, exist_ok=True)
    return path


def extract_audio(video_path: str | Path, workdir: str | Path, progress: Callable[[int, str], None] | None = None) -> dict:
    video_path = Path(video_path)
    workdir = Path(workdir)
    audio = workdir / "audio.wav"
    if audio.exists() and audio.stat().st_size > 4096:
        probe = ffmpeg_probe(audio)
        return {"path": str(audio), "duration": probe.get("duration", 0), "cached": True}
    if progress:
        progress(5, "分离音轨")
    cmd = [
        FFMPEG,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(audio),
    ]
    proc = run_cmd(cmd, timeout=300)
    if proc.returncode != 0 or not audio.exists() or audio.stat().st_size < 2048:
        err = proc.stderr.decode("utf-8", errors="ignore")[-500:]
        raise RuntimeError(f"音轨分离失败，视频可能没有音轨：{err}")
    probe = ffmpeg_probe(audio)
    if not probe.get("has_audio"):
        raise RuntimeError("分离出的音频无效")
    return {"path": str(audio), "duration": probe.get("duration", 0), "cached": False}


def extract_frames(
    video_path: str | Path,
    workdir: str | Path,
    max_frames: int = 10,
    duration: float | None = None,
    progress: Callable[[int, str], None] | None = None,
) -> list[dict]:
    video_path = Path(video_path)
    workdir = Path(workdir)
    frames_dir = workdir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(frames_dir.glob("frame_*.jpg"))
    if len(existing) >= 3:
        wanted = max(3, min(int(max_frames or 10), 16))
        if len(existing) > wanted:
            # Reuse an evenly spaced subset for fast re-analysis instead of
            # OCR-ing every frame left from an earlier full run.
            step = (len(existing) - 1) / max(1, wanted - 1)
            existing = [existing[round(i * step)] for i in range(wanted)]
        return _frame_infos(existing, duration or 0)

    probe = ffmpeg_probe(video_path)
    duration = float(duration or probe.get("duration") or 0)
    if not probe.get("has_video"):
        raise RuntimeError("下载文件不含视频轨，无法抽帧观看")
    if duration <= 0:
        duration = 1
    count = max(3, min(int(max_frames or 10), 16))
    # Start after the opening shot and end before the final frame; distribute
    # samples across the whole runtime so the report reflects the full video.
    times = []
    for i in range(count):
        t = duration * (0.06 + (i + 0.5) / count * 0.88)
        times.append(round(max(0.2, min(duration - 0.2, t)), 2))
    if progress:
        progress(4, f"抽帧观看画面（{count} 帧）")
    for idx, ts in enumerate(times, start=1):
        out = frames_dir / f"frame_{idx:02d}.jpg"
        if out.exists() and out.stat().st_size > 1000:
            continue
        cmd = [
            FFMPEG,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            str(ts),
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            "scale='min(1280,iw)':-2",
            "-q:v",
            "3",
            str(out),
        ]
        run_cmd(cmd, timeout=90)
        if progress:
            progress(4 + int(idx / count * 88), f"抽帧 {idx}/{count} · {fmt_ts(ts)}")
    infos = _frame_infos(sorted(frames_dir.glob("frame_*.jpg")), duration)
    if len(infos) < 3:
        raise RuntimeError("视频抽帧不足 3 张，无法完成真实画面观看")
    _contact_sheet(workdir, infos)
    return infos


def _frame_infos(files: list[Path], duration: float) -> list[dict]:
    infos = []
    for idx, path in enumerate(files):
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                w, h = im.size
                small = im.resize((64, 36))
                pixels = list(small.getdata())
                luma = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in pixels) / max(1, len(pixels))
            t = duration * (0.06 + (idx + 0.5) / max(1, len(files)) * 0.88) if duration else idx * 3.0
            infos.append(
                {
                    "index": idx + 1,
                    "path": str(path),
                    "file": path.name,
                    "time": round(t, 2),
                    "time_label": fmt_ts(t),
                    "width": w,
                    "height": h,
                    "mean_luma": round(luma, 1),
                }
            )
        except Exception:
            continue
    return infos


def _contact_sheet(workdir: Path, infos: list[dict]) -> str | None:
    if not infos:
        return None
    cols = min(3, len(infos))
    rows = math.ceil(len(infos) / cols)
    thumb_w, thumb_h = 360, 640
    gap = 8
    canvas = Image.new("RGB", (cols * thumb_w + (cols + 1) * gap, rows * thumb_h + (rows + 1) * gap), "#121214")
    draw = ImageDraw.Draw(canvas)
    for i, info in enumerate(infos):
        try:
            with Image.open(info["path"]) as im:
                im = ImageOps.contain(im.convert("RGB"), (thumb_w, thumb_h))
                x = gap + (i % cols) * (thumb_w + gap) + (thumb_w - im.width) // 2
                y = gap + (i // cols) * (thumb_h + gap) + (thumb_h - im.height) // 2
                canvas.paste(im, (x, y))
                draw.text((gap + (i % cols) * (thumb_w + gap) + 8, y + 8), info.get("time_label", ""), fill="#ffefc2")
        except Exception:
            continue
    out = workdir / "contact_sheet.jpg"
    canvas.save(out, quality=88)
    return str(out)


def download_cover(url: str | None, workdir: str | Path) -> str | None:
    if not url:
        return None
    out = Path(workdir) / "cover.jpg"
    if out.exists() and out.stat().st_size > 1000:
        return str(out)
    try:
        import httpx

        with httpx.Client(headers={"User-Agent": USER_AGENT, "Referer": "https://www.xiaohongshu.com/"}, timeout=30) as client:
            resp = client.get(url)
            resp.raise_for_status()
            if "image" not in resp.headers.get("content-type", "") and len(resp.content) < 2000:
                return None
            out.write_bytes(resp.content)
        with Image.open(out) as im:
            im.convert("RGB").save(out, quality=88)
        return str(out)
    except Exception:
        return None


def make_srt(segments: list[dict]) -> str:
    def stamp(sec: float) -> str:
        sec = max(0, float(sec))
        h = int(sec // 3600)
        m = int((sec % 3600) // 60)
        s = int(sec % 60)
        ms = int(round((sec - int(sec)) * 1000))
        if ms == 1000:
            s += 1
            ms = 0
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    lines = []
    for i, seg in enumerate(segments, start=1):
        lines.append(str(i))
        lines.append(f"{stamp(seg.get('start', 0))} --> {stamp(seg.get('end', 0))}")
        lines.append(str(seg.get("text", "")).strip())
        lines.append("")
    return "\n".join(lines)


def extract_cover_frame(video_path: str | Path, workdir: str | Path) -> str | None:
    out = Path(workdir) / "poster.jpg"
    if out.exists():
        return str(out)
    cmd = [
        FFMPEG,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        "0.3",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "3",
        str(out),
    ]
    run_cmd(cmd, timeout=60)
    return str(out) if out.exists() else None


def images_to_slideshow(urls: list[str], workdir: str | Path, platform: str = "xiaohongshu") -> dict:
    """Turn an image note into a video so the existing OCR/frame pipeline works."""
    import httpx
    from PIL import Image

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    imgs: list[Path] = []
    referer = "https://www.xiaohongshu.com/" if platform == "xiaohongshu" else "https://www.douyin.com/"
    with httpx.Client(headers={"User-Agent": USER_AGENT, "Referer": referer}, timeout=40, follow_redirects=True) as client:
        for i, url in enumerate(urls[:20]):
            try:
                resp = client.get(url)
                if resp.status_code >= 400 or len(resp.content) < 1000:
                    continue
                raw = workdir / f"note_{i}.img"
                raw.write_bytes(resp.content)
                out = workdir / f"note_{i}.jpg"
                with Image.open(raw) as im:
                    img = im.convert("RGB")
                    img.thumbnail((1280, 1280))
                    img.save(out, quality=88)
                imgs.append(out)
            except Exception:
                continue
    if not imgs:
        raise RuntimeError("图片笔记没有可下载的图片")
    listing = workdir / "note_slideshow.txt"
    lines = []
    for p in imgs:
        lines.append(f"file '{p.as_posix()}'")
        lines.append("duration 2.0")
    lines.append(f"file '{imgs[-1].as_posix()}'")
    listing.write_text("\n".join(lines), encoding="utf-8")
    out = workdir / "source_slideshow.mp4"
    vf = "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1"
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-vf", vf, "-vsync", "vfr", "-pix_fmt", "yuv420p", str(out)]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(proc.stderr.decode("utf-8", errors="ignore")[-400:] or "图片合成视频失败")
    return {"ok": True, "path": str(out), "duration": len(imgs) * 2.0, "images": len(imgs)}


def zip_assets(files: list[Path], target: Path) -> Path:
    import zipfile

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for path in files:
            if path.exists() and path.is_file():
                z.write(path, arcname=path.name)
    return target
