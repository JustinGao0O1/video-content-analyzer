from __future__ import annotations

import hashlib
import hmac
import secrets
import time


ITERATIONS = 240_000


def _b64(data: bytes) -> str:
    import base64

    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    import base64

    pad = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + pad)


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or _b64(secrets.token_bytes(16))
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), _unb64(salt), ITERATIONS)
    return salt, _b64(digest)


def verify_password(password: str, salt: str, expected_hash: str) -> bool:
    _, actual = hash_password(password, salt)
    return hmac.compare_digest(actual, expected_hash)


def cookie_name(account_id: str) -> str:
    safe = "".join(ch for ch in account_id if ch.isalnum() or ch in "_-")
    return f"guanxi_sess_{safe}"


def create_session(account_id: str, secret: str, ttl: int = 7 * 86400) -> str:
    expiry = int(time.time()) + int(ttl)
    payload = f"{account_id}.{expiry}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session(value: str | None, account_id: str, secret: str) -> bool:
    if not value:
        return False
    try:
        parts = value.split(".")
        if len(parts) != 3:
            return False
        got_id, expiry, sig = parts
        if got_id != account_id:
            return False
        if int(expiry) < int(time.time()):
            return False
        payload = f"{got_id}.{expiry}"
        expected = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)
    except Exception:
        return False
