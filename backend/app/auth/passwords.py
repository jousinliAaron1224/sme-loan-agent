"""密碼：scrypt 加 16 bytes 鹽，存 `scrypt$<鹽>$<雜湊>`（base64），對照法巴版 api/acct.js 的 hashPw／checkPw／pwProblem。

鐵律 18：預設密碼只能出現在這個資料夾的常數、測試與文件裡；雜湊不出現在任何回應、log、稽核。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import re

DEFAULT_PASSWORD = "huanan2026"   # 示範帳號與管理員重設後的預設密碼（README 14.3.2，工程預設）
MIN_LENGTH = 8
_N, _R, _P, _DKLEN = 16384, 8, 1, 32   # 同 Node crypto.scrypt 預設參數、keylen 32
_SALT_BYTES = 16


def _scrypt(pw: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN, maxmem=64 * 1024 * 1024)


def hash_pw(pw: str) -> str:
    salt = os.urandom(_SALT_BYTES)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(_scrypt(pw, salt)).decode()}"


def check_pw(pw: str, stored: str | None) -> bool:
    parts = str(stored or "").split("$")
    if len(parts) != 3 or parts[0] != "scrypt" or not parts[1] or not parts[2]:
        return False
    try:
        salt, want = base64.b64decode(parts[1]), base64.b64decode(parts[2])
    except (binascii.Error, ValueError):
        return False
    got = _scrypt(str(pw), salt)
    return len(got) == len(want) and hmac.compare_digest(got, want)


def pw_problem(pw: object) -> str | None:
    """新密碼規則（前端即時提示、後端再檢查一次）：至少 8 個字、要有英文和數字。回 None = 合格。"""
    if not isinstance(pw, str) or len(pw) < MIN_LENGTH:
        return "新密碼需要至少 8 個字。"
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"[0-9]", pw):
        return "新密碼需要包含英文和數字。"
    return None
