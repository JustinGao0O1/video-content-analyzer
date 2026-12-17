from __future__ import annotations

import html
import json
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.accounts import (
    DEFAULT_ACCOUNTS,
    config_dir,
    ensure_config,
    get_account,
    save_config,
    user_data_dir,
)
from app.auth import cookie_name, create_session, hash_password, verify_password, verify_session

app = FastAPI(title="观析 · 账户", docs_url=None, redoc_url=None)

HUB_PORT = int(os.getenv("GUANXI_HUB_PORT", "8765"))
HUB_URL = os.getenv("GUANXI_HUB_URL", f"http://127.0.0.1:{HUB_PORT}").rstrip("/")
# "保持 7 天直接登录" is the default; unchecking it makes the login a
# browser-session login that ends when the app is fully closed.
SESSION_TTL = 7 * 86400
SHORT_SESSION_TTL = 12 * 3600
LAST_COOKIE = "guanxi_last_account"

PAGE_CSS = """
:root{--ink:#111827;--muted:#6b7280;--line:#e5e7eb;--bg:#f5f6f8;--blue:#2563eb}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif;font-size:14px;line-height:1.6}
.wrap{max-width:880px;margin:0 auto;padding:56px 24px}
.brand{display:flex;align-items:center;gap:10px;margin-bottom:34px}
.mark{width:36px;height:36px;border-radius:8px;background:var(--ink);display:grid;place-items:center}
.mark:after{content:"";width:0;height:0;border-left:9px solid #fff;border-top:6px solid transparent;border-bottom:6px solid transparent;margin-left:2px}
.brand b{font-size:19px}
.brand span{color:var(--muted);font-size:11px}
h1{font-size:24px;margin:0 0 6px;font-weight:650}
.sub{color:var(--muted);margin:0 0 24px;font-size:13px}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:22px}
.accounts{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:18px}
.account{border:1px solid var(--line);border-radius:8px;padding:14px}
.account b{display:block;font-size:15px}
.account span{font-size:11px;color:var(--muted)}
.account a{display:inline-block;margin-top:8px;font-size:11px;color:var(--blue);text-decoration:none}
label{display:block;font-size:12px;color:var(--muted);margin:12px 0 5px}
input,select{width:100%;border:1px solid #d1d5db;border-radius:7px;padding:9px 10px;font:inherit;background:#fff;outline:none}
input:focus,select:focus{border-color:var(--blue);box-shadow:0 0 0 3px #dbeafe}
.btn{display:inline-flex;align-items:center;justify-content:center;border:1px solid var(--ink);background:var(--ink);color:#fff;border-radius:7px;padding:8px 14px;font:inherit;font-size:12px;cursor:pointer;text-decoration:none}
.btn.blue{background:var(--blue);border-color:var(--blue)}
.btn.light{background:#fff;color:var(--ink);border-color:var(--line)}
.btn.danger{background:#fff;color:#b91c1c;border-color:#fecaca}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:16px}
.hint{font-size:11px;color:var(--muted);margin-top:12px}
.remember{display:flex;align-items:center;gap:7px;margin-top:12px;color:var(--muted);font-size:12px;cursor:pointer}
.remember input{width:auto;margin:0}
.error{background:#fef2f2;border:1px solid #fecaca;color:#b91c1c;padding:8px 10px;border-radius:6px;font-size:12px;margin-bottom:10px}
.success{background:#f0fdf4;border:1px solid #bbf7d0;color:#15803d;padding:8px 10px;border-radius:6px;font-size:12px;margin-bottom:10px}
.meta{font-size:12px;color:var(--muted);border-top:1px solid var(--line);margin-top:18px;padding-top:14px}
.meta code{font-size:11px;color:#374151;word-break:break-all}
@media(max-width:600px){.wrap{padding:30px 16px}.accounts{grid-template-columns:1fr}}
"""


def _page(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} · 观析</title><style>{PAGE_CSS}</style></head>
<body><div class="wrap">
<div class="brand"><div class="mark"></div><div><b>观析</b><br><span>视频内容分析 · 账户</span></div></div>
{body}
</div></body></html>"""


def _config():
    return ensure_config()


def _valid_account(data: dict, request: Request, account: dict) -> bool:
    return verify_session(
        request.cookies.get(cookie_name(account["id"])),
        account["id"],
        data["secret"],
    )


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    data = _config()
    # After the first successful login, opening the app goes straight into the
    # last used account. Use /?switch=1 to show the account chooser again.
    if request.query_params.get("switch") != "1":
        last = request.cookies.get(LAST_COOKIE, "")
        ordered = sorted(data["accounts"], key=lambda a: 0 if a["id"] == last else 1)
        for account in ordered:
            if _valid_account(data, request, account):
                return RedirectResponse(f"http://127.0.0.1:{account['port']}/", status_code=303)
    cards = []
    for account in data["accounts"]:
        logged = _valid_account(data, request, account)
        action = (
            f'<a href="http://127.0.0.1:{account["port"]}/">进入账户 →</a>'
            if logged
            else '<span>需要登录</span>'
        )
        cards.append(
            f'<div class="account"><b>{html.escape(account["display_name"])}</b>'
            f'<span>{html.escape(account["username"])}</span><br>{action}</div>'
        )
    options = "".join(
        f'<option value="{html.escape(a["id"])}">{html.escape(a["display_name"])}（{html.escape(a["username"])}）</option>'
        for a in data["accounts"]
    )
    body = f"""
    <h1>选择账户</h1>
    <p class="sub">两个账户的数据、报告、登录 Cookie 完全分开保存。</p>
    <div class="accounts">{''.join(cards)}</div>
    <div class="card">
      <form method="post" action="/login">
        <label for="account_id">登录账户</label>
        <select id="account_id" name="account_id">{options}</select>
        <label for="password">密码</label>
        <input id="password" name="password" type="password" autocomplete="current-password" placeholder="输入账户密码">
        <label class="remember"><input id="remember" name="remember" type="checkbox" value="1" checked> 保持 7 天免登录（下次打开直接进入）</label>
        <div class="row"><button class="btn blue" type="submit">登录</button></div>
      </form>
      <div class="hint">首次登录账号和密码见安装目录的「账户信息.txt」。登录后可在账户设置里修改密码。</div>
    </div>"""
    return HTMLResponse(_page("选择账户", body))


@app.post("/login")
async def login(request: Request):
    data = _config()
    form = await request.form()
    account_id = str(form.get("account_id") or "")
    password = str(form.get("password") or "")
    account = get_account(data, account_id)
    if not account or not verify_password(password, account["salt"], account["hash"]):
        body = """
        <h1>登录失败</h1>
        <p class="sub">账户或密码不正确。</p>
        <div class="card"><a class="btn light" href="/">返回账户选择</a></div>"""
        return HTMLResponse(_page("登录失败", body), status_code=401)
    remember = str(form.get("remember") or "") in {"1", "on", "true"}
    ttl = SESSION_TTL if remember else SHORT_SESSION_TTL
    token = create_session(account_id, data["secret"], ttl)
    response = RedirectResponse(f"http://127.0.0.1:{account['port']}/", status_code=303)
    response.set_cookie(
        cookie_name(account_id),
        token,
        max_age=ttl if remember else None,
        httponly=True,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        LAST_COOKIE,
        account_id,
        max_age=ttl if remember else None,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return response


@app.get("/account", response_class=HTMLResponse)
def account_page(request: Request, account: str = ""):
    data = _config()
    target = get_account(data, account)
    if not target or not _valid_account(data, request, target):
        return RedirectResponse("/", status_code=303)
    changed = request.query_params.get("changed") == "1"
    data_path = user_data_dir(target["id"])
    body = f"""
    <h1>{html.escape(target['display_name'])}</h1>
    <p class="sub">账户设置与退出登录</p>
    <div class="card">
      {('<div class="success">密码已更新。</div>' if changed else '')}
      <div class="meta" style="border-top:0;margin-top:0;padding-top:0">
        用户名：<b>{html.escape(target['username'])}</b><br>
        数据目录：<code>{html.escape(str(data_path))}</code>
      </div>
      <form method="post" action="/change-password">
        <input type="hidden" name="account_id" value="{html.escape(target['id'])}">
        <label>当前密码</label><input name="current" type="password" autocomplete="current-password">
        <label>新密码（至少 8 位）</label><input name="new" type="password" autocomplete="new-password">
        <label>再次输入新密码</label><input name="confirm" type="password" autocomplete="new-password">
        <div class="row"><button class="btn blue" type="submit">修改密码</button></div>
      </form>
      <div class="row">
        <a class="btn light" href="http://127.0.0.1:{target['port']}/">进入账户</a>
        <a class="btn light" href="/?switch=1">切换账户</a>
        <a class="btn danger" href="/logout?account={html.escape(target['id'])}">退出登录</a>
      </div>
      <div class="hint">退出后，这个账户的报告和文件仍保存在上面的数据目录里。</div>
    </div>"""
    return HTMLResponse(_page(target["display_name"], body))


@app.post("/change-password")
async def change_password(request: Request):
    data = _config()
    form = await request.form()
    account_id = str(form.get("account_id") or "")
    target = get_account(data, account_id)
    if not target or not _valid_account(data, request, target):
        return RedirectResponse("/", status_code=303)
    current = str(form.get("current") or "")
    new = str(form.get("new") or "")
    confirm = str(form.get("confirm") or "")
    if not verify_password(current, target["salt"], target["hash"]) or len(new) < 8 or new != confirm:
        body = """
        <h1>密码未修改</h1>
        <p class="sub">请检查当前密码，新密码至少 8 位且两次输入一致。</p>
        <div class="card"><a class="btn light" href="/account?account=%s">返回</a></div>""" % html.escape(account_id)
        return HTMLResponse(_page("密码未修改", body), status_code=400)
    salt, digest = hash_password(new)
    target["salt"] = salt
    target["hash"] = digest
    save_config(data)
    try:
        info = config_dir() / "账户信息.txt"
        if info.exists():
            info.write_text(
                "观析 · 账户密码已修改。\n\n如忘记密码，请联系安装者在本机重置 accounts.json。\n",
                encoding="utf-8-sig",
            )
    except Exception:
        pass
    return RedirectResponse(f"/account?account={account_id}&changed=1", status_code=303)


@app.get("/logout")
def logout(request: Request, account: str = ""):
    response = RedirectResponse("/?switch=1", status_code=303)
    if account:
        response.delete_cookie(cookie_name(account), path="/")
        if request.cookies.get(LAST_COOKIE) == account:
            response.delete_cookie(LAST_COOKIE, path="/")
    return response


@app.get("/health")
def health():
    return JSONResponse({"ok": True, "service": "guanxi-hub", "accounts": len(_config()["accounts"])})
