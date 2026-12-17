from __future__ import annotations

import json
from typing import Any

from ..db import execute, now_iso, query_all

CATEGORIES = ["外贸", "微信小店", "投流广告", "认知", "AI"]
UNCATEGORIZED = "未分类"
CATEGORY_OPTIONS = CATEGORIES + [UNCATEGORIZED]

# Order matters when scores tie: specific business categories win over the
# broader "认知" bucket.
_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "微信小店",
        (
            "微信小店", "视频号小店", "微信电商", "微信小店的", "小店保证金",
            "小店类目", "视频号", "微信支付", "微信小店注册", "小店开通",
        ),
    ),
    (
        "外贸",
        (
            "外贸", "跨境", "跨境电商", "出口", "海外市场", "亚马逊", "独立站",
            "国际站", "阿里国际", "海关", "货代", "询盘", "展会", "外贸客户",
            "tiktok shop", "shopify", "速卖通", "temu", "出口退税",
        ),
    ),
    (
        "投流广告",
        (
            "投流", "投放", "千川", "巨量", "聚光", "广告", "信息流", "出价",
            "出价策略", "转化成本", "roi", "素材", "计划", "消耗", "曝光",
            "点击率", "获客成本", "广告账户", "定向", "跑量",
        ),
    ),
    (
        "AI",
        (
            "ai", "人工智能", "大模型", "deepseek", "chatgpt", "豆包", "智能体",
            "agent", "提示词", "生成式", "机器学习", "算法", "claude", "midjourney",
            "文生图", "文生视频", "知识库",
        ),
    ),
    (
        "认知",
        (
            "认知", "思维", "底层逻辑", "人性", "成长", "商业认知", "反思",
            "本质", "价值", "选择", "方法论", "规律", "觉醒", "格局", "长期主义",
            "大道至简", "考公", "考编", "自律", "拖延", "学习", "直播：",
        ),
    ),
]


def _count(text: str, needle: str) -> int:
    return text.count(needle.casefold()) if needle else 0


def infer_category(
    title: str = "",
    transcript: str = "",
    ocr_text: str = "",
    keywords: list[str] | None = None,
) -> str:
    title_l = (title or "").casefold()
    body = f"{transcript or ''}\n{ocr_text or ''}".casefold()
    kw_text = " ".join(keywords or []).casefold()
    best = UNCATEGORIZED
    best_score = 0
    for category, terms in _RULES:
        score = 0
        for term in terms:
            score += _count(title_l, term) * 3
            score += _count(body, term)
            score += _count(kw_text, term) * 2
        if score > best_score:
            best, best_score = category, score
    return best if best_score > 0 else UNCATEGORIZED


def backfill_categories(limit: int = 5000) -> int:
    """Classify videos created before the category feature existed."""
    rows = query_all(
        """SELECT id, title, transcript, ocr_json, keyword_hits_json
           FROM videos
           WHERE category IS NULL OR category=''
           ORDER BY created_at DESC LIMIT ?""",
        (limit,),
    )
    updated = 0
    for row in rows:
        ocr = ""
        try:
            ocr = " ".join(str(x.get("text") or "") for x in (json.loads(row.get("ocr_json") or "[]") or []))
        except Exception:
            pass
        category = infer_category(
            row.get("title") or "",
            row.get("transcript") or "",
            ocr,
            [],
        )
        execute("UPDATE videos SET category=?, updated_at=? WHERE id=?", (category, now_iso(), row["id"]))
        updated += 1
    return updated
