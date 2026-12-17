from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from ..config import FFMPEG, MEDIA_DIR, USER_AGENT
from ..utils import safe_component
from .browser import BrowserSession, _extract_initial_state
from .cookies import cookiefile, cookie_header, load_cookies
from .links import parse_link, platform_label


@dataclass
class VideoRef:
    platform: str
    video_id: str
    url: str
    title: str = ""
    author: str = ""
    author_id: str = ""
    published_at: str | None = None
    duration: float | None = None
    cover: str | None = None
    direct_url: str | None = None
    image_urls: list[str] = field(default_factory=list)
    kind: str = "video"
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class VideoMeta:
    platform: str
    video_id: str
    canonical_url: str
    title: str = ""
    description: str = ""
    author: str = ""
    author_id: str = ""
    published_at: str | None = None
    duration: float | None = None
    cover: str | None = None
    direct_url: str | None = None
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _ts_to_iso(value: Any) -> str | None:
    try:
        ts = float(value)
        if ts > 10_000_000_000:
            ts /= 1000
        if ts <= 0:
            return None
        return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
    except Exception:
        return None


def _first_url(value: Any) -> str | None:
    if isinstance(value, str) and value.startswith("http"):
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.startswith("http"):
                return item
            if isinstance(item, dict):
                url = item.get("url") or item.get("url_list") or item.get("masterUrl")
                found = _first_url(url)
                if found:
                    return found
    if isinstance(value, dict):
        for key in ("url_list", "url", "masterUrl", "master_url", "src", "play_addr", "cover"):
            if key in value:
                found = _first_url(value[key])
                if found:
                    return found
    return None


def _walk_dicts(obj: Any, depth: int = 0) -> Iterable[dict]:
    if depth > 10:
        return
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _walk_dicts(value, depth + 1)
    elif isinstance(obj, list):
        for item in obj[:200]:
            yield from _walk_dicts(item, depth + 1)


def _xhs_token_from_url(url: str) -> str | None:
    m = re.search(r"[?&]xsec_token=([^&]+)", url)
    return m.group(1) if m else None


def _canonical_note_url(platform: str, video_id: str, token: str | None = None) -> str:
    if platform == "xiaohongshu":
        base = f"https://www.xiaohongshu.com/explore/{video_id}"
        if token:
            base += f"?xsec_token={token}&xsec_source=pc_share"
        return base
    return f"https://www.douyin.com/video/{video_id}"


def _clean_creator_name(value: str, platform: str) -> str:
    value = (value or "").strip()
    for suffix in (
        " - 小红书",
        " - 抖音",
        "的小红书主页",
        "的抖音主页",
        "的主页 - 抖音",
        "的主页",
        "小红书",
        "抖音",
    ):
        value = value.replace(suffix, "")
    return value.strip(" -·|").rstrip("的")


def crawl_profile(
    platform: str,
    profile_url: str,
    limit: int = 10,
    progress: Callable[[int, str], None] | None = None,
    strict_author: bool = False,
) -> dict:
    """Open a creator profile in a real browser and collect video references.

    Uses both rendered DOM links and intercepted platform JSON. The caller gets
    an explicit error when login, captcha, or network risk blocks the profile.
    """
    refs: list[VideoRef] = []
    creator: dict[str, Any] = {"name": "", "creator_id": "", "avatar": "", "platform": platform}
    if progress:
        progress(5, f"打开{platform_label(platform)}创作者主页")
    with BrowserSession(platform) as session:
        nav = session.goto(profile_url, wait_ms=3800, timeout=70000)
        if not nav.get("ok"):
            return {"ok": False, "error": f"主页打开失败：{nav.get('error')}", "videos": [], "creator": creator}
        if nav.get("blocked"):
            return {
                "ok": False,
                "error": nav["blocked"],
                "videos": [],
                "creator": creator,
                "blocked": True,
            }
        body = nav.get("body") or ""
        if "登录" in body and nav.get("login_required"):
            return {
                "ok": False,
                "error": "主页要求登录。请先在「设置 → 平台登录」完成扫码登录。",
                "videos": [],
                "creator": creator,
                "login_required": True,
            }
        creator.update(_creator_from_page(session, platform))
        if progress:
            progress(12, "读取主页作品列表")

        # Let lazy-loaded feed requests happen, then parse all captured JSON.
        rounds = 30 if strict_author and limit > 50 else (10 if limit > 6 else 6)
        for i in range(rounds):
            session.scroll_feed(1, pause=1.0)
            if progress:
                progress(min(60, 15 + int((i + 1) / rounds * 40)), f"加载作品 {i + 1}/{rounds}")
            if len(refs) >= limit + 4:
                break
        refs = _refs_from_responses(platform, session.responses, creator)
        if strict_author and creator.get("creator_id"):
            cid = creator["creator_id"]
            refs = [r for r in refs if r.author_id == cid]
        else:
            dom_refs = _refs_from_dom(session, platform, creator)
            refs = _merge_refs(refs + dom_refs)
        if not refs:
            # Sometimes the profile is a single "note" URL that redirected.
            html = session.html()
            m = re.search(r'"(?:note_id|noteId)"\s*:\s*"([0-9a-f]{20,32})"', html)
            if m:
                refs = [
                    VideoRef(
                        platform=platform,
                        video_id=m.group(1),
                        url=_canonical_note_url(platform, m.group(1)),
                        title=creator.get("name", ""),
                        author=creator.get("name", ""),
                        author_id=creator.get("creator_id", ""),
                    )
                ]
        refs = [r for r in refs if r.kind == "video"][: max(1, limit)]
        if progress:
            progress(100, f"找到 {len(refs)} 条视频")
        if not refs:
            return {
                "ok": False,
                "error": "主页没有解析到视频。可能全部为图文笔记、主页需要登录，或平台触发了验证。",
                "videos": [],
                "creator": creator,
                "body_excerpt": body[:300],
            }
        return {"ok": True, "videos": [r.to_dict() for r in refs], "creator": creator}


def crawl_saved_page(platform: str, page_url: str, limit: int = 60) -> dict:
    """Read the logged-in user's 喜欢/收藏 page and collect visible videos.

    The page URL is supplied by the user because both platforms keep changing
    their private profile/tab routes. The browser uses the existing platform
    cookies, so it is the same logged-in account.
    """
    if platform not in {"xiaohongshu", "douyin"}:
        return {"ok": False, "error": "暂不支持该平台", "videos": []}
    creator: dict[str, Any] = {"name": "我的收藏", "creator_id": "", "platform": platform}
    try:
        with BrowserSession(platform) as session:
            nav = session.goto(page_url, wait_ms=4500, timeout=70000)
            if not nav.get("ok"):
                return {"ok": False, "error": f"页面打开失败：{nav.get('error')}", "videos": []}
            if nav.get("blocked"):
                return {"ok": False, "error": nav["blocked"], "videos": [], "blocked": True}
            rounds = min(80, max(8, limit // 15))
            accumulated = {}
            for _ in range(rounds):
                session.scroll_containers(rounds=1, pause=0.65)
                for ref in _refs_from_dom(session, platform, creator):
                    accumulated[ref.video_id] = ref
                if len(accumulated) >= limit:
                    break
            refs = _refs_from_responses(platform, session.responses, creator)
            refs = _merge_refs(refs + list(accumulated.values()))
            refs = [r for r in refs if r.kind == "video"][: max(1, limit)]
            if not refs:
                return {
                    "ok": False,
                    "error": "页面上没有识别到视频。请确认已登录，且当前页面是“喜欢/收藏”列表。",
                    "videos": [],
                }
            return {"ok": True, "videos": [r.to_dict() for r in refs], "count": len(refs)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:250], "videos": []}


def _creator_from_page(session: BrowserSession, platform: str) -> dict:
    info = {"name": "", "creator_id": "", "avatar": ""}
    title = ""
    try:
        title = session.page.title()
    except Exception:
        pass
    info["name"] = _clean_creator_name(title, platform)
    try:
        og_title = session.page.locator('meta[property="og:title"]').first.get_attribute("content", timeout=2000)
        if og_title:
            info["name"] = _clean_creator_name(og_title, platform)
    except Exception:
        pass
    try:
        avatar = session.page.locator('meta[property="og:image"]').first.get_attribute("content", timeout=2000)
        if avatar:
            info["avatar"] = avatar
    except Exception:
        pass
    # Platform JSON carries the real profile avatar; og:image is often a cover.
    if not info["avatar"]:
        for resp in session.responses:
            for d in _walk_dicts(resp.get("data")):
                for key in ("avatar_larger", "avatar_medium", "avatar_thumb", "avatar"):
                    if key in d:
                        found = _first_url(d[key])
                        if found:
                            info["avatar"] = found
                            break
                if info["avatar"]:
                    break
            if info["avatar"]:
                break
    if not info["avatar"]:
        html = session.html()
        m = re.search(
            r'"avatar(?:_larger|_medium|_thumb)?"\s*:\s*\{[^{}]*?"url_list"\s*:\s*\[\s*"([^"]+)"',
            html,
        )
        if m:
            info["avatar"] = m.group(1).replace("\\/", "/")
    m = re.search(r"/user/(?:profile/)?([A-Za-z0-9_\-]{16,})", session.page_url())
    if m:
        info["creator_id"] = m.group(1)
    return info


def _refs_from_responses(platform: str, responses: list[dict], creator: dict) -> list[VideoRef]:
    found: list[VideoRef] = []
    for resp in responses:
        data = resp.get("data")
        if platform == "xiaohongshu":
            found.extend(_xhs_refs_from_data(data, creator))
        else:
            found.extend(_dy_refs_from_data(data, creator))
    return _merge_refs(found)


def _xhs_refs_from_data(data: Any, creator: dict) -> list[VideoRef]:
    out: list[VideoRef] = []
    seen = set()
    for d in _walk_dicts(data):
        note_id = d.get("note_id") or d.get("noteId") or d.get("id")
        if not isinstance(note_id, str) or not re.fullmatch(r"[0-9a-fA-F]{20,32}", note_id):
            continue
        if note_id in seen:
            continue
        card = d.get("note_card") or d.get("noteCard") or d
        note_type = str(
            d.get("type") or d.get("note_type") or d.get("noteType")
            or card.get("type") or card.get("note_type") or ""
        ).lower()
        if note_type in {"normal", "image", "video"}:
            is_video = note_type == "video"
        else:
            # XHS API may omit the type; only treat explicit video fields as video.
            is_video = bool(d.get("video") or d.get("video_url") or d.get("videoUrl") or card.get("video"))
            if not is_video:
                continue
        title = (
            d.get("display_title")
            or d.get("displayTitle")
            or d.get("title")
            or card.get("display_title")
            or card.get("title")
            or ""
        )
        cover = _first_url(d.get("cover") or card.get("cover") or d.get("image"))
        token = d.get("xsec_token") or d.get("xsecToken") or d.get("xsec_source_token") or card.get("xsec_token")
        user = d.get("user") or card.get("user") or {}
        author = user.get("nickname") or creator.get("name", "")
        author_id = user.get("user_id") or user.get("userId") or creator.get("creator_id", "")
        published = _ts_to_iso(d.get("time") or d.get("publish_time") or d.get("publishTime"))
        if not is_video:
            continue
        seen.add(note_id)
        out.append(
            VideoRef(
                platform="xiaohongshu",
                video_id=note_id,
                url=_canonical_note_url("xiaohongshu", note_id, token),
                title=str(title),
                author=author,
                author_id=author_id,
                published_at=published,
                duration=_float_or_none(d.get("duration")),
                cover=cover,
                kind="video",
            )
        )
    return out


def _dy_refs_from_data(data: Any, creator: dict) -> list[VideoRef]:
    out: list[VideoRef] = []
    seen = set()
    for d in _walk_dicts(data):
        aweme_id = d.get("aweme_id") or d.get("awemeId")
        if not isinstance(aweme_id, str) or not re.fullmatch(r"\d{8,24}", aweme_id):
            continue
        if aweme_id in seen:
            continue
        video = d.get("video") or {}
        author = d.get("author") or {}
        play = video.get("play_addr") or video.get("playAddr") or {}
        cover = video.get("cover") or video.get("origin_cover") or {}
        duration = _float_or_none(video.get("duration") or d.get("duration"))
        if duration and duration > 1000:
            duration = duration / 1000
        cover_url = _first_url(cover)
        direct = _first_url(play)
        images = []
        for im in (d.get("images") or d.get("image_post_info", {}).get("images") or []):
            u = _first_url(im)
            if u and u not in images:
                images.append(u)
        title = d.get("desc") or d.get("title") or ""
        if not title and not direct and not images:
            continue
        seen.add(aweme_id)
        out.append(
            VideoRef(
                platform="douyin",
                video_id=aweme_id,
                url=f"https://www.douyin.com/video/{aweme_id}",
                title=str(title),
                author=author.get("nickname") or creator.get("name", ""),
                author_id=author.get("sec_uid") or creator.get("creator_id", ""),
                published_at=_ts_to_iso(d.get("create_time") or d.get("createTime")),
                duration=duration,
                cover=cover_url or (images[0] if images else None),
                direct_url=direct,
                image_urls=images,
                kind="image" if images and not duration else "video",
            )
        )
    return out


def _refs_from_dom(session: BrowserSession, platform: str, creator: dict) -> list[VideoRef]:
    script = (
        "() => Array.from(document.querySelectorAll('a[href]')).map(a => ({href:a.href,"
        "text:(a.innerText||a.getAttribute('title')||'').trim(),"
        "img:(a.querySelector('img')?.src||'')})).filter(x => "
        + ("/\\/explore\\/|\\/discovery\\/item\\//" if platform == "xiaohongshu" else "/\\/video\\//")
        + ".test(x.href))"
    )
    rows = session.evaluate(script, []) or []
    out: list[VideoRef] = []
    seen = set()
    for row in rows[:120]:
        href = row.get("href") or ""
        if platform == "xiaohongshu":
            m = re.search(r"/(?:explore|discovery/item)/([0-9a-fA-F]{20,32})", href)
        else:
            m = re.search(r"/video/(\d{8,24})", href)
        if not m:
            continue
        vid = m.group(1)
        if vid in seen:
            continue
        seen.add(vid)
        token = _xhs_token_from_url(href) if platform == "xiaohongshu" else None
        out.append(
            VideoRef(
                platform=platform,
                video_id=vid,
                url=_canonical_note_url(platform, vid, token),
                title=(row.get("text") or "").strip()[:200],
                author=creator.get("name", ""),
                author_id=creator.get("creator_id", ""),
                cover=row.get("img") or None,
                kind="video",
            )
        )
    return out


def _merge_refs(refs: list[VideoRef]) -> list[VideoRef]:
    merged: dict[str, VideoRef] = {}
    for ref in refs:
        if not ref.video_id:
            continue
        old = merged.get(ref.video_id)
        if not old:
            merged[ref.video_id] = ref
            continue
        if not old.title and ref.title:
            old.title = ref.title
        if not old.cover and ref.cover:
            old.cover = ref.cover
        if not old.published_at and ref.published_at:
            old.published_at = ref.published_at
        if not old.direct_url and ref.direct_url:
            old.direct_url = ref.direct_url
        if not old.author and ref.author:
            old.author = ref.author
    return list(merged.values())


def _float_or_none(value: Any) -> float | None:
    try:
        return round(float(value), 2)
    except Exception:
        return None


def _browser_video_snapshot(platform: str, url: str) -> dict:
    with BrowserSession(platform) as session:
        nav = session.goto(url, wait_ms=5500)
        if not nav.get("ok"):
            return {"ok": False, "error": nav.get("error")}
        if nav.get("blocked"):
            return {"ok": False, "error": nav["blocked"], "blocked": True}
        state = _extract_initial_state(session)
        title = ""
        desc = ""
        author = ""
        cover = ""
        video_id = ""
        direct = None
        duration = None
        published = None
        image_urls: list[str] = []
        if platform == "xiaohongshu" and isinstance(state, dict):
            note_map = (((state.get("note") or {}).get("noteDetailMap")) or {})
            for _, item in note_map.items():
                note = (item or {}).get("note") or {}
                if note:
                    video_id = note.get("noteId") or note.get("note_id") or video_id
                    title = note.get("title") or title
                    desc = note.get("desc") or desc
                    author = ((note.get("user") or {}).get("nickname")) or author
                    image_urls = [u for u in (_first_url(im) for im in (note.get("imageList") or [])) if u]
                    cover = image_urls[0] if image_urls else cover
                    published = _ts_to_iso(note.get("time"))
                    v = note.get("video") or {}
                    media = v.get("media") or {}
                    stream = media.get("stream") or {}
                    urls = []
                    for codec in ("h264", "h265", "av1"):
                        for fmt in stream.get(codec) or []:
                            for u in fmt.get("masterUrl") or []:
                                urls.append(u)
                            for u in fmt.get("backupUrls") or []:
                                urls.append(u)
                    if urls:
                        direct = urls[0]
                    ca = v.get("capa") or {}
                    duration = _float_or_none(ca.get("duration"))
                    break
        elif platform == "douyin":
            # Capture the video element and any MP4 URLs from network responses.
            media = session.media_urls()
            direct = media[0] if media else None
            for resp in session.responses:
                refs = _dy_refs_from_data(resp.get("data"), {"name": author})
                if refs:
                    ref = refs[0]
                    video_id = ref.video_id
                    title = ref.title
                    author = ref.author
                    cover = ref.cover or cover
                    direct = ref.direct_url or direct
                    image_urls = ref.image_urls
                    if image_urls and not ref.duration:
                        direct = None
                    published = ref.published_at
                    duration = ref.duration
                    break
        if not video_id:
            m = re.search(r"/(?:video|explore|note)/([A-Za-z0-9]{8,32})", session.page_url())
            if m:
                video_id = m.group(1)
        og_title = ""
        try:
            og_title = session.page.locator('meta[property="og:title"]').first.get_attribute("content", timeout=1500) or ""
        except Exception:
            pass
        if not title:
            title = og_title
        return {
            "ok": True,
            "url": session.page_url(),
            "id": video_id,
            "title": title,
            "description": desc,
            "author": author,
            "cover": cover,
            "direct_url": direct,
            "duration": duration,
            "published_at": published,
            "image_urls": image_urls,
            "media_urls": session.media_urls(),
            "body_excerpt": session.body_text(1200),
        }


def fetch_comments(platform: str, url: str, limit: int = 15) -> dict:
    """Best-effort real comments. Never invent comments when the platform API
    does not expose them; the caller/report must show the honest status."""
    if platform not in {"xiaohongshu", "douyin"}:
        return {"status": "不支持该平台", "items": []}
    try:
        import yt_dlp

        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "getcomments": True,
            "socket_timeout": 30,
            "retries": 1,
        }
        cf = cookiefile(platform)
        if cf:
            opts["cookiefile"] = cf
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
        raw = info.get("comments") or []
        items = []
        for c in raw:
            if not isinstance(c, dict):
                continue
            text = str(c.get("text") or "").strip()
            if not text:
                continue
            items.append(
                {
                    "text": text[:500],
                    "author": str(c.get("author") or c.get("author_id") or "匿名")[:80],
                    "like_count": int(c.get("like_count") or 0),
                    "parent": str(c.get("parent") or "")[:80],
                }
            )
        items.sort(key=lambda c: -c["like_count"])
        items = items[:limit]
        return {"status": "ok" if items else "empty", "items": items, "count": len(items)}
    except Exception as exc:
        return {"status": f"平台接口未返回评论：{str(exc)[:180]}", "items": [], "count": 0}


def fetch_metadata(platform: str, url: str, progress: Callable[[int, str], None] | None = None) -> dict:
    """Read platform metadata and, when possible, a direct media URL."""
    if progress:
        progress(4, "读取视频信息")
    detection = parse_link(url, resolve=False)
    video_id = detection.video_id or ""
    errors: list[str] = []
    data: dict[str, Any] | None = None
    if platform in {"xiaohongshu", "douyin", "bilibili"}:
        try:
            import yt_dlp

            opts = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "noplaylist": True,
                "socket_timeout": 25,
                "retries": 2,
            }
            cf = cookiefile(platform)
            if cf:
                opts["cookiefile"] = cf
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
            if info:
                data = {
                    "id": str(info.get("id") or video_id),
                    "title": info.get("title") or info.get("description") or "",
                    "description": info.get("description") or "",
                    "author": info.get("uploader") or info.get("channel") or "",
                    "author_id": info.get("uploader_id") or info.get("channel_id") or "",
                    "duration": _float_or_none(info.get("duration")),
                    "cover": info.get("thumbnail") or "",
                    "published_at": _ts_to_iso(info.get("timestamp"))
                    or (info.get("upload_date") and _date_to_iso(info.get("upload_date"))),
                    "direct_url": info.get("url"),
                    "webpage_url": info.get("webpage_url") or url,
                    "view_count": info.get("view_count"),
                    "like_count": info.get("like_count"),
                    "comment_count": info.get("comment_count"),
                }
        except Exception as exc:
            errors.append(f"yt-dlp: {str(exc)[:200]}")

    # A successful yt-dlp extraction with a playable URL is enough. Opening a
    # browser for every video is slow and needlessly increases risk-control
    # exposure; the browser is a fallback for blocked/missing formats.
    need_browser = not (data and data.get("direct_url") and (data.get("title") or data.get("description"))) or (
        platform == "douyin" and not (data or {}).get("duration")
    )
    if need_browser:
        snapshot = _browser_video_snapshot(platform, url)
        if snapshot.get("ok"):
            if not data:
                data = {
                    "id": snapshot.get("id") or video_id,
                    "title": snapshot.get("title") or "",
                    "description": snapshot.get("description") or "",
                    "author": snapshot.get("author") or "",
                    "author_id": "",
                    "duration": snapshot.get("duration"),
                    "cover": snapshot.get("cover") or "",
                    "published_at": snapshot.get("published_at"),
                    "direct_url": snapshot.get("direct_url"),
                    "image_urls": snapshot.get("image_urls") or [],
                    "webpage_url": snapshot.get("url") or url,
                }
            else:
                data.setdefault("direct_url", snapshot.get("direct_url"))
                data["image_urls"] = snapshot.get("image_urls") or data.get("image_urls") or []
                data["browser_media_urls"] = snapshot.get("media_urls") or []
                data["body_excerpt"] = snapshot.get("body_excerpt") or ""
                if not data.get("title"):
                    data["title"] = snapshot.get("title") or ""
        elif snapshot.get("blocked"):
            errors.append(snapshot.get("error") or "页面被平台安全验证拦截")
        else:
            errors.append(f"browser: {snapshot.get('error')}")

    if not data:
        hint = "；".join(errors)
        if not load_cookies(platform):
            hint = "尚未配置平台 Cookie/登录；" + hint
        return {
            "ok": False,
            "error": f"无法读取视频信息：{hint[:500]}",
            "errors": errors,
            "video_id": video_id,
        }
    if not data.get("id"):
        data["id"] = video_id
    if not data.get("webpage_url"):
        data["webpage_url"] = url
    data.update(
        {
            "ok": True,
            "platform": platform,
            "video_id": str(data.get("id")),
            "canonical_url": url,
            "errors": errors,
            "direct_url": data.get("direct_url") or (data.get("browser_media_urls") or [None])[0],
        }
    )
    return data


def _date_to_iso(value: str) -> str | None:
    try:
        return datetime.strptime(str(value), "%Y%m%d").astimezone().isoformat(timespec="seconds")
    except Exception:
        return None


def download_video(
    platform: str,
    url: str,
    video_id: str,
    direct_url: str | None = None,
    progress: Callable[[int, str], None] | None = None,
) -> dict:
    """Download the real media file. Returns a path only after validating that
    the result is a non-trivial media file, never an HTML error page."""
    folder = MEDIA_DIR / platform / safe_component(video_id, "video", 40)
    folder.mkdir(parents=True, exist_ok=True)
    # Reuse an existing complete download.
    for existing in folder.glob("source.*"):
        if existing.stat().st_size > 30_000 and existing.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".m4a"}:
            return {
                "ok": True,
                "path": str(existing),
                "size": existing.stat().st_size,
                "method": "cached",
            }
    errors: list[str] = []
    cf = cookiefile(platform)
    referer = (
        "https://www.xiaohongshu.com/" if platform == "xiaohongshu"
        else "https://www.bilibili.com/" if platform == "bilibili"
        else "https://www.douyin.com/"
    )
    if progress:
        progress(6, "准备下载视频")

    try:
        import yt_dlp

        def hook(d):
            if not progress:
                return
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                pct = int(done / total * 100) if total else 0
                speed = d.get("speed") or 0
                progress(
                    8 + min(62, pct * 0.62),
                    f"下载视频 {pct}% · {float(speed) / 1024 / 1024:.1f} MB/s" if speed else f"下载视频 {pct}%",
                )
            elif d.get("status") == "finished":
                progress(72, "视频下载完成，准备解析")

        opts = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "outtmpl": str(folder / "source.%(ext)s"),
            "format": "bv*+ba/b",
            "merge_output_format": "mp4",
            "ffmpeg_location": str(Path(FFMPEG).parent),
            "socket_timeout": 35,
            "retries": 3,
            "fragment_retries": 5,
            "concurrent_fragment_downloads": 4,
            "http_headers": {"User-Agent": USER_AGENT, "Referer": referer},
            "progress_hooks": [hook],
            "overwrites": True,
            "noprogress": True,
        }
        if cf:
            opts["cookiefile"] = cf
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
        filepath = None
        if info:
            req = info.get("requested_downloads") or []
            if req:
                filepath = req[0].get("filepath")
            if not filepath:
                filepath = info.get("_filename")
        if filepath and Path(filepath).exists() and Path(filepath).stat().st_size > 30_000:
            return {
                "ok": True,
                "path": str(filepath),
                "size": Path(filepath).stat().st_size,
                "method": "yt-dlp",
            }
        errors.append("yt-dlp 未产出有效视频文件")
    except Exception as exc:
        errors.append(f"yt-dlp: {str(exc)[:260]}")

    # Fallback: direct CDN URL captured from the browser.
    candidates = [direct_url] if direct_url else []
    if not candidates:
        if progress:
            progress(18, "yt-dlp 被平台拒绝，打开真实浏览器抓取视频流")
        try:
            with BrowserSession(platform) as session:
                session.goto(url, wait_ms=4500)
                candidates = [u for u in session.media_urls() if str(u).startswith("http")]
        except Exception as exc:
            errors.append(f"browser media: {str(exc)[:180]}")
    for existing in folder.glob("source.*"):
        if existing.suffix.lower() in {".part", ".ytdl"}:
            continue
    if candidates:
        if progress:
            progress(20, "使用浏览器捕获的直链下载")
        try:
            import httpx

            headers = {
                "User-Agent": USER_AGENT,
                "Referer": referer,
                "Accept": "*/*",
                "Accept-Language": "zh-CN,zh;q=0.9",
            }
            cookie = cookie_header(platform)
            if cookie:
                headers["Cookie"] = cookie
            target = folder / "source.mp4"
            with httpx.Client(headers=headers, follow_redirects=True, timeout=60) as client:
                with client.stream("GET", candidates[0]) as resp:
                    resp.raise_for_status()
                    ctype = resp.headers.get("content-type", "")
                    if "text/html" in ctype:
                        raise RuntimeError("直链返回 HTML，可能是防盗链或登录失效")
                    total = int(resp.headers.get("content-length") or 0)
                    done = 0
                    with open(target, "wb") as f:
                        for chunk in resp.iter_bytes(1024 * 256):
                            f.write(chunk)
                            done += len(chunk)
                            if progress and total:
                                progress(20 + int(done / total * 45), f"下载视频 {int(done / total * 100)}%")
            if target.exists() and target.stat().st_size > 30_000:
                with open(target, "rb") as f:
                    head = f.read(16)
                if head[4:8] == b"ftyp" or head[:4] in {b"\x1aE\xdf\xa3", b"RIFF"}:
                    return {
                        "ok": True,
                        "path": str(target),
                        "size": target.stat().st_size,
                        "method": "direct",
                    }
                target.unlink(missing_ok=True)
                errors.append("直链文件不是有效的视频容器")
        except Exception as exc:
            errors.append(f"direct: {str(exc)[:220]}")

    if not load_cookies(platform):
        errors.append("未配置登录 Cookie，平台通常会拒绝匿名下载")
    return {
        "ok": False,
        "error": "视频下载失败：" + "；".join(errors)[:700],
        "errors": errors,
    }


def probe_url_access(platform: str) -> dict:
    """Low-cost cookie/session check used by Settings and dashboard."""
    from .cookies import cookie_status

    status = cookie_status(platform)
    if not status["count"]:
        return {
            "ok": False,
            "platform": platform,
            "message": "未配置 Cookie。公开内容也可能被平台要求登录。",
            "cookie": status,
        }
    with BrowserSession(platform) as session:
        nav = session.goto(
            "https://www.xiaohongshu.com/" if platform == "xiaohongshu" else "https://www.douyin.com/",
            wait_ms=2500,
            timeout=35000,
        )
    if not nav.get("ok"):
        return {"ok": False, "platform": platform, "message": f"访问失败：{nav.get('error')}", "cookie": status}
    if nav.get("blocked"):
        return {"ok": False, "platform": platform, "message": nav["blocked"], "cookie": status}
    return {
        "ok": True,
        "platform": platform,
        "message": "浏览器访问正常，Cookie 已加载。",
        "cookie": status,
        "title": nav.get("title"),
    }
