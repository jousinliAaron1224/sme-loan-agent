"""登入 token：`v1.<payload>.<簽章>`，HMAC-SHA256、base64url（對照法巴版 api/acct.js 的 sign／verify）。

- payload 只有 `u`（user_id）與 `exp`（到期，毫秒）。
- 一般 7 天、勾「記住我」30 天（F-258 工程預設；原本 12 小時／7 天）。
- 密鑰：環境變數 `AUTH_SECRET`；沒填就自動產生一組存在 `AUTH_SECRET_FILE`（預設 data/runtime/auth_secret，不進 git），
  重啟沿用；但容器重建時 data/runtime/ 不保留，所以伺服器一定要在 .env 填 AUTH_SECRET（scripts/deploy.sh 會在沒填時自動補）。
  密鑰不出現在任何回應或 log（鐵律 18）。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import threading
from pathlib import Path

from ..config import REPO_ROOT
from . import clock

TOKEN_HOURS = 7 * 24   # F-258：一般 7 天（名稱沿用）
REMEMBER_DAYS = 30

_lock = threading.Lock()
_cache: dict[str, str] = {}   # 密鑰檔路徑 → 密鑰（讀過一次就不再讀檔）


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def secret_path() -> Path:
    value = os.getenv("AUTH_SECRET_FILE", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "runtime" / "auth_secret"


def secret() -> str:
    env = os.getenv("AUTH_SECRET", "")
    if env.strip():
        return env.strip()
    path = secret_path()
    key = str(path)
    with _lock:
        if key in _cache:
            return _cache[key]
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError:
            value = ""
        if not value:
            value = secrets.token_urlsafe(48)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(path.name + ".tmp")
                tmp.write_text(value, encoding="utf-8")
                os.chmod(tmp, 0o600)
                os.replace(tmp, path)
            except OSError as exc:  # 唯讀檔案系統：只放記憶體（重啟後要重新登入）
                print(f"[auth] 無法儲存自動產生的密鑰檔：{type(exc).__name__}", flush=True)
        _cache[key] = value
        return value


def _sig(payload_b64: str, key: str) -> str:
    return _b64u(hmac.new(key.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest())


def sign(payload: dict, key: str | None = None) -> str:
    p = _b64u(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    return f"v1.{p}.{_sig(p, key if key is not None else secret())}"


def verify(token: str | None, key: str | None = None) -> dict | None:
    """簽章對、沒過期 → payload；其他（格式錯、竄改、過期、別的密鑰簽的）一律 None。"""
    parts = str(token or "").split(".")
    if len(parts) != 3:
        return None
    v, p, sig = parts
    if v != "v1" or not p or not sig:
        return None
    want = _sig(p, key if key is not None else secret())
    if len(sig) != len(want) or not hmac.compare_digest(sig.encode("ascii", "replace"), want.encode("ascii")):
        return None
    try:
        d = json.loads(_b64u_decode(p).decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("u"), str) or not isinstance(d.get("exp"), (int, float)):
        return None
    return d if d["exp"] > clock.now_ms() else None


def issue(user_id: str, remember: bool = False) -> tuple[str, int]:
    """簽一張新 token，回 (token, 到期毫秒)。"""
    ttl_ms = (REMEMBER_DAYS * 24 if remember else TOKEN_HOURS) * 3600 * 1000
    exp = clock.now_ms() + ttl_ms
    return sign({"u": user_id, "exp": exp}), exp
