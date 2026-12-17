from __future__ import annotations

import json
import re
import time
from http.cookiejar import MozillaCookieJar
from pathlib import Path
from typing import Any

from ..config import COOKIE_DIR
from ..db import log_activity

PLATFORM_DOMAINS = {
    "xiaohongshu": ".xiaohongshu.com",
    "douyin": ".douyin.com",
}
SESSION_NAMES = {
    "xiaohongshu": {"web_session", "a1", "webId"},
    "douyin": {"sessionid", "sessionid_ss", "sid_guard", "passport_csrf_token"},
}


def _path(platform: str) -> Path:
    return COOKIE_DIR / f"{platform}.json"


def _netscape_path(platform: str) -> Path:
    return COOKIE_DIR / f"{platform}.txt"


def normalize_cookie(raw: dict, platform: str) -> dict:
    domain = raw.get("domain") or PLATFORM_DOMAINS.get(platform, "")
    name = str(raw.get("name", "")).strip()
    value = str(raw.get("value", ""))
    expires = raw.get("expirationDate", raw.get("expires", raw.get("expiry", 0)))
    try:
        expires = int(float(expires or 0))
    except Exception:
        expires = 0
    if expires < 0:
        expires = 0
    same_site = raw.get("sameSite") or raw.get("same_site") or "Lax"
    if isinstance(same_site, str):
        same_site = same_site.capitalize()
    return {
        "name": name,
        "value": value,
        "domain": domain,
        "path": raw.get("path") or "/",
        "expires": expires,
        "httpOnly": bool(raw.get("httpOnly", raw.get("http_only", False))),
        "secure": bool(raw.get("secure", True)),
        "sameSite": same_site if same_site in {"Strict", "Lax", "None"} else "Lax",
    }


def parse_cookie_text(text: str, platform: str) -> list[dict]:
    text = (text or "").strip()
    if not text:
        return []
    # JSON export from Cookie-Editor / EditThisCookie
    if text.startswith("[") or text.startswith("{"):
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                data = data.get("cookies", [data])
            if isinstance(data, list):
                result = []
                for item in data:
                    if isinstance(item, dict) and item.get("name"):
                        c = normalize_cookie(item, platform)
                        if not _domain_matches(c["domain"], platform):
                            c["domain"] = PLATFORM_DOMAINS.get(platform, c["domain"])
                        result.append(c)
                return _dedupe(result)
        except Exception:
            pass

    result = []
    # Netscape cookies.txt
    if "\t" in text and any(line and not line.startswith("#") for line in text.splitlines()):
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            http_only = line.startswith("#HttpOnly_")
            if http_only:
                line = line[len("#HttpOnly_") :]
            parts = line.split("\t")
            if len(parts) >= 7:
                domain, _flag, path, secure, expires, name, value = parts[:7]
                try:
                    expires_i = int(float(expires))
                except Exception:
                    expires_i = 0
                result.append(
                    normalize_cookie(
                        {
                            "domain": domain,
                            "path": path,
                            "secure": secure.upper() == "TRUE",
                            "expires": expires_i,
                            "name": name,
                            "value": value,
                            "httpOnly": http_only,
                        },
                        platform,
                    )
                )
        if result:
            return _dedupe(result)

    # Header string: a=b; c=d
    for part in re.split(r";\s*", text):
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        if not name or name.lower() in {"path", "domain", "expires", "secure", "httponly", "samesite"}:
            continue
        result.append(
            normalize_cookie(
                {"name": name, "value": value.strip(), "domain": PLATFORM_DOMAINS.get(platform, "")},
                platform,
            )
        )
    return _dedupe(result)


def _dedupe(items: list[dict]) -> list[dict]:
    seen: dict[tuple, dict] = {}
    for c in items:
        key = (c.get("domain"), c.get("path", "/"), c.get("name"))
        seen[key] = c
    return list(seen.values())


def _domain_matches(domain: str, platform: str) -> bool:
    domain = (domain or "").lower()
    if platform == "xiaohongshu":
        return "xiaohongshu" in domain or "xhscdn" in domain
    if platform == "douyin":
        return "douyin" in domain or "iesdouyin" in domain
    return True


def save_cookies(platform: str, cookies: list[dict]) -> list[dict]:
    cleaned = []
    for c in cookies:
        if not c.get("name"):
            continue
        if not _domain_matches(c.get("domain", ""), platform):
            c = dict(c)
            c["domain"] = PLATFORM_DOMAINS.get(platform, c.get("domain", ""))
        cleaned.append(normalize_cookie(c, platform))
    cleaned = _dedupe(cleaned)
    _path(platform).write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_netscape(platform, cleaned)
    log_activity(f"已更新{PLATFORM_DOMAINS.get(platform, platform)}登录 Cookie（{len(cleaned)} 条）", "auth")
    return cleaned


def load_cookies(platform: str) -> list[dict]:
    p = _path(platform)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def clear_cookies(platform: str) -> None:
    for p in (_path(platform), _netscape_path(platform)):
        try:
            p.unlink(missing_ok=True)
        except Exception:
            pass


def _write_netscape(platform: str, cookies: list[dict]) -> None:
    lines = ["# Netscape HTTP Cookie File", "# Generated by 观析. Local use only.", ""]
    for c in cookies:
        domain = c.get("domain") or PLATFORM_DOMAINS.get(platform, "")
        include_sub = "TRUE" if domain.startswith(".") else "FALSE"
        expires = int(c.get("expires") or 0)
        if expires <= 0:
            # yt-dlp treats 0 as session cookie.
            expires = 0
        secure = "TRUE" if c.get("secure") else "FALSE"
        prefix = "#HttpOnly_" if c.get("httpOnly") else ""
        lines.append(
            f"{prefix}{domain}\t{include_sub}\t{c.get('path', '/')}\t{secure}\t{expires}\t{c['name']}\t{c.get('value', '')}"
        )
    _netscape_path(platform).write_text("\n".join(lines) + "\n", encoding="utf-8")


def cookiefile(platform: str) -> str | None:
    p = _netscape_path(platform)
    if not p.exists() or not load_cookies(platform):
        return None
    return str(p)


def cookie_header(platform: str) -> str:
    return "; ".join(f"{c['name']}={c.get('value', '')}" for c in load_cookies(platform))


def cookie_status(platform: str) -> dict[str, Any]:
    cookies = load_cookies(platform)
    names = {c["name"] for c in cookies}
    session_names = SESSION_NAMES.get(platform, set())
    now = int(time.time())
    valid = [c for c in cookies if not c.get("expires") or c["expires"] > now]
    return {
        "platform": platform,
        "count": len(cookies),
        "valid_count": len(valid),
        "has_login": bool(names & session_names),
        "updated": _path(platform).stat().st_mtime if _path(platform).exists() else None,
        "names": sorted(names),
    }


def import_from_browser(platform: str, browser: str = "auto") -> dict:
    """Best-effort import from a local Chrome/Edge profile.

    Chromium cookie databases are locked or protected on some machines; we return
    an honest error instead of silently proceeding without credentials.
    """
    try:
        import browser_cookie3
    except Exception as exc:
        return {"ok": False, "error": f"未安装 browser-cookie3：{exc}"}

    domain = "xiaohongshu.com" if platform == "xiaohongshu" else "douyin.com"
    browsers = ["chrome", "edge", "brave"] if browser == "auto" else [browser]
    errors = []
    for name in browsers:
        fn = getattr(browser_cookie3, name, None)
        if not fn:
            continue
        try:
            jar = fn(domain_name=domain)
            cookies = []
            for c in jar:
                if domain not in (c.domain or ""):
                    continue
                cookies.append(
                    {
                        "name": c.name,
                        "value": c.value,
                        "domain": c.domain,
                        "path": c.path,
                        "expires": c.expires or 0,
                        "secure": bool(c.secure),
                        "httpOnly": bool(c.has_nonstandard_attr("HttpOnly")),
                    }
                )
            if cookies:
                save_cookies(platform, cookies)
                return {"ok": True, "count": len(cookies), "browser": name}
            errors.append(f"{name}: 该浏览器没有找到 {domain} 的 Cookie")
        except Exception as exc:
            errors.append(f"{name}: {str(exc)[:120]}")
    return {"ok": False, "error": "；".join(errors) or "没有找到可导入的浏览器 Cookie"}


def storage_state_path(platform: str) -> Path:
    from ..config import BROWSER_DIR

    return BROWSER_DIR / f"{platform}_state.json"


def save_storage_state(platform: str, state: dict) -> None:
    p = storage_state_path(platform)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    cookies = state.get("cookies") or []
    if cookies:
        save_cookies(platform, cookies)


def load_storage_state(platform: str) -> dict | None:
    p = storage_state_path(platform)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def playwright_cookies(platform: str) -> list[dict]:
    state = load_storage_state(platform)
    if state and state.get("cookies"):
        return state["cookies"]
    out = []
    for c in load_cookies(platform):
        expires = c.get("expires") or -1
        out.append(
            {
                "name": c["name"],
                "value": c.get("value", ""),
                "domain": c.get("domain", PLATFORM_DOMAINS.get(platform, "")),
                "path": c.get("path", "/"),
                "expires": float(expires) if expires else -1,
                "httpOnly": bool(c.get("httpOnly")),
                "secure": bool(c.get("secure")),
                "sameSite": c.get("sameSite", "Lax"),
            }
        )
    return out


def cookie_jar_for_httpx(platform: str) -> MozillaCookieJar:
    jar = MozillaCookieJar()
    if _netscape_path(platform).exists():
        try:
            jar.load(str(_netscape_path(platform)), ignore_discard=True, ignore_expires=True)
        except Exception:
            pass
    return jar
