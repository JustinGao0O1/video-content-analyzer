from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from ..db import get_setting
from ..utils import extract_json_object, fmt_ts, truncate

REQUIREMENTS: dict[str, dict[str, str]] = {
    "summary": {"label": "内容总结", "hint": "一句话概括 + 3–5 句内容概要"},
    "script": {"label": "口播文案", "hint": "按时间顺序整理真实转写，带时间戳"},
    "viewpoints": {"label": "核心观点", "hint": "作者明确表达的观点、判断与结论"},
    "structure": {"label": "内容结构", "hint": "拆解开场钩子、问题、展开、转折、收尾"},
    "selling_points": {"label": "产品卖点", "hint": "产品/服务的卖点、差异化和购买理由"},
    "steps": {"label": "步骤流程", "hint": "教程、操作或方法的具体步骤"},
    "quotes": {"label": "关键金句", "hint": "值得摘录的原话，保留原意"},
    "pain_points": {"label": "用户痛点", "hint": "目标用户的问题、焦虑与未被满足的需求"},
    "topics": {"label": "选题方向", "hint": "可延展的内容选题与切入角度"},
}
DEFAULT_REQUIREMENTS = list(REQUIREMENTS.keys())

STOPWORDS = set(
    "这个 那个 我们 你们 他们 自己 然后 就是 这样 那样 一个 一种 可以 没有 什么 怎么 为什么 因为 所以 但是 如果 其实 真的 非常 特别 一定 需要 觉得 知道 看到 现在 时候 东西 事情 大家 今天 视频 内容 分享 一下 一些 很多 还是 已经 不是 这种 感觉 可能 应该 这些 那些 这么 那么 以及 或者 而且 之后 之前 里面 出来 起来 比较 有点 一点".split()
)
CUE_VIEW = ("我觉得", "我认为", "其实", "关键是", "核心是", "最重要的是", "一定要", "不要", "真相", "本质", "记住", "结论", "建议", "千万别", "必须")
CUE_PAIN = ("难", "痛点", "困扰", "不会", "担心", "害怕", "焦虑", "问题", "麻烦", "踩坑", "失败", "卡住", "不知道", "纠结", "内耗", "踩雷", "缺点")
CUE_SELL = ("卖点", "优势", "效果", "成分", "功效", "价格", "优惠", "性价比", "适合", "解决", "对比", "区别", "配方", "设计", "材质", "品质", "好吃", "好用", "显瘦", "提升")
CUE_STEP = ("第一步", "第二步", "第三步", "首先", "其次", "然后", "接着", "最后", "再", "先", "放入", "加入", "打开", "点击", "选择", "涂抹", "安装", "设置")
CUE_QUOTE = ("记住", "一定", "千万", "不要", "最好的", "真正的", "唯一", "永远", "如果", "因为", "所以", "不是", "而是")
STRUCTURE_CUES = {
    "开场钩子": ("你有没有", "你知道吗", "为什么", "今天", "最近", "很多人", "有没有发现", "先问"),
    "提出问题": ("问题", "痛点", "难", "不会", "焦虑", "困扰", "担心", "误区"),
    "给出方法": ("方法", "步骤", "首先", "第一", "教你", "怎么做", "可以", "建议", "核心"),
    "证明/案例": ("比如", "案例", "数据", "结果", "效果", "我用", "亲测", "对比", "实验"),
    "收尾转化": ("最后", "总结", "记住", "关注", "点赞", "收藏", "评论", "下单", "链接", "行动"),
}


class AnalysisError(RuntimeError):
    pass


def requirements_payload(keys: list[str] | None = None, custom_prompt: str = "") -> list[dict]:
    keys = keys or DEFAULT_REQUIREMENTS
    return [
        {"key": k, "label": REQUIREMENTS[k]["label"], "hint": REQUIREMENTS[k]["hint"]}
        for k in keys
        if k in REQUIREMENTS
    ] + ([{"key": "custom", "label": "自定义要求", "hint": custom_prompt}] if custom_prompt.strip() else [])


def _llm_endpoint() -> tuple[str, str, str]:
    base = str(get_setting("llm_base_url", "https://api.deepseek.com/v1")).rstrip("/")
    key = str(get_setting("llm_api_key", "") or "")
    model = str(get_setting("llm_model", "deepseek-chat") or "deepseek-chat")
    if base.endswith("/chat/completions"):
        url = base
    else:
        url = base + "/chat/completions"
    return url, key, model


def llm_configured() -> bool:
    return bool(get_setting("llm_enabled", True)) and bool(get_setting("llm_api_key", ""))


def test_llm() -> dict:
    url, key, model = _llm_endpoint()
    if not key:
        return {"ok": False, "error": "尚未填写分析模型 API Key"}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "只回复两个字：正常"}],
        "temperature": 0,
        "max_tokens": 16,
    }
    started = time.time()
    try:
        with httpx.Client(timeout=60) as client:
            r = client.post(url, headers={"Authorization": f"Bearer {key}"}, json=payload)
            if r.status_code >= 400:
                return {"ok": False, "status": r.status_code, "error": _api_error(r)}
            data = r.json()
            text = data["choices"][0]["message"]["content"]
            return {
                "ok": True,
                "model": model,
                "latency": round(time.time() - started, 1),
                "reply": str(text)[:80],
            }
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}


def _api_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        message = data.get("error", {}).get("message") if isinstance(data.get("error"), dict) else data.get("message")
        return f"HTTP {resp.status_code}: {message or resp.text[:250]}"
    except Exception:
        return f"HTTP {resp.status_code}: {resp.text[:250]}"


def _context_block(meta: dict, transcript: dict, ocr: list[dict], vision: dict | None) -> str:
    segs = transcript.get("segments") or []
    lines = []
    for seg in segs:
        lines.append(f"[{fmt_ts(seg.get('start', 0))}] {seg.get('text', '')}")
    full = "\n".join(lines) if lines else transcript.get("text", "")
    full = truncate(full, 30000, "\n…（转写过长，已截断尾部；报告基于前 30000 字）")
    ocr_lines = []
    for item in ocr or []:
        if item.get("text"):
            ocr_lines.append(f"[{item.get('file')}] {item.get('text')}")
    ocr_text = truncate("\n".join(ocr_lines), 6000, "\n…（画面文字过长，已截断）")
    comments = meta.get("comments") or []
    comment_lines = []
    for c in comments[:30]:
        if c.get("text"):
            comment_lines.append(
                f"[赞 {c.get('like_count') or 0}] {c.get('author') or '匿名'}：{c.get('text')}"
            )
    parts = [
        "【视频元数据（只作背景，不得当作内容证据）】",
        f"平台：{meta.get('platform_label') or meta.get('platform')}",
        f"标题：{meta.get('title') or '（无）'}",
        f"作者：{meta.get('author') or '（未知）'}",
        f"简介：{truncate(meta.get('description') or '（无）', 1200)}",
        f"时长：{meta.get('duration') or '未知'} 秒",
        "",
        "【真实口播转写（ASR，带时间戳）】",
        full or "（未识别到口播语音）",
        "",
        "【真实画面文字（OCR，来自抽取的关键帧）】",
        ocr_text or "（未识别到画面文字）",
        "",
        "【真实评论区（平台返回的高赞评论；没有则为空，绝不编造）】",
        "\n".join(comment_lines) if comment_lines else f"（未获取到评论区数据：{meta.get('comments_status') or '平台未返回'}）",
    ]
    if vision and vision.get("text"):
        parts += ["", "【视觉模型对真实关键帧的描述】", truncate(vision["text"], 5000)]
    return "\n".join(parts)


def _prompt(meta: dict, transcript: dict, ocr: list[dict], vision: dict | None, keys: list[str], custom_prompt: str) -> str:
    selected = [REQUIREMENTS[k] for k in keys if k in REQUIREMENTS]
    wanted = "\n".join(f"- {r['label']}：{r['hint']}" for r in selected)
    schema = {
        "one_liner": "",
        "summary": "",
        "structure": [{"stage": "", "time": "mm:ss", "content": "", "purpose": ""}],
        "viewpoints": [{"point": "", "evidence": "", "time": "mm:ss"}],
        "key_points": [{"point": "", "evidence": "", "time": "mm:ss"}],
        "key_concepts": [{"term": "", "definition": "", "plain": "", "where": "mm:ss"}],
        "action_steps": [{"step": "", "detail": "", "time": "mm:ss"}],
        "comment_insights": [{"type": "补充|反例|纠错", "content": "", "likes": 0, "author": ""}],
        "comments_status": "",
        "knowledge_tree": "用 ├─ / └─ / │ 缩进字符画出的树状图；根节点是主题，子节点是做法、知识或步骤",
        "category": "外贸|微信小店|投流广告|认知|AI|未分类（六选一）",
        "selling_points": [{"point": "", "evidence": "", "time": "mm:ss"}],
        "steps": [{"step": "", "detail": "", "time": "mm:ss"}],
        "quotes": [{"text": "", "time": "mm:ss"}],
        "pain_points": [{"pain_point": "", "evidence": "", "time": "mm:ss"}],
        "topics": [{"title": "", "angle": "", "evidence": ""}],
        "custom": [{"requirement": "", "answer": "", "evidence": ""}],
        "keywords": [],
        "uncertainties": [],
    }
    # Keep the required output compact; the report only uses these blocks.
    schema.pop("structure", None)
    schema.pop("selling_points", None)
    schema.pop("quotes", None)
    schema.pop("pain_points", None)
    schema.pop("topics", None)
    schema.pop("custom", None)
    return f"""你是一名严谨的短视频内容拆解编辑。你的任务是分析一条软件已经真实下载、转写并抽帧观看过的视频。

铁律：
1. 只能依据下方提供的真实口播转写、画面 OCR 和视觉描述。不得根据标题、账号名或常识补写视频里没有说过的内容。
2. 每条观点/卖点/步骤/痛点都必须尽量给出 evidence（尽量引用转写原句）与 time（mm:ss）。找不到证据就留空，不要编造。
3. 如果某项内容在视频中不存在，返回空数组，并在 uncertainties 里说明。
4. summary 只总结视频真实讲了什么，不写营销套话；one_liner 不超过 35 字。
5. 保留作者原意，不把推测写成事实。不要输出 JSON 以外的任何文字。
6. 无论用户勾选什么，都必须输出以下五块内容（没有真实依据就留空并在 comments_status/uncertainties 说明）：
   ① one_liner：一句话主旨，不超过 35 字，说清这条内容到底在讲什么。
   ② key_points：3–7 条核心要点，每条一句话，按逻辑顺序，不复述废话。
   ③ key_concepts：关键概念数组，每项包含术语、定义、通俗解释、出现位置；只收视频里真正出现的术语。
   ④ action_steps：如果内容是方法论/教程，提炼成可执行步骤；如果不是方法论，返回空数组。
   ⑤ comment_insights：只依据下面提供的真实评论区内容，按“补充/反例/纠错”分类；没有评论就返回空数组，comments_status 写“未获取到评论区数据”，绝不能编造评论。
   ⑥ knowledge_tree：用 ├─ / └─ / │ 字符画出一棵内容树，根节点是视频主题，子节点是该视频讲的做法、知识、内容或步骤；层级按逻辑关系，不要只重复要点。
   ⑦ keywords：5–10 个真正帮助检索的关键词。
7. 转写里可能出现同音错别字（例如“少马”应为“扫码”、“账服”应为“账户”）。请结合上下文改成规范术语；不要改变原意，也不要据此补充视频没说的内容。

用户选择要整理的内容：
{wanted or '- 内容总结'}

自定义要求：
{custom_prompt.strip() or '（无）'}

输出严格 JSON，结构如下（所有键都要有，未要求的数组可为空）：
{json.dumps(schema, ensure_ascii=False, indent=2)}

{_context_block(meta, transcript, ocr, vision)}"""


def analyze(
    meta: dict,
    transcript: dict,
    ocr: list[dict],
    vision: dict | None,
    keys: list[str],
    custom_prompt: str,
    progress=None,
) -> dict:
    mode = str(get_setting("analysis_mode", "auto"))
    configured = llm_configured()
    if progress:
        progress(5, "整理结构化内容")
    if mode != "local" and configured:
        try:
            result = _analyze_llm(meta, transcript, ocr, vision, keys, custom_prompt)
            result["engine"] = "llm"
            result["engine_label"] = f"大模型 · {result.get('model', '')}"
            return result
        except Exception as exc:
            if mode == "llm" and not get_setting("allow_local_fallback", True):
                raise AnalysisError(f"分析模型调用失败：{str(exc)[:350]}") from exc
            fallback = _analyze_local(meta, transcript, ocr, keys, custom_prompt)
            fallback["warning"] = f"分析模型调用失败，已回退到本地原文提取模式。原因：{str(exc)[:240]}"
            fallback["engine"] = "local-fallback"
            fallback["engine_label"] = "本地原文提取（模型失败回退）"
            return fallback
    if not configured and mode == "llm":
        raise AnalysisError("你选择了「仅大模型」模式，但尚未配置分析模型 API Key。请在设置中填写，或切换为自动/本地模式。")
    result = _analyze_local(meta, transcript, ocr, keys, custom_prompt)
    result["engine"] = "local"
    result["engine_label"] = "本地原文提取"
    if not configured:
        result["warning"] = "未配置分析模型，当前为本地原文提取：只做真实转写的归类与摘录，不做生成式归纳。配置 DeepSeek 等模型后可获得更好的观点提炼。"
    return result


def _analyze_llm(meta: dict, transcript: dict, ocr: list[dict], vision: dict | None, keys: list[str], custom_prompt: str) -> dict:
    url, key, model = _llm_endpoint()
    if not key:
        raise AnalysisError("未配置 API Key")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "你是严谨的中文短视频内容分析师，只输出严格 JSON。"},
            {"role": "user", "content": _prompt(meta, transcript, ocr, vision, keys, custom_prompt)},
        ],
        "temperature": float(get_setting("llm_temperature", 0.2) or 0.2),
        "max_tokens": 5000,
        "response_format": {"type": "json_object"},
    }
    timeout = int(get_setting("llm_timeout", 180) or 180)
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, json=payload)
            if resp.status_code >= 400 and "response_format" in payload:
                # Some OpenAI-compatible providers do not implement JSON mode.
                retry = {k: v for k, v in payload.items() if k != "response_format"}
                resp = client.post(url, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, json=retry)
            if resp.status_code >= 400:
                raise AnalysisError(_api_error(resp))
            data = resp.json()
    except httpx.HTTPError as exc:
        raise AnalysisError(f"网络请求失败：{exc}") from exc
    choices = data.get("choices") or []
    if not choices:
        raise AnalysisError("模型返回为空")
    content = choices[0].get("message", {}).get("content") or ""
    parsed = extract_json_object(content)
    if not parsed:
        raise AnalysisError(f"模型未返回可解析 JSON：{str(content)[:200]}")
    return normalize_analysis(parsed, model=model)


def _coerce_list(value: Any, fields: tuple[str, ...]) -> list[dict]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if isinstance(item, str):
            out.append({fields[0]: item})
        elif isinstance(item, dict):
            row = {}
            for field in fields:
                v = item.get(field, "")
                if isinstance(v, list):
                    v = "；".join(str(x) for x in v if x)
                row[field] = str(v).strip() if v is not None else ""
            if any(row.values()):
                out.append(row)
    return out[:12]


def normalize_analysis(data: dict, model: str = "") -> dict:
    result = {
        "one_liner": str(data.get("one_liner") or "").strip()[:80],
        "summary": str(data.get("summary") or "").strip(),
        "content_type": str(data.get("content_type") or "").strip(),
        "target_audience": str(data.get("target_audience") or "").strip(),
        "structure": _coerce_list(data.get("structure"), ("stage", "time", "content", "purpose")),
        "viewpoints": _coerce_list(data.get("viewpoints"), ("point", "evidence", "time")),
        "key_points": _coerce_list(data.get("key_points"), ("point", "evidence", "time")),
        "key_concepts": _coerce_list(data.get("key_concepts"), ("term", "definition", "plain", "where")),
        "action_steps": _coerce_list(data.get("action_steps"), ("step", "detail", "time")),
        "comment_insights": _coerce_list(data.get("comment_insights"), ("type", "content", "likes", "author")),
        "comments_status": str(data.get("comments_status") or "").strip(),
        "knowledge_tree": str(data.get("knowledge_tree") or "").strip(),
        "category": str(data.get("category") or "").strip(),
        "selling_points": _coerce_list(data.get("selling_points"), ("point", "evidence", "time")),
        "steps": _coerce_list(data.get("steps"), ("step", "detail", "time")),
        "quotes": _coerce_list(data.get("quotes"), ("text", "time")),
        "pain_points": _coerce_list(data.get("pain_points"), ("pain_point", "evidence", "time")),
        "topics": _coerce_list(data.get("topics"), ("title", "angle", "evidence")),
        "custom": _coerce_list(data.get("custom"), ("requirement", "answer", "evidence")),
        "keywords": [str(k).strip() for k in (data.get("keywords") or []) if str(k).strip()][:15],
        "uncertainties": [str(k).strip() for k in (data.get("uncertainties") or []) if str(k).strip()][:10],
        "model": model,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if not result["one_liner"] and result["summary"]:
        result["one_liner"] = truncate(result["summary"].split("。")[0], 40)
    return result


def _sentences(transcript: dict) -> list[dict]:
    segments = transcript.get("segments") or []
    out: list[dict] = []
    if segments:
        for seg in segments:
            text = str(seg.get("text") or "").strip()
            start = float(seg.get("start") or 0)
            end = float(seg.get("end") or start)
            parts = [p for p in re.split(r"(?<=[。！？!?；;])", text) if p.strip()]
            if not parts:
                parts = [text]
            span = (end - start) / max(1, len(parts))
            for i, part in enumerate(parts):
                part = part.strip()
                if len(part) >= 2:
                    out.append({"text": part, "time": start + i * span, "end": start + (i + 1) * span})
    else:
        text = str(transcript.get("text") or "").strip()
        parts = [p for p in re.split(r"(?<=[。！？!?；;])", text) if p.strip()]
        for i, part in enumerate(parts):
            out.append({"text": part.strip(), "time": i * 4.0, "end": i * 4.0 + 4})
    # Merge very short fragments.
    merged: list[dict] = []
    for s in out:
        if merged and len(merged[-1]["text"]) < 6:
            merged[-1]["text"] += s["text"]
            merged[-1]["end"] = s["end"]
        else:
            merged.append(s)
    return [s for s in merged if len(re.sub(r"\s", "", s["text"])) >= 2]


def _keywords(text: str, top_k: int = 14) -> list[str]:
    text = text.strip()
    if not text:
        return []
    try:
        import jieba.analyse

        tags = jieba.analyse.extract_tags(text, topK=top_k * 2, withWeight=False)
    except Exception:
        tags = re.findall(r"[\u4e00-\u9fff]{2,6}", text)
    out = []
    for tag in tags:
        tag = str(tag).strip()
        if len(tag) < 2 or tag in STOPWORDS or tag.isdigit():
            continue
        if tag not in out:
            out.append(tag)
        if len(out) >= top_k:
            break
    return out


def _pick(sentences: list[dict], cues: tuple[str, ...], limit: int = 6) -> list[dict]:
    scored = []
    for s in sentences:
        hits = sum(1 for cue in cues if cue in s["text"])
        if hits:
            scored.append((hits, len(s["text"]), s))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    out = []
    seen = set()
    for _, _, s in scored:
        key = s["text"][:18]
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _local_structure(sentences: list[dict], duration: float) -> list[dict]:
    if not sentences:
        return []
    total = max(duration, sentences[-1]["end"], 1)
    buckets = [(0, 0.18, "开场钩子"), (0.18, 0.42, "提出问题/背景"), (0.42, 0.72, "内容展开"), (0.72, 0.88, "证明/案例"), (0.88, 1.01, "收尾")]
    rows = []
    for start_pct, end_pct, fallback_stage in buckets:
        subset = [s for s in sentences if start_pct <= (s["time"] / total) < end_pct]
        if not subset:
            continue
        text = "".join(s["text"] for s in subset[:4])
        stage = fallback_stage
        for candidate, cues in STRUCTURE_CUES.items():
            if any(cue in text for cue in cues):
                stage = candidate
                break
        rows.append(
            {
                "stage": stage,
                "time": fmt_ts(subset[0]["time"]),
                "content": truncate(text, 220),
                "purpose": "按真实转写的时间顺序归类" if stage == fallback_stage else "由原话中的结构提示词识别",
            }
        )
    return rows


def _analyze_local(meta: dict, transcript: dict, ocr: list[dict], keys: list[str], custom_prompt: str) -> dict:
    sentences = _sentences(transcript)
    text = "".join(s["text"] for s in sentences) or str(transcript.get("text") or "")
    ocr_text = " ".join(str(i.get("text") or "") for i in (ocr or []))
    kws = _keywords((text + " ") * 3 + ocr_text + " " + str(meta.get("title") or ""), 14)
    summary_sentences = sentences[:3] if len(sentences) <= 5 else sentences[:2] + _pick(sentences[2:], ("所以", "总之", "最后", "记住", "关键"), 2)
    summary = "".join(s["text"] for s in summary_sentences) if summary_sentences else "视频未识别到足够的口播内容。"
    one_liner = truncate((summary.split("。")[0] or summary or "未识别到有效口播"), 42)
    duration = float(meta.get("duration") or (sentences[-1]["end"] if sentences else 0) or 0)

    structure = _local_structure(sentences, duration) if "structure" in keys else []
    viewpoints = []
    if "viewpoints" in keys:
        for s in _pick(sentences, CUE_VIEW, 6):
            viewpoints.append({"point": s["text"], "evidence": s["text"], "time": fmt_ts(s["time"])})
    selling_points = []
    if "selling_points" in keys:
        for s in _pick(sentences, CUE_SELL, 6):
            selling_points.append({"point": truncate(s["text"], 80), "evidence": s["text"], "time": fmt_ts(s["time"])})
    steps = []
    if "steps" in keys:
        step_sentences = _pick(sentences, CUE_STEP, 8)
        for i, s in enumerate(step_sentences, start=1):
            steps.append({"step": f"第 {i} 步", "detail": s["text"], "time": fmt_ts(s["time"])})
    quotes = []
    if "quotes" in keys:
        candidates = [s for s in sentences if 6 <= len(s["text"]) <= 55 and any(c in s["text"] for c in CUE_QUOTE)]
        if not candidates:
            candidates = sorted([s for s in sentences if 6 <= len(s["text"]) <= 55], key=lambda s: -len(s["text"]))[:5]
        for s in candidates[:5]:
            quotes.append({"text": s["text"], "time": fmt_ts(s["time"])})
    pain_points = []
    if "pain_points" in keys:
        for s in _pick(sentences, CUE_PAIN, 6):
            pain_points.append({"pain_point": truncate(s["text"], 75), "evidence": s["text"], "time": fmt_ts(s["time"])})
    topics = []
    if "topics" in keys:
        for kw in kws[:6]:
            evidence = next((s["text"] for s in sentences if kw in s["text"]), "")
            topics.append({"title": f"围绕「{kw}」展开的选题", "angle": "来自视频中真实出现的高频关键词", "evidence": truncate(evidence, 120)})
    custom = []
    if custom_prompt.strip():
        custom.append(
            {
                "requirement": custom_prompt.strip(),
                "answer": "当前为本地原文提取模式，未调用生成式模型，无法可靠完成这项自定义归纳。请配置分析模型后重新分析。",
                "evidence": "",
            }
        )
    return {
        "one_liner": one_liner,
        "summary": summary,
        "content_type": "口播/知识分享" if sentences else "以画面为主",
        "target_audience": "需结合账号定位判断（本地模式不推测）",
        "structure": structure,
        "viewpoints": viewpoints,
        "key_points": [{"point": v["point"], "evidence": v["evidence"], "time": v["time"]} for v in viewpoints][:7],
        "key_concepts": [],
        "action_steps": steps,
        "comment_insights": [],
        "comments_status": str(meta.get("comments_status") or "本地模式未获取到评论区数据"),
        "knowledge_tree": "\n".join(
            [one_liner] + [f"{'└─' if i == len(viewpoints) else '├─'} {v['point']}" for i, v in enumerate(viewpoints[:7], 1)]
        ),
        "category": "",
        "selling_points": selling_points,
        "steps": steps,
        "quotes": quotes,
        "pain_points": pain_points,
        "topics": topics,
        "custom": custom,
        "keywords": kws,
        "uncertainties": [
            "当前为本地原文提取，仅做原话摘录与时间归类；观点/结构不是生成式归纳。",
            "未识别到的模块留空，未做任何补写。",
        ],
        "model": "",
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def match_keywords(texts: dict[str, str], keywords: list[str], scope: str = "content") -> dict:
    """Search keywords in actual video-derived text. Returns evidence, not a
    bare boolean, so monitoring decisions are auditable."""
    keywords = [k.strip() for k in keywords if k and k.strip()]
    if not keywords:
        return {"matched": False, "keywords": [], "hits": []}
    sources = {"transcript": texts.get("transcript", "") or "", "ocr": texts.get("ocr", "") or ""}
    if scope == "all":
        sources["title"] = texts.get("title", "") or ""
        sources["description"] = texts.get("description", "") or ""
    hits = []
    for kw in keywords:
        found = []
        total = 0
        context = ""
        needle = kw.casefold()
        for source, text in sources.items():
            hay = text.casefold()
            count = hay.count(needle)
            if count:
                total += count
                found.append(source)
                if not context:
                    idx = hay.find(needle)
                    context = text[max(0, idx - 50) : idx + len(kw) + 70].replace("\n", " ")
        if found:
            hits.append({"keyword": kw, "sources": found, "count": total, "context": context.strip()})
    return {"matched": bool(hits), "keywords": [h["keyword"] for h in hits], "hits": hits}


def keyword_summary(hits: list[dict]) -> str:
    if not hits:
        return "未命中"
    return "、".join(f"{h['keyword']}({'/'.join(h['sources'])})" for h in hits)
