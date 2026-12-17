from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from ..config import USER_AGENT
from ..utils import clean_url

URL_RE = re.compile(r"https?://[^\s<>'\"，。；、！!）)】\]}]+", re.I)
XHS_HOSTS = {
    "xiaohongshu.com",
    "www.xiaohongshu.com",
    "xhslink.com",
    "www.xhslink.com",
    "xhslink.cn",
    "www.xhslink.cn",
}
DY_HOSTS = {
    "douyin.com",
    "www.douyin.com",
    "v.douyin.com",
    "iesdouyin.com",
    "www.iesdouyin.com",
    "m.douyin.com",
}
BILI_HOSTS = {"bilibili.com", "www.bilibili.com", "m.bilibili.com", "b23.tv"}
VIDEO_ID_RE = re.compile(r"/(?:explore|discovery/item|note)/([0-9a-fA-F]{16,32})")
DY_VIDEO_RE = re.compile(r"/(?:video|note)/(\d{8,24})")
DY_PROFILE_RE = re.compile(r"/user/([A-Za-z0-9_\-]{8,})")
XHS_PROFILE_RE = re.compile(r"/user/profile/([0-9a-fA-F]{16,32})")
BILI_VIDEO_RE = re.compile(r"/video/(BV[0-9A-Za-z]{10,20})", re.I)


@dataclass
class Detection:
    platform: str = "unknown"  # xiaohongshu | douyin | unknown
    kind: str = "unknown"  # profile | video | unknown
    video_id: str | None = None
    creator_id: str | None = None
    canonical_url: str | None = None
    original_url: str | None = None
    short_link: bool = False
    note: str = ""
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "kind": self.kind,
            "video_id": self.video_id,
            "creator_id": self.creator_id,
            "canonical_url": self.canonical_url,
            "original_url": self.original_url,
            "short_link": self.short_link,
            "note": self.note,
            "warnings": self.warnings,
            "platform_label": platform_label(self.platform),
            "kind_label": {"video": "单条视频", "profile": "创作者主页", "unknown": "未识别"}.get(self.kind, "未识别"),
        }


def platform_label(platform: str) -> str:
    return {"xiaohongshu": "小红书", "douyin": "抖音", "bilibili": "哔哩哔哩"}.get(platform, "未知平台")


def kind_label(kind: str) -> str:
    return {"video": "单条视频", "profile": "创作者主页", "unknown": "未识别"}.get(kind, "未识别")


def extract_first_url(text: str) -> str | None:
    """Accept a URL or a full share caption, returning the first URL."""
    text = (text or "").strip()
    m = URL_RE.search(text)
    if m:
        return clean_url(m.group(0))
    if text.startswith(("www.", "xhslink.", "v.douyin.", "b23.tv")):
        return clean_url("https://" + text)
    return None


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def _is_xhs(host: str) -> bool:
    return any(host == h or host.endswith("." + h) for h in XHS_HOSTS)


def _is_dy(host: str) -> bool:
    return any(host == h or host.endswith("." + h) for h in DY_HOSTS)


def _is_bili(host: str) -> bool:
    return any(host == h or host.endswith("." + h) for h in BILI_HOSTS)


def _looks_short(url: str) -> bool:
    host = _host(url)
    path = urlparse(url).path
    return (
        host in {"xhslink.com", "www.xhslink.com", "xhslink.cn", "www.xhslink.cn", "v.douyin.com", "b23.tv"}
        and len(path) > 2
    ) or (host in {"v.douyin.com", "b23.tv"} and path.strip("/"))


def parse_link(text: str, resolve: bool = True, timeout: float = 18) -> Detection:
    raw = extract_first_url(text)
    if not raw:
        return Detection(note="没有找到有效链接，请粘贴小红书或抖音链接/分享文案。")
    host = _host(raw)
    platform = "xiaohongshu" if _is_xhs(host) else "douyin" if _is_dy(host) else "bilibili" if _is_bili(host) else "unknown"
    if platform == "unknown":
        return Detection(
            platform="unknown",
            kind="unknown",
            original_url=raw,
            note="目前支持小红书、抖音和哔哩哔哩（bilibili.com / b23.tv）。",
        )

    det = Detection(platform=platform, original_url=raw, canonical_url=raw)
    det.short_link = _looks_short(raw)
    if det.short_link and resolve:
        resolved = resolve_short_link(raw, timeout=timeout)
        if resolved:
            det.canonical_url = resolved
            det.warnings.append("已展开短链接")
        else:
            det.note = "短链接展开失败，请复制浏览器打开后的完整链接。"
            det.warnings.append("短链接展开失败，可能需要登录或网络受限")
            return det

    _fill_from_url(det, det.canonical_url or raw)
    if det.kind == "video" and platform == "xiaohongshu":
        det.note = "将下载视频并进行语音转写、画面抽帧/OCR 与结构化分析。"
    elif det.kind == "profile":
        det.note = "将抓取主页下的视频列表，按你的数量限制逐条真实观看和分析。"
    elif det.kind == "video":
        det.note = "将下载视频并进行语音转写、画面抽帧/OCR 与结构化分析。"
    else:
        det.note = "链接已识别平台，但未能判断是主页还是视频；请使用完整链接。"
    return det


def _fill_from_url(det: Detection, url: str) -> None:
    parsed = urlparse(url)
    path = parsed.path or ""
    query = parse_qs(parsed.query)
    platform = det.platform

    if platform == "xiaohongshu":
        if "modal_id" in query and re.fullmatch(r"[0-9a-fA-F]{16,32}", query["modal_id"][0]):
            det.kind = "video"
            det.video_id = query["modal_id"][0]
            det.canonical_url = f"https://www.xiaohongshu.com/explore/{det.video_id}"
            if "xsec_token" in query:
                det.canonical_url += f"?xsec_token={query['xsec_token'][0]}&xsec_source=pc_share"
            return
        m = VIDEO_ID_RE.search(path)
        if m:
            det.kind = "video"
            det.video_id = m.group(1)
            token = (query.get("xsec_token") or [""])[0]
            det.canonical_url = f"https://www.xiaohongshu.com/explore/{det.video_id}"
            if token:
                det.canonical_url += f"?xsec_token={token}&xsec_source=pc_share"
            return
        m = XHS_PROFILE_RE.search(path)
        if m:
            det.kind = "profile"
            det.creator_id = m.group(1)
            det.canonical_url = f"https://www.xiaohongshu.com/user/profile/{det.creator_id}"
            token = (query.get("xsec_token") or [""])[0]
            if token:
                det.canonical_url += f"?xsec_token={token}&xsec_source=pc_share"
            return
        # xhslink can occasionally land on /explore without a clean path.
        m = re.search(r"/([0-9a-fA-F]{20,32})(?:\?|$)", path)
        if m:
            det.kind = "video"
            det.video_id = m.group(1)
            det.canonical_url = f"https://www.xiaohongshu.com/explore/{det.video_id}"
            return

    if platform == "bilibili":
        m = BILI_VIDEO_RE.search(path)
        if m:
            det.kind = "video"
            det.video_id = m.group(1)
            det.canonical_url = f"https://www.bilibili.com/video/{det.video_id}"
            return

    if platform == "douyin":
        if "modal_id" in query and re.fullmatch(r"\d{8,24}", query["modal_id"][0]):
            det.kind = "video"
            det.video_id = query["modal_id"][0]
            det.canonical_url = f"https://www.douyin.com/video/{det.video_id}"
            return
        m = DY_VIDEO_RE.search(path)
        if m:
            det.kind = "video"
            det.video_id = m.group(1)
            det.canonical_url = f"https://www.douyin.com/video/{det.video_id}"
            return
        m = DY_PROFILE_RE.search(path)
        if m:
            det.kind = "profile"
            det.creator_id = m.group(1)
            det.canonical_url = f"https://www.douyin.com/user/{det.creator_id}"
            return
        # iesdouyin share URLs
        m = re.search(r"/share/(?:video|note)/(\d{8,24})", path)
        if m:
            det.kind = "video"
            det.video_id = m.group(1)
            det.canonical_url = f"https://www.douyin.com/video/{det.video_id}"


def resolve_short_link(url: str, timeout: float = 18) -> str | None:
    """Expand a share short link without a browser, following redirects and
    common JS/meta refreshes."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    try:
        from .cookies import cookie_header

        platform = "xiaohongshu" if _is_xhs(_host(url)) else "douyin" if _is_dy(_host(url)) else None
        if platform:
            cookie = cookie_header(platform)
            if cookie:
                headers["Cookie"] = cookie
    except Exception:
        pass
    current = url
    try:
        with httpx.Client(headers=headers, follow_redirects=True, timeout=timeout) as client:
            resp = client.get(current)
            final = str(resp.url)
            if final != url and not _looks_short(final):
                return final
            body = resp.text[:300000]
            patterns = [
                r'window\.location(?:\.href)?\s*=\s*["\']([^"\']+)',
                r'location\.replace\(["\']([^"\']+)',
                r'<meta[^>]+http-equiv=["\']refresh["\'][^>]+url=([^"\'>]+)',
                r'"url"\s*:\s*"(https?://[^"]+)"',
            ]
            for pattern in patterns:
                m = re.search(pattern, body, re.I)
                if m:
                    candidate = m.group(1).replace("\\u002F", "/").replace("\\/", "/")
                    if candidate.startswith("http"):
                        return candidate
            return final if not _looks_short(final) else None
    except Exception:
        return None
