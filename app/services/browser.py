from __future__ import annotations

import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import BROWSER_DIR, USER_AGENT
from ..db import get_setting, log_activity, set_setting
from .cookies import (
    load_cookies,
    load_storage_state,
    playwright_cookies,
    save_storage_state,
)

LOGIN_URLS = {
    "xiaohongshu": "https://www.xiaohongshu.com/login",
    "douyin": "https://www.douyin.com/",
}
SESSION_COOKIES = {
    "xiaohongshu": {"web_session", "webId"},
    "douyin": {"sessionid", "sessionid_ss", "sid_guard"},
}

_login_lock = threading.Lock()
_login_state: dict[str, Any] = {
    "status": "idle",
    "platform": None,
    "message": "",
    "started_at": None,
    "finished_at": None,
}


def browser_state() -> dict:
    return dict(_login_state)


def _launch_kwargs(headless: bool) -> dict:
    channel = str(get_setting("browser_channel", "msedge") or "msedge")
    return {
        "channel": channel,
        "headless": headless,
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--lang=zh-CN",
            "--disable-notifications",
            "--no-first-run",
        ],
    }


def _new_context(pw, headless: bool, platform: str):
    browser = pw.chromium.launch(**_launch_kwargs(headless))
    state = load_storage_state(platform)
    context = browser.new_context(
        storage_state=state if state and state.get("cookies") else None,
        user_agent=USER_AGENT,
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
        viewport={"width": 1440, "height": 960},
    )
    cookies = playwright_cookies(platform)
    if cookies:
        try:
            context.add_cookies(cookies)
        except Exception:
            pass
    context.add_init_script(
        """
        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN','zh']});
        Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
        window.chrome = window.chrome || {runtime: {}};
        """
    )
    return browser, context


class BrowserSession:
    """A fresh browser context seeded with the saved platform cookies.

    Captures JSON API responses so profile crawling does not depend on fragile
    CSS selectors alone.
    """

    def __init__(self, platform: str, headless: bool | None = None):
        self.platform = platform
        self.headless = bool(get_setting("headless", True)) if headless is None else headless
        self.pw = None
        self.browser = None
        self.context = None
        self.page = None
        self.responses: list[dict] = []
        self._last_save = 0

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        self.pw = sync_playwright().start()
        self.browser, self.context = _new_context(self.pw, self.headless, self.platform)
        self.page = self.context.new_page()
        self.page.on("response", self._on_response)
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if self.context:
                state = self.context.storage_state()
                save_storage_state(self.platform, state)
        except Exception:
            pass
        try:
            if self.browser:
                self.browser.close()
        except Exception:
            pass
        try:
            if self.pw:
                self.pw.stop()
        except Exception:
            pass
        return False

    def _on_response(self, response):
        try:
            url = response.url
            if len(self.responses) > 120:
                return
            ctype = (response.headers or {}).get("content-type", "")
            if "json" not in ctype and not re.search(r"/api/|aweme|user_posted|note", url):
                return
            if not re.search(
                r"user_posted|user_post|aweme/post|aweme/detail|note/detail|feed|user/profile|web/v1",
                url,
                re.I,
            ):
                return
            data = response.json()
            if isinstance(data, (dict, list)):
                self.responses.append({"url": url, "status": response.status, "data": data})
        except Exception:
            return

    def goto(self, url: str, wait_ms: int = 3500, timeout: int = 45000) -> dict:
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            self.page.wait_for_timeout(wait_ms)
            title = ""
            try:
                title = self.page.title()
            except Exception:
                pass
            body = ""
            try:
                body = self.page.locator("body").inner_text(timeout=3000)[:2500]
            except Exception:
                pass
            self._save_if_needed()
            return {
                "ok": True,
                "url": self.page.url,
                "title": title,
                "body": body,
                "blocked": _blocked_reason(title, body),
                "login_required": _login_required(title, body),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:400], "url": url, "title": "", "body": ""}

    def _save_if_needed(self):
        if time.time() - self._last_save < 10:
            return
        self._last_save = time.time()
        try:
            save_storage_state(self.platform, self.context.storage_state())
        except Exception:
            pass

    def scroll_feed(self, rounds: int = 8, pause: float = 1.1) -> None:
        for _ in range(rounds):
            try:
                self.page.mouse.wheel(0, 1300)
                self.page.wait_for_timeout(int(pause * 1000))
            except Exception:
                break
        self._save_if_needed()

    def scroll_containers(self, rounds: int = 20, pause: float = 0.8) -> None:
        """Scroll the actual page scroller, not just window.

        Douyin/Xiaohongshu put the feed inside an inner route-scroll container;
        window.scrollTo(0, body.scrollHeight) does nothing there.
        """
        for _ in range(rounds):
            try:
                self.page.evaluate(
                    """() => {
                      let best = null;
                      for (const e of document.querySelectorAll('*')) {
                        if (e.scrollHeight > e.clientHeight + 300 && e.clientHeight > 250) {
                          if (!best || e.scrollHeight > best.scrollHeight) best = e;
                        }
                      }
                      if (best) best.scrollTop = best.scrollHeight;
                      window.scrollTo(0, document.body.scrollHeight);
                    }"""
                )
                self.page.wait_for_timeout(int(pause * 1000))
            except Exception:
                break
        self._save_if_needed()

    def evaluate(self, script: str, default=None):
        try:
            return self.page.evaluate(script)
        except Exception:
            return default

    def body_text(self, limit: int = 5000) -> str:
        try:
            return self.page.locator("body").inner_text(timeout=2500)[:limit]
        except Exception:
            return ""

    def page_url(self) -> str:
        try:
            return self.page.url
        except Exception:
            return ""

    def html(self) -> str:
        try:
            return self.page.content()
        except Exception:
            return ""

    def media_urls(self) -> list[str]:
        urls = []
        try:
            src = self.page.locator("video").first.get_attribute("src", timeout=2500)
            if src:
                urls.append(src)
        except Exception:
            pass
        try:
            current = self.page.evaluate(
                "() => Array.from(document.querySelectorAll('video')).map(v => v.currentSrc || v.src).filter(Boolean)"
            )
            urls.extend(current or [])
        except Exception:
            pass
        for r in self.responses:
            for u in _find_media_urls(r.get("data")):
                urls.append(u)
        seen = []
        for u in urls:
            if u and u.startswith("http") and u not in seen:
                seen.append(u)
        return seen


def _blocked_reason(title: str, body: str) -> str | None:
    text = f"{title}\n{body}"
    if "验证码中间页" in text or "安全验证" in text:
        return "平台弹出验证码/安全验证，请在登录窗口中手动完成验证后重试。"
    if "安全限制" in text or "IP存在风险" in text:
        return "平台判定当前网络存在风险（安全限制），请切换网络或在登录窗口完成验证。"
    if "当前笔记暂时无法浏览" in text:
        return "当前笔记暂时无法浏览，可能已删除、仅粉丝可见或需要登录。"
    if "你访问的页面不见了" in text or "页面不存在" in text:
        return "页面不存在或内容已下架。"
    return None


def _login_required(title: str, body: str) -> bool:
    text = f"{title}\n{body}"
    return any(k in text for k in ("登录后查看", "请先登录", "扫码登录", "登录后继续"))


def _find_media_urls(data: Any, depth: int = 0) -> list[str]:
    """Find likely playable video URLs in platform JSON."""
    if depth > 8:
        return []
    out: list[str] = []
    if isinstance(data, str):
        if re.search(r"\.mp4|/video/tos/|xhscdn\.com/.*video|douyinvod\.com", data, re.I):
            out.append(data)
    elif isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, str) and re.search(r"play_addr|master_url|masterUrl|backup_url|playUrl|url_list", key, re.I):
                if value.startswith("http"):
                    out.append(value)
            out.extend(_find_media_urls(value, depth + 1))
    elif isinstance(data, list):
        for item in data:
            out.extend(_find_media_urls(item, depth + 1))
    return out


def _extract_initial_state(session: BrowserSession) -> Any:
    state = session.evaluate("() => window.__INITIAL_STATE__ || null")
    if state:
        return state
    html = session.html()
    for marker in ("window.__INITIAL_STATE__=", "window.__INITIAL_STATE__ ="):
        idx = html.find(marker)
        if idx >= 0:
            raw = html[idx + len(marker) :]
            # Best effort: find the matching JSON object by brace counting.
            start = raw.find("{")
            if start < 0:
                continue
            depth = 0
            in_str = False
            esc = False
            for i in range(start, len(raw)):
                ch = raw[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                elif ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        import json

                        try:
                            return json.loads(raw[start : i + 1])
                        except Exception:
                            break
    return None


def start_login(platform: str) -> dict:
    global _login_state
    if platform not in LOGIN_URLS:
        return {"ok": False, "error": "不支持的平台"}
    with _login_lock:
        if _login_state.get("status") == "running":
            return {"ok": False, "error": "登录窗口已在运行，请先完成或等待超时"}
        _login_state = {
            "status": "running",
            "platform": platform,
            "message": "正在打开浏览器，请扫码或登录…",
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "finished_at": None,
        }
    t = threading.Thread(target=_login_worker, args=(platform,), daemon=True, name=f"login-{platform}")
    t.start()
    return {"ok": True, "status": browser_state()}


def _has_login_cookie(platform: str) -> bool:
    names = {c.get("name") for c in load_cookies(platform)}
    required = SESSION_COOKIES.get(platform, set())
    return bool(names & required)


def _capture_xhs_profile(page) -> None:
    """After XHS login, try to remember the user's own profile URL."""
    try:
        page.goto("https://www.xiaohongshu.com/explore", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2500)
        href = page.evaluate(
            """() => {
              const links=[...document.querySelectorAll('a[href*="/user/profile/"]')];
              const own=links.find(a => /我|个人主页|我的主页/.test((a.innerText||'')+(a.getAttribute('title')||'')))
                || links.find(a => a.closest('header,nav,[class*=user],[class*=avatar]'));
              return own ? own.href : '';
            }"""
        )
        if href and "/user/profile/" in href:
            set_setting("xhs_profile_url", href.split("?")[0].split("#")[0])
            log_activity("已记录小红书主页，登录后可直接开启赞过/收藏监督", "auth", "info")
    except Exception:
        pass


def _login_worker(platform: str) -> None:
    global _login_state
    from playwright.sync_api import sync_playwright

    pw = None
    context = None
    try:
        pw = sync_playwright().start()
        # Use a normal isolated visible context (not a persistent Edge profile).
        # A locked/corrupt persistent profile can make the login tab close or
        # reload repeatedly before the QR code can be scanned.
        _browser, context = _new_context(pw, False, platform)
        page = context.new_page()
        page.goto(LOGIN_URLS[platform], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        deadline = time.time() + 300
        last_msg = ""
        logged_in = False
        while time.time() < deadline:
            try:
                if page.is_closed():
                    break
            except Exception:
                break
            try:
                context.cookies()
            except Exception:
                break
            # Persistent-context cookies are not yet in our JSON store, so snapshot
            # the context storage into a temporary check.
            try:
                state = context.storage_state()
                names = {c.get("name") for c in state.get("cookies", [])}
                required = SESSION_COOKIES.get(platform, set())
                if names & required:
                    save_storage_state(platform, state)
                    _login_state.update(
                        status="success",
                        message="登录成功，Cookie 已保存；登录窗口会保持打开，完成后可直接关闭。",
                        finished_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                    )
                    if not logged_in:
                        logged_in = True
                        # Keep the browser available after the QR scan instead of
                        # closing it a couple of seconds later.
                        deadline = time.time() + 900
                        try:
                            pass
                        except Exception as exc:
                            log_activity(f"登录后自动开启监督失败：{str(exc)[:160]}", "auth", "warn")
                    page.wait_for_timeout(1500)
                    continue
            except Exception:
                pass
            try:
                body = page.locator("body").inner_text(timeout=1500)
                if "验证" in body and "完成验证" not in body:
                    last_msg = "如出现验证码，请在打开的浏览器中手动完成。"
                elif "扫码登录" in body:
                    last_msg = "请使用小红书/抖音 App 扫码登录。"
                elif "登录" in body:
                    last_msg = "请在打开的浏览器中完成登录。"
                if last_msg and not logged_in:
                    _login_state["message"] = last_msg
            except Exception:
                pass
            time.sleep(2)
        else:
            _login_state.update(
                status="timeout",
                message="登录等待超时。可重新打开登录窗口；已保存本次获得的 Cookie。",
                finished_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            )
        try:
            save_storage_state(platform, context.storage_state())
        except Exception:
            pass
        if _login_state.get("status") == "running":
            _login_state.update(
                status="closed",
                message="登录窗口已关闭；如已完成登录，Cookie 会保留。",
                finished_at=datetime.now().astimezone().isoformat(timespec="seconds"),
            )
        log_activity(f"{platform} 登录窗口已结束：{_login_state.get('status')}", "auth")
    except Exception as exc:
        _login_state.update(
            status="error",
            message=f"打开登录窗口失败：{str(exc)[:300]}",
            finished_at=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
        log_activity(f"登录窗口失败：{str(exc)[:200]}", "auth", "error")
    finally:
        try:
            if context:
                context.close()
        except Exception:
            pass
        try:
            if pw:
                pw.stop()
        except Exception:
            pass


def close_login() -> dict:
    # Closing from another thread is not safely supported by Playwright sync.
    # The window's own close event will be observed by the worker loop.
    _login_state["message"] = "请直接关闭浏览器窗口，程序会保存登录状态。"
    return {"ok": True, "message": _login_state["message"]}


def browser_diagnostics() -> dict:

    channel = str(get_setting("browser_channel", "msedge"))
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    return {
        "channel": channel,
        "edge_found": edge.exists(),
        "chrome_found": chrome.exists(),
        "state": browser_state(),
    }
