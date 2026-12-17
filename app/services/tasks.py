from __future__ import annotations

import json
import queue
import threading
import time
import traceback
from datetime import datetime, timedelta
from typing import Any, Callable

from ..config import MAX_MONITOR_CREATORS, MAX_WORKERS
from ..db import (
    execute,
    get_setting,
    log_activity,
    new_id,
    now_iso,
    query_all,
    query_one,
    scalar,
    set_setting,
)
from ..utils import safe_component, truncate
from .analyzer import DEFAULT_REQUIREMENTS, match_keywords
from .links import parse_link, platform_label
from .pipeline import create_or_get_video, get_video, get_video_by_platform, process_video
from .platforms import crawl_profile, crawl_saved_page


class TaskRunner:
    def __init__(self, workers: int = MAX_WORKERS):
        self.queue: queue.Queue = queue.Queue()
        self.workers = workers
        self.started = False
        self._lock = threading.Lock()
        self._running_jobs: set[str] = set()

    def start(self):
        with self._lock:
            if self.started:
                return
            for i in range(self.workers):
                t = threading.Thread(target=self._worker, name=f"guanxi-worker-{i+1}", daemon=True)
                t.start()
            self.started = True

    def submit(self, job_id: str, fn: Callable[[str], None]) -> None:
        self.start()
        self.queue.put((job_id, fn))

    def _worker(self):
        while True:
            job_id, fn = self.queue.get()
            try:
                execute("UPDATE jobs SET status='running', updated_at=? WHERE id=?", (now_iso(), job_id))
                self._running_jobs.add(job_id)
                fn(job_id)
            except Exception as exc:
                traceback.print_exc()
                execute(
                    "UPDATE jobs SET status='failed', error=?, message=?, updated_at=? WHERE id=?",
                    (str(exc)[:1200], "任务异常中断", now_iso(), job_id),
                )
                log_activity(f"任务 {job_id} 异常：{str(exc)[:180]}", "job", "error", job_id)
            finally:
                self._running_jobs.discard(job_id)
                self.queue.task_done()


runner = TaskRunner()


def create_job(
    kind: str,
    input_url: str = "",
    title: str = "",
    platform: str | None = None,
    requirements: list[str] | None = None,
    custom_prompt: str = "",
    max_videos: int = 1,
    folder: str = "",
    creator_id: str | None = None,
    trigger: str = "manual",
    fast: bool = False,
) -> dict:
    job_id = new_id("j_")
    execute(
        """INSERT INTO jobs(id, kind, platform, input_url, title, status, stage, progress,
           message, total, requirements_json, custom_prompt, max_videos, folder, creator_id,
           created_at, updated_at, trigger, fast)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            job_id,
            kind,
            platform,
            input_url,
            title,
            "queued",
            "排队中",
            0,
            "等待处理",
            0,
            json.dumps(requirements or DEFAULT_REQUIREMENTS, ensure_ascii=False),
            custom_prompt,
            max_videos,
            folder,
            creator_id,
            now_iso(),
            now_iso(),
            trigger,
            1 if fast else 0,
        ),
    )
    return query_one("SELECT * FROM jobs WHERE id=?", (job_id,))  # type: ignore


def update_job(job_id: str, **fields) -> None:
    allowed = {"status", "stage", "progress", "message", "error", "total", "completed", "failed", "title", "platform", "kind"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    fields["updated_at"] = now_iso()
    cols = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE jobs SET {cols} WHERE id=?", list(fields.values()) + [job_id])


def create_job_item(job_id: str, url: str = "", title: str = "", video_db_id: str = "", status: str = "queued") -> str:
    item_id = new_id("i_")
    execute(
        """INSERT INTO job_items(id, job_id, video_db_id, url, title, status, created_at, updated_at)
           VALUES(?,?,?,?,?,?,?,?)""",
        (item_id, job_id, video_db_id, url, title, status, now_iso(), now_iso()),
    )
    return item_id


def submit_manual_job(
    text: str,
    requirements: list[str],
    custom_prompt: str,
    max_videos: int = 10,
    folder: str = "",
    fast: bool = False,
) -> dict:
    detection = parse_link(text, resolve=True)
    if detection.platform == "unknown":
        return {"ok": False, "error": detection.note or "无法识别链接", "detection": detection.as_dict()}
    kind = "profile" if detection.kind == "profile" else "video"
    job = create_job(
        kind=kind,
        input_url=text,
        title=(("主页批量解析" if kind == "profile" else "单条视频解析") + (" · 极速" if fast else "")),
        platform=detection.platform,
        requirements=requirements,
        custom_prompt=custom_prompt,
        max_videos=max(1, min(int(max_videos or 1), 30)),
        folder=folder,
        fast=fast,
    )
    runner.submit(job["id"], run_manual_job)
    return {"ok": True, "job": job, "detection": detection.as_dict()}


def submit_batch_job(
    urls: list[str],
    requirements: list[str],
    custom_prompt: str,
    fast: bool = False,
) -> dict:
    cleaned: list[str] = []
    for raw in urls:
        for line in str(raw or "").splitlines():
            line = line.strip()
            if line and line not in cleaned:
                cleaned.append(line)
    if not cleaned:
        return {"ok": False, "error": "请至少粘贴一条视频链接"}
    if len(cleaned) > 1000:
        return {"ok": False, "error": "一次最多 1000 条，请分批提交"}
    job = create_job(
        kind="batch",
        input_url="\n".join(cleaned),
        title=f"批量解析 · {len(cleaned)} 条" + (" · 极速" if fast else ""),
        platform="multiple",
        requirements=requirements,
        custom_prompt=custom_prompt,
        max_videos=len(cleaned),
        fast=fast,
    )
    runner.submit(job["id"], run_batch_job)
    return {"ok": True, "job": job, "count": len(cleaned)}


def run_batch_job(job_id: str) -> None:
    """Resolve up to 20 individual video links and process them one by one.

    One worker handles the whole batch, so the queue is predictable and does not
    start 20 CPU-heavy ASR/OCR pipelines at the same time.
    """
    job = query_one("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not job:
        return
    try:
        lines = [ln.strip() for ln in (job.get("input_url") or "").splitlines() if ln.strip()]
        requirements = _json_list(job.get("requirements_json")) or DEFAULT_REQUIREMENTS
        custom_prompt = job.get("custom_prompt") or ""
        fast = bool(job.get("fast"))
        entries: list[dict] = []
        seen: set[str] = set()
        for raw in lines:
            try:
                detection = parse_link(raw, resolve=True)
            except Exception as exc:
                entries.append({"raw": raw, "detection": None, "error": str(exc)[:200]})
                continue
            if detection.platform == "unknown":
                entries.append({"raw": raw, "detection": detection, "error": detection.note or "无法识别链接"})
                continue
            if detection.kind != "video" or not detection.video_id:
                entries.append({"raw": raw, "detection": detection, "error": "批量队列仅支持单条视频；主页请单独解析"})
                continue
            key = f"{detection.platform}:{detection.video_id}"
            if key in seen:
                entries.append({"raw": raw, "detection": detection, "error": "重复链接，已跳过", "duplicate": True})
                continue
            seen.add(key)
            entries.append({"raw": raw, "detection": detection, "error": None})
        total = len(entries)
        update_job(
            job_id,
            total=total,
            stage=f"队列已建立 · {total} 条",
            progress=2,
            message="按顺序处理，前面的完成后自动处理下一条",
        )
        completed = failed = 0
        items: list[tuple[dict, str]] = []
        for entry in entries:
            det = entry.get("detection")
            label = (det.canonical_url if det else entry["raw"]) or entry["raw"]
            item_id = create_job_item(
                job_id,
                url=label,
                title=label[:300],
                status="queued",
            )
            items.append((entry, item_id))

        for idx, (entry, item_id) in enumerate(items, start=1):
            det = entry.get("detection")
            if entry.get("error"):
                status = "skipped" if entry.get("duplicate") else "failed"
                execute(
                    "UPDATE job_items SET status=?, message=?, updated_at=? WHERE id=?",
                    (status, entry["error"], now_iso(), item_id),
                )
                if status == "skipped":
                    completed += 1
                else:
                    failed += 1
                update_job(
                    job_id,
                    stage=f"队列 {idx}/{total}",
                    progress=int(3 + idx / max(1, total) * 94),
                    completed=completed,
                    failed=failed,
                    message=entry["error"],
                )
                continue
            try:
                update_job(
                    job_id,
                    stage=f"队列 {idx}/{total} · 准备下载",
                    progress=int(3 + (idx - 1) / max(1, total) * 94),
                    message=f"正在处理第 {idx}/{total} 条",
                )
                video = create_or_get_video(
                    det.platform,
                    det.video_id,
                    {
                        "platform": det.platform,
                        "video_id": det.video_id,
                        "canonical_url": det.canonical_url,
                        "title": "",
                    },
                    requirements,
                    custom_prompt,
                    source="manual_batch",
                    task_id=job_id,
                )
                execute(
                    "UPDATE job_items SET video_db_id=?, title=?, updated_at=? WHERE id=?",
                    (video["id"], video.get("title") or det.video_id, now_iso(), item_id),
                )
                if video.get("skip"):
                    execute(
                        "UPDATE job_items SET status='skipped', message=?, updated_at=? WHERE id=?",
                        (video.get("skip_reason"), now_iso(), item_id),
                    )
                    completed += 1
                else:
                    result = process_video(video["id"], job_item_id=item_id, fast=fast)
                    if result.get("ok"):
                        completed += 1
                    else:
                        failed += 1
                update_job(
                    job_id,
                    stage=f"队列 {idx}/{total}",
                    progress=int(3 + idx / max(1, total) * 94),
                    completed=completed,
                    failed=failed,
                    message=f"已完成 {completed} 条，失败 {failed} 条",
                )
            except Exception as exc:
                failed += 1
                execute(
                    "UPDATE job_items SET status='failed', message=?, updated_at=? WHERE id=?",
                    (str(exc)[:300], now_iso(), item_id),
                )
                update_job(
                    job_id,
                    stage=f"队列 {idx}/{total}",
                    progress=int(3 + idx / max(1, total) * 94),
                    completed=completed,
                    failed=failed,
                    message=f"第 {idx} 条异常：{str(exc)[:120]}",
                )
        status = "done" if failed == 0 else ("partial" if completed else "failed")
        update_job(
            job_id,
            status=status,
            progress=100,
            stage="批量队列完成" if status != "failed" else "批量队列失败",
            message=f"成功 {completed} 条，失败 {failed} 条",
            completed=completed,
            failed=failed,
            total=total,
        )
        log_activity(f"批量队列完成：成功 {completed}，失败 {failed}", "job", "success" if failed == 0 else "warn", job_id)
    except Exception as exc:
        traceback.print_exc()
        update_job(job_id, status="failed", progress=100, stage="批量队列异常", message="批量任务异常", error=str(exc)[:1200])
        log_activity(f"批量任务异常：{str(exc)[:160]}", "job", "error", job_id)


def run_manual_job(job_id: str) -> None:
    job = query_one("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not job:
        return
    try:
        detection = parse_link(job.get("input_url") or "", resolve=True)
        if detection.platform == "unknown":
            update_job(job_id, status="failed", error=detection.note, message="链接识别失败", stage="链接识别")
            return
        requirements = _json_list(job.get("requirements_json")) or DEFAULT_REQUIREMENTS
        custom_prompt = job.get("custom_prompt") or ""
        fast = bool(job.get("fast"))
        update_job(job_id, platform=detection.platform, kind=detection.kind or job["kind"])
        if detection.kind == "video" or (detection.kind == "unknown" and detection.video_id):
            _run_single(job, detection, requirements, custom_prompt, fast=fast)
        elif detection.kind == "profile":
            _run_profile(job, detection, requirements, custom_prompt, fast=fast)
        else:
            update_job(
                job_id,
                status="failed",
                message="无法判断链接类型",
                error=detection.note or "请使用完整的作品或创作者主页链接。",
            )
    except Exception as exc:
        traceback.print_exc()
        update_job(job_id, status="failed", message="任务异常中断", error=str(exc)[:1200])
        log_activity(f"任务异常：{str(exc)[:160]}", "job", "error", job_id)


def _run_single(job: dict, detection, requirements: list[str], custom_prompt: str, fast: bool = False) -> None:
    job_id = job["id"]
    vid = detection.video_id
    if not vid:
        vid = (detection.canonical_url or "").rstrip("/").split("/")[-1].split("?")[0]
    update_job(job_id, stage="读取视频信息", progress=3, message="正在读取视频信息", total=1)
    item_id = create_job_item(job_id, detection.canonical_url or "", "")
    meta = {
        "platform": detection.platform,
        "video_id": vid,
        "canonical_url": detection.canonical_url,
        "title": "",
    }
    video = create_or_get_video(
        detection.platform,
        vid,
        meta,
        requirements,
        custom_prompt,
        source="manual",
        task_id=job_id,
    )
    execute("UPDATE job_items SET video_db_id=?, title=?, updated_at=? WHERE id=?", (video["id"], video.get("title") or "视频", now_iso(), item_id))
    if video.get("skip"):
        execute("UPDATE job_items SET status='skipped', message=?, updated_at=? WHERE id=?", (video.get("skip_reason"), now_iso(), item_id))
        update_job(
            job_id,
            status="done",
            progress=100,
            stage="已存在分析结果",
            message=video.get("skip_reason") or "已去重",
            completed=1,
            total=1,
        )
        return
    update_job(job_id, stage="下载并观看视频", progress=10, message="正在真实下载视频")
    result = process_video(video["id"], job_item_id=item_id, job_id=job_id, fast=fast)
    if result.get("ok"):
        update_job(
            job_id,
            status="done",
            progress=100,
            stage="分析完成",
            message="已真实观看、分析并归档",
            completed=1,
            total=1,
        )
    else:
        update_job(
            job_id,
            status="failed",
            progress=100,
            stage="未成功分析",
            message="未成功观看/分析，未生成虚假结果",
            error=result.get("error") or "分析失败",
            failed=1,
            total=1,
        )


def _run_profile(job: dict, detection, requirements: list[str], custom_prompt: str, fast: bool = False) -> None:
    job_id = job["id"]
    limit = max(1, min(int(job.get("max_videos") or 10), 30))
    update_job(job_id, stage="打开创作者主页", progress=3, message="正在抓取主页作品列表")
    crawl = crawl_profile(
        detection.platform,
        detection.canonical_url or job.get("input_url") or "",
        limit=limit,
        progress=lambda pct, msg: update_job(job_id, progress=min(12, 3 + int(pct * 0.09)), stage=msg, message=msg),
    )
    if not crawl.get("ok"):
        update_job(
            job_id,
            status="failed",
            stage="主页抓取失败",
            message="主页无法访问，未开始分析",
            error=crawl.get("error") or "主页没有解析到视频",
            progress=100,
        )
        return
    refs = crawl.get("videos") or []
    creator = crawl.get("creator") or {}
    folder = job.get("folder") or creator.get("name") or "手动解析"
    update_job(job_id, total=len(refs), stage=f"找到 {len(refs)} 条视频", progress=12, message="准备逐条真实观看")
    pseudo_creator = {
        "name": creator.get("name") or folder,
        "folder_name": folder,
        "platform": detection.platform,
        "profile_url": detection.canonical_url,
        "keywords": [],
        "interval_minutes": 0,
    }
    completed = failed = 0
    for idx, ref in enumerate(refs, start=1):
        vid = ref.get("video_id")
        if not vid:
            continue
        item_id = create_job_item(
            job_id,
            ref.get("url") or "",
            ref.get("title") or ref.get("url") or f"视频 {idx}",
        )
        video = create_or_get_video(
            detection.platform,
            vid,
            {
                "platform": detection.platform,
                "video_id": vid,
                "canonical_url": ref.get("url"),
                "title": ref.get("title") or "",
                "author": ref.get("author") or creator.get("name") or "",
                "author_id": ref.get("author_id") or "",
                "published_at": ref.get("published_at"),
                "duration": ref.get("duration"),
                "cover": ref.get("cover"),
                "direct_url": ref.get("direct_url"),
            },
            requirements,
            custom_prompt,
            source="manual_profile",
            task_id=job_id,
        )
        execute("UPDATE job_items SET video_db_id=?, updated_at=? WHERE id=?", (video["id"], now_iso(), item_id))
        if video.get("skip"):
            execute("UPDATE job_items SET status='skipped', message=?, updated_at=? WHERE id=?", (video.get("skip_reason"), now_iso(), item_id))
            completed += 1
            update_job(job_id, completed=completed, failed=failed, progress=12 + int(idx / len(refs) * 70))
            continue
        update_job(
            job_id,
            stage=f"观看第 {idx}/{len(refs)} 条：{truncate(ref.get('title') or vid, 30)}",
            message="下载 → 转写 → 抽帧 → 分析",
            progress=12 + int(idx / len(refs) * 70),
        )
        result = process_video(video["id"], job_item_id=item_id, creator=pseudo_creator, fast=fast)
        if result.get("ok"):
            completed += 1
        else:
            failed += 1
        update_job(
            job_id,
            completed=completed,
            failed=failed,
            progress=min(95, 12 + int(idx / len(refs) * 82)),
            message=f"已完成 {completed}/{len(refs)}，失败 {failed}",
        )
    status = "done" if failed == 0 else ("partial" if completed else "failed")
    update_job(
        job_id,
        status=status,
        progress=100,
        stage="批量分析完成" if status != "failed" else "全部失败",
        message=f"成功 {completed} 条，失败 {failed if 'failed' in locals() else 0} 条",
        completed=completed,
        failed=failed,
    )
    log_activity(f"主页批量分析完成：成功 {completed}，失败 {failed}", "job", "success" if failed == 0 else "warn", job_id)


def create_creator(payload: dict) -> dict:
    detection = parse_link(payload.get("profile_url") or "", resolve=True)
    if detection.platform == "unknown" or detection.kind != "profile":
        return {"ok": False, "error": detection.note or "请提供完整的创作者主页链接"}
    if scalar("SELECT COUNT(*) FROM creators", (), 0) >= MAX_MONITOR_CREATORS:
        return {
            "ok": False,
            "error": f"监控上限为 {MAX_MONITOR_CREATORS} 名博主。请先删除不再需要的监控，再添加新的。",
        }
    library_only = bool(payload.get("library_only"))
    duplicate = None
    if not library_only and detection.creator_id:
        duplicate = query_one(
            "SELECT id, name FROM creators WHERE platform=? AND creator_id=?",
            (detection.platform, detection.creator_id),
        )
    if not duplicate and not library_only:
        duplicate = query_one(
            "SELECT id, name FROM creators WHERE platform=? AND profile_url=?",
            (detection.platform, detection.canonical_url or payload.get("profile_url")),
        )
    if duplicate:
        return {"ok": False, "error": f"「{duplicate.get('name')}」已经在监控列表中"}
    name = (payload.get("name") or "").strip() or f"{platform_label(detection.platform)}创作者"
    folder = safe_component((payload.get("folder_name") or "").strip() or name, "创作者", 54)
    # Ensure folder uniqueness scoped to platform.
    base_folder = folder
    idx = 2
    while query_one(
        "SELECT id FROM creators WHERE platform=? AND folder_name=?",
        (detection.platform, folder),
    ):
        folder = f"{base_folder}_{idx}"
        idx += 1
    keywords = payload.get("keywords") or []
    if isinstance(keywords, str):
        keywords = [k.strip() for k in keywords.replace("，", ",").replace("、", ",").split(",") if k.strip()]
    keywords = list(dict.fromkeys([str(k).strip() for k in keywords if str(k).strip()]))
    interval = max(int(get_setting("monitor_min_interval", 10)), min(int(payload.get("interval_minutes") or 60), 10080))
    requirements = payload.get("requirements") or DEFAULT_REQUIREMENTS
    reqs = [r for r in requirements if r in DEFAULT_REQUIREMENTS] or DEFAULT_REQUIREMENTS
    creator_id = new_id("c_")
    now = datetime.now().astimezone()
    execute(
        """INSERT INTO creators(
            id, platform, profile_url, creator_id, name, avatar, folder_name, keywords_json,
            interval_minutes, enabled, next_check_at, requirements_json, custom_prompt,
            match_scope, initialized, scan_existing, library_only, scan_limit, max_new, created_at, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            creator_id,
            detection.platform,
            detection.canonical_url or payload.get("profile_url"),
            detection.creator_id,
            name,
            "",
            folder,
            json.dumps(keywords, ensure_ascii=False),
            interval,
            1 if payload.get("enabled", True) else 0,
            (now + timedelta(seconds=8)).isoformat(timespec="seconds"),
            json.dumps(reqs, ensure_ascii=False),
            payload.get("custom_prompt") or "",
            payload.get("match_scope") or get_setting("match_scope", "content"),
            0,
            1 if payload.get("scan_existing") else 0,
            1 if library_only else 0,
            max(1, min(int(payload.get("scan_limit") or 12), 5000)),
            max(1, min(int(payload.get("max_new") or 6), 5000)),
            now.isoformat(timespec="seconds"),
            now.isoformat(timespec="seconds"),
        ),
    )
    from .archive import creator_readme

    creator = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    try:
        creator_readme(creator)
    except Exception:
        pass
    log_activity(f"新增监控创作者：{name}（{platform_label(detection.platform)}）", "monitor", "success", creator_id)
    return {"ok": True, "creator": creator, "detection": detection.as_dict()}


_running_creators: set[str] = set()
_running_lock = threading.Lock()


def enqueue_monitor_check(creator_id: str, trigger: str = "manual") -> dict:
    creator = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    if not creator:
        return {"ok": False, "error": "创作者不存在"}
    with _running_lock:
        if creator_id in _running_creators:
            return {"ok": False, "error": "该创作者正在检查中"}
        _running_creators.add(creator_id)
    job = create_job(
        kind="monitor",
        input_url=creator.get("profile_url") or "",
        title=f"监控检查 · {creator.get('name')}",
        platform=creator.get("platform"),
        requirements=_json_list(creator.get("requirements_json")),
        custom_prompt=creator.get("custom_prompt") or "",
        max_videos=int(creator.get("scan_limit") or get_setting("monitor_scan_limit", 12)),
        folder=creator.get("folder_name") or "",
        creator_id=creator_id,
        trigger=trigger,
    )
    runner.submit(job["id"], lambda jid: _monitor_job_wrapper(jid, creator_id))
    return {"ok": True, "job": job}


def _monitor_job_wrapper(job_id: str, creator_id: str) -> None:
    try:
        run_monitor_check(job_id, creator_id)
    finally:
        with _running_lock:
            _running_creators.discard(creator_id)


def run_monitor_check(job_id: str, creator_id: str) -> None:
    creator = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    job = query_one("SELECT * FROM jobs WHERE id=?", (job_id,))
    if not creator or not job:
        update_job(job_id, status="failed", error="监控记录不存在", progress=100)
        return
    keywords = _json_list(creator.get("keywords_json"))
    requirements = _json_list(creator.get("requirements_json")) or DEFAULT_REQUIREMENTS
    scan_limit = int(creator.get("scan_limit") or get_setting("monitor_scan_limit", 12))
    max_new = int(creator.get("max_new") or get_setting("monitor_max_new_per_run", 6))
    update_job(job_id, stage="打开主页检查更新", progress=3, message="正在打开创作者主页", total=0)
    try:
        crawl = crawl_profile(
            creator["platform"],
            creator["profile_url"],
            limit=scan_limit,
            strict_author=bool(creator.get("library_only")),
            progress=lambda pct, msg: update_job(job_id, progress=min(10, 3 + int(pct * 0.07)), stage=msg, message=msg),
        )
        if not crawl.get("ok"):
            _mark_creator_check(creator, "failed", crawl.get("error") or "主页检查失败")
            update_job(
                job_id,
                status="failed",
                progress=100,
                stage="检查失败",
                message="主页无法访问，未产生分析结果",
                error=crawl.get("error") or "主页检查失败",
            )
            log_activity(f"监控检查失败：{creator['name']} · {str(crawl.get('error'))[:140]}", "monitor", "error", creator_id)
            return
        refs = crawl.get("videos") or []
        crawled_creator = crawl.get("creator") or {}
        if crawled_creator.get("name") and (creator.get("name") or "").startswith(("小红书创作者", "抖音创作者")):
            execute("UPDATE creators SET name=?, updated_at=? WHERE id=?", (crawled_creator["name"], now_iso(), creator_id))
            creator["name"] = crawled_creator["name"]
        if crawled_creator.get("avatar") and crawled_creator.get("avatar") != creator.get("avatar"):
            execute("UPDATE creators SET avatar=?, updated_at=? WHERE id=?", (crawled_creator["avatar"], now_iso(), creator_id))
            creator["avatar"] = crawled_creator["avatar"]
        known = {row["platform_video_id"] for row in query_all("SELECT platform_video_id FROM events WHERE creator_id=?", (creator_id,))}
        new_refs = list(refs) if creator.get("library_only") else [r for r in refs if r.get("video_id") not in known]

        # First run is a baseline by default: it records current works without
        # pretending they are new. Users can opt in to analyzing history.
        if not creator.get("initialized") and not creator.get("scan_existing"):
            for ref in new_refs:
                _insert_event(creator, ref, "baseline", [], "添加监控前已存在的作品，仅记录链接与发布时间")
            creator["initialized"] = 1
            _mark_creator_check(creator, "baseline", f"基线完成：记录 {len(new_refs)} 条现有作品")
            update_job(
                job_id,
                status="done",
                progress=100,
                stage="监控基线已建立",
                message=f"已记录当前 {len(new_refs)} 条作品；之后发布的新视频才会触发关键词分析。",
                completed=0,
                total=len(new_refs),
            )
            log_activity(f"监控基线：{creator['name']} 记录 {len(new_refs)} 条现有作品", "monitor", "info", creator_id)
            return

        if not new_refs:
            _mark_creator_check(creator, "ok", "暂无更新")
            update_job(job_id, status="done", progress=100, stage="检查完成", message="暂无新视频", completed=0, total=0)
            return

        to_process = list(new_refs) if creator.get("library_only") else new_refs[:max_new]
        update_job(job_id, total=len(to_process), stage=f"发现 {len(to_process)} 条新视频", progress=12, message="逐条真实观看并匹配关键词")
        completed = failed = matched = 0
        for idx, ref in enumerate(to_process, start=1):
            event_id = _insert_event(creator, ref, "pending", [], "")
            platform_video_id = ref.get("video_id")
            title = ref.get("title") or ""
            existing = get_video_by_platform(creator["platform"], platform_video_id)
            if existing and existing.get("status") == "analyzed":
                if creator.get("library_only"):
                    execute(
                        "UPDATE videos SET library_scope='creator', creator_id=?, updated_at=? WHERE id=?",
                        (creator_id, now_iso(), existing["id"]),
                    )
                texts = {
                    "transcript": existing.get("transcript") or "",
                    "ocr": _ocr_text(existing.get("ocr_json")),
                    "title": existing.get("title") or title,
                    "description": existing.get("description") or "",
                }
                hit = match_keywords(texts, keywords, creator.get("match_scope") or "content")
                if keywords and not hit.get("matched"):
                    _update_event(
                        event_id,
                        "not_matched",
                        [],
                        "该视频此前已分析；本次内容未命中关键词",
                        analysis_video_id=existing["id"],
                    )
                else:
                    _update_event(
                        event_id,
                        "matched" if keywords else "analyzed",
                        hit.get("keywords") or [],
                        "复用已有分析结果" if not keywords else "命中关键词；复用已有分析结果",
                        analysis_video_id=existing["id"],
                    )
                    matched += 1
                completed += 1
                update_job(job_id, completed=completed, failed=failed, progress=12 + int(idx / len(to_process) * 75))
                continue

            meta = {
                "platform": creator["platform"],
                "video_id": platform_video_id,
                "canonical_url": ref.get("url"),
                "title": title,
                "author": ref.get("author") or creator["name"],
                "author_id": ref.get("author_id") or creator.get("creator_id") or "",
                "published_at": ref.get("published_at"),
                "duration": ref.get("duration"),
                "cover": ref.get("cover"),
                "direct_url": ref.get("direct_url"),
            }
            video = create_or_get_video(
                creator["platform"],
                platform_video_id,
                meta,
                requirements,
                creator.get("custom_prompt") or "",
                source="monitor",
                creator_id=creator_id,
                task_id=job_id,
            )
            if creator.get("library_only"):
                execute(
                    "UPDATE videos SET library_scope='creator', creator_id=?, updated_at=? WHERE id=?",
                    (creator_id, now_iso(), video["id"]),
                )
            if video.get("skip") and video.get("status") == "analyzed":
                texts = {
                    "transcript": video.get("transcript") or "",
                    "ocr": _ocr_text(video.get("ocr_json")),
                    "title": video.get("title") or title,
                    "description": video.get("description") or "",
                }
                hit = match_keywords(texts, keywords, creator.get("match_scope") or "content")
                _update_event(
                    event_id,
                    "matched" if hit.get("matched") else "not_matched",
                    hit.get("keywords") or [],
                    "复用已有分析结果",
                    analysis_video_id=video["id"],
                )
                completed += 1
                update_job(job_id, completed=completed, failed=failed, progress=12 + int(idx / len(to_process) * 75))
                continue
            if video.get("skip"):
                _update_event(event_id, "failed", [], video.get("skip_reason") or "视频正在被其他任务处理", error=video.get("skip_reason") or "")
                failed += 1
                update_job(job_id, completed=completed, failed=failed, progress=12 + int(idx / len(to_process) * 75))
                continue
            update_job(
                job_id,
                stage=f"观看 {idx}/{len(to_process)}：{truncate(title or platform_video_id, 25)}",
                message="下载 → 转写 → 抽帧 → 关键词匹配 → 分析",
                progress=12 + int(idx / len(to_process) * 55),
            )
            result = process_video(
                video["id"],
                creator=creator,
                require_keywords=keywords or None,
            )
            _sync_event_from_video(event_id, video["id"])
            if not result.get("ok"):
                _update_event(
                    event_id,
                    "failed",
                    [],
                    result.get("error") or "未成功观看/分析",
                    analysis_video_id=video["id"],
                    error=result.get("error") or "",
                )
                failed += 1
            elif result.get("matched") is False:
                hit = result.get("keyword_result") or {}
                _update_event(
                    event_id,
                    "not_matched",
                    hit.get("keywords") or [],
                    "已真实观看，内容未命中关键词",
                    analysis_video_id=video["id"],
                )
                completed += 1
            else:
                hit = result.get("keyword_result") or {}
                _update_event(
                    event_id,
                    "matched" if keywords else "analyzed",
                    hit.get("keywords") or keywords,
                    "已真实观看、命中关键词并完成分析" if keywords else "未设置关键词，已分析全部新视频",
                    analysis_video_id=video["id"],
                )
                completed += 1
                if keywords:
                    matched += 1
            update_job(
                job_id,
                completed=completed,
                failed=failed,
                progress=min(96, 12 + int(idx / len(to_process) * 84)),
                message=f"已处理 {idx}/{len(to_process)}，命中 {matched}，失败 {failed}",
            )
        status = "done" if failed == 0 else ("partial" if completed else "failed")
        remaining = max(0, len(new_refs) - len(to_process))
        msg = f"检查完成：处理 {len(to_process)} 条，命中 {matched} 条，失败 {failed} 条"
        if remaining:
            msg += f"；另有 {remaining} 条留待下轮"
        _mark_creator_check(creator, "ok" if failed == 0 else "partial", msg)
        execute(
            "UPDATE creators SET hit_count=(SELECT COUNT(*) FROM events WHERE creator_id=? AND match_status='matched') WHERE id=?",
            (creator_id, creator_id),
        )
        update_job(
            job_id,
            status=status,
            progress=100,
            stage="监控检查完成",
            message=msg,
            completed=completed,
            failed=failed,
        )
        log_activity(f"监控检查：{creator['name']} · {msg}", "monitor", "success" if failed == 0 else "warn", creator_id)
    except Exception as exc:
        traceback.print_exc()
        _mark_creator_check(creator, "failed", str(exc)[:300])
        update_job(job_id, status="failed", progress=100, stage="检查异常", message="监控任务异常", error=str(exc)[:1200])
        log_activity(f"监控异常：{str(exc)[:150]}", "monitor", "error", creator_id)


def _insert_event(creator: dict, ref: dict, status: str, keywords: list[str], reason: str) -> str:
    event_id = new_id("e_")
    existing = query_one(
        "SELECT id FROM events WHERE creator_id=? AND platform_video_id=?",
        (creator["id"], str(ref.get("video_id"))),
    )
    if existing:
        return existing["id"]
    execute(
        """INSERT INTO events(id, creator_id, platform_video_id, title, published_at, url, detected_at,
           match_status, matched_keywords_json, reason) VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            event_id,
            creator["id"],
            str(ref.get("video_id")),
            ref.get("title") or "",
            ref.get("published_at"),
            ref.get("url") or "",
            now_iso(),
            status,
            json.dumps(keywords, ensure_ascii=False),
            reason,
        ),
    )
    return event_id


def _update_event(event_id: str, status: str, keywords: list[str], reason: str, analysis_video_id: str = "", error: str = "") -> None:
    execute(
        """UPDATE events SET match_status=?, matched_keywords_json=?, reason=?, video_db_id=?, error=?
           WHERE id=?""",
        (status, json.dumps(keywords, ensure_ascii=False), reason, analysis_video_id or None, error or None, event_id),
    )


def _sync_event_from_video(event_id: str, video_id: str) -> None:
    row = get_video(video_id)
    if not row:
        return
    execute(
        """UPDATE events SET title=COALESCE(NULLIF(?,''), title),
           published_at=COALESCE(?, published_at), url=COALESCE(NULLIF(?,''), url)
           WHERE id=?""",
        (row.get("title") or "", row.get("published_at"), row.get("canonical_url") or "", event_id),
    )


def _ocr_text(ocr_json: str | None) -> str:
    try:
        rows = json.loads(ocr_json or "[]")
        return " ".join(str(r.get("text") or "") for r in rows)
    except Exception:
        return ""


def _mark_creator_check(creator: dict, status: str, message: str) -> None:
    now = datetime.now().astimezone()
    interval = max(10, int(creator.get("interval_minutes") or 60))
    initialized = 1 if status in {"ok", "partial", "baseline"} else int(creator.get("initialized") or 0)
    execute(
        """UPDATE creators SET last_checked_at=?, next_check_at=?, last_status=?, last_error=?,
           check_count=check_count+1, initialized=?, updated_at=? WHERE id=?""",
        (
            now.isoformat(timespec="seconds"),
            (now + timedelta(minutes=interval)).isoformat(timespec="seconds"),
            status,
            "" if status in {"ok", "baseline"} else message[:800],
            initialized,
            now.isoformat(timespec="seconds"),
            creator["id"],
        ),
    )


def _json_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    try:
        data = json.loads(value or "[]")
        return data if isinstance(data, list) else []
    except Exception:
        return []


def recover_interrupted_jobs() -> int:
    """A local app cannot keep a worker thread alive across a process restart.

    Never leave a job/video stuck at "running" after a restart: mark it failed
    with a concrete reason. The downloaded media is kept, so the user can retry
    without pretending the report exists.
    """
    processing = ("queued", "resolving", "downloading", "watching", "analyzing", "archiving")
    reason = "软件被关闭或重启，任务在处理过程中中断；未生成报告。可点击重新分析，已下载的媒体会复用。"
    interrupted = query_all("SELECT id FROM jobs WHERE status IN ('queued','running')")
    for job in interrupted:
        execute(
            "UPDATE jobs SET status='failed', stage='任务中断', message=?, error=?, updated_at=? WHERE id=?",
            ("任务因软件关闭/重启中断", reason, now_iso(), job["id"]),
        )
    execute(
        "UPDATE job_items SET status='failed', message=?, updated_at=? WHERE status IN ('queued','processing')",
        ("任务中断", now_iso()),
    )
    placeholders = ",".join("?" for _ in processing)
    execute(
        f"UPDATE videos SET status='failed', stage='任务中断', error=?, updated_at=? WHERE status IN ({placeholders})",
        [reason, now_iso(), *processing],
    )
    execute(
        "UPDATE events SET match_status='failed', reason=?, error=? WHERE match_status='pending'",
        ("任务因软件关闭/重启中断，未生成虚假结果", "任务中断"),
    )
    if interrupted:
        log_activity(f"启动恢复：{len(interrupted)} 个未完成任务已标记为中断，可重试", "system", "warn")
    return len(interrupted)


SAVED_KIND_LABELS = {"like": "赞过", "collection": "收藏", "creator": "分享视频"}
_saved_running: set[str] = set()
_saved_lock = threading.Lock()
_saved_scheduler_started = False


def list_saved_sources() -> list[dict]:
    rows = query_all("SELECT * FROM saved_sources ORDER BY platform, kind")
    return [
        {
            "id": r["id"],
            "platform": r.get("platform"),
            "platform_label": platform_label(r.get("platform") or ""),
            "kind": r.get("kind"),
            "kind_label": SAVED_KIND_LABELS.get(r.get("kind") or "", "喜欢/收藏"),
            "url": r.get("url") or "",
            "enabled": bool(r.get("enabled")),
            "initialized": bool(r.get("initialized")),
            "interval_minutes": r.get("interval_minutes") or 1,
            "interval_seconds": r.get("interval_seconds") or 10,
            "last_check_label": r.get("last_check_at") or "",
            "last_status": r.get("last_status") or "",
            "last_error": r.get("last_error") or "",
            "discovered_count": r.get("discovered_count") or 0,
            "analyzed_count": r.get("analyzed_count") or 0,
        }
        for r in rows
    ]


def create_saved_source(platform: str, kind: str, url: str, interval_minutes: int = 1, interval_seconds: int = 10) -> dict:
    if platform not in {"xiaohongshu", "douyin"}:
        return {"ok": False, "error": "平台只支持小红书或抖音"}
    if kind not in SAVED_KIND_LABELS:
        return {"ok": False, "error": "类型只支持点赞、收藏或分享视频"}
    url = (url or "").strip()
    if not url.startswith("http"):
        return {"ok": False, "error": "请粘贴完整的页面链接"}
    detected = parse_link(url, resolve=False)
    if detected.platform != platform:
        return {"ok": False, "error": f"这个链接看起来不是{platform_label(platform)}页面"}
    if query_one("SELECT id FROM saved_sources WHERE platform=? AND kind=? AND url=?", (platform, kind, url)):
        return {"ok": False, "error": "这个喜欢/收藏页面已经绑定"}
    sid = new_id("ss_")
    now = now_iso()
    execute(
        """INSERT INTO saved_sources(id,platform,kind,url,enabled,initialized,interval_minutes,interval_seconds,last_status,created_at,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (sid, platform, kind, url, 1, 0, max(1, min(int(interval_minutes or 1), 30)), max(5, min(int(interval_seconds or 10), 3600)), "等待首次检查", now, now),
    )
    return {"ok": True, "source": query_one("SELECT * FROM saved_sources WHERE id=?", (sid,))}


def auto_bind_xhs(profile_url: str = "") -> dict:
    """Create the two XHS streams from the logged-in user's profile.

    The caller only supplies the profile URL once (or login capture supplies
    it); likes and collections are derived automatically.
    """
    import re

    url = (profile_url or get_setting("xhs_profile_url", "") or "").strip()
    m = re.search(r"/user/profile/([0-9a-fA-F]+)", url)
    if not m:
        return {"ok": False, "error": "没有识别到小红书主页链接，请先登录并粘贴一次主页链接"}
    uid = m.group(1)
    base = f"https://www.xiaohongshu.com/user/profile/{uid}"
    with _saved_lock:
        old = query_all("SELECT * FROM saved_sources WHERE platform='xiaohongshu' AND kind IN ('like','collection')")
        same_profile = True
        for row in old:
            old_id = re.search(r"/user/profile/([0-9a-fA-F]+)", row.get("url") or "")
            if not old_id or old_id.group(1) != uid:
                same_profile = False
                break
        if not same_profile:
            for row in old:
                execute("DELETE FROM saved_items WHERE source_id=?", (row["id"],))
                execute("DELETE FROM saved_sources WHERE id=?", (row["id"],))
            old = []
        # Only liked videos are monitored now; collections are intentionally removed.
        for row in old:
            if row["kind"] != "like":
                execute("DELETE FROM saved_items WHERE source_id=?", (row["id"],))
                execute("DELETE FROM saved_sources WHERE id=?", (row["id"],))
        by_kind = {row["kind"]: row for row in old if row["kind"] == "like"}
        sources = []
        for kind, source_url in (("like", f"{base}?tab=liked"),):
            existing = by_kind.get(kind)
            if existing:
                if existing.get("url") != source_url:
                    execute("UPDATE saved_sources SET url=?, updated_at=? WHERE id=?", (source_url, now_iso(), existing["id"]))
                sources.append(query_one("SELECT * FROM saved_sources WHERE id=?", (existing["id"],)))
            else:
                result = create_saved_source("xiaohongshu", kind, source_url, 1)
                if not result.get("ok"):
                    return result
                sources.append(result["source"])
    set_setting("xhs_profile_url", base)
    return {"ok": True, "sources": sources, "profile_url": base}


DOUYIN_PROFILE_URL = (
    "https://www.douyin.com/user/"
    "MS4wLjABAAAA3dxKQ-jIMhKRhG_GmMPf7f8orNdy6Q6AEzj05YAzeMRaIj9Cs-EePY7XRb3dkufS"
)


def ensure_douyin_likes_source() -> dict:
    url = "https://www.douyin.com/user/self?showTab=like"
    existing = query_one("SELECT * FROM saved_sources WHERE platform='douyin' AND kind='like'")
    if existing:
        return {"ok": True, "source": existing, "existing": True}
    result = create_saved_source("douyin", "like", url, 10)
    if result.get("ok"):
        execute("UPDATE saved_sources SET initialized=1, last_status='等待检查', updated_at=? WHERE id=?", (now_iso(), result["source"]["id"]))
    return result


def ensure_douyin_preset() -> dict:
    url = DOUYIN_PROFILE_URL
    existing = query_one("SELECT * FROM saved_sources WHERE platform='douyin' AND kind='creator'")
    if existing:
        if existing.get("url") != url:
            execute(
                "UPDATE saved_sources SET url=?, initialized=0, last_status='等待首次检查', last_error='', last_check_at=NULL, updated_at=? WHERE id=?",
                (url, now_iso(), existing["id"]),
            )
        return {"ok": True, "source": query_one("SELECT * FROM saved_sources WHERE id=?", (existing["id"],)), "existing": True}
    return create_saved_source("douyin", "creator", url, 1)


def delete_saved_source(source_id: str) -> dict:
    if not query_one("SELECT id FROM saved_sources WHERE id=?", (source_id,)):
        return {"ok": False, "error": "绑定不存在"}
    execute("DELETE FROM saved_items WHERE source_id=?", (source_id,))
    execute("DELETE FROM saved_sources WHERE id=?", (source_id,))
    return {"ok": True}


def check_saved_source(source_id: str, trigger: str = "manual") -> dict:
    source = query_one("SELECT * FROM saved_sources WHERE id=?", (source_id,))
    if not source:
        return {"ok": False, "error": "绑定不存在"}
    with _saved_lock:
        if source_id in _saved_running:
            return {"ok": False, "error": "这个页面正在检查中"}
        _saved_running.add(source_id)
    now = now_iso()
    execute("UPDATE saved_sources SET last_check_at=?, last_status=?, updated_at=? WHERE id=?", (now, "正在检查", now, source_id))
    try:
        if source.get("kind") == "creator":
            crawl = crawl_profile(source["platform"], source["url"], strict_author=True)
            if not crawl.get("ok"):
                time.sleep(2)
                crawl = crawl_profile(source["platform"], source["url"], strict_author=True)
        else:
            crawl = crawl_saved_page(source["platform"], source["url"])
        if not crawl.get("ok"):
            msg = crawl.get("error") or "无法读取喜欢/收藏页面"
            execute("UPDATE saved_sources SET last_status='失败', last_error=?, updated_at=? WHERE id=?", (msg[:500], now_iso(), source_id))
            return {"ok": False, "error": msg}
        videos = crawl.get("videos") or []
        if source.get("kind") == "creator":
            creator = crawl.get("creator") or {}
            cid = creator.get("creator_id") or ""
            cname = creator.get("name") or ""
            videos = [
                ref for ref in videos
                if (cid and ref.get("author_id") == cid) or (not cid and cname and ref.get("author") == cname)
            ]
        first_check = not bool(source.get("initialized"))
        new_count = 0
        baseline_count = 0
        for ref in videos:
            vid = ref.get("video_id")
            if not vid:
                continue
            existing = query_one("SELECT id FROM saved_items WHERE source_id=? AND video_id=?", (source_id, vid))
            if existing:
                continue
            status = "baseline" if first_check else "pending"
            execute(
                """INSERT INTO saved_items(id,source_id,platform,kind,video_id,url,title,first_seen_at,status,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (new_id("si_"), source_id, source["platform"], source["kind"], vid, ref.get("url") or "", ref.get("title") or "", now_iso(), status, now_iso()),
            )
            if first_check:
                baseline_count += 1
            else:
                new_count += 1
        if first_check:
            execute(
                "UPDATE saved_sources SET initialized=1, last_status=?, last_error='', discovered_count=discovered_count+?, updated_at=? WHERE id=?",
                (f"首次绑定已记录 {baseline_count} 条现有内容；以后新增的会自动分析", baseline_count, now_iso(), source_id),
            )
            return {"ok": True, "baseline": True, "new_count": 0, "baseline_count": baseline_count}
        pending_count = scalar(
            "SELECT COUNT(*) FROM saved_items WHERE source_id=? AND status='pending'",
            (source_id,),
            0,
        )
        running = query_one(
            "SELECT id FROM jobs WHERE kind='saved' AND input_url=? AND status IN ('queued','running') LIMIT 1",
            (source_id,),
        )
        if pending_count or new_count:
            if running:
                execute(
                    "UPDATE saved_sources SET last_status=?, last_error='', discovered_count=discovered_count+?, updated_at=? WHERE id=?",
                    (
                        f"发现 {new_count} 条新视频，等待当前队列处理" if new_count else f"有 {pending_count} 条待分析视频，当前队列处理中",
                        new_count,
                        now_iso(),
                        source_id,
                    ),
                )
                return {"ok": True, "new_count": new_count, "job": None, "queued": True}
            total_pending = max(int(pending_count or 0), int(new_count or 0))
            execute(
                "UPDATE saved_sources SET last_status=?, last_error='', discovered_count=discovered_count+?, updated_at=? WHERE id=?",
                (f"发现 {new_count} 条新视频，已加入分析队列" if new_count else f"继续分析 {total_pending} 条待处理视频", new_count, now_iso(), source_id),
            )
            job = create_job(
                kind="saved",
                input_url=source_id,
                title=f"{platform_label(source['platform'])} · {SAVED_KIND_LABELS.get(source['kind'], source['kind'])} · {total_pending} 条",
                platform=source["platform"],
                requirements=DEFAULT_REQUIREMENTS,
                max_videos=total_pending,
                trigger="saved",
            )
            runner.submit(job["id"], lambda jid: run_saved_job(jid, source_id))
            return {"ok": True, "job": job, "new_count": new_count}
        execute("UPDATE saved_sources SET last_status='已检查，没有新视频', last_error='', updated_at=? WHERE id=?", (now_iso(), source_id))
        return {"ok": True, "new_count": 0}
    finally:
        with _saved_lock:
            _saved_running.discard(source_id)


def run_saved_job(job_id: str, source_id: str) -> None:
    source = query_one("SELECT * FROM saved_sources WHERE id=?", (source_id,))
    if not source:
        update_job(job_id, status="failed", stage="绑定已删除", message="绑定已删除")
        return
    items = query_all(
        "SELECT * FROM saved_items WHERE source_id=? AND status='pending' ORDER BY first_seen_at ASC",
        (source_id,),
    )
    total = len(items)
    update_job(job_id, total=total, stage="准备分析收藏视频", progress=3, message=f"共 {total} 条")
    completed = failed = 0
    for idx, item in enumerate(items, start=1):
        item_id = create_job_item(job_id, url=item["url"], title=item["title"])
        update_job(
            job_id,
            stage=f"收藏分析 {idx}/{total}",
            progress=max(3, int(3 + (idx - 1) / max(1, total) * 93)),
            message=f"正在分析第 {idx}/{total} 条",
        )
        try:
            canonical = item["url"] or (
                f"https://www.douyin.com/video/{item['video_id']}" if source["platform"] == "douyin" else ""
            )
            meta = {
                "platform": source["platform"],
                "video_id": item["video_id"],
                "canonical_url": canonical,
                "title": item["title"] or "",
            }
            video = create_or_get_video(
                source["platform"],
                item["video_id"],
                meta,
                DEFAULT_REQUIREMENTS,
                "",
                source=f"saved_{source['kind']}",
                task_id=job_id,
            )
            execute("UPDATE job_items SET video_db_id=?, title=?, updated_at=? WHERE id=?", (video["id"], video.get("title") or item["title"] or "视频", now_iso(), item_id))
            if video.get("skip"):
                execute("UPDATE saved_items SET status='skipped', video_db_id=?, updated_at=? WHERE id=?", (video["id"], now_iso(), item["id"]))
                completed += 1
            else:
                execute("UPDATE saved_items SET status='processing', video_db_id=?, updated_at=? WHERE id=?", (video["id"], now_iso(), item["id"]))
                result = process_video(video["id"], job_item_id=item_id)
                if result.get("ok"):
                    execute("UPDATE saved_items SET status='analyzed', video_db_id=?, updated_at=? WHERE id=?", (video["id"], now_iso(), item["id"]))
                    completed += 1
                else:
                    execute("UPDATE saved_items SET status='failed', video_db_id=?, updated_at=? WHERE id=?", (video["id"], now_iso(), item["id"]))
                    failed += 1
        except Exception as exc:
            failed += 1
            execute("UPDATE saved_items SET status='failed', updated_at=? WHERE id=?", (now_iso(), item["id"]))
            execute("UPDATE job_items SET status='failed', message=?, updated_at=? WHERE id=?", (str(exc)[:300], now_iso(), item_id))
        update_job(
            job_id,
            progress=max(3, int(3 + idx / max(1, total) * 93)),
            completed=completed,
            failed=failed,
            message=f"完成 {completed} 条，失败 {failed} 条",
        )
    status = "done" if failed == 0 else ("partial" if completed else "failed")
    update_job(
        job_id,
        status=status,
        progress=100,
        stage="收藏视频分析完成" if status != "failed" else "收藏视频分析失败",
        message=f"完成 {completed} 条，失败 {failed} 条",
        completed=completed,
        failed=failed,
        total=total,
    )
    execute("UPDATE saved_sources SET analyzed_count=analyzed_count+?, updated_at=? WHERE id=?", (completed, now_iso(), source_id))
    log_activity(f"自动个人监督分析：{platform_label(source['platform'])} {SAVED_KIND_LABELS.get(source['kind'],'')} · 完成 {completed}，失败 {failed}", "saved", "success" if failed == 0 else "warn", source_id)


def reset_stale_saved_checks() -> int:
    """If the app was closed mid-check, clear the stuck '正在检查' state so
    the scheduler checks that source immediately after restart."""
    rows = query_all("SELECT id FROM saved_sources WHERE last_status='正在检查'")
    for row in rows:
        execute(
            "UPDATE saved_sources SET last_status='等待检查', last_check_at=NULL, updated_at=? WHERE id=?",
            (now_iso(), row["id"]),
        )
    return len(rows)


def reset_monitor_session() -> None:
    """Every app launch starts a new monitoring window.

    Existing likes/videos at launch become the baseline; only items that
    appear after this moment are analyzed. Old pending jobs are discarded.
    """
    execute(
        "UPDATE job_items SET status='failed', message='本次监控窗口未处理' WHERE job_id IN "
        "(SELECT id FROM jobs WHERE kind='saved' AND status IN ('queued','running'))"
    )
    execute("UPDATE jobs SET status='cancelled', error='新监控窗口开始，旧任务取消' WHERE kind='saved' AND status IN ('queued','running')")
    for row in query_all("SELECT id,platform,kind FROM saved_sources"):
        if row.get("platform") == "douyin" and row.get("kind") == "like":
            # Douyin likes are a persistent watch: keep the baseline/seen set
            # so the first check analyzes the current likes once, not every launch.
            continue
        execute("DELETE FROM saved_items WHERE source_id=?", (row["id"],))
        execute(
            "UPDATE saved_sources SET initialized=0, discovered_count=0, analyzed_count=0, last_status='等待检查', last_error='', last_check_at=NULL, created_at=?, updated_at=? WHERE id=?",
            (now_iso(), now_iso(), row["id"]),
        )


def start_saved_scheduler() -> None:
    global _saved_scheduler_started
    if _saved_scheduler_started:
        return
    _saved_scheduler_started = True
    try:
        reset_monitor_session()
    except Exception:
        pass
    threading.Thread(target=_saved_loop, name="guanxi-saved-scheduler", daemon=True).start()
    log_activity("自动个人监督已启动", "saved", "info")


def _saved_loop() -> None:
    time.sleep(5)
    while True:
        try:
            rows = query_all("SELECT * FROM saved_sources WHERE enabled=1 AND platform='douyin' AND kind='like'")
            for source in rows:
                if source["id"] in _saved_running:
                    continue
                last = source.get("last_check_at")
                interval = max(5, int(source.get("interval_seconds") or 10))
                if last:
                    try:
                        elapsed = (datetime.now().astimezone() - datetime.fromisoformat(last)).total_seconds()
                        if elapsed < interval:
                            continue
                    except Exception:
                        pass
                # Never let a slow Douyin page block Xiaohongshu (or vice
                # versa): each source gets its own check thread.
                with _saved_lock:
                    if source["id"] in _saved_running:
                        continue
                threading.Thread(
                    target=check_saved_source,
                    args=(source["id"], "schedule"),
                    name=f"saved-check-{source['kind']}",
                    daemon=True,
                ).start()
        except Exception as exc:
            log_activity(f"自动个人监督调度异常：{str(exc)[:160]}", "saved", "error")
        time.sleep(5)


_scheduler_started = False
_scheduler_lock = threading.Lock()


def start_scheduler() -> None:
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True
    t = threading.Thread(target=_scheduler_loop, name="guanxi-monitor-scheduler", daemon=True)
    t.start()
    log_activity("自动监控调度器已启动", "monitor", "info")


def _scheduler_loop() -> None:
    time.sleep(3)
    while True:
        try:
            now = now_iso()
            due = query_all(
                "SELECT * FROM creators WHERE enabled=1 AND (next_check_at IS NULL OR next_check_at<=?)",
                (now,),
            )
            for creator in due:
                with _running_lock:
                    if creator["id"] in _running_creators:
                        continue
                # Reserve the slot before enqueue to prevent double scheduling.
                execute(
                    "UPDATE creators SET next_check_at=?, updated_at=? WHERE id=?",
                    (
                        (datetime.now().astimezone() + timedelta(minutes=max(10, int(creator.get("interval_minutes") or 60)))).isoformat(timespec="seconds"),
                        now_iso(),
                        creator["id"],
                    ),
                )
                result = enqueue_monitor_check(creator["id"], trigger="schedule")
                if not result.get("ok"):
                    log_activity(f"自动检查未启动：{creator['name']} · {result.get('error')}", "monitor", "warn", creator["id"])
        except Exception as exc:
            log_activity(f"调度器异常：{str(exc)[:180]}", "monitor", "error")
        time.sleep(20)
