from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from ..config import ARCHIVE_DIR
from ..db import execute, now_iso
from ..utils import safe_component, write_json
from .report import build_markdown, build_report_json


def _creator_folder(meta: dict, creator: dict | None) -> Path:
    if creator:
        name = creator.get("folder_name") or creator.get("name") or meta.get("author") or "未命名创作者"
        return ARCHIVE_DIR / str(meta.get("platform") or creator.get("platform") or "unknown") / safe_component(name, "创作者")
    author = meta.get("author") or "未知作者"
    return ARCHIVE_DIR / "手动解析" / str(meta.get("platform") or "unknown") / safe_component(author, "未知作者")


def archive_video(video: dict, payload: dict, creator: dict | None = None) -> dict:
    """Write the report, transcript, frames and evidence into a per-creator
    folder. Returns the archive path. This is the single source of truth for
    "已归档" — it is only called after a real watched/analyzed verdict."""
    meta = payload.get("meta") or {}
    date_prefix = (meta.get("published_at") or now_iso())[:10]
    base = _creator_folder(meta, creator)
    name = f"{date_prefix}_{meta.get('video_id','video')}_{safe_component(meta.get('title') or '未命名视频', '视频', 38)}"
    folder = base / name
    folder.mkdir(parents=True, exist_ok=True)
    frames_dir = folder / "frames"
    frames_dir.mkdir(exist_ok=True)

    # Copy the actual extracted frames. These prove the video was decoded and
    # let the user audit the visual analysis later.
    new_frames = []
    for frame in payload.get("frames") or []:
        src = Path(frame.get("path") or "")
        if src.exists():
            target = frames_dir / src.name
            shutil.copy2(src, target)
            item = dict(frame)
            item["path"] = str(target)
            new_frames.append(item)
    payload = dict(payload)
    payload["frames"] = new_frames
    media_dir = Path(payload.get("media_dir") or "") if payload.get("media_dir") else None
    if not media_dir and meta.get("local_path"):
        media_dir = Path(meta["local_path"]).parent
    if media_dir:
        for extra in ("contact_sheet.jpg", "cover.jpg", "poster.jpg"):
            src = media_dir / extra
            if src.exists():
                shutil.copy2(src, folder / extra)

    report = build_markdown(payload)
    report_json = build_report_json(payload)
    (folder / "report.md").write_text(report, encoding="utf-8")
    write_json(folder / "report.json", report_json)
    (folder / "transcript.txt").write_text((payload.get("transcript") or {}).get("text") or "", encoding="utf-8")
    (folder / "transcript.srt").write_text((payload.get("transcript") or {}).get("srt") or "", encoding="utf-8")
    write_json(
        folder / "metadata.json",
        {
            "meta": meta,
            "watch_evidence": payload.get("watch_evidence") or {},
            "analyzed_at": payload.get("analyzed_at") or now_iso(),
            "engine": (payload.get("analysis") or {}).get("engine"),
            "creator": creator or {},
        },
    )
    if (payload.get("transcript") or {}).get("segments"):
        write_json(folder / "transcript_segments.json", payload["transcript"]["segments"])
    _write_batch_manifest(base, creator)
    execute(
        "UPDATE videos SET archive_dir=?, report_md=?, analysis_json=?, updated_at=? WHERE id=?",
        (
            str(folder),
            report,
            json.dumps(payload.get("analysis") or {}, ensure_ascii=False),
            now_iso(),
            video["id"],
        ),
    )
    return {"path": str(folder), "report": str(folder / "report.md"), "name": name}


def _write_batch_manifest(base: Path, creator: dict | None) -> None:
    if not creator:
        return
    videos = [
        p for p in base.iterdir() if p.is_dir() and (p / "report.md").exists()
    ]
    lines = [
        f"# 创作者监控档案 · {creator.get('name') or base.name}",
        "",
        f"- 平台：{'小红书' if creator.get('platform') == 'xiaohongshu' else '抖音'}",
        f"- 主页：{creator.get('profile_url') or '—'}",
        f"- 监控关键词：{'、'.join(creator.get('keywords') or []) or '未设置'}",
        f"- 检查间隔：每 {creator.get('interval_minutes') or 60} 分钟",
        f"- 已归档视频：{len(videos)} 条",
        f"- 最后更新：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "## 已归档视频",
        "",
    ]
    for p in sorted(videos, reverse=True):
        lines.append(f"- [{p.name}]({p.name}/report.md)")
    (base / "_监控档案.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_docx(video: dict) -> Path:
    import re

    from docx import Document
    from docx.shared import Inches, Pt

    report = video.get("report_md") or ""
    out = Path(video.get("archive_dir") or ".")
    out.mkdir(parents=True, exist_ok=True)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "微软雅黑"
    style.font.size = Pt(10.5)
    for line in report.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("# "):
            doc.add_heading(stripped[2:].strip(), level=1)
        elif stripped.startswith("## "):
            doc.add_heading(stripped[3:].strip(), level=2)
        elif stripped.startswith("### "):
            doc.add_heading(stripped[4:].strip(), level=3)
        elif stripped.startswith("> "):
            p = doc.add_paragraph(stripped[2:].strip())
            p.style = doc.styles["Intense Quote"]
        elif stripped.startswith("|"):
            if re.match(r"^\|?[\s:\-|]+\|", stripped):
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|") if c.strip()]
            if cells:
                doc.add_paragraph(" ｜ ".join(cells))
        elif stripped.startswith("!["):
            m = re.search(r"!\[[^\]]*\]\(([^)]+)\)", stripped)
            if m:
                img = out / m.group(1)
                if img.exists():
                    try:
                        doc.add_picture(str(img), width=Inches(3.4))
                    except Exception:
                        pass
        elif re.match(r"^\d+\.\s", stripped):
            doc.add_paragraph(re.sub(r"^\d+\.\s*", "", stripped), style="List Number")
        elif stripped.startswith("- "):
            doc.add_paragraph(stripped[2:].replace("**", "").strip(), style="List Bullet")
        elif stripped.startswith("*") and stripped.endswith("*"):
            doc.add_paragraph(stripped.strip("*"))
        else:
            clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", stripped)
            clean = re.sub(r"`([^`]+)`", r"\1", clean)
            doc.add_paragraph(clean)
    path = out / "report.docx"
    doc.save(path)
    return path


def creator_readme(creator: dict) -> Path:
    base = ARCHIVE_DIR / creator["platform"] / safe_component(creator.get("folder_name") or creator.get("name"), "创作者")
    base.mkdir(parents=True, exist_ok=True)
    path = base / "_监控档案.md"
    _write_batch_manifest(base, creator)
    return path
