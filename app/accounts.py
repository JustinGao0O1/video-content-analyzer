from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from .auth import hash_password

DEFAULT_ACCOUNTS = [
    {
        "id": "account1",
        "username": "account1",
        "display_name": "账户一",
        "port": 8766,
        "default_password": "Guanxi@2026A",
    },
    {
        "id": "account2",
        "username": "account2",
        "display_name": "账户二",
        "port": 8767,
        "default_password": "Guanxi@2026B",
    },
]


def config_dir() -> Path:
    raw = os.getenv("GUANXI_CONFIG_DIR")
    if raw:
        return Path(raw).resolve()
    base = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA") or str(Path.home())
    return Path(base) / "Guanxi"


def config_path() -> Path:
    return config_dir() / "accounts.json"


def user_data_dir(account_id: str) -> Path:
    return config_dir() / "users" / account_id


def _seed() -> dict:
    accounts = []
    for item in DEFAULT_ACCOUNTS:
        salt, digest = hash_password(item["default_password"])
        accounts.append(
            {
                "id": item["id"],
                "username": item["username"],
                "display_name": item["display_name"],
                "port": item["port"],
                "salt": salt,
                "hash": digest,
            }
        )
    return {"version": 1, "secret": secrets.token_hex(32), "accounts": accounts}


def ensure_config() -> dict:
    base = config_dir()
    (base / "users").mkdir(parents=True, exist_ok=True)
    (base / "logs").mkdir(parents=True, exist_ok=True)
    path = config_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("secret") and data.get("accounts"):
                return data
        except Exception:
            pass
    data = _seed()
    save_config(data)
    # Helpful only on first launch; contains no hashes, just the initial login.
    info = base / "账户信息.txt"
    if not info.exists():
        info.write_text(
            "观析 · 初始账户\n\n"
            "账户一：account1 / Guanxi@2026A\n"
            "账户二：account2 / Guanxi@2026B\n\n"
            "首次登录后请在“账户设置”里修改密码。\n",
            encoding="utf-8-sig",
        )
    return data


def save_config(data: dict) -> None:
    base = config_dir()
    base.mkdir(parents=True, exist_ok=True)
    path = config_path()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def get_account(data: dict, account_id: str) -> dict | None:
    for account in data.get("accounts", []):
        if account.get("id") == account_id:
            return account
    return None


def ensure_account_dirs(data: dict) -> None:
    for account in data.get("accounts", []):
        user_data_dir(account["id"]).mkdir(parents=True, exist_ok=True)
