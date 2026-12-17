from __future__ import annotations


def _safe(value) -> str:
    return str(value or "").replace("|", "\\|").strip()


def _tree_text(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        lines: list[str] = []
        for item in value:
            if isinstance(item, str):
                lines.append(f"- {item}")
            elif isinstance(item, dict):
                label = item.get("label") or item.get("title") or item.get("point") or ""
                children = item.get("children") or []
                lines.append(f"- {label}")
                for child in children:
                    if isinstance(child, str):
                        lines.append(f"  - {child}")
                    elif isinstance(child, dict):
                        lines.append(f"  - {child.get('label') or child.get('title') or child.get('point') or ''}")
        return "\n".join(lines)
    return ""


def build_markdown(payload: dict) -> str:
    """The report is intentionally limited to the requested five blocks,
    one tree diagram and keywords. Metadata, transcripts and OCR stay in the
    evidence tab / JSON export and must not clutter the report."""
    meta = payload.get("meta") or {}
    analysis = payload.get("analysis") or {}
    comments = payload.get("comments") or {}
    lines: list[str] = []
    title = meta.get("title") or "视频内容"
    lines += [f"# {title}", ""]

    one_line = analysis.get("one_liner") or analysis.get("summary") or "未生成一句话主旨。"
    lines += ["## 一句话主旨", "", str(one_line).strip(), ""]

    key_points = analysis.get("key_points") or analysis.get("viewpoints") or []
    lines += ["## 核心要点", ""]
    if key_points:
        for i, row in enumerate(key_points[:7], 1):
            if isinstance(row, str):
                text = row
            else:
                text = row.get("point") or row.get("content") or ""
            if text:
                lines.append(f"{i}. {text}")
        lines.append("")
    else:
        lines += ["未提取到核心要点。", ""]

    concepts = analysis.get("key_concepts") or []
    lines += ["## 关键概念", ""]
    if concepts:
        lines += ["| 术语 | 定义 | 通俗解释 | 出现位置 |", "| --- | --- | --- | --- |"]
        for row in concepts:
            lines.append(
                f"| {_safe(row.get('term'))} | {_safe(row.get('definition'))} | "
                f"{_safe(row.get('plain'))} | {_safe(row.get('where'))} |"
            )
        lines.append("")
    else:
        lines += ["无。", ""]

    action_steps = analysis.get("action_steps") or analysis.get("steps") or []
    lines += ["## 可操作建议/步骤", ""]
    if action_steps:
        for i, row in enumerate(action_steps, 1):
            step = row.get("step") or f"第 {i} 步"
            detail = row.get("detail") or ""
            lines.append(f"{i}. {step}" + (f"：{detail}" if detail and detail != step else ""))
        lines.append("")
    else:
        lines += ["无", ""]

    insights = analysis.get("comment_insights") or []
    lines += ["## 评论区补充与纠错", ""]
    if insights:
        for row in insights:
            kind = row.get("type") or "补充"
            content = row.get("content") or ""
            if content:
                lines.append(f"- **{kind}**：{content}")
        lines.append("")
    else:
        status = analysis.get("comments_status") or comments.get("status") or "未获取到评论区数据"
        lines += [status if status.startswith("未获取") else f"未获取到评论区补充或纠错。{status}", ""]

    tree = _tree_text(analysis.get("knowledge_tree"))
    lines += ["## 内容树状图", ""]
    if tree:
        lines += ["```text", tree, "```", ""]
    else:
        lines += ["未生成树状图。", ""]

    keywords = analysis.get("keywords") or []
    if isinstance(keywords, str):
        keywords = [k.strip() for k in keywords.replace("，", ",").split(",") if k.strip()]
    lines += ["## 关键字", ""]
    if keywords:
        lines += ["、".join(str(k) for k in keywords if str(k).strip()), ""]
    else:
        lines += ["无", ""]
    return "\n".join(lines)


def build_report_json(payload: dict) -> dict:
    return {
        "schema": "guanxi.report.v1",
        "video": payload.get("meta") or {},
        "creator": payload.get("creator") or {},
        "analysis": payload.get("analysis") or {},
        "requirements": payload.get("requirements") or [],
        "comments": payload.get("comments") or {},
        "transcript": payload.get("transcript") or {},
        "ocr": payload.get("ocr") or [],
        "frames": [
            {k: v for k, v in f.items() if k != "path"} for f in (payload.get("frames") or [])
        ],
        "watch_evidence": payload.get("watch_evidence") or {},
        "keyword_hits": payload.get("keyword_hits") or [],
        "analyzed_at": payload.get("analyzed_at"),
    }
