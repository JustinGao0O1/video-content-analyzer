from __future__ import annotations

import csv
import io
import json
import os
import shutil
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .auth import cookie_name, verify_session
from .config import (
    APP_NAME,
    APP_VERSION,
    ARCHIVE_DIR,
    DATA_DIR,
    DB_PATH,
    FFMPEG,
    HOST,
    MEDIA_DIR,
    MODEL_DIR,
    PORT,
    STATIC_DIR,
)
from .db import (
    all_settings,
    cleanup_analyzed_media,
    cleanup_old_media,
    execute,
    get_setting,
    init_db,
    log_activity,
    now_iso,
    query_all,
    query_one,
    scalar,
    set_setting,
)
from .services.analyzer import (
    DEFAULT_REQUIREMENTS,
    REQUIREMENTS,
    _llm_endpoint,
    llm_configured,
    requirements_payload,
    test_llm,
)
from .services.asr import available_models, model_status
from .services.browser import browser_diagnostics, browser_state, close_login, start_login
from .services.cookies import (
    clear_cookies,
    cookie_status,
    import_from_browser,
    parse_cookie_text,
    save_cookies,
)
from .services.links import parse_link
from .services.pipeline import get_video
from .services.platforms import probe_url_access
from .services.selftest import submit_selftest
from .services.tasks import (
    auto_bind_xhs,
    check_saved_source,
    create_creator,
    create_saved_source,
    delete_saved_source,
    enqueue_monitor_check,
    ensure_douyin_likes_source,
    ensure_douyin_preset,
    list_saved_sources,
    recover_interrupted_jobs,
    runner,
    start_saved_scheduler,
    start_scheduler,
    submit_batch_job,
    submit_manual_job,
    update_job,
)
from .services.categories import CATEGORIES, CATEGORY_OPTIONS, backfill_categories
from .services.documents import (
    ensure_category_documents,
    export_category_docx,
    get_category_document,
    get_creator_document,
    list_category_documents,
    refresh_category_document,
)
from .services.report import build_markdown
from .services.folders import (
    assign_folder_for_category,
    backfill_video_folders,
    create_folder,
    delete_folder,
    ensure_default_folders,
    list_folders,
)
from .services.vision import vision_ready
from .utils import fmt_datetime, fmt_duration, human_size, safe_component


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    try:
        backfill_categories()
        ensure_default_folders()
        backfill_video_folders()
        normalize_stored_reports()
    except Exception as exc:
        log_activity(f"启动数据整理失败：{str(exc)[:180]}", "system", "warn")
    try:
        recover_interrupted_jobs()
    except Exception as exc:
        log_activity(f"启动恢复失败：{str(exc)[:180]}", "system", "warn")
    start_scheduler()
    ensure_category_documents()
    log_activity("观析服务已启动", "system", "info")
    # House-keeping does not block startup.
    try:
        freed = cleanup_analyzed_media()
        if freed:
            log_activity(f"已清理已完成解析的原始视频，释放 {freed / 1024 / 1024:.1f} MB", "system", "info")
        cleanup_old_media(int(get_setting("keep_video_days", 7) or 7))
    except Exception:
        pass
    yield


app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan, docs_url="/api/docs", redoc_url=None)

ACCOUNT_ID = os.getenv("GUANXI_ACCOUNT_ID", "").strip()
ACCOUNT_NAME = os.getenv("GUANXI_ACCOUNT_NAME", "").strip()
AUTH_SECRET = os.getenv("GUANXI_AUTH_SECRET", "").strip()
HUB_URL = os.getenv("GUANXI_HUB_URL", "http://127.0.0.1:8765").rstrip("/")


@app.middleware("http")
async def account_guard(request: Request, call_next):
    """When launched by the account launcher, each backend requires its signed
    session cookie. The single-user development mode (no env) stays open."""
    if not ACCOUNT_ID or not AUTH_SECRET:
        return await call_next(request)
    path = request.url.path
    # Used by the launcher/health checks; it exposes no user content.
    if path == "/api/health":
        return await call_next(request)
    valid = verify_session(
        request.cookies.get(cookie_name(ACCOUNT_ID)),
        ACCOUNT_ID,
        AUTH_SECRET,
    )
    if valid:
        return await call_next(request)
    if path.startswith("/api/"):
        return JSONResponse({"detail": "登录已失效，请返回账户页面重新登录。"}, status_code=401)
    return RedirectResponse(HUB_URL + "/", status_code=303)


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class AnalyzeBody(BaseModel):
    url: str
    requirements: list[str] = Field(default_factory=lambda: list(DEFAULT_REQUIREMENTS))
    custom_prompt: str = ""
    max_videos: int = 10
    folder: str = ""
    fast_mode: bool = False


class BatchAnalyzeBody(BaseModel):
    urls: list[str] = Field(default_factory=list)
    requirements: list[str] = Field(default_factory=lambda: list(DEFAULT_REQUIREMENTS))
    custom_prompt: str = ""
    fast_mode: bool = False


class DetectBody(BaseModel):
    url: str


class SettingsBody(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class CookieBody(BaseModel):
    platform: str
    cookie_text: str


class LoginBody(BaseModel):
    platform: str


class CreatorBody(BaseModel):
    profile_url: str
    name: str = ""
    library_only: bool = False
    scan_limit: int = 12
    max_new: int = 6
    folder_name: str = ""
    keywords: list[str] | str = Field(default_factory=list)
    interval_minutes: int = 60
    enabled: bool = True
    requirements: list[str] = Field(default_factory=lambda: list(DEFAULT_REQUIREMENTS))
    custom_prompt: str = ""
    match_scope: str = "content"
    scan_existing: bool = False


class CreatorPatch(BaseModel):
    name: str | None = None
    folder_name: str | None = None
    keywords: list[str] | str | None = None
    interval_minutes: int | None = None
    enabled: bool | None = None
    requirements: list[str] | None = None
    custom_prompt: str | None = None
    match_scope: str | None = None


class VideoFlags(BaseModel):
    favorite: bool | None = None
    pinned: bool | None = None
    category: str | None = None
    folder_id: str | None = None


class FolderBody(BaseModel):
    name: str
    category_tag: str = ""
    make_default: bool = False


class SavedSourceBody(BaseModel):
    platform: str
    kind: str
    url: str
    interval_minutes: int = 1


class XhsBindBody(BaseModel):
    profile_url: str = ""


class ChatBody(BaseModel):
    question: str
    history: list[dict] = []


class ReanalyzeBody(BaseModel):
    requirements: list[str] = Field(default_factory=lambda: list(DEFAULT_REQUIREMENTS))
    custom_prompt: str = ""


# ---------------------------------------------------------------------------
# helpers


def _json(value: Any, default: Any) -> Any:
    if value is None or value == "":
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return default


def _platform_label(value: str | None) -> str:
    return {"xiaohongshu": "小红书", "douyin": "抖音", "bilibili": "哔哩哔哩", "local": "系统自检", "multiple": "多链接"}.get(value or "", value or "未知")


def _canonical_report(row: dict) -> str:
    """Render exactly the report shown in the UI from the stored analysis.

    The old 9-section / transcript / evidence blocks must never leak into a
    Word export, even for reports created by an older app version.
    """
    analysis = _json(row.get("analysis_json"), {})
    if not any(
        analysis.get(k)
        for k in ("one_liner", "summary", "key_points", "viewpoints", "action_steps", "steps", "keywords")
    ):
        return ""
    comments = _json(row.get("comments_json"), {"status": "未获取到评论区数据", "items": []})
    return build_markdown(
        {
            "meta": {
                "title": row.get("title") or "视频内容",
                "platform": row.get("platform"),
                "video_id": row.get("video_id"),
                "author": row.get("author_name"),
                "duration": row.get("duration"),
                "canonical_url": row.get("canonical_url"),
                "published_at": row.get("published_at"),
            },
            "analysis": analysis,
            "comments": comments,
        }
    )


def normalize_stored_reports() -> int:
    rows = query_all("SELECT * FROM videos WHERE report_md IS NOT NULL AND report_md<>''")
    changed = 0
    for row in rows:
        canonical = _canonical_report(row)
        if not canonical or canonical.strip() == (row.get("report_md") or "").strip():
            continue
        execute("UPDATE videos SET report_md=? WHERE id=?", (canonical, row["id"]))
        archive_dir = row.get("archive_dir") or ""
        if archive_dir:
            try:
                path = Path(archive_dir) / "report.md"
                if path.parent.exists():
                    path.write_text(canonical, encoding="utf-8")
            except Exception:
                pass
        changed += 1
    return changed


STATUS_LABELS = {
    "queued": "排队中",
    "resolving": "读取信息",
    "downloading": "下载视频",
    "watching": "观看/转写",
    "analyzing": "结构分析",
    "archiving": "归档中",
    "analyzed": "已完成",
    "no_match": "已观看·未命中",
    "failed": "未成功分析",
}


def _video_public(row: dict, detail: bool = False) -> dict:
    vid = row["id"]
    frames = _json(row.get("frames_json"), [])
    evidence = _json(row.get("watch_evidence_json"), {})
    hits = _json(row.get("keyword_hits_json"), [])
    cover_path = row.get("cover_path") or ""
    cover = f"/api/videos/{vid}/cover" if cover_path else ""
    if not cover and frames:
        cover = f"/api/videos/{vid}/frame/{quote(frames[0].get('file', ''))}"
    if not cover and row.get("cover_url"):
        cover = row["cover_url"]
    data = {
        "id": vid,
        "platform": row.get("platform"),
        "platform_label": _platform_label(row.get("platform")),
        "video_id": row.get("video_id"),
        "canonical_url": row.get("canonical_url") or "",
        "title": row.get("title") or row.get("canonical_url") or "未命名视频",
        "author": row.get("author_name") or "",
        "published_at": row.get("published_at"),
        "published_label": fmt_datetime(row.get("published_at")),
        "duration": row.get("duration"),
        "duration_label": fmt_duration(row.get("duration")),
        "cover": cover,
        "status": row.get("status"),
        "status_label": STATUS_LABELS.get(row.get("status") or "", row.get("status") or ""),
        "progress": row.get("progress") or 0,
        "stage": row.get("stage") or "",
        "error": row.get("error") or "",
        "watched": bool(row.get("watched")),
        "watch_evidence": evidence,
        "keyword_hits": hits,
        "file_size": evidence.get("file_size"),
        "file_size_label": human_size(evidence.get("file_size")),
        "favorite": bool(row.get("favorite")),
        "pinned": bool(row.get("pinned")),
        "category": row.get("category") or "未分类",
        "folder_id": row.get("folder_id") or "",
        "has_report": bool(row.get("report_md")),
        "archive_dir": row.get("archive_dir") or "",
        "archive_name": Path(row.get("archive_dir") or "").name if row.get("archive_dir") else "",
        "created_at": row.get("created_at"),
        "created_label": fmt_datetime(row.get("created_at")),
        "analyzed_at": row.get("analyzed_at"),
        "analyzed_label": fmt_datetime(row.get("analyzed_at")),
        "source": row.get("source"),
    }
    if detail:
        data.update(
            {
                "canonical_url": row.get("canonical_url") or "",
                "description": row.get("description") or "",
                "analysis": _json(row.get("analysis_json"), {}),
                "comments": _json(row.get("comments_json"), {"status": "未获取", "items": []}),
                "transcript": _json(row.get("transcript_json"), {"text": row.get("transcript") or "", "segments": []}),
                "ocr": _json(row.get("ocr_json"), []),
                "frames": [
                    {
                        **f,
                        "url": f"/api/videos/{vid}/frame/{quote(f.get('file', ''))}",
                    }
                    for f in frames
                ],
                "video_url": f"/api/videos/{vid}/media" if row.get("local_path") and Path(row.get("local_path")).exists() else "",
                "report_md": _canonical_report(row) or (row.get("report_md") or ""),
                "requirements": _json(row.get("requirements_json"), []),
                "custom_prompt": row.get("custom_prompt") or "",
                "vision_text": row.get("vision_text") or "",
                "content_hash": row.get("content_hash") or "",
                "file_size": evidence.get("file_size"),
                "file_size_label": human_size(evidence.get("file_size")),
            }
        )
    return data


def _job_public(job: dict, detail: bool = False) -> dict:
    items = query_all("SELECT * FROM job_items WHERE job_id=? ORDER BY created_at ASC", (job["id"],))
    return {
        "id": job["id"],
        "kind": job.get("kind"),
        "kind_label": {
            "video": "单条视频",
            "profile": "创作者主页",
            "monitor": "自动监控",
            "selftest": "系统自检",
            "reanalyze": "重新分析",
            "batch": "批量队列",
            "saved": "自动个人监督",
        }.get(job.get("kind") or "", job.get("kind") or ""),
        "platform": job.get("platform"),
        "platform_label": _platform_label(job.get("platform")),
        "fast": bool(job.get("fast")),
        "title": job.get("title") or "分析任务",
        "input_url": job.get("input_url") or "",
        "status": job.get("status"),
        "status_label": {
            "queued": "排队中",
            "running": "处理中",
            "done": "已完成",
            "partial": "部分完成",
            "failed": "失败",
        }.get(job.get("status") or "", job.get("status") or ""),
        "stage": job.get("stage") or "",
        "progress": job.get("progress") or 0,
        "message": job.get("message") or "",
        "error": job.get("error") or "",
        "total": job.get("total") or 0,
        "completed": job.get("completed") or 0,
        "failed": job.get("failed") or 0,
        "created_at": job.get("created_at"),
        "created_label": fmt_datetime(job.get("created_at")),
        "updated_at": job.get("updated_at"),
        "trigger": job.get("trigger") or "manual",
        "requirements": _json(job.get("requirements_json"), []),
        "items": [
            {
                "id": it["id"],
                "url": it.get("url") or "",
                "title": it.get("title") or it.get("url") or "视频",
                "status": it.get("status"),
                "message": it.get("message") or "",
                "video_db_id": it.get("video_db_id"),
                "video": _video_public(get_video(it["video_db_id"])) if it.get("video_db_id") and get_video(it["video_db_id"]) else None,
            }
            for it in items
        ]
        if detail
        else [],
    }


def _creator_public(row: dict) -> dict:
    keywords = _json(row.get("keywords_json"), [])
    if isinstance(keywords, str):
        keywords = [k.strip() for k in keywords.replace("，", ",").replace("、", ",").split(",") if k.strip()]
    if not isinstance(keywords, list):
        keywords = []
    reqs = _json(row.get("requirements_json"), DEFAULT_REQUIREMENTS)
    events_total = scalar("SELECT COUNT(*) FROM events WHERE creator_id=?", (row["id"],), 0)
    events_matched = scalar("SELECT COUNT(*) FROM events WHERE creator_id=? AND match_status='matched'", (row["id"],), 0)
    events_failed = scalar("SELECT COUNT(*) FROM events WHERE creator_id=? AND match_status='failed'", (row["id"],), 0)
    from .utils import safe_component

    folder = ARCHIVE_DIR / (row.get("platform") or "unknown") / safe_component(row.get("folder_name") or row.get("name") or "创作者", "创作者")
    return {
        "id": row["id"],
        "platform": row.get("platform"),
        "platform_label": _platform_label(row.get("platform")),
        "profile_url": row.get("profile_url"),
        "creator_id": row.get("creator_id"),
        "name": row.get("name"),
        "avatar": row.get("avatar") or "",
        "folder_name": row.get("folder_name"),
        "folder_path": str(folder),
        "archive_exists": folder.exists(),
        "keywords": keywords,
        "interval_minutes": row.get("interval_minutes") or 60,
        "enabled": bool(row.get("enabled")),
        "last_checked_at": row.get("last_checked_at"),
        "last_checked_label": fmt_datetime(row.get("last_checked_at")),
        "next_check_at": row.get("next_check_at"),
        "next_check_label": fmt_datetime(row.get("next_check_at")),
        "last_status": row.get("last_status") or "",
        "last_error": row.get("last_error") or "",
        "check_count": row.get("check_count") or 0,
        "hit_count": row.get("hit_count") or 0,
        "events_total": events_total,
        "events_matched": events_matched,
        "events_failed": events_failed,
        "requirements": reqs,
        "custom_prompt": row.get("custom_prompt") or "",
        "match_scope": row.get("match_scope") or "content",
        "initialized": bool(row.get("initialized")),
        "created_at": row.get("created_at"),
        "created_label": fmt_datetime(row.get("created_at")),
    }


def _event_public(row: dict) -> dict:
    return {
        "id": row["id"],
        "creator_id": row["creator_id"],
        "creator_name": row.get("creator_name") or "",
        "platform": row.get("platform") or "",
        "platform_label": _platform_label(row.get("platform")),
        "video_db_id": row.get("video_db_id"),
        "platform_video_id": row.get("platform_video_id"),
        "url": row.get("url") or "",
        "title": row.get("title") or row.get("url") or "未命名视频",
        "published_at": row.get("published_at"),
        "published_label": fmt_datetime(row.get("published_at")),
        "detected_at": row.get("detected_at"),
        "detected_label": fmt_datetime(row.get("detected_at")),
        "match_status": row.get("match_status"),
        "match_label": {
            "matched": "命中关键词",
            "not_matched": "已观看·未命中",
            "failed": "未成功分析",
            "pending": "处理中",
            "baseline": "历史基线",
            "analyzed": "已分析",
        }.get(row.get("match_status") or "", row.get("match_status") or ""),
        "matched_keywords": _json(row.get("matched_keywords_json"), []),
        "reason": row.get("reason") or "",
        "error": row.get("error") or "",
    }


# ---------------------------------------------------------------------------
# app pages / health


@app.get("/", response_class=HTMLResponse)
def index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return HTMLResponse("<h1>观析正在初始化…</h1>", status_code=503)
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


@app.get("/api/health")
def health():
    ffmpeg_ok = False
    try:
        from .utils import run_cmd

        ffmpeg_ok = Path(FFMPEG).exists() and run_cmd([FFMPEG, "-version"], timeout=8).returncode == 0
    except Exception:
        pass
    ocr_ok = False
    try:
        import rapidocr_onnxruntime  # noqa: F401

        ocr_ok = True
    except Exception:
        pass
    disk = shutil.disk_usage(str(DATA_DIR))
    return {
        "ok": True,
        "app": APP_NAME,
        "version": __version__,
        "time": now_iso(),
        "ffmpeg": {"path": FFMPEG, "ok": ffmpeg_ok},
        "ocr": {"ok": ocr_ok},
        "asr": model_status(),
        "llm": {"configured": llm_configured(), "model": get_setting("llm_model", "deepseek-chat")},
        "vision": {"configured": vision_ready()},
        "browser": browser_diagnostics(),
        "cookies": {p: cookie_status(p) for p in ("xiaohongshu", "douyin")},
        "storage": {
            "data_dir": str(DATA_DIR),
            "archive_dir": str(ARCHIVE_DIR),
            "free": disk.free,
            "free_label": human_size(disk.free),
            "db": str(DB_PATH),
        },
    }


@app.get("/api/dashboard")
def dashboard():
    now = datetime.now().astimezone()
    today = now.strftime("%Y-%m-%d")
    stats = {
        "analyzed": scalar("SELECT COUNT(*) FROM videos WHERE status='analyzed'", default=0),
        "watched": scalar("SELECT COUNT(*) FROM videos WHERE watched=1", default=0),
        "failed": scalar("SELECT COUNT(*) FROM videos WHERE status='failed'", default=0),
        "no_match": scalar("SELECT COUNT(*) FROM videos WHERE status='no_match'", default=0),
        "creators": scalar("SELECT COUNT(*) FROM creators WHERE enabled=1", default=0),
        "matched": scalar("SELECT COUNT(*) FROM events WHERE match_status='matched'", default=0),
        "today_analyzed": scalar("SELECT COUNT(*) FROM videos WHERE substr(analyzed_at,1,10)=?", (today,), 0),
        "running_jobs": scalar("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')", default=0),
    }
    days = []
    for i in range(6, -1, -1):
        day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
        count = scalar("SELECT COUNT(*) FROM videos WHERE substr(analyzed_at,1,10)=?", (day,), 0)
        detections = scalar("SELECT COUNT(*) FROM events WHERE substr(detected_at,1,10)=?", (day,), 0)
        days.append({"date": day[5:], "analyzed": count, "detected": detections})
    recent_videos = [_video_public(r) for r in query_all("SELECT * FROM videos WHERE status='analyzed' ORDER BY analyzed_at DESC LIMIT 5")]
    recent_jobs = [_job_public(r) for r in query_all("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 6")]
    recent_events = [
        _event_public(r)
        for r in query_all(
            """SELECT e.*, c.name AS creator_name, c.platform FROM events e JOIN creators c ON c.id=e.creator_id
               ORDER BY COALESCE(e.published_at, e.detected_at) DESC LIMIT 7"""
        )
    ]
    creators = [_creator_public(r) for r in query_all("SELECT * FROM creators ORDER BY created_at DESC LIMIT 4")]
    activity = query_all("SELECT * FROM activity ORDER BY id DESC LIMIT 8")
    errors = [
        _video_public(r)
        for r in query_all("SELECT * FROM videos WHERE status='failed' ORDER BY updated_at DESC LIMIT 4")
    ]
    return {
        "stats": stats,
        "chart": days,
        "recent_videos": recent_videos,
        "recent_jobs": recent_jobs,
        "recent_events": recent_events,
        "creators": creators,
        "activity": activity,
        "attention": {"failed_videos": errors},
        "storage": health()["storage"],
        "llm_configured": llm_configured(),
        "asr_ready": model_status()["ready"],
        "cookies_ready": {p: cookie_status(p)["has_login"] for p in ("xiaohongshu", "douyin")},
    }


# ---------------------------------------------------------------------------
# detection / manual jobs


@app.post("/api/detect")
def detect(body: DetectBody):
    if not body.url.strip():
        raise HTTPException(400, "请粘贴链接")
    detection = parse_link(body.url, resolve=True)
    return detection.as_dict()


@app.post("/api/analyze")
def analyze(body: AnalyzeBody):
    if not body.url.strip():
        raise HTTPException(400, "请粘贴链接")
    reqs = [r for r in (body.requirements or DEFAULT_REQUIREMENTS) if r in REQUIREMENTS]
    if not reqs:
        reqs = list(DEFAULT_REQUIREMENTS)
    result = submit_manual_job(
        body.url,
        reqs,
        body.custom_prompt.strip(),
        max_videos=max(1, min(body.max_videos, 30)),
        folder=body.folder.strip(),
        fast=body.fast_mode,
    )
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "提交失败")
    return result


@app.post("/api/analyze-batch")
def analyze_batch(body: BatchAnalyzeBody):
    urls = [u.strip() for u in (body.urls or []) if u and u.strip()]
    if not urls:
        raise HTTPException(400, "请至少粘贴一条视频链接")
    if len(urls) > 20:
        raise HTTPException(400, "批量队列最多 20 条，请分两次提交")
    reqs = [r for r in (body.requirements or DEFAULT_REQUIREMENTS) if r in REQUIREMENTS] or list(DEFAULT_REQUIREMENTS)
    result = submit_batch_job(urls, reqs, body.custom_prompt.strip(), fast=body.fast_mode)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "提交失败")
    return result


@app.get("/api/jobs")
def jobs(limit: int = 30, status: str | None = None):
    sql = "SELECT * FROM jobs"
    params: list[Any] = []
    if status:
        sql += " WHERE status=?"
        params.append(status)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(max(1, min(limit, 100)))
    return {"jobs": [_job_public(r) for r in query_all(sql, params)]}


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: str):
    row = query_one("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not row:
        raise HTTPException(404, "任务不存在")
    data = _job_public(row, detail=True)
    data["requirements_meta"] = requirements_payload(_json(row.get("requirements_json"), []), row.get("custom_prompt") or "")
    return data


@app.post("/api/selftest")
def selftest():
    return submit_selftest()


# ---------------------------------------------------------------------------
# library folders


@app.get("/api/folders")
def folders():
    return {"folders": list_folders()}


@app.post("/api/folders")
def add_folder(body: FolderBody):
    result = create_folder(body.name, body.category_tag, body.make_default)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "创建失败")
    return result


@app.delete("/api/folders/{folder_id}")
def remove_folder(folder_id: str):
    result = delete_folder(folder_id)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "删除失败")
    return result


# ---------------------------------------------------------------------------
# category documents


@app.get("/api/documents")
def documents():
    return {"documents": list_category_documents()}


@app.get("/api/documents/{category}")
def document_detail(category: str):
    if category not in CATEGORIES:
        raise HTTPException(404, "文档分类不存在")
    doc = get_category_document(category)
    if not doc:
        raise HTTPException(404, "文档正在生成，请稍后刷新")
    return doc


@app.post("/api/documents/{category}/refresh")
def document_refresh(category: str):
    if category not in CATEGORIES:
        raise HTTPException(404, "文档分类不存在")
    from .services.documents import request_document_refresh

    request_document_refresh(category)
    return {"ok": True}


@app.get("/api/documents/{category}/download")
def document_download(category: str, format: str = "md"):
    doc = get_category_document(category)
    if not doc:
        raise HTTPException(404, "文档正在生成，请稍后刷新")
    if format == "docx":
        try:
            path = export_category_docx(category)
        except Exception as exc:
            raise HTTPException(500, f"文档导出失败：{exc}")
        return FileResponse(
            str(path),
            filename=f"{category}操作手册.docx",
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    return Response(
        doc["content_md"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{category}操作手册.md')}"},
    )


# ---------------------------------------------------------------------------
# automatic likes / collections


@app.get("/api/saved/sources")
def saved_sources():
    return {
        "sources": list_saved_sources(),
        "xhs_profile_url": get_setting("xhs_profile_url", "") or "",
        "douyin_user_id": "23518410565",
    }


@app.post("/api/saved/xhs/auto")
def saved_xhs_auto(body: XhsBindBody):
    result = auto_bind_xhs(body.profile_url)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "小红书绑定失败")
    return result


@app.post("/api/saved/douyin/preset")
def saved_douyin_preset():
    result = ensure_douyin_preset()
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "抖音绑定失败")
    return result


@app.post("/api/saved/sources")
def add_saved_source(body: SavedSourceBody):
    result = create_saved_source(body.platform, body.kind, body.url, body.interval_minutes)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "绑定失败")
    return result


@app.delete("/api/saved/sources/{source_id}")
def remove_saved_source(source_id: str):
    result = delete_saved_source(source_id)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "删除失败")
    return result


@app.post("/api/saved/sources/{source_id}/check")
def check_saved(source_id: str):
    result = check_saved_source(source_id, trigger="manual")
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "检查失败")
    return result


# ---------------------------------------------------------------------------
# videos / library


@app.get("/api/videos")
def videos(
    q: str = "",
    platform: str = "",
    status: str = "",
    creator_id: str = "",
    favorite: str = "",
    category: str = "",
    folder_id: str = "",
    library_scope: str = "main",
    limit: int = 30,
    offset: int = 0,
):
    where = ["1=1"]
    params: list[Any] = []
    if q:
        where.append("(title LIKE ? OR author_name LIKE ? OR video_id LIKE ?)")
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if platform:
        where.append("platform=?")
        params.append(platform)
    if status:
        where.append("status=?")
        params.append(status)
    if creator_id:
        where.append("creator_id=?")
        params.append(creator_id)
    if library_scope:
        where.append("library_scope=?")
        params.append(library_scope)
    if favorite in {"1", "true", "yes"}:
        where.append("favorite=1")
    if category == "未分类":
        where.append("(category IS NULL OR category='' OR category='未分类')")
    elif category:
        where.append("category=?")
        params.append(category)
    if folder_id == "__none__":
        where.append("(folder_id IS NULL OR folder_id='')")
    elif folder_id:
        where.append("folder_id=?")
        params.append(folder_id)
    clause = " AND ".join(where)
    total = scalar(f"SELECT COUNT(*) FROM videos WHERE {clause}", params, 0)
    rows = query_all(
        f"SELECT * FROM videos WHERE {clause} ORDER BY pinned DESC, COALESCE(analyzed_at, created_at) DESC LIMIT ? OFFSET ?",
        params + [max(1, min(limit, 100)), max(0, offset)],
    )
    return {"total": total, "items": [_video_public(r) for r in rows], "offset": offset, "limit": limit}


@app.get("/api/videos/{video_id}")
def video_detail(video_id: str):
    row = get_video(video_id)
    if not row:
        raise HTTPException(404, "视频不存在")
    data = _video_public(row, detail=True)
    events = query_all(
        """SELECT e.*, c.name AS creator_name, c.platform FROM events e JOIN creators c ON c.id=e.creator_id
           WHERE e.video_db_id=? ORDER BY e.detected_at DESC""",
        (video_id,),
    )
    data["events"] = [_event_public(e) for e in events]
    return data


@app.patch("/api/videos/{video_id}")
def update_video_flags(video_id: str, body: VideoFlags):
    row = get_video(video_id)
    if not row:
        raise HTTPException(404, "视频不存在")
    old_category = row.get("category") or ""
    sets = []
    params: list[Any] = []
    if body.favorite is not None:
        sets.append("favorite=?")
        params.append(1 if body.favorite else 0)
    if body.pinned is not None:
        sets.append("pinned=?")
        params.append(1 if body.pinned else 0)
    category = None
    if body.category is not None:
        category = body.category.strip() or "未分类"
        if category not in CATEGORY_OPTIONS:
            raise HTTPException(400, "不支持的内容分类")
        sets.append("category=?")
        params.append(category)
    if body.folder_id is not None:
        target_folder = body.folder_id.strip()
        if target_folder:
            if not query_one("SELECT id FROM library_folders WHERE id=?", (target_folder,)):
                raise HTTPException(400, "文件夹不存在")
            sets.append("folder_id=?")
            params.append(target_folder)
        else:
            sets.append("folder_id=NULL")
    if not sets:
        raise HTTPException(400, "没有要修改的标记")
    sets.append("updated_at=?")
    params.append(now_iso())
    params.append(video_id)
    execute(f"UPDATE videos SET {', '.join(sets)} WHERE id=?", params)
    if category is not None and body.folder_id is None:
        assign_folder_for_category(video_id, category)
    if category is not None and category != old_category:
        from .services.documents import request_document_refresh

        for cat in {old_category, category}:
            if cat:
                request_document_refresh(cat)
    updated = get_video(video_id)
    return _video_public(updated)  # type: ignore[arg-type]


def _path_bytes(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
        if path.is_dir():
            return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    except Exception:
        pass
    return 0


def _delete_path(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


@app.delete("/api/videos/{video_id}")
def delete_video_permanent(video_id: str):
    row = get_video(video_id)
    if not row:
        raise HTTPException(404, "视频不存在")
    if row.get("status") in {"queued", "resolving", "downloading", "watching", "analyzing", "archiving"}:
        raise HTTPException(409, "该视频仍在处理中，请等任务结束后再删除。")

    candidates: list[Path] = []
    local = Path(row["local_path"]).resolve() if row.get("local_path") else None
    platform_media = MEDIA_DIR / (row.get("platform") or "unknown")
    if local and local.exists():
        if local.parent.parent == platform_media and _safe_under(local.parent, MEDIA_DIR):
            candidates.append(local.parent)
        elif _safe_under(local.parent, DATA_DIR / "selftest"):
            candidates.append(local.parent)
        elif _safe_under(local, DATA_DIR):
            candidates.append(local)
    inferred_media = MEDIA_DIR / (row.get("platform") or "unknown") / safe_component(row.get("video_id") or "video", "video", 40)
    if inferred_media.exists() and _safe_under(inferred_media, MEDIA_DIR):
        candidates.append(inferred_media)
    if row.get("archive_dir"):
        archive = Path(row["archive_dir"]).resolve()
        if archive.exists() and _safe_under(archive, ARCHIVE_DIR):
            candidates.append(archive)
    if row.get("cover_path"):
        cover = Path(row["cover_path"]).resolve()
        if cover.exists() and _safe_under(cover, DATA_DIR):
            candidates.append(cover)
    if row.get("audio_path"):
        audio = Path(row["audio_path"]).resolve()
        if audio.exists() and _safe_under(audio, DATA_DIR):
            candidates.append(audio)

    # Prefer deleting a parent directory once; drop nested duplicates.
    selected: list[Path] = []
    for path in sorted(set(candidates), key=lambda p: len(p.parts)):
        if any(_safe_under(path, parent) for parent in selected):
            continue
        selected = [parent for parent in selected if not _safe_under(parent, path)]
        selected.append(path)

    freed = sum(_path_bytes(path) for path in selected)
    errors = []
    for path in selected:
        try:
            _delete_path(path)
        except Exception as exc:
            errors.append(f"{path.name}: {str(exc)[:120]}")
    if errors:
        raise HTTPException(500, "删除文件失败，视频记录未删除，请关闭占用文件的程序后重试：" + "；".join(errors))

    execute(
        "UPDATE events SET video_db_id=NULL, reason=COALESCE(reason,'') || '（视频已从内容库永久删除）' WHERE video_db_id=?",
        (video_id,),
    )
    execute("UPDATE job_items SET video_db_id=NULL WHERE video_db_id=?", (video_id,))
    execute("DELETE FROM videos WHERE id=?", (video_id,))
    log_activity(f"永久删除视频：{(row.get('title') or video_id)[:60]}，释放 {human_size(freed)}", "library", "warn", video_id)
    return {"ok": True, "freed": freed, "freed_label": human_size(freed), "removed": [str(p) for p in selected]}


@app.get("/api/videos/{video_id}/media")
def video_media(video_id: str):
    row = get_video(video_id)
    if not row or not row.get("local_path"):
        raise HTTPException(404, "本地视频文件不存在")
    path = Path(row["local_path"]).resolve()
    if not path.exists():
        raise HTTPException(404, "视频文件已被清理（报告与关键帧仍保留）")
    if not _safe_under(path, DATA_DIR):
        raise HTTPException(403, "非法路径")
    return FileResponse(str(path), media_type="video/mp4", filename=path.name, content_disposition_type="inline")


@app.get("/api/videos/{video_id}/cover")
def video_cover(video_id: str):
    row = get_video(video_id)
    if not row:
        raise HTTPException(404, "视频不存在")
    candidates = [row.get("cover_path"), row.get("local_path")]
    for c in candidates:
        if c and Path(c).exists() and Path(c).is_file():
            p = Path(c).resolve()
            if _safe_under(p, DATA_DIR):
                return FileResponse(str(p))
    frames = _json(row.get("frames_json"), [])
    if frames:
        p = Path(frames[0].get("path") or "")
        if p.exists():
            return FileResponse(str(p))
    raise HTTPException(404, "没有封面")


@app.get("/api/videos/{video_id}/frame/{name}")
def video_frame(video_id: str, name: str):
    row = get_video(video_id)
    if not row:
        raise HTTPException(404, "视频不存在")
    frames = _json(row.get("frames_json"), [])
    frame = next((f for f in frames if f.get("file") == name or Path(f.get("path") or "").name == name), None)
    if not frame:
        raise HTTPException(404, "关键帧不存在")
    p = Path(frame.get("path") or "").resolve()
    if not p.exists() or not _safe_under(p, DATA_DIR):
        raise HTTPException(404, "关键帧文件不存在")
    return FileResponse(str(p), media_type="image/jpeg")


@app.post("/api/videos/{video_id}/chat")
def video_chat(video_id: str, body: ChatBody):
    row = get_video(video_id)
    if not row or not row.get("report_md"):
        raise HTTPException(404, "该视频还没有可问答的报告")
    if not llm_configured():
        raise HTTPException(400, "请先在设置中配置 DeepSeek")
    url, key, model = _llm_endpoint()
    analysis = _json(row.get("analysis_json"), {})
    context = (row.get("report_md") or "")[:12000]
    messages = [
        {"role": "system", "content": "你是观析的视频内容问答助手。只根据给出的视频报告回答；报告没有的信息要明确说不知道，不要编造。回答简洁、具体。"},
        {"role": "user", "content": f"视频报告：\n{context}"},
    ]
    for h in (body.history or [])[-8:]:
        if h.get("role") in {"user", "assistant"} and h.get("content"):
            messages.append({"role": h["role"], "content": str(h["content"])[:3000]})
    messages.append({"role": "user", "content": body.question.strip()[:3000]})
    import httpx

    try:
        with httpx.Client(timeout=120) as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model, "messages": messages, "temperature": 0.2, "max_tokens": 1500},
            )
        if resp.status_code >= 400:
            raise HTTPException(502, f"DeepSeek 返回错误：{resp.status_code}")
        answer = (resp.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
        return {"answer": answer.strip()}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"问答失败：{str(exc)[:200]}")


@app.get("/api/videos/{video_id}/report")
def video_report(video_id: str, format: str = "md", download: bool = False):
    row = get_video(video_id)
    if not row or not row.get("report_md"):
        raise HTTPException(404, "该视频没有可导出的报告")
    report_text = _canonical_report(row) or row["report_md"]
    if format == "json":
        content = json.dumps(
            {
                "video": _video_public(row, detail=True),
                "analysis": _json(row.get("analysis_json"), {}),
                "transcript": _json(row.get("transcript_json"), {}),
            },
            ensure_ascii=False,
            indent=2,
        )
        return Response(
            content,
            media_type="application/json",
            headers={"Content-Disposition": _disposition(row, "report.json", download)},
        )
    if format == "docx":
        from .services.archive import export_docx

        try:
            path = export_docx({**row, "report_md": report_text})
        except Exception as exc:
            raise HTTPException(500, f"Word 导出失败：{exc}")
        return FileResponse(
            str(path),
            filename=Path(path).name,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    if format == "srt":
        return Response(
            row.get("srt") or "",
            media_type="application/x-subrip",
            headers={"Content-Disposition": _disposition(row, "transcript.srt", True)},
        )
    return Response(
        report_text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": _disposition(row, "report.md", download)},
    )


@app.get("/api/videos/{video_id}/download")
def video_download(video_id: str):
    row = get_video(video_id)
    if not row:
        raise HTTPException(404, "视频不存在")
    archive = Path(row.get("archive_dir") or "")
    if not archive.exists():
        raise HTTPException(404, "归档文件夹不存在")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in archive.rglob("*"):
            if p.is_file():
                z.write(p, arcname=str(Path(archive.name) / p.relative_to(archive)))
    buf.seek(0)
    name = f"{archive.name}.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@app.post("/api/videos/{video_id}/reanalyze")
def reanalyze(video_id: str, body: ReanalyzeBody):
    row = get_video(video_id)
    if not row:
        raise HTTPException(404, "视频不存在")
    reqs = [r for r in (body.requirements or DEFAULT_REQUIREMENTS) if r in REQUIREMENTS] or list(DEFAULT_REQUIREMENTS)
    job = _create_reanalyze_job(row, reqs, body.custom_prompt)
    return {"ok": True, "job": job}


def _create_reanalyze_job(row: dict, reqs: list[str], custom_prompt: str) -> dict:
    from .services.tasks import create_job

    job = create_job(
        kind="reanalyze",
        input_url=row.get("canonical_url") or "",
        title=f"重新分析 · {(row.get('title') or row.get('canonical_url') or row.get('video_id'))[:80]}",
        platform=row.get("platform"),
        requirements=reqs,
        custom_prompt=custom_prompt,
        max_videos=1,
        trigger="manual",
    )
    execute(
        "UPDATE videos SET requirements_json=?, custom_prompt=?, status='queued', error=NULL, progress=0, updated_at=? WHERE id=?",
        (json.dumps(reqs, ensure_ascii=False), custom_prompt, now_iso(), row["id"]),
    )
    runner.submit(job["id"], lambda jid: _run_reanalyze(jid, row["id"]))
    return _job_public(job)


def _run_reanalyze(job_id: str, video_id: str) -> None:
    row = get_video(video_id)
    update_job(job_id, stage="重新观看视频", progress=5, message="复用已下载媒体，重新转写/分析", total=1)
    try:
        from .services.pipeline import process_video

        from .services.tasks import create_job_item

        item_id = create_job_item(
            job_id,
            url=row.get("canonical_url") or "",
            title=row.get("title") or row.get("video_id") or "视频",
            video_db_id=video_id,
            status="processing",
        )
        local_source = row.get("local_path") if row.get("platform") == "local" and row.get("local_path") and Path(row["local_path"]).exists() else None
        creator = None
        if row.get("creator_id"):
            creator = query_one("SELECT * FROM creators WHERE id=?", (row["creator_id"],))
        result = process_video(
            video_id,
            job_item_id=item_id,
            job_id=job_id,
            creator=creator,
            force=True,
            local_source=local_source,
        )
        if result.get("ok"):
            update_job(job_id, status="done", progress=100, stage="重新分析完成", message="报告已更新", completed=1, total=1)
        else:
            update_job(job_id, status="failed", progress=100, stage="重新分析失败", message="未生成报告", error=result.get("error"), failed=1, total=1)
    except Exception as exc:
        update_job(job_id, status="failed", progress=100, stage="重新分析失败", error=str(exc)[:1000])


def _disposition(row: dict, filename: str, download: bool) -> str:
    title = "".join(ch for ch in (row.get("title") or row.get("video_id") or "report") if ch.isalnum() or ch in " _-（）()")[:50].strip()
    name = f"{title}_{filename}" if title else filename
    disp = "attachment" if download else "inline"
    return f"{disp}; filename*=UTF-8''{quote(name)}"


def _safe_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# creators / monitoring


class DouyinLikesAnalyzeBody(BaseModel):
    urls: list[str]


@app.get("/api/douyin-likes/preview")
def douyin_likes_preview(limit: int = 20):
    from .services.platforms import crawl_saved_page

    result = crawl_saved_page("douyin", "https://www.douyin.com/user/self?showTab=like", limit=max(1, min(limit, 1000)))
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "读取我的喜欢失败")
    return {"videos": result.get("videos") or [], "count": len(result.get("videos") or [])}


@app.post("/api/douyin-likes/analyze")
def douyin_likes_analyze(body: DouyinLikesAnalyzeBody):
    urls = [u for u in body.urls if u][:1000]
    result = submit_batch_job(urls, DEFAULT_REQUIREMENTS, "")
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "提交失败")
    return result


@app.get("/api/douyin-likes")
def douyin_likes():
    rows = [r for r in list_saved_sources() if r["platform"] == "douyin" and r["kind"] == "like"]
    return {"sources": rows}


@app.post("/api/douyin-likes/ensure")
def douyin_likes_ensure():
    result = ensure_douyin_likes_source()
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "开启失败")
    return result


@app.get("/api/creator-libraries")
def creator_libraries():
    rows = query_all("SELECT * FROM creators WHERE library_only=1 ORDER BY created_at DESC")
    out = []
    for r in rows:
        out.append(
            {
                "id": r["id"],
                "name": r.get("name") or "博主",
                "platform": r.get("platform"),
                "platform_label": _platform_label(r.get("platform")),
                "profile_url": r.get("profile_url") or "",
                "avatar": r.get("avatar") or "",
                "last_status": r.get("last_status") or "",
                "last_error": r.get("last_error") or "",
                "video_count": scalar("SELECT COUNT(*) FROM videos WHERE creator_id=? AND library_scope='creator'", (r["id"],), 0),
                "doc_exists": bool(query_one("SELECT 1 FROM creator_documents WHERE creator_id=?", (r["id"],))),
            }
        )
    return {"creators": out}


@app.post("/api/creator-libraries")
def create_creator_library(body: CreatorBody):
    payload = body.model_dump()
    payload.update({"library_only": True, "enabled": False, "scan_existing": True, "scan_limit": 5000, "max_new": 5000, "interval_minutes": 1440})
    result = create_creator(payload)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "创建博主解读失败")
    creator = result["creator"]
    job = enqueue_monitor_check(creator["id"], trigger="creator-library")
    return {"ok": True, "creator": _creator_public(creator), "job": job.get("job") if job.get("ok") else None}


@app.get("/api/creator-libraries/{creator_id}/document")
def creator_library_document(creator_id: str):
    doc = get_creator_document(creator_id)
    if not doc:
        from .services.documents import refresh_creator_document

        refresh_creator_document(creator_id)
        doc = get_creator_document(creator_id)
    if not doc:
        raise HTTPException(404, "博主文档还没有生成")
    return doc


@app.get("/api/creators")
def creators():
    rows = query_all("SELECT * FROM creators ORDER BY enabled DESC, created_at DESC")
    return {"creators": [_creator_public(r) for r in rows]}


@app.post("/api/creators")
def add_creator(body: CreatorBody):
    result = create_creator(body.model_dump())
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "添加失败")
    creator = result["creator"]
    public = _creator_public(creator)
    # Kick off a baseline soon, but do not block the UI.
    check = None
    try:
        check = enqueue_monitor_check(creator["id"], trigger="initial")
    except Exception:
        pass
    return {
        "ok": True,
        "creator": public,
        "detection": result.get("detection"),
        "job": (check or {}).get("job"),
    }


@app.patch("/api/creators/{creator_id}")
def patch_creator(creator_id: str, body: CreatorPatch):
    row = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    if not row:
        raise HTTPException(404, "创作者不存在")
    fields: dict[str, Any] = {}
    if body.name is not None:
        fields["name"] = body.name.strip() or row.get("name")
    if body.folder_name is not None:
        from .utils import safe_component

        folder = safe_component(body.folder_name.strip() or row.get("folder_name"), row.get("name") or "创作者", 54)
        existing = query_one("SELECT id FROM creators WHERE platform=? AND folder_name=? AND id<>?", (row["platform"], folder, creator_id))
        if existing:
            raise HTTPException(400, "同一平台下已存在同名文件夹")
        fields["folder_name"] = folder
    if body.keywords is not None:
        kws = body.keywords
        if isinstance(kws, str):
            kws = [k.strip() for k in kws.replace("，", ",").replace("、", ",").split(",") if k.strip()]
        fields["keywords_json"] = json.dumps(list(dict.fromkeys([str(k).strip() for k in kws if str(k).strip()])), ensure_ascii=False)
    if body.interval_minutes is not None:
        fields["interval_minutes"] = max(int(get_setting("monitor_min_interval", 10)), min(int(body.interval_minutes), 10080))
    if body.enabled is not None:
        fields["enabled"] = 1 if body.enabled else 0
        if body.enabled:
            fields["next_check_at"] = (datetime.now().astimezone() + timedelta(seconds=10)).isoformat(timespec="seconds")
    if body.requirements is not None:
        reqs = [r for r in body.requirements if r in REQUIREMENTS] or list(DEFAULT_REQUIREMENTS)
        fields["requirements_json"] = json.dumps(reqs, ensure_ascii=False)
    if body.custom_prompt is not None:
        fields["custom_prompt"] = body.custom_prompt.strip()
    if body.match_scope is not None:
        fields["match_scope"] = body.match_scope if body.match_scope in {"content", "all"} else "content"
    if fields:
        fields["updated_at"] = now_iso()
        cols = ", ".join(f"{k}=?" for k in fields)
        execute(f"UPDATE creators SET {cols} WHERE id=?", list(fields.values()) + [creator_id])
    creator = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    try:
        from .services.archive import creator_readme

        creator_readme(creator)
    except Exception:
        pass
    log_activity(f"更新监控设置：{creator.get('name')}", "monitor", "info", creator_id)
    return {"ok": True, "creator": _creator_public(creator)}


@app.delete("/api/creators/{creator_id}")
def delete_creator(creator_id: str):
    row = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    if not row:
        raise HTTPException(404, "创作者不存在")
    execute("DELETE FROM creators WHERE id=?", (creator_id,))
    log_activity(f"移除监控：{row.get('name')}（归档文件保留在磁盘）", "monitor", "warn", creator_id)
    return {"ok": True, "message": "已移除监控，历史归档文件保留。"}


@app.post("/api/creators/{creator_id}/check")
def check_creator(creator_id: str):
    result = enqueue_monitor_check(creator_id, trigger="manual")
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "无法启动检查")
    return result


@app.get("/api/creators/{creator_id}/events")
def creator_events(creator_id: str, limit: int = 50):
    rows = query_all(
        """SELECT e.*, c.name AS creator_name, c.platform FROM events e JOIN creators c ON c.id=e.creator_id
           WHERE e.creator_id=? ORDER BY COALESCE(e.published_at, e.detected_at) DESC LIMIT ?""",
        (creator_id, max(1, min(limit, 200))),
    )
    return {"events": [_event_public(r) for r in rows]}


@app.post("/api/creators/{creator_id}/open-folder")
def open_creator_folder(creator_id: str):
    row = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    if not row:
        raise HTTPException(404, "创作者不存在")
    from .utils import safe_component

    folder = ARCHIVE_DIR / (row.get("platform") or "unknown") / safe_component(row.get("folder_name") or "创作者", "创作者")
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.startfile(str(folder))  # type: ignore[attr-defined]
    except Exception as exc:
        raise HTTPException(500, f"无法打开文件夹：{exc}")
    return {"ok": True, "path": str(folder)}


@app.get("/api/creators/{creator_id}/download")
def download_creator(creator_id: str):
    row = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    if not row:
        raise HTTPException(404, "创作者不存在")
    from .utils import safe_component

    folder = ARCHIVE_DIR / (row.get("platform") or "unknown") / safe_component(row.get("folder_name") or "创作者", "创作者")
    if not folder.exists():
        raise HTTPException(404, "还没有归档内容")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in folder.rglob("*"):
            if p.is_file():
                z.write(p, arcname=str(Path(folder.name) / p.relative_to(folder)))
    buf.seek(0)
    name = f"{row.get('folder_name') or row.get('name')}_归档.zip"
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@app.get("/api/events")
def events(creator_id: str = "", status: str = "", limit: int = 100):
    where = ["1=1"]
    params: list[Any] = []
    if creator_id:
        where.append("e.creator_id=?")
        params.append(creator_id)
    if status:
        where.append("e.match_status=?")
        params.append(status)
    sql = f"""SELECT e.*, c.name AS creator_name, c.platform FROM events e JOIN creators c ON c.id=e.creator_id
              WHERE {' AND '.join(where)} ORDER BY COALESCE(e.published_at, e.detected_at) DESC LIMIT ?"""
    rows = query_all(sql, params + [max(1, min(limit, 500))])
    return {"events": [_event_public(r) for r in rows]}


@app.post("/api/events/{event_id}/retry")
def retry_event(event_id: str):
    event = query_one("SELECT * FROM events WHERE id=?", (event_id,))
    if not event:
        raise HTTPException(404, "记录不存在")
    if event["match_status"] not in {"failed", "not_matched"}:
        raise HTTPException(400, "只有失败或未命中的记录可以重试")
    execute("DELETE FROM events WHERE id=?", (event_id,))
    if event.get("video_db_id"):
        execute(
            "UPDATE videos SET status='queued', error=NULL, progress=0, updated_at=? WHERE id=? AND status='failed'",
            (now_iso(), event["video_db_id"]),
        )
    result = enqueue_monitor_check(event["creator_id"], trigger="retry")
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "重试启动失败")
    return result


@app.get("/api/events/export.csv")
def export_events():
    rows = query_all("""SELECT e.*, c.name AS creator_name, c.platform FROM events e JOIN creators c ON c.id=e.creator_id
                        ORDER BY COALESCE(e.published_at, e.detected_at) DESC""")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["创作者", "平台", "视频标题", "发布时间", "检测时间", "状态", "命中关键词", "链接", "失败原因"])
    for r in rows:
        writer.writerow(
            [
                r.get("creator_name"),
                _platform_label(r.get("platform")),
                r.get("title"),
                r.get("published_at"),
                r.get("detected_at"),
                {"matched": "命中", "not_matched": "未命中", "failed": "未成功分析", "baseline": "历史基线", "pending": "处理中"}.get(r.get("match_status"), r.get("match_status")),
                "、".join(_json(r.get("matched_keywords_json"), [])),
                r.get("url"),
                r.get("error") or "",
            ]
        )
    content = "\ufeff" + buf.getvalue()
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''monitor_events.csv"},
    )


@app.get("/api/activity")
def activity(limit: int = 50):
    return {"activity": query_all("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (max(1, min(limit, 200)),))}


# ---------------------------------------------------------------------------
# platform auth


@app.get("/api/platform/status")
def platform_status():
    return {
        "cookies": {p: cookie_status(p) for p in ("xiaohongshu", "douyin")},
        "browser": browser_diagnostics(),
        "login": browser_state(),
    }


@app.post("/api/platform/cookies")
def set_platform_cookies(body: CookieBody):
    if body.platform not in {"xiaohongshu", "douyin"}:
        raise HTTPException(400, "不支持的平台")
    cookies = parse_cookie_text(body.cookie_text, body.platform)
    if not cookies:
        raise HTTPException(400, "没有解析到有效 Cookie。支持 Cookie 文本、Netscape cookies.txt 或 JSON 导出。")
    save_cookies(body.platform, cookies)
    return {"ok": True, "status": cookie_status(body.platform), "message": f"已保存 {len(cookies)} 条 Cookie"}


@app.delete("/api/platform/cookies/{platform}")
def delete_platform_cookies(platform: str):
    if platform not in {"xiaohongshu", "douyin"}:
        raise HTTPException(400, "不支持的平台")
    clear_cookies(platform)
    return {"ok": True, "status": cookie_status(platform)}


@app.post("/api/platform/import-browser")
def import_browser(body: LoginBody):
    if body.platform not in {"xiaohongshu", "douyin"}:
        raise HTTPException(400, "不支持的平台")
    result = import_from_browser(body.platform)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "导入失败")
    return {"ok": True, **result, "status": cookie_status(body.platform)}


@app.post("/api/platform/login")
def platform_login(body: LoginBody):
    if body.platform not in {"xiaohongshu", "douyin"}:
        raise HTTPException(400, "不支持的平台")
    result = start_login(body.platform)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error") or "无法打开登录窗口")
    return result


@app.get("/api/browser/status")
def get_browser_status():
    return {"browser": browser_diagnostics(), "login": browser_state(), "cookies": {p: cookie_status(p) for p in ("xiaohongshu", "douyin")}}


@app.post("/api/browser/close")
def browser_close():
    return close_login()


@app.post("/api/platform/test")
def platform_test(body: LoginBody):
    if body.platform not in {"xiaohongshu", "douyin"}:
        raise HTTPException(400, "不支持的平台")
    return probe_url_access(body.platform)


# ---------------------------------------------------------------------------
# settings


SETTINGS_KEYS = {
    "llm_enabled",
    "llm_base_url",
    "llm_api_key",
    "llm_model",
    "llm_temperature",
    "llm_timeout",
    "vision_enabled",
    "vision_base_url",
    "vision_api_key",
    "vision_model",
    "vision_max_frames",
    "analysis_mode",
    "asr_model",
    "asr_device",
    "asr_compute_type",
    "asr_language",
    "asr_hotwords",
    "max_frames",
    "keep_video_days",
    "close_behavior",
    "browser_channel",
    "headless",
    "profile_default_limit",
    "monitor_min_interval",
    "monitor_scan_limit",
    "monitor_max_new_per_run",
    "match_scope",
    "allow_local_fallback",
}


@app.get("/api/settings")
def get_settings():
    values = all_settings(include_secrets=False)
    return {
        "values": values,
        "meta": {
            "llm_configured": llm_configured(),
            "vision_configured": vision_ready(),
            "has_llm_key": bool(get_setting("llm_api_key", "")),
            "has_vision_key": bool(get_setting("vision_api_key", "")),
            "asr_models": available_models(),
            "asr_status": model_status(),
            "data_dir": str(DATA_DIR),
            "archive_dir": str(ARCHIVE_DIR),
            "model_dir": str(MODEL_DIR),
            "requirements": [{"key": k, **v} for k, v in REQUIREMENTS.items()],
        },
    }


@app.post("/api/settings")
def save_settings(body: SettingsBody):
    values = body.values or {}
    changed = []
    for key, value in values.items():
        if key not in SETTINGS_KEYS:
            continue
        if key in {"llm_api_key", "vision_api_key"}:
            if isinstance(value, str) and value.startswith("••"):
                continue
            if value is None:
                continue
        if key == "asr_model" and value not in {m["name"] for m in available_models()}:
            continue
        if key in {"max_frames", "vision_max_frames", "keep_video_days", "profile_default_limit", "monitor_min_interval", "monitor_scan_limit", "monitor_max_new_per_run", "llm_timeout"}:
            try:
                value = int(value)
            except Exception:
                continue
        if key == "llm_temperature":
            try:
                value = float(value)
            except Exception:
                continue
        if key == "analysis_mode" and value not in {"auto", "llm", "local"}:
            continue
        if key == "match_scope" and value not in {"content", "all"}:
            continue
        set_setting(key, value)
        changed.append(key)
    log_activity(f"更新设置：{', '.join(changed) if changed else '无变更'}", "settings", "info")
    return {"ok": True, "changed": changed, "values": all_settings(include_secrets=False), "llm_configured": llm_configured()}


@app.post("/api/settings/test-llm")
def settings_test_llm():
    return test_llm()


@app.get("/api/meta")
def meta():
    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "platforms": [{"key": "xiaohongshu", "label": "小红书"}, {"key": "douyin", "label": "抖音"}],
        "requirements": [{"key": k, **v} for k, v in REQUIREMENTS.items()],
        "video_categories": CATEGORY_OPTIONS,
        "status_labels": STATUS_LABELS,
        "has_llm": llm_configured(),
        "account": (
            {
                "id": ACCOUNT_ID,
                "name": ACCOUNT_NAME or ACCOUNT_ID,
                "hub_url": HUB_URL,
                "settings_url": f"{HUB_URL}/account?account={ACCOUNT_ID}",
                "logout_url": f"{HUB_URL}/logout?account={ACCOUNT_ID}",
            }
            if ACCOUNT_ID
            else None
        ),
    }


# ---------------------------------------------------------------------------
# SPA fallback


@app.get("/{full_path:path}")
def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(404, "API 不存在")
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return HTMLResponse("<h1>观析正在初始化…</h1>", status_code=503)
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


def run():
    import uvicorn

    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=False, log_level="info")


if __name__ == "__main__":
    run()
