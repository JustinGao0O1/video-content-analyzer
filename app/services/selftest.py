from __future__ import annotations

import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ..config import DATA_DIR, FFMPEG
from ..db import log_activity, now_iso, query_one
from ..utils import ffmpeg_probe, run_cmd
from .analyzer import DEFAULT_REQUIREMENTS
from .pipeline import create_or_get_video, process_video
from .tasks import create_job, create_job_item, runner, update_job

VOICE_SCRIPT = (
    "大家好，今天分享三个提高短视频完播率的动作。"
    "第一，前三秒先给结果，不要先寒暄，让观众马上知道这条视频和自己有关。"
    "第二，每五秒设置一个小转折，用问题、对比或者反常识，把人留在视频里。"
    "第三，结尾用一句提问收口，引导用户在评论区回答。"
    "记住，完播率不是靠运气，而是靠节奏设计。"
    "你最容易在第几秒划走？"
)
SLIDES = [
    ("3 个动作", "提高完播率", "系统自检 · 真实视频分析"),
    ("01  前三秒先给结果", "02  每 5 秒一个小转折", "03  结尾用提问收口"),
    ("完播率不是运气", "是节奏设计", "你最容易在第几秒划走？"),
]


def _font(size: int, bold: bool = False):
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]
    for p in candidates:
        try:
            if Path(p).exists():
                return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _make_slides(folder: Path) -> list[Path]:
    images = []
    for i, lines in enumerate(SLIDES, start=1):
        img = Image.new("RGB", (720, 1280), "#101014")
        draw = ImageDraw.Draw(img)
        # soft vertical accent panel
        for y in range(1280):
            ratio = y / 1280
            draw.line((0, y, 720, y), fill=(int(16 + ratio * 8), int(16 + ratio * 6), int(20 + ratio * 8)))
        draw.rounded_rectangle((54, 300, 666, 960), radius=28, fill="#17171d", outline="#2e2e38", width=2)
        draw.rectangle((54, 300, 60, 960), fill="#f05a3c")
        y = 390
        for j, text in enumerate(lines):
            f = _font(54 if j == 0 else 34, bold=(j != 1))
            color = "#f5efe4" if j < 2 else "#c9a87c"
            # Wrap long line by character count.
            max_chars = 10 if j == 0 else 15
            chunks = [text[k : k + max_chars] for k in range(0, len(text), max_chars)] or [text]
            for chunk in chunks:
                draw.text((110, y), chunk, font=f, fill=color)
                y += 74 if j == 0 else 56
            y += 38
        draw.text((56, 1130), "GUANXI · SELF TEST", font=_font(22), fill="#6d6d78")
        draw.text((56, 1170), "本视频由系统生成，用于验证真实下载/转写/抽帧链路", font=_font(18), fill="#55555e")
        out = folder / f"slide_{i}.png"
        img.save(out)
        images.append(out)
    return images


def _make_voice(folder: Path) -> Path:
    wav = folder / "voice.wav"
    script = folder / "tts.ps1"
    escaped = VOICE_SCRIPT.replace("'", "''")
    ps = f"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice = $s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -eq 'zh-CN' }} | Select-Object -First 1
if ($voice) {{ $s.SelectVoice($voice.VoiceInfo.Name) }}
$s.Rate = 0
$s.SetOutputToWaveFile('{str(wav).replace("'", "''")}')
$s.Speak('{escaped}')
$s.Dispose()
"""
    script.write_text("\ufeff" + ps, encoding="utf-8")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if not wav.exists() or wav.stat().st_size < 2048:
        raise RuntimeError("Windows 中文语音生成失败：" + proc.stderr.decode("utf-8", errors="ignore")[-300:])
    return wav


def _make_video(folder: Path, images: list[Path], voice: Path) -> Path:
    duration = float(ffmpeg_probe(voice).get("duration") or 20)
    each = max(3.0, duration / len(images))
    concat = folder / "slides.txt"
    lines = []
    for img in images:
        lines.append(f"file '{img.as_posix()}'")
        lines.append(f"duration {each:.2f}")
    lines.append(f"file '{images[-1].as_posix()}'")
    concat.write_text("\n".join(lines), encoding="utf-8")
    out = folder / "selftest.mp4"
    cmd = [
        FFMPEG,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat),
        "-i",
        str(voice),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "30",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-shortest",
        str(out),
    ]
    proc = run_cmd(cmd, timeout=180)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError("自检视频编码失败：" + proc.stderr.decode("utf-8", errors="ignore")[-500:])
    return out


def submit_selftest() -> dict:
    job = create_job(
        kind="selftest",
        input_url="",
        title="系统自检 · 验证真实观看链路",
        platform="local",
        requirements=DEFAULT_REQUIREMENTS,
        max_videos=1,
        trigger="selftest",
    )
    runner.submit(job["id"], run_selftest)
    return {"ok": True, "job": job}


def run_selftest(job_id: str) -> None:
    try:
        update_job(job_id, stage="生成测试视频", progress=3, message="生成本地中文视频与幻灯片")
        job = query_one("SELECT * FROM jobs WHERE id=?", (job_id,))
        stamp = time.strftime("%Y%m%d-%H%M%S")
        folder = DATA_DIR / "selftest" / stamp
        folder.mkdir(parents=True, exist_ok=True)
        update_job(job_id, progress=8, message="合成中文语音")
        voice = _make_voice(folder)
        update_job(job_id, progress=16, message="绘制测试画面")
        images = _make_slides(folder)
        update_job(job_id, progress=28, message="编码 MP4")
        video_path = _make_video(folder, images, voice)
        update_job(job_id, progress=40, stage="真实观看测试视频", message="开始下载校验/转写/抽帧/分析")
        video = create_or_get_video(
            "local",
            f"selftest-{stamp}",
            {
                "platform": "local",
                "video_id": f"selftest-{stamp}",
                "canonical_url": "",
                "title": "系统自检：3 个动作提高完播率",
                "description": "系统生成的本地测试视频",
                "author": "系统自检",
                "author_id": "selftest",
                "published_at": now_iso(),
                "duration": ffmpeg_probe(video_path).get("duration"),
                "cover": "",
            },
            DEFAULT_REQUIREMENTS,
            "",
            source="selftest",
            task_id=job_id,
            force=True,
        )
        item_id = create_job_item(
            job_id,
            url="",
            title="系统自检：3 个动作提高完播率",
            video_db_id=video["id"],
            status="processing",
        )
        result = process_video(
            video["id"],
            job_item_id=item_id,
            creator={"name": "系统自检", "folder_name": "系统自检", "platform": "local"},
            local_source=str(video_path),
            force=True,
        )
        if result.get("ok"):
            update_job(
                job_id,
                status="done",
                progress=100,
                stage="自检通过",
                message="已真实生成、转写、抽帧、分析并归档一条本地视频",
                completed=1,
                total=1,
            )
            log_activity("系统自检通过：真实转写/抽帧/分析链路可用", "selftest", "success", video["id"])
        else:
            update_job(
                job_id,
                status="failed",
                progress=100,
                stage="自检失败",
                message="真实观看链路未通过，请查看错误",
                error=result.get("error") or "自检失败",
                failed=1,
                total=1,
            )
    except Exception as exc:
        update_job(job_id, status="failed", progress=100, stage="自检失败", message="无法生成测试视频", error=str(exc)[:1200])
        log_activity(f"系统自检失败：{str(exc)[:180]}", "selftest", "error", job_id)
