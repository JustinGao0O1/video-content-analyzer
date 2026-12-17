from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Iterable

from .config import DB_PATH

_local = threading.local()
_init_lock = threading.Lock()
_initialized = False


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex[:16]
    return f"{prefix}{raw}" if prefix else raw


def connect() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        _local.conn = conn
    return conn


@contextmanager
def transaction():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def execute(sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
    with transaction() as conn:
        cur = conn.execute(sql, tuple(params))
        return cur


def query_all(sql: str, params: Iterable[Any] = ()) -> list[dict]:
    cur = connect().execute(sql, tuple(params))
    return [dict(r) for r in cur.fetchall()]


def query_one(sql: str, params: Iterable[Any] = ()) -> dict | None:
    cur = connect().execute(sql, tuple(params))
    row = cur.fetchone()
    return dict(row) if row else None


def scalar(sql: str, params: Iterable[Any] = (), default: Any = None) -> Any:
    row = connect().execute(sql, tuple(params)).fetchone()
    return row[0] if row and row[0] is not None else default


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS creators (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    profile_url TEXT NOT NULL,
    creator_id TEXT,
    name TEXT NOT NULL,
    avatar TEXT,
    folder_name TEXT NOT NULL,
    keywords_json TEXT NOT NULL DEFAULT '[]',
    interval_minutes INTEGER NOT NULL DEFAULT 60,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_checked_at TEXT,
    next_check_at TEXT,
    last_status TEXT,
    last_error TEXT,
    check_count INTEGER NOT NULL DEFAULT 0,
    hit_count INTEGER NOT NULL DEFAULT 0,
    requirements_json TEXT NOT NULL DEFAULT '[]',
    custom_prompt TEXT NOT NULL DEFAULT '',
    match_scope TEXT NOT NULL DEFAULT 'content',
    initialized INTEGER NOT NULL DEFAULT 0,
    scan_existing INTEGER NOT NULL DEFAULT 0,
    library_only INTEGER NOT NULL DEFAULT 0,
    scan_limit INTEGER NOT NULL DEFAULT 12,
    max_new INTEGER NOT NULL DEFAULT 6,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS library_folders (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category_tag TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS creator_documents (
    creator_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content_md TEXT NOT NULL,
    video_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS category_documents (
    category TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    content_md TEXT NOT NULL,
    video_ids_json TEXT NOT NULL DEFAULT '[]',
    video_count INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_sources (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    kind TEXT NOT NULL,
    url TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    initialized INTEGER NOT NULL DEFAULT 0,
    interval_minutes INTEGER NOT NULL DEFAULT 1,
    interval_seconds INTEGER NOT NULL DEFAULT 10,
    last_check_at TEXT,
    last_status TEXT,
    last_error TEXT,
    discovered_count INTEGER NOT NULL DEFAULT 0,
    analyzed_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(platform, kind, url)
);

CREATE TABLE IF NOT EXISTS saved_items (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    kind TEXT NOT NULL,
    video_id TEXT NOT NULL,
    url TEXT,
    title TEXT,
    first_seen_at TEXT NOT NULL,
    video_db_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    updated_at TEXT NOT NULL,
    UNIQUE(source_id, video_id)
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    platform TEXT,
    input_url TEXT,
    title TEXT,
    status TEXT NOT NULL,
    stage TEXT,
    progress INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    error TEXT,
    total INTEGER NOT NULL DEFAULT 0,
    completed INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    requirements_json TEXT NOT NULL DEFAULT '[]',
    custom_prompt TEXT,
    max_videos INTEGER NOT NULL DEFAULT 1,
    folder TEXT,
    creator_id TEXT,
    fast INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_items (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    video_db_id TEXT,
    url TEXT,
    title TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS videos (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    video_id TEXT NOT NULL,
    canonical_url TEXT,
    title TEXT,
    description TEXT,
    author_name TEXT,
    author_id TEXT,
    published_at TEXT,
    duration REAL,
    cover_url TEXT,
    cover_path TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    stage TEXT,
    progress INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    local_path TEXT,
    audio_path TEXT,
    content_hash TEXT,
    transcript TEXT,
    transcript_json TEXT,
    srt TEXT,
    ocr_json TEXT,
    frames_json TEXT,
    vision_text TEXT,
    analysis_json TEXT,
    report_md TEXT,
    archive_dir TEXT,
    watched INTEGER NOT NULL DEFAULT 0,
    favorite INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0,
    category TEXT NOT NULL DEFAULT '',
    folder_id TEXT,
    library_scope TEXT NOT NULL DEFAULT 'main',
    comments_json TEXT,
    watch_evidence_json TEXT,
    keyword_hits_json TEXT,
    requirements_json TEXT NOT NULL DEFAULT '[]',
    custom_prompt TEXT,
    task_id TEXT,
    creator_id TEXT,
    monitor_id TEXT,
    source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    analyzed_at TEXT,
    UNIQUE(platform, video_id)
);

CREATE INDEX IF NOT EXISTS idx_videos_created ON videos(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_videos_creator ON videos(creator_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(status);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    creator_id TEXT NOT NULL,
    video_db_id TEXT,
    platform_video_id TEXT NOT NULL,
    title TEXT,
    published_at TEXT,
    url TEXT,
    detected_at TEXT NOT NULL,
    match_status TEXT NOT NULL,
    matched_keywords_json TEXT NOT NULL DEFAULT '[]',
    reason TEXT,
    error TEXT,
    UNIQUE(creator_id, platform_video_id),
    FOREIGN KEY(creator_id) REFERENCES creators(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_events_creator ON events(creator_id, detected_at DESC);

CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'info',
    kind TEXT NOT NULL DEFAULT 'system',
    message TEXT NOT NULL,
    ref TEXT
);

CREATE INDEX IF NOT EXISTS idx_activity_ts ON activity(ts DESC);
"""


DEFAULT_SETTINGS: dict[str, Any] = {
    "llm_enabled": True,
    "llm_base_url": "https://api.deepseek.com/v1",
    "llm_api_key": "",
    "llm_model": "deepseek-chat",
    "llm_temperature": 0.2,
    "llm_timeout": 180,
    "vision_enabled": False,
    "vision_base_url": "",
    "vision_api_key": "",
    "vision_model": "",
    "vision_max_frames": 6,
    "analysis_mode": "auto",
    "asr_model": "base",
    "asr_beam_size": 3,
    "asr_device": "cpu",
    "asr_compute_type": "int8",
    "asr_language": "zh",
    "asr_hotwords": "完播率,短视频,口播,小红书,抖音,电商,微信小店,自然流量,投流,体验分,微信小店,实名微信,扫码,店铺类型,企业,个体工商户,经营者,法人,身份证,营业执照,对公账户,对私账户,银行卡,超级管理员,经办人,人脸识别,审核,类目,上架",
    "max_frames": 8,
    "keep_video_days": 7,
    "close_behavior": "close",
    "browser_channel": "msedge",
    "headless": True,
    "profile_default_limit": 10,
    "monitor_min_interval": 10,
    "match_scope": "content",
    "allow_local_fallback": True,
    "monitor_scan_limit": 12,
    "monitor_max_new_per_run": 6,
}


def init_db() -> None:
    global _initialized
    if _initialized:
        return
    with _init_lock:
        if _initialized:
            return
        conn = connect()
        conn.executescript(SCHEMA)
        conn.commit()
        for key, value in DEFAULT_SETTINGS.items():
            execute(
                "INSERT OR IGNORE INTO settings(key, value, updated_at) VALUES(?,?,?)",
                (key, json.dumps(value, ensure_ascii=False), now_iso()),
            )
        _migrate(conn)
        _initialized = True


def _migrate(conn: sqlite3.Connection) -> None:
    """Small additive migrations for users upgrading an existing local DB."""
    wanted = {
        "creators": {
            "requirements_json": "TEXT NOT NULL DEFAULT '[]'",
            "custom_prompt": "TEXT NOT NULL DEFAULT ''",
            "match_scope": "TEXT NOT NULL DEFAULT 'content'",
            "initialized": "INTEGER NOT NULL DEFAULT 0",
            "scan_existing": "INTEGER NOT NULL DEFAULT 0",
            "library_only": "INTEGER NOT NULL DEFAULT 0",
            "scan_limit": "INTEGER NOT NULL DEFAULT 12",
            "max_new": "INTEGER NOT NULL DEFAULT 6",
        },
        "videos": {
            "keyword_hits_json": "TEXT",
            "favorite": "INTEGER NOT NULL DEFAULT 0",
            "pinned": "INTEGER NOT NULL DEFAULT 0",
            "category": "TEXT NOT NULL DEFAULT ''",
            "folder_id": "TEXT",
            "library_scope": "TEXT NOT NULL DEFAULT 'main'",
            "comments_json": "TEXT",
        },
        "saved_sources": {
            "initialized": "INTEGER NOT NULL DEFAULT 0",
            "interval_seconds": "INTEGER NOT NULL DEFAULT 10",
        },
        "category_documents": {"version": "INTEGER NOT NULL DEFAULT 0"},
        "jobs": {"trigger": "TEXT DEFAULT 'manual'", "fast": "INTEGER NOT NULL DEFAULT 0"},
    }
    for table, columns in wanted.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    conn.commit()


def get_setting(key: str, default: Any = None) -> Any:
    init_db()
    row = query_one("SELECT value FROM settings WHERE key=?", (key,))
    if not row:
        return DEFAULT_SETTINGS.get(key, default)
    try:
        return json.loads(row["value"])
    except Exception:
        return row["value"]


def set_setting(key: str, value: Any) -> None:
    execute(
        """INSERT INTO settings(key, value, updated_at) VALUES(?,?,?)
           ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
        (key, json.dumps(value, ensure_ascii=False), now_iso()),
    )


def all_settings(include_secrets: bool = False) -> dict[str, Any]:
    init_db()
    result = dict(DEFAULT_SETTINGS)
    for row in query_all("SELECT key, value FROM settings"):
        try:
            result[row["key"]] = json.loads(row["value"])
        except Exception:
            result[row["key"]] = row["value"]
    if not include_secrets:
        for key in ("llm_api_key", "vision_api_key"):
            if result.get(key):
                result[key] = "••••••••"
    return result


def log_activity(message: str, kind: str = "system", level: str = "info", ref: str | None = None) -> None:
    try:
        execute(
            "INSERT INTO activity(ts, level, kind, message, ref) VALUES(?,?,?,?,?)",
            (now_iso(), level, kind, message, ref),
        )
        # Keep the local activity feed bounded.
        execute(
            "DELETE FROM activity WHERE id NOT IN (SELECT id FROM activity ORDER BY id DESC LIMIT 500)"
        )
    except Exception:
        pass


def remove_source_media(video_id: str) -> int:
    """Delete downloaded source video/audio after a successful parse.

    Only files inside the app's MEDIA_DIR are touched, never a user's local
    source file imported from elsewhere.
    """
    from pathlib import Path

    from .config import MEDIA_DIR

    row = query_one("SELECT local_path, audio_path FROM videos WHERE id=?", (video_id,))
    if not row:
        return 0
    freed = 0
    root = MEDIA_DIR.resolve()
    for key in ("local_path", "audio_path"):
        try:
            path = Path(row.get(key) or "")
            if not path.exists():
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(root):
                continue
            freed += resolved.stat().st_size
            resolved.unlink()
        except Exception:
            continue
    execute("UPDATE videos SET local_path=NULL, audio_path=NULL, updated_at=? WHERE id=?", (now_iso(), video_id))
    return freed


def cleanup_analyzed_media() -> int:
    """Free disk space for videos that already have a finished report."""
    freed = 0
    rows = query_all(
        "SELECT id FROM videos WHERE status='analyzed' AND (local_path IS NOT NULL OR audio_path IS NOT NULL)"
    )
    for row in rows:
        freed += remove_source_media(row["id"])
    return freed


def cleanup_old_media(days: int) -> int:
    """Delete cached source media older than N days, keeping reports and evidence."""
    if days <= 0:
        return 0
    from pathlib import Path

    cutoff = datetime.now().timestamp() - timedelta(days=days).total_seconds()
    removed = 0
    for row in query_all("SELECT id, local_path, audio_path FROM videos WHERE local_path IS NOT NULL"):
        try:
            p = Path(row["local_path"] or "")
            if p.exists() and p.stat().st_mtime < cutoff:
                p.unlink()
                removed += 1
        except Exception:
            continue
    return removed
