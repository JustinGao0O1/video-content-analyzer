from __future__ import annotations

import json
import threading
import traceback
from pathlib import Path
from typing import Any

from ..db import execute, log_activity, new_id, now_iso, query_one, remove_source_media
from ..utils import ffmpeg_probe, fmt_duration, sha256_file
from .analyzer import DEFAULT_REQUIREMENTS, analyze, match_keywords
from .archive import archive_video
from .asr import transcribe
from .categories import CATEGORIES, infer_category
from .folders import assign_folder_for_category
from .media import (
    download_cover,
    extract_audio,
    extract_cover_frame,
    extract_frames,
    images_to_slideshow,
    make_srt,
    video_workspace,
)
from .platforms import download_video, fetch_comments, fetch_metadata
from .vision import describe_frames, ocr_frames, vision_ready

VIDEO_STATUS_LABELS = {
    "queued": "排队中",
    "resolving": "读取信息",
    "downloading": "下载视频",
    "watching": "观看/转写",
    "analyzing": "结构分析",
    "archiving": "归档",
    "analyzed": "已完成",
    "no_match": "已观看·未命中",
    "failed": "未成功分析",
}


def get_video(video_id: str) -> dict | None:
    return query_one("SELECT * FROM videos WHERE id=?", (video_id,))


def get_video_by_platform(platform: str, platform_video_id: str) -> dict | None:
    return query_one("SELECT * FROM videos WHERE platform=? AND video_id=?", (platform, platform_video_id))


def update_video(video_id: str, **fields) -> None:
    allowed = {
        "canonical_url",
        "title",
        "description",
        "author_name",
        "author_id",
        "published_at",
        "duration",
        "cover_url",
        "cover_path",
        "status",
        "stage",
        "progress",
        "error",
        "local_path",
        "audio_path",
        "content_hash",
        "transcript",
        "transcript_json",
        "srt",
        "ocr_json",
        "frames_json",
        "vision_text",
        "analysis_json",
        "report_md",
        "archive_dir",
        "watched",
        "favorite",
        "pinned",
        "category",
        "folder_id",
        "comments_json",
        "watch_evidence_json",
        "keyword_hits_json",
        "requirements_json",
        "custom_prompt",
        "creator_id",
        "monitor_id",
        "analyzed_at",
    }
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    fields["updated_at"] = now_iso()
    cols = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE videos SET {cols} WHERE id=?", list(fields.values()) + [video_id])


def create_or_get_video(
    platform: str,
    platform_video_id: str,
    meta: dict | None = None,
    requirements: list[str] | None = None,
    custom_prompt: str = "",
    source: str = "manual",
    creator_id: str | None = None,
    task_id: str | None = None,
    force: bool = False,
) -> dict:
    meta = meta or {}
    existing = get_video_by_platform(platform, platform_video_id)
    if existing:
        updates = {}
        for key, col in (
            ("title", "title"),
            ("description", "description"),
            ("author", "author_name"),
            ("author_id", "author_id"),
            ("published_at", "published_at"),
            ("duration", "duration"),
            ("cover", "cover_url"),
            ("canonical_url", "canonical_url"),
        ):
            if meta.get(key) and not existing.get(col):
                updates[col] = meta[key]
        if source == "monitor" and creator_id:
            updates["creator_id"] = creator_id
        if task_id:
            updates["task_id"] = task_id
        if existing["status"] == "analyzed" and not force:
            return {**existing, **updates, "skip": True, "skip_reason": "该视频已分析并归档，自动去重跳过。"}
        if existing["status"] in {"queued", "resolving", "downloading", "watching", "analyzing", "archiving"} and not force:
            if updates:
                update_video(existing["id"], **updates)
            return {**existing, "skip": True, "skip_reason": "该视频正在处理中，避免重复分析。"}
        if existing["status"] in {"failed", "no_match"} and not force:
            updates.setdefault("status", "queued")
            updates.setdefault("error", None)
            updates.setdefault("progress", 0)
        if updates:
            update_video(existing["id"], **updates)
            existing.update(updates)
        return {**existing, "skip": False}

    vid = new_id("v_")
    requirements = requirements or DEFAULT_REQUIREMENTS
    execute(
        """INSERT INTO videos(
            id, platform, video_id, canonical_url, title, description, author_name, author_id,
            published_at, duration, cover_url, status, progress, requirements_json, custom_prompt,
            source, creator_id, task_id, created_at, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            vid,
            platform,
            platform_video_id,
            meta.get("canonical_url") or meta.get("url"),
            meta.get("title") or "",
            meta.get("description") or "",
            meta.get("author") or "",
            meta.get("author_id") or "",
            meta.get("published_at"),
            meta.get("duration"),
            meta.get("cover") or "",
            "queued",
            0,
            json.dumps(requirements, ensure_ascii=False),
            custom_prompt,
            source,
            creator_id,
            task_id,
            now_iso(),
            now_iso(),
        ),
    )
    return get_video(vid)  # type: ignore[return-value]


def process_video(
    video_id: str,
    job_item_id: str | None = None,
    creator: dict | None = None,
    require_keywords: list[str] | None = None,
    force: bool = False,
    local_source: str | None = None,
    job_id: str | None = None,
    fast: bool = False,
) -> dict:
    """The real watch pipeline. Every completed report passes through:
    download → decode check → audio → ASR → frames → OCR/vision → analysis → archive.
    Any failure is persisted as failed, with the reason, and never archived.
    """
    video = get_video(video_id)
    if not video:
        return {"ok": False, "error": "视频记录不存在"}
    if video["status"] == "analyzed" and not force:
        return {"ok": True, "skipped": True, "reason": "已分析", "video": video}

    platform = video["platform"]
    platform_video_id = video["video_id"]
    requirements = _json_list(video.get("requirements_json")) or DEFAULT_REQUIREMENTS
    custom_prompt = video.get("custom_prompt") or ""
    meta = {
        "platform": platform,
        "video_id": platform_video_id,
        "canonical_url": video.get("canonical_url"),
        "title": video.get("title") or "",
        "description": video.get("description") or "",
        "author": video.get("author_name") or "",
        "author_id": video.get("author_id") or "",
        "published_at": video.get("published_at"),
        "duration": video.get("duration"),
        "cover": video.get("cover_url") or "",
    }
    hit_result = {"matched": False, "keywords": [], "hits": []}

    def progress(pct: int, message: str, status: str | None = None) -> None:
        pct = max(0, min(99, int(pct)))
        patch: dict[str, Any] = {
            "progress": pct,
            "stage": message,
            "status": status or _stage_status(message),
        }
        update_video(video_id, **patch)
        if job_item_id:
            execute(
                "UPDATE job_items SET status=?, message=?, updated_at=? WHERE id=?",
                ("processing", message, now_iso(), job_item_id),
            )
        if job_id:
            try:
                from .tasks import update_job

                update_job(job_id, progress=pct, stage=message, message=message)
            except Exception:
                pass

    def fail(stage: str, error: str, watched: bool | None = None) -> dict:
        error = (error or "未知错误").strip()
        patch = {
            "status": "failed",
            "stage": stage,
            "error": error[:2000],
            "watched": 1 if watched else 0,
            "updated_at": now_iso(),
        }
        if watched:
            patch["watch_evidence_json"] = json.dumps(
                {"watched": True, "failed_stage": stage, "error": error[:500], "verified_at": now_iso()},
                ensure_ascii=False,
            )
        update_video(video_id, **patch)
        if job_item_id:
            execute(
                "UPDATE job_items SET status='failed', message=?, updated_at=? WHERE id=?",
                (error[:500], now_iso(), job_item_id),
            )
        log_activity(f"视频 {platform_video_id} 未成功分析：{error[:180]}", "pipeline", "error", video_id)
        return {"ok": False, "error": error, "video_id": video_id}

    try:
        progress(2, "开始读取视频")
        if not local_source and platform in {"xiaohongshu", "douyin", "bilibili"} and (
            not meta.get("title") or not meta.get("duration") or (platform == "xiaohongshu" and not meta.get("canonical_url"))
        ):
            progress(4, "向平台读取视频元数据")
            fetched = fetch_metadata(platform, meta.get("canonical_url") or _video_url(platform, platform_video_id))
            if fetched.get("ok"):
                for key in ("title", "description", "author", "author_id", "published_at", "duration", "cover", "canonical_url", "direct_url", "image_urls"):
                    if fetched.get(key):
                        meta[key] = fetched[key]
                if fetched.get("id"):
                    meta["video_id"] = str(fetched["id"])
                update_video(
                    video_id,
                    title=meta.get("title") or "",
                    description=meta.get("description") or "",
                    author_name=meta.get("author") or "",
                    author_id=meta.get("author_id") or "",
                    published_at=meta.get("published_at"),
                    duration=meta.get("duration"),
                    cover_url=meta.get("cover") or "",
                    canonical_url=meta.get("canonical_url"),
                )
            elif not meta.get("title"):
                return fail("读取信息", fetched.get("error") or "无法读取视频信息")

        if local_source:
            progress(8, "读取本地视频文件", "downloading")
            local_path = Path(local_source)
            if not local_path.exists() or local_path.stat().st_size < 1024:
                return fail("下载视频", "本地视频文件不存在或为空")
            dl = {"ok": True, "path": str(local_path)}
        else:
            if meta.get("image_urls") and not meta.get("duration"):
                progress(8, "识别到图文笔记，合成阅读用视频", "downloading")
                try:
                    dl = images_to_slideshow(meta["image_urls"], video_workspace(platform, platform_video_id), platform)
                except Exception as exc:
                    return fail("解析图片笔记", f"图片笔记解析失败：{str(exc)[:300]}")
                local_path = Path(dl["path"])
            else:
                progress(8, "下载真实视频文件", "downloading")
                dl = download_video(
                    platform,
                    meta.get("canonical_url") or _video_url(platform, platform_video_id),
                    platform_video_id,
                    direct_url=meta.get("direct_url"),
                    progress=lambda pct, msg: progress(8 + int(pct * 0.12), msg, "downloading"),
                )
            if not dl.get("ok") and meta.get("image_urls"):
                try:
                    dl = images_to_slideshow(meta["image_urls"], video_workspace(platform, platform_video_id), platform)
                except Exception as exc:
                    return fail("解析图片笔记", f"图片笔记解析失败：{str(exc)[:300]}")
            if not dl.get("ok"):
                return fail("下载视频", dl.get("error") or "下载失败")
            local_path = Path(dl["path"])
        probe = ffmpeg_probe(local_path)
        if not probe.get("has_video") or probe.get("duration", 0) <= 0:
            return fail("校验视频", "下载文件不含有效视频轨，平台可能返回了错误页。")
        meta["duration"] = probe.get("duration") or meta.get("duration") or 0
        meta["local_path"] = str(local_path)
        comments = {"status": "正在读取评论区", "items": []} if not fast else {"status": "极速模式未抓取评论区", "items": []}
        comments_thread = None
        if not fast:
            comment_url = meta.get("canonical_url") or _video_url(platform, platform_video_id)

            def _load_comments() -> None:
                try:
                    comments.update(fetch_comments(platform, comment_url))
                except Exception as exc:
                    comments.update({"status": f"评论区读取失败：{str(exc)[:160]}", "items": []})

            # Comments are useful but must not block ASR/OCR. Read them in the
            # background and collect them before the LLM call.
            comments_thread = threading.Thread(target=_load_comments, name="guanxi-comments", daemon=True)
            comments_thread.start()
            progress(22, "后台读取评论，同时继续转写", "watching")
        file_size = local_path.stat().st_size
        digest = sha256_file(local_path)
        update_video(
            video_id,
            local_path=str(local_path),
            content_hash=digest,
            duration=meta["duration"],
            status="watching",
            progress=22,
            stage="视频已下载，开始真实观看",
        )
        workdir = video_workspace(platform, platform_video_id)
        progress(24, f"视频已下载（{fmt_duration(meta['duration'])}），分离音轨", "watching")
        transcript: dict = {"text": "", "segments": [], "char_count": 0, "srt": ""}
        asr_error = ""
        try:
            audio = extract_audio(local_path, workdir)
            update_video(video_id, audio_path=audio["path"])
            asr = transcribe(
                audio["path"],
                progress=lambda pct, msg: progress(26 + int(pct * 0.30), msg, "watching"),
                context_terms=f"{meta.get('title') or ''} {meta.get('description') or ''}",
                fast=fast,
            )
            asr["srt"] = make_srt(asr.get("segments") or [])
            transcript = asr
            update_video(
                video_id,
                transcript=asr.get("text") or "",
                transcript_json=json.dumps(asr, ensure_ascii=False),
                srt=asr.get("srt") or "",
            )
        except Exception as exc:
            asr_error = str(exc)[:350]
            log_activity(f"视频 {platform_video_id} 语音转写失败（继续尝试画面分析）：{asr_error[:120]}", "pipeline", "warn", video_id)

        progress(60, "抽取关键帧，观看画面", "watching")
        try:
            configured_frames = int(_setting_int("max_frames", 10))
            frames = extract_frames(
                local_path,
                workdir,
                max_frames=max(4, min(configured_frames, 6)) if fast else configured_frames,
                duration=meta["duration"],
                progress=lambda pct, msg: progress(60 + int(pct * 0.12), msg, "watching"),
            )
        except Exception as exc:
            return fail("观看画面", f"抽帧失败：{exc}", watched=False)

        progress(74, "识别画面文字（OCR）", "watching")
        ocr = ocr_frames([f["path"] for f in frames])
        ocr_text = "\n".join(o.get("text", "") for o in ocr if o.get("text"))
        vision = None
        if vision_ready() and not fast:
            progress(80, "视觉模型理解关键帧", "watching")
            vision = describe_frames(
                [f["path"] for f in frames],
                context=f"{meta.get('title')} / {meta.get('author')}",
            )
        visual_engine = "关键帧 + OCR（极速模式）" if fast else "关键帧 + OCR"
        if vision and vision.get("text"):
            visual_engine = f"关键帧 + OCR + 视觉模型（{vision.get('model')}）"
        elif vision and vision.get("error"):
            visual_engine = f"关键帧 + OCR（视觉模型失败：{str(vision.get('error'))[:80]}）"
        vision_text = (vision or {}).get("text") or ""
        if ocr_text:
            update_video(video_id, ocr_json=json.dumps(ocr, ensure_ascii=False), vision_text=vision_text)
        transcript_chars = len(transcript.get("text") or "")
        watched = len(frames) >= 3 and bool(transcript_chars >= 6 or len(ocr_text) >= 4 or vision_text)
        if not watched:
            reason = "视频已下载，但未识别到可分析的口播或画面文字。"
            if asr_error:
                reason += f" 语音转写失败：{asr_error}"
            reason += " 为避免伪造内容，标记为未成功分析。"
            return fail("观看校验", reason, watched=False)

        update_video(
            video_id,
            frames_json=json.dumps(frames, ensure_ascii=False),
            watched=1,
            watch_evidence_json=json.dumps(
                {
                    "watched": True,
                    "file_size": file_size,
                    "sha256": digest,
                    "duration": meta["duration"],
                    "frames": len(frames),
                    "ocr_frames_with_text": sum(1 for o in ocr if o.get("text")),
                    "transcript_chars": transcript_chars,
                    "asr_model": transcript.get("model") or "",
                    "asr_error": asr_error,
                    "visual_engine": visual_engine,
                    "verified_at": now_iso(),
                },
                ensure_ascii=False,
            ),
            progress=84,
            stage="已完成真实观看",
        )

        if require_keywords:
            hit_result = match_keywords(
                {
                    "transcript": transcript.get("text") or "",
                    "ocr": ocr_text,
                    "title": meta.get("title") or "",
                    "description": meta.get("description") or "",
                },
                require_keywords,
                scope=str((creator or {}).get("match_scope") or _setting("match_scope", "content")),
            )
            if not hit_result.get("matched"):
                update_video(
                    video_id,
                    status="no_match",
                    progress=100,
                    stage="已真实观看，未命中关键词",
                    watched=1,
                    error=None,
                    keyword_hits_json=json.dumps(hit_result.get("hits") or [], ensure_ascii=False),
                )
                if job_item_id:
                    execute(
                        "UPDATE job_items SET status='no_match', message=?, updated_at=? WHERE id=?",
                        ("已观看，未命中关键词", now_iso(), job_item_id),
                    )
                return {
                    "ok": True,
                    "matched": False,
                    "video_id": video_id,
                    "keyword_result": hit_result,
                    "watched": True,
                }

        if comments_thread is not None:
            comments_thread.join(timeout=3)
            if comments_thread.is_alive():
                comments["status"] = "评论读取超时，已跳过"
            update_video(video_id, comments_json=json.dumps(comments, ensure_ascii=False))
        progress(86, "拆解内容并生成结构化结果", "analyzing")
        try:
            analysis = analyze(
                {
                    **meta,
                    "platform_label": _platform_label(platform),
                    "comments": comments.get("items") or [],
                    "comments_status": comments.get("status") or "",
                },
                transcript,
                ocr,
                vision,
                requirements,
                custom_prompt,
                progress=lambda pct, msg: progress(86 + int(pct * 0.06), msg, "analyzing"),
            )
        except Exception as exc:
            return fail("内容分析", f"视频已真实观看，但内容分析失败：{exc}", watched=True)
        if not analysis.get("summary") and not analysis.get("one_liner") and not analysis.get("key_points"):
            return fail("内容分析", "分析模型没有返回有效内容；为避免伪造，未生成报告。", watched=True)

        if not video.get("category") or video.get("category") == "未分类":
            llm_category = analysis.get("category") or ""
            category = llm_category if llm_category in CATEGORIES else infer_category(
                meta.get("title") or "",
                transcript.get("text") or "",
                ocr_text,
                analysis.get("keywords") or [],
            )
            update_video(video_id, category=category)
            assign_folder_for_category(video_id, category)

        analyzed_at = now_iso()
        payload = {
            "meta": {
                **meta,
                "platform_label": _platform_label(platform),
                "local_path": str(local_path),
            },
            "analysis": analysis,
            "transcript": transcript,
            "ocr": ocr,
            "comments": comments,
            "frames": frames,
            "watch_evidence": {
                "watched": True,
                "file_size": file_size,
                "sha256": digest,
                "duration": meta["duration"],
                "frames_count": len(frames),
                "transcript_chars": transcript_chars,
                "asr_model": transcript.get("model") or "",
                "visual_engine": visual_engine,
                "fast_mode": bool(fast),
                "verified_at": analyzed_at,
            },
            "keyword_hits": hit_result.get("hits") or [],
            "requirements": requirements,
            "creator": creator or {},
            "analyzed_at": analyzed_at,
            "media_dir": str(workdir),
        }
        progress(94, "写入创作者归档文件夹", "archiving")
        try:
            cover = download_cover(meta.get("cover"), workdir)
            if not cover:
                cover = extract_cover_frame(local_path, workdir)
            update_video(video_id, cover_path=cover or "")
            archived = archive_video(video, payload, creator=creator)
        except Exception as exc:
            return fail("归档", f"内容已分析，但归档写入失败：{exc}", watched=True)
        update_video(
            video_id,
            status="analyzed",
            progress=100,
            stage="已完成并归档",
            error=None,
            analysis_json=json.dumps(analysis, ensure_ascii=False),
            report_md=(Path(archived["report"]).read_text(encoding="utf-8") if Path(archived["report"]).exists() else ""),
            archive_dir=archived["path"],
            analyzed_at=analyzed_at,
            title=meta.get("title") or video.get("title") or "",
            author_name=meta.get("author") or video.get("author_name") or "",
            duration=meta.get("duration") or video.get("duration"),
            watched=1,
            watch_evidence_json=json.dumps(payload["watch_evidence"], ensure_ascii=False),
            keyword_hits_json=json.dumps(hit_result.get("hits") or [], ensure_ascii=False),
        )
        if not local_source:
            try:
                freed = remove_source_media(video_id)
                if freed:
                    log_activity(f"已清理原始视频，释放 {freed / 1024 / 1024:.1f} MB", "pipeline", "info", video_id)
            except Exception:
                pass
        if job_item_id:
            execute(
                "UPDATE job_items SET status='analyzed', message=?, updated_at=? WHERE id=?",
                ("已完成并归档", now_iso(), job_item_id),
            )
        try:
            from .documents import request_document_refresh

            final = get_video(video_id)
            if final:
                for category in {video.get("category") or "", final.get("category") or ""}:
                    if category:
                        request_document_refresh(category)
                if final.get("library_scope") == "creator" and final.get("creator_id"):
                    from .documents import refresh_creator_document

                    refresh_creator_document(final["creator_id"])
        except Exception:
            pass
        log_activity(f"已真实观看并归档视频：{(meta.get('title') or platform_video_id)[:60]}", "pipeline", "success", video_id)
        return {
            "ok": True,
            "matched": True if require_keywords else None,
            "video_id": video_id,
            "archive_dir": archived["path"],
            "report": archived["report"],
            "analysis": analysis,
            "keyword_result": hit_result,
        }
    except Exception as exc:
        traceback.print_exc()
        return fail("处理异常", f"处理过程中断：{str(exc)[:500]}", watched=False)


def _stage_status(stage: str | None) -> str:
    if not stage:
        return "watching"
    if "下载" in stage:
        return "downloading"
    if "分析" in stage or "拆解" in stage:
        return "analyzing"
    if "归档" in stage:
        return "archiving"
    if "读取" in stage:
        return "resolving"
    return "watching"


def _video_url(platform: str, video_id: str) -> str:
    if platform == "xiaohongshu":
        return f"https://www.xiaohongshu.com/explore/{video_id}"
    if platform == "bilibili":
        return f"https://www.bilibili.com/video/{video_id}"
    return f"https://www.douyin.com/video/{video_id}"


def _platform_label(platform: str) -> str:
    return {"xiaohongshu": "小红书", "douyin": "抖音", "bilibili": "哔哩哔哩", "local": "系统自检"}.get(platform, platform)


def _json_list(value: str | None) -> list:
    try:
        data = json.loads(value or "[]")
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _setting(key: str, default: Any) -> Any:
    from ..db import get_setting

    return get_setting(key, default)


def _setting_int(key: str, default: int) -> int:
    try:
        return int(_setting(key, default))
    except Exception:
        return default
