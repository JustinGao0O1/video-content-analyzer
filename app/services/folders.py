from __future__ import annotations

from ..db import execute, new_id, now_iso, query_all, query_one
from .categories import CATEGORIES, UNCATEGORIZED


def ensure_default_folders() -> None:
    """Every category gets one default folder so auto-classification has a home."""
    for category in CATEGORIES:
        row = query_one(
            "SELECT id FROM library_folders WHERE category_tag=? AND is_default=1 LIMIT 1",
            (category,),
        )
        if row:
            continue
        existing = query_one("SELECT id FROM library_folders WHERE name=?", (category,))
        folder_id = existing["id"] if existing else new_id("fd_")
        if existing:
            execute(
                "UPDATE library_folders SET category_tag=?, is_default=1, updated_at=? WHERE id=?",
                (category, now_iso(), folder_id),
            )
        else:
            now = now_iso()
            execute(
                """INSERT INTO library_folders(id,name,category_tag,is_default,created_at,updated_at)
                   VALUES(?,?,?,?,?,?)""",
                (folder_id, category, category, 1, now, now),
            )


def default_folder_for(category: str) -> dict | None:
    if not category or category == UNCATEGORIZED:
        return None
    return query_one(
        "SELECT * FROM library_folders WHERE category_tag=? AND is_default=1 LIMIT 1",
        (category,),
    )


def is_default_folder(folder_id: str | None) -> bool:
    if not folder_id:
        return False
    row = query_one("SELECT is_default FROM library_folders WHERE id=?", (folder_id,))
    return bool(row and row.get("is_default"))


def assign_folder_for_category(video_id: str, category: str) -> None:
    """Move a video to its category's default folder unless the user put it in
    a custom folder on purpose."""
    video = query_one("SELECT id, folder_id FROM videos WHERE id=?", (video_id,))
    if not video:
        return
    current = video.get("folder_id")
    if current and not is_default_folder(current):
        return
    target = default_folder_for(category)
    if target and target["id"] != current:
        execute("UPDATE videos SET folder_id=?, updated_at=? WHERE id=?", (target["id"], now_iso(), video_id))


def backfill_video_folders() -> int:
    rows = query_all(
        "SELECT id, category, folder_id FROM videos WHERE folder_id IS NULL OR folder_id=''"
    )
    moved = 0
    for row in rows:
        target = default_folder_for(row.get("category") or "")
        if target:
            execute("UPDATE videos SET folder_id=?, updated_at=? WHERE id=?", (target["id"], now_iso(), row["id"]))
            moved += 1
    return moved


def list_folders() -> list[dict]:
    rows = query_all(
        """SELECT f.*, COUNT(v.id) AS video_count
           FROM library_folders f LEFT JOIN videos v ON v.folder_id=f.id
           GROUP BY f.id
           ORDER BY f.is_default DESC,
             CASE f.category_tag
               WHEN '外贸' THEN 1 WHEN '微信小店' THEN 2 WHEN '投流广告' THEN 3
               WHEN '认知' THEN 4 WHEN 'AI' THEN 5 ELSE 99 END,
             f.created_at ASC"""
    )
    return [
        {
            "id": r["id"],
            "name": r.get("name") or "",
            "category_tag": r.get("category_tag") or "",
            "is_default": bool(r.get("is_default")),
            "video_count": r.get("video_count") or 0,
        }
        for r in rows
    ]


def create_folder(name: str, category_tag: str = "", make_default: bool = False) -> dict:
    name = (name or "").strip()
    if not name:
        return {"ok": False, "error": "文件夹名称不能为空"}
    category_tag = (category_tag or "").strip()
    if category_tag and category_tag not in CATEGORIES:
        return {"ok": False, "error": "不支持的分类标签"}
    if query_one("SELECT id FROM library_folders WHERE name=?", (name,)):
        return {"ok": False, "error": "已经有同名文件夹"}
    folder_id = new_id("fd_")
    now = now_iso()
    old_default = default_folder_for(category_tag) if (make_default and category_tag) else None
    execute(
        """INSERT INTO library_folders(id,name,category_tag,is_default,created_at,updated_at)
           VALUES(?,?,?,?,?,?)""",
        (folder_id, name, category_tag, 1 if (make_default and category_tag) else 0, now, now),
    )
    if make_default and category_tag:
        execute(
            "UPDATE library_folders SET is_default=0, updated_at=? WHERE category_tag=? AND id<>?",
            (now, category_tag, folder_id),
        )
        # Only videos that were unfiled or sat in the old default folder move;
        # custom folders chosen by the user stay untouched.
        if old_default:
            execute(
                """UPDATE videos SET folder_id=?, updated_at=?
                   WHERE category=? AND (folder_id IS NULL OR folder_id='' OR folder_id=?)""",
                (folder_id, now, category_tag, old_default["id"]),
            )
        else:
            execute(
                "UPDATE videos SET folder_id=?, updated_at=? WHERE category=? AND (folder_id IS NULL OR folder_id='')",
                (folder_id, now, category_tag),
            )
    return {"ok": True, "folder": query_one("SELECT * FROM library_folders WHERE id=?", (folder_id,))}


def delete_folder(folder_id: str) -> dict:
    folder = query_one("SELECT * FROM library_folders WHERE id=?", (folder_id,))
    if not folder:
        return {"ok": False, "error": "文件夹不存在"}
    if folder.get("is_default"):
        return {"ok": False, "error": "默认分类文件夹不能删除"}
    execute("UPDATE videos SET folder_id=NULL, updated_at=? WHERE folder_id=?", (now_iso(), folder_id))
    execute("DELETE FROM library_folders WHERE id=?", (folder_id,))
    return {"ok": True}
