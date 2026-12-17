from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from ..config import DOCUMENTS_DIR
from ..db import execute, log_activity, now_iso, query_all, query_one
from .analyzer import _llm_endpoint, llm_configured
from .categories import CATEGORIES

DOCUMENT_VERSION = 2
CATEGORY_FRAMEWORKS: dict[str, list[str]] = {
    "微信小店": [
        "开店准备", "注册开店", "资料与资质", "店铺类型与管理员", "商品选品",
        "商品上架", "订单与发货", "一件代发", "退货与售后", "结算与对账",
        "活动与流量", "数据复盘与多店复制",
    ],
    "外贸": [
        "客户开发", "询盘与需求确认", "报价", "样品", "订单与PI", "付款方式",
        "生产与交期", "验货", "报关与单证", "物流与交付", "收款与核销", "售后与复购",
    ],
    "投流广告": [
        "投放目标", "账户与像素", "受众设置", "素材准备", "计划搭建",
        "出价与预算", "审核与上线", "投放监控", "优化调整", "复盘与放量",
    ],
    "认知": [
        "问题定义", "信息输入", "拆解框架", "核心原则", "行动步骤", "复盘与迭代",
    ],
    "AI": [
        "需求定义", "工具选择", "上下文与提示", "执行流程", "结果验证", "迭代与扩展",
    ],
}

_lock = threading.Lock()
_pending: set[str] = set()
_worker_started = False
_refreshing: set[str] = set()


def _sources(category: str, limit: int = 40) -> list[dict]:
    rows = query_all(
        """SELECT id,title,analyzed_at,analysis_json,comments_json,frames_json
           FROM videos WHERE category=? AND status='analyzed'
           ORDER BY COALESCE(analyzed_at, created_at) ASC LIMIT ?""",
        (category, limit),
    )
    out = []
    for row in rows:
        analysis = {}
        try:
            analysis = json.loads(row.get("analysis_json") or "{}")
        except Exception:
            pass
        out.append(
            {
                "video_id": row["id"],
                "title": row.get("title") or "",
                "one_liner": analysis.get("one_liner") or analysis.get("summary") or "",
                "key_points": [p.get("point") for p in (analysis.get("key_points") or analysis.get("viewpoints") or []) if p.get("point")][:8],
                "concepts": [
                    {"term": c.get("term"), "definition": c.get("definition"), "plain": c.get("plain")}
                    for c in (analysis.get("key_concepts") or [])[:10]
                ],
                "steps": [
                    {"step": s.get("step") or "", "detail": s.get("detail") or ""}
                    for s in (analysis.get("action_steps") or analysis.get("steps") or [])[:20]
                ],
                "tree": analysis.get("knowledge_tree") or "",
                "keywords": (analysis.get("keywords") or [])[:15],
                "frames": [
                    f.get("file") or ""
                    for f in (json.loads(row.get("frames_json") or "[]") or [])[:1]
                    if f.get("file")
                ],
                "analyzed_at": row.get("analyzed_at"),
            }
        )
    return out


def _arrow_flow(sources: list[dict]) -> str:
    labels: list[str] = []
    for src in sources:
        for step in src.get("steps") or []:
            label = str(step.get("step") or "").strip()
            if label and label not in labels:
                labels.append(label)
    return " → ".join(labels[:12]) or "暂无明确步骤"


def _source_index(sources: list[dict]) -> str:
    lines = ["", "## 视频来源与流程索引", ""]
    for src in sources:
        flow = " → ".join(
            [str(s.get("step") or s.get("detail") or "").strip() for s in (src.get("steps") or []) if (s.get("step") or s.get("detail"))]
        )
        lines.append(f"### {src.get('title') or src.get('video_id')}")
        if src.get("one_liner"):
            lines.append(f"- 内容：{src['one_liner']}")
        lines.append(f"- 流程：{flow or '暂无明确步骤'}")
        if src.get("key_points"):
            lines.append("- 要点：" + "；".join(str(x) for x in src["key_points"][:6]))
        lines.append("")
    return "\n".join(lines)


def _local_document(category: str, sources: list[dict]) -> str:
    lines = [f"# {category}操作手册", ""]
    framework = CATEGORY_FRAMEWORKS.get(category, [])
    lines += ["## 步骤框架", "", " → ".join(framework) or "暂无步骤框架。", ""]
    lines += ["## 流程总览", "", _arrow_flow(sources), "", "## 详细内容", ""]
    all_steps: list[dict] = []
    for src in sources:
        for step in src.get("steps") or []:
            if step.get("step") or step.get("detail"):
                all_steps.append(step)
    for section in framework:
        lines += [f"### {section}", ""]
        keys = [section] + re.findall(r"[\u4e00-\u9fa5]{2,4}", section)
        matched = []
        for step in all_steps:
            text = f"{step.get('step') or ''} {step.get('detail') or ''}"
            if any(k and k in text for k in keys):
                label = str(step.get("step") or step.get("detail") or "").strip()
                if label and label not in matched:
                    matched.append(label)
        if matched:
            lines += [" → ".join(matched[:10]), ""]
        else:
            lines += ["暂无视频补充。", ""]
    if sources:
        lines += ["## 视频内容与操作步骤", ""]
        for src in sources:
            lines += [f"### {src.get('title') or src.get('video_id')}", ""]
            if src.get("one_liner"):
                lines += [f"**内容**：{src['one_liner']}", ""]
            if src.get("steps"):
                lines += ["**操作步骤**", ""]
                for i, step in enumerate(src["steps"], 1):
                    detail = step.get("detail") or ""
                    lines.append(f"{i}. {step.get('step') or '步骤'}" + (f"：{detail}" if detail else ""))
                lines.append("")
            if src.get("key_points"):
                lines += ["**知识要点**", ""] + [f"- {p}" for p in src["key_points"]] + [""]
    lines.append(_source_index(sources))
    return "\n".join(lines)


def _knowledge_extras(sources: list[dict]) -> str:
    terms: dict[str, str] = {}
    images: list[tuple[str, str, str]] = []
    for src in sources:
        for c in src.get("concepts") or []:
            term = str(c.get("term") or "").strip()
            if term and term not in terms:
                terms[term] = str(c.get("definition") or c.get("plain") or "").strip()
        if src.get("frames"):
            images.append((src.get("title") or src.get("video_id") or "视频", src["video_id"], src["frames"][0]))
    lines = []
    if terms:
        lines += ["", "## 专业术语表", ""]
        for term, definition in terms.items():
            lines.append(f"- **{term}**：{definition or '暂无解释'}")
    if images:
        lines += ["", "## 知识点配图", ""]
        for title, video_id, frame in images[:8]:
            lines += [f"**{title}**", "", f"![{title}](/api/videos/{video_id}/frame/{frame})", ""]
    return "\n".join(lines)


def _llm_document(category: str, sources: list[dict]) -> str | None:
    url, key, model = _llm_endpoint()
    if not key or not llm_configured():
        return None
    compact = json.dumps(sources, ensure_ascii=False)[:36000]
    framework = CATEGORY_FRAMEWORKS.get(category, [])
    prompt = f"""你是一名内容编辑。请把同一类目（{category}）下多条真实解析视频整理成一份可执行的中文操作手册。

必须覆盖的分类框架标题（按顺序，可增加但不能删除）：
{" / ".join(framework)}

硬性要求：
- 只依据提供的视频解析数据，不得编造；没有视频依据的框架标题保留标题，正文写“暂无视频补充”。
- 不要评价视频好坏，不要写风险提示、免责声明、审核结论。
- 内容必须逻辑清晰、按步骤组织；流程用箭头表示，例如 A→B→C。
- 先给出“步骤框架”，再逐节补充详细内容；能合并的重复内容合并。
- 新知识可以增加新的小标题，但不要丢掉已有主题。
- 输出 Markdown，有一个 H1 标题，后续用 H2/H3 分节。
- 不要输出 JSON、代码块或与文档无关的说明。
- 不要自己写“视频来源与流程索引”，程序会统一追加。

视频数据：
{compact}
"""
    try:
        with httpx.Client(timeout=180) as client:
            r = client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                    "max_tokens": 7000,
                },
            )
            if r.status_code >= 400:
                return None
            content = (r.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
            content = content.strip()
            if not content.startswith("#"):
                content = f"# {category}操作手册\n\n{content}"
            return content
    except Exception:
        return None


def refresh_category_document(category: str) -> str:
    if category not in CATEGORIES:
        return ""
    if category in _refreshing:
        return ""
    _refreshing.add(category)
    try:
        sources = _sources(category)
        content = (_llm_document(category, sources) if sources else "") or _local_document(category, sources)
        content = _ensure_framework(content, category)
        if sources and "## 视频来源与流程索引" not in content:
            content = content.rstrip() + "\n" + _source_index(sources)
        extras = _knowledge_extras(sources)
        if extras and "## 专业术语表" not in content:
            content = content.rstrip() + "\n" + extras
        # Keep exactly one file per category; old content is replaced.
        path = DOCUMENTS_DIR / f"{category}.md"
        path.write_text(content, encoding="utf-8")
        title = f"{category}操作手册"
        m = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
        if m:
            title = m.group(1).strip()
        execute(
            """INSERT INTO category_documents(category,title,content_md,video_ids_json,video_count,version,updated_at)
               VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(category) DO UPDATE SET title=excluded.title, content_md=excluded.content_md,
                 video_ids_json=excluded.video_ids_json, video_count=excluded.video_count,
                 version=excluded.version, updated_at=excluded.updated_at""",
            (category, title, content, json.dumps([s["video_id"] for s in sources]), len(sources), DOCUMENT_VERSION, now_iso()),
        )
        # Remove stale category files left by old versions.
        for old in DOCUMENTS_DIR.glob("*.md"):
            if old.stem not in CATEGORIES:
                try:
                    old.unlink()
                except Exception:
                    pass
        log_activity(f"文档已更新：{category}（{len(sources)} 条视频）", "documents", "success")
        return content
    except Exception as exc:
        log_activity(f"文档生成失败：{category} · {str(exc)[:160]}", "documents", "error")
        return ""
    finally:
        _refreshing.discard(category)


def _ensure_framework(content: str, category: str) -> str:
    missing = []
    for title in CATEGORY_FRAMEWORKS.get(category, []):
        if not re.search(r"^#{2,4}\s*" + re.escape(title) + r"\s*$", content, re.MULTILINE):
            missing.append(title)
    if not missing:
        return content
    block = "\n".join(f"## {title}\n\n暂无视频补充。\n" for title in missing)
    marker = "## 视频来源与流程索引"
    if marker in content:
        return content.replace(marker, block + "\n" + marker, 1)
    return content.rstrip() + "\n\n" + block


def _worker() -> None:
    while True:
        with _lock:
            if not _pending:
                time.sleep(2)
                continue
            category = _pending.pop()
        try:
            refresh_category_document(category)
        except Exception:
            pass


def request_document_refresh(category: str) -> None:
    global _worker_started
    if category not in CATEGORIES:
        return
    with _lock:
        _pending.add(category)
        if _worker_started:
            return
        _worker_started = True
    threading.Thread(target=_worker, name="guanxi-documents", daemon=True).start()


def ensure_category_documents() -> None:
    for category in CATEGORIES:
        docs = query_one("SELECT updated_at, video_count, version FROM category_documents WHERE category=?", (category,))
        count = query_one(
            "SELECT COUNT(*) AS n FROM videos WHERE category=? AND status='analyzed'",
            (category,),
        )["n"]
        latest = query_one(
            "SELECT MAX(COALESCE(analyzed_at, created_at)) AS t FROM videos WHERE category=? AND status='analyzed'",
            (category,),
        )
        stale = (
            not docs
            or int(docs.get("version") or 0) != DOCUMENT_VERSION
            or int(docs.get("video_count") or 0) != int(count)
            or (latest and latest.get("t") and latest["t"] > (docs.get("updated_at") or ""))
        )
        if stale:
            request_document_refresh(category)


def refresh_creator_document(creator_id: str) -> str:
    creator = query_one("SELECT * FROM creators WHERE id=?", (creator_id,))
    if not creator:
        return ""
    rows = query_all(
        "SELECT id,title,analyzed_at,analysis_json,frames_json FROM videos WHERE creator_id=? AND library_scope='creator' AND status='analyzed' ORDER BY analyzed_at ASC",
        (creator_id,),
    )
    sources = []
    for row in rows:
        try:
            analysis = json.loads(row.get("analysis_json") or "{}")
        except Exception:
            analysis = {}
        sources.append(
            {
                "video_id": row["id"],
                "title": row.get("title") or "",
                "one_liner": analysis.get("one_liner") or analysis.get("summary") or "",
                "key_points": [p.get("point") for p in (analysis.get("key_points") or []) if p.get("point")][:8],
                "concepts": analysis.get("key_concepts") or [],
                "steps": analysis.get("action_steps") or [],
                "frames": [f.get("file") for f in (json.loads(row.get("frames_json") or "[]") or [])[:1] if f.get("file")],
            }
        )
    name = creator.get("name") or "博主"
    lines = [f"# {name} · 博主内容手册", "", f"主页：{creator.get('profile_url') or ''}", "", f"已解析视频：{len(sources)} 条", ""]
    lines += ["## 内容框架", ""]
    for src in sources:
        lines += [f"### {src['title'] or src['video_id']}", ""]
        if src["one_liner"]:
            lines += [f"**内容**：{src['one_liner']}", ""]
        if src["steps"]:
            lines += ["**操作步骤**", ""]
            for i, step in enumerate(src["steps"], 1):
                lines.append(f"{i}. {step.get('step') or '步骤'}：{step.get('detail') or ''}")
            lines += [""]
        if src["key_points"]:
            lines += ["**要点**", ""] + [f"- {p}" for p in src["key_points"]] + [""]
    extras = _knowledge_extras(sources)
    content = "\n".join(lines) + ("\n" + extras if extras else "")
    path = DOCUMENTS_DIR / "creators"
    path.mkdir(parents=True, exist_ok=True)
    (path / f"{creator_id}.md").write_text(content, encoding="utf-8")
    execute(
        """INSERT INTO creator_documents(creator_id,title,content_md,video_count,updated_at)
           VALUES(?,?,?,?,?)
           ON CONFLICT(creator_id) DO UPDATE SET title=excluded.title, content_md=excluded.content_md,
             video_count=excluded.video_count, updated_at=excluded.updated_at""",
        (creator_id, f"{name} · 博主内容手册", content, len(sources), now_iso()),
    )
    return content


def get_creator_document(creator_id: str) -> dict | None:
    row = query_one("SELECT * FROM creator_documents WHERE creator_id=?", (creator_id,))
    return dict(row) if row else None


def list_category_documents() -> list[dict]:
    rows = {r["category"]: r for r in query_all("SELECT * FROM category_documents")}
    out = []
    for category in CATEGORIES:
        row = rows.get(category)
        out.append(
            {
                "category": category,
                "title": (row or {}).get("title") or f"{category}操作手册",
                "video_count": (row or {}).get("video_count") or 0,
                "updated_at": (row or {}).get("updated_at") or "",
                "preview": ((row or {}).get("content_md") or "").replace("\n", " ")[:160],
                "exists": bool(row),
            }
        )
    return out


def get_category_document(category: str) -> dict | None:
    row = query_one("SELECT * FROM category_documents WHERE category=?", (category,))
    if not row:
        return None
    return {
        "category": category,
        "title": row.get("title") or f"{category}操作手册",
        "content_md": row.get("content_md") or "",
        "video_count": row.get("video_count") or 0,
        "updated_at": row.get("updated_at") or "",
    }


def export_category_docx(category: str) -> Path:
    doc = get_category_document(category)
    if not doc:
        raise RuntimeError("文档还不存在")
    from .archive import export_docx

    out = DOCUMENTS_DIR / "_docx" / category
    if out.exists():
        import shutil

        shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    return export_docx({"report_md": doc["content_md"], "archive_dir": str(out)})
