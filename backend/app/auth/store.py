"""帳號存取：`data/runtime/accounts.json`（不進 git；路徑可用環境變數 `ACCOUNTS_FILE` 改）。

- 啟動時載入記憶體，改動時整份寫回（先寫暫存檔再 `os.replace`，避免寫到一半壞掉）。
- 沒有帳號檔時，依 `data/auth/demo_accounts.json`（進 git、不含密碼）建立示範帳號，密碼都是預設密碼（F-82）。
- 欄位名照法巴版（README 14.3.3）：user_id、name、email、contact_email、ext、title、avatar_color、role、perm、
  pw、pw_changed_at、logins、updated_at。`pw` 只在這個模組與 api_auth 內部用，**對外一律用 pub()／list_accounts()**。
- 載入既有帳號檔時，姓名結尾的「（虛構）」去掉並寫回（F-254 一次性轉換）。
- 「重置 Demo」（POST /api/reset）不會碰這裡（README 14.3.2）。
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path

from ..config import REPO_ROOT
from . import clock
from .passwords import DEFAULT_PASSWORD, hash_pw

KEEP_LOGINS = 10
COLORS = ("#C8161D", "#8A1C1C", "#2F5D8A", "#3F6B4E", "#6B4E9B", "#4A4A4A")   # 頭像底色 6 選 1（工程預設）
DEMO_ACCOUNTS = REPO_ROOT / "data" / "auth" / "demo_accounts.json"

_lock = threading.RLock()
_accounts: dict[str, dict] | None = None   # user_id → 帳號（含 pw）；None = 還沒載入


def accounts_path() -> Path:
    value = os.getenv("ACCOUNTS_FILE", "")
    return Path(value) if value.strip() else REPO_ROOT / "data" / "runtime" / "accounts.json"


def _seed() -> dict[str, dict]:
    raw = json.loads(DEMO_ACCOUNTS.read_text(encoding="utf-8"))
    items = raw["items"] if isinstance(raw, dict) else raw
    pw = hash_pw(DEFAULT_PASSWORD)   # 同法巴版：預設密碼只雜湊一次
    now = clock.now_iso()
    out: dict[str, dict] = {}
    for it in items:
        out[it["user_id"]] = {
            "user_id": it["user_id"], "name": it["name"], "email": it["email"].strip().lower(),
            "contact_email": "", "ext": "", "title": it.get("title", ""),
            "avatar_color": it.get("avatar_color") if it.get("avatar_color") in COLORS else COLORS[0],
            "role": it["role"], "perm": it["perm"],
            "pw": pw, "pw_changed_at": None, "updated_at": now, "logins": [],
        }
    return out


def _write(accounts: dict[str, dict]) -> None:
    path = accounts_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"items": list(accounts.values())}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


FAKE_SUFFIXES = ("（虛構）", "(虛構)")


def _strip_fake_suffix(accounts: dict[str, dict]) -> int:
    """F-254 一次性轉換：舊帳號檔的姓名結尾「（虛構）」／「(虛構)」去掉（只動 name）。回傳轉換幾個。"""
    n = 0
    for u in accounts.values():
        name = str(u.get("name") or "")
        for suf in FAKE_SUFFIXES:
            if name.endswith(suf) and name[: -len(suf)].strip():
                u["name"] = name[: -len(suf)].rstrip()
                n += 1
                break
    if n:
        print(f"[auth] 已轉換 {n} 個帳號姓名", flush=True)
    return n


def _load() -> dict[str, dict]:
    path = accounts_path()
    if path.is_file():
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = raw["items"] if isinstance(raw, dict) else raw
        accounts = {u["user_id"]: u for u in items}
        if _strip_fake_suffix(accounts):
            try:
                _write(accounts)
            except OSError as exc:
                print(f"[auth] 帳號檔寫入失敗：{type(exc).__name__}", flush=True)
        return accounts
    accounts = _seed()
    try:
        _write(accounts)
    except OSError as exc:  # 唯讀檔案系統：帳號只在記憶體（demo 穩定優先）
        print(f"[auth] 帳號檔寫入失敗：{type(exc).__name__}", flush=True)
    return accounts


def _all() -> dict[str, dict]:
    global _accounts
    with _lock:
        if _accounts is None:
            _accounts = _load()
        return _accounts


def reload() -> None:
    """重新從檔案載入（模擬重啟；沒有檔案就重建示範帳號）。"""
    global _accounts
    with _lock:
        _accounts = None
        _all()


# ---------- 內部用（含 pw） ----------

def get(user_id: str) -> dict | None:
    """帳號（含 pw）的副本；改完用 put() 存回。"""
    with _lock:
        u = _all().get(user_id)
        return copy.deepcopy(u) if u else None


def by_email(email: str) -> dict | None:
    email = (email or "").strip().lower()
    with _lock:
        u = next((x for x in _all().values() if x.get("email") == email), None)
        return copy.deepcopy(u) if u else None


def put(user: dict) -> None:
    with _lock:
        accounts = _all()
        accounts[user["user_id"]] = copy.deepcopy(user)
        try:
            _write(accounts)
        except OSError as exc:
            print(f"[auth] 帳號檔寫入失敗：{type(exc).__name__}", flush=True)


def all_users() -> list[dict]:
    """全部帳號（含 pw）的副本，依示範帳號順序。"""
    with _lock:
        return [copy.deepcopy(u) for u in _all().values()]


def add_login(user: dict, device: str) -> dict:
    """登入成功：記一筆 {ts, device}，新的在前、最多 10 筆。"""
    user["logins"] = ([{"ts": clock.now_iso(), "device": device}] + list(user.get("logins") or []))[:KEEP_LOGINS]
    put(user)
    return user


# ---------- 對外（不含 pw） ----------

def pub(user: dict) -> dict:
    """對外：不含密碼雜湊與登入紀錄（同法巴版 pub）。"""
    return {k: copy.deepcopy(v) for k, v in user.items() if k not in ("pw", "logins")}


def safe(user: dict) -> dict:
    """不含密碼雜湊、含登入紀錄（request.state.user 與 list_accounts 用）。"""
    return {k: copy.deepcopy(v) for k, v in user.items() if k != "pw"}


def list_accounts() -> list[dict]:
    """全部帳號，不含 pw、含 logins（給首頁 GET /api/home 算「今天 N 人登入」等用）。"""
    return [safe(u) for u in all_users()]
