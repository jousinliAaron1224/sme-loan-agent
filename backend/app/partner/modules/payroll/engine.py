"""薪資轉帳引擎（純函式）：身分證檢查碼、名單檢核、示範媒體檔、遮罩。資料只來自客戶上傳的名單與本次輸入。"""
from __future__ import annotations

import csv
import json
import re
from functools import lru_cache

from ...config import DATA_DIR

BASE = DATA_DIR / "payroll"
LETTER = dict(A=10, B=11, C=12, D=13, E=14, F=15, G=16, H=17, I=34, J=18, K=19, L=20, M=21, N=22, O=35, P=23, Q=24, R=25, S=26, T=27, U=28, V=29,
              W=32, X=30, Y=31, Z=33)


@lru_cache(maxsize=1)
def policy() -> dict:
    return json.loads((BASE / "policy.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def media_format() -> dict:
    return json.loads((BASE / "media_format.json").read_text(encoding="utf-8"))


def sample_roster() -> list[dict]:
    with open(BASE / "sample_roster.csv", encoding="utf-8") as f:
        return [{**r, "amount": int(r["amount"])} for r in csv.DictReader(f)]


def id_valid(s: str) -> bool:
    """身分證字號（第 2 碼 1／2）或新式居留證號（第 2 碼 8／9），依內政部規則驗檢查碼。"""
    s = (s or "").upper()
    if not re.fullmatch(r"[A-Z][1289]\d{8}", s):
        return False
    n = LETTER[s[0]]
    total = n // 10 + (n % 10) * 9 + sum(int(d) * w for d, w in zip(s[1:9], range(8, 0, -1))) + int(s[9])
    return total % 10 == 0


def mask_id(s: str) -> str:
    return f"{s[:3]}****{s[-3:]}" if len(s or "") >= 6 else "****"


def mask_account(s: str) -> str:
    return f"****{s[-4:]}" if len(s or "") >= 4 else "****"


def mask_name(s: str) -> str:
    return s[0] + "○" + s[2:] if len(s or "") >= 3 else (s[0] + "○" if len(s or "") == 2 else s)


def check_roster(rows: list[dict]) -> dict:
    """回 {rows:[{no, errors}], issues:[{title, text, rows}], ok, count, total, own, other}。列號從 1 開始。"""
    p = policy()
    errs: dict[int, list[str]] = {i: [] for i in range(1, len(rows) + 1)}
    issues: list[dict] = []

    def add(title, no, text):
        errs[no].append(title)
        hit = next((x for x in issues if x["title"] == title and x["text"] == text), None)
        if hit:
            hit["rows"].append(no)
        else:
            issues.append({"title": title, "text": text, "rows": [no]})
    seen_acct: dict[str, list[int]] = {}
    seen_id: dict[str, list[int]] = {}
    for no, r in enumerate(rows, 1):
        if not id_valid(r.get("id_no", "")):
            add("身分證字號格式", no, "檢查碼不符" if re.fullmatch(r"[A-Za-z][1289]\d{8}", r.get("id_no", "")) else "格式不符")
        if not re.fullmatch(r"\d{3}", str(r.get("bank", ""))) or not re.fullmatch(r"\d{4}", str(r.get("branch", ""))):
            add("銀行與分行代號格式", no, "銀行代號須為 3 碼、分行代號須為 4 碼")
        if not re.fullmatch(r"\d{10,16}", str(r.get("account", ""))):
            add("帳號格式", no, "帳號須為 10 至 16 碼數字")
        amt = int(r.get("amount") or 0)
        if amt <= 0:
            add("金額異常", no, "實發金額為 0")
        elif amt > p["single_max"]:
            add("金額異常", no, "單筆超過上限")
        seen_acct.setdefault(f"{r.get('bank')}-{r.get('account')}", []).append(no)
        seen_id.setdefault(str(r.get("id_no", "")).upper(), []).append(no)
    for nos in seen_acct.values():
        if len(nos) > 1:
            for no in nos:
                errs[no].append("帳號重複")
            issues.append({"title": "帳號重複", "text": "使用同一帳號", "rows": nos})
    for k, nos in seen_id.items():
        if k and len(nos) > 1:
            for no in nos:
                errs[no].append("身分證字號重複")
            issues.append({"title": "身分證字號重複", "text": "使用同一身分證字號", "rows": nos})
    ok = sum(1 for e in errs.values() if not e)
    own = sum(1 for r in rows if str(r.get("bank")) == p["own_bank"])
    return {"rows": [{"no": no, "errors": e} for no, e in errs.items()], "issues": issues, "ok": ok, "count": len(rows),
            "total": sum(int(r.get("amount") or 0) for r in rows), "own": own, "other": len(rows) - own}


def _field(v, n: int, num: bool = False, enc: str = "cp950") -> bytes:
    if num:
        return str(v).rjust(n, "0")[:n].encode(enc)
    b = str(v).encode(enc)[:n]
    return b + b" " * (n - len(b))


def media_file(tax_id: str, account: str, roc_date: str, memo: str, rows: list[dict]) -> list[bytes]:
    """示範固定長度媒體檔（每列 length 位元組）。名單有錯誤時不產生（丟 ValueError）。"""
    if check_roster(rows)["ok"] != len(rows):
        raise ValueError("名單尚有待確認項目")
    f = media_format()
    enc, L = f["encoding"], f["length"]

    def line(parts: list[bytes]) -> bytes:
        b = b"".join(parts)
        return b + b" " * (L - len(b))
    out = [line([b"H", _field(tax_id, 8, True), _field(account, 14, True), _field(roc_date, 7, True), _field(memo, 14, enc=enc)])]
    for i, r in enumerate(rows, 1):
        out.append(line([b"D", _field(i, 6, True), _field(r["bank"], 3, True), _field(r["branch"], 4, True), _field(r["account"], 16, True),
                         _field(int(r["amount"]), 13, True), _field(str(r["id_no"]).upper(), 10), _field(r["emp_no"], 10)]))
    out.append(line([b"T", _field(len(rows), 6, True), _field(sum(int(r["amount"]) for r in rows), 15, True)]))
    return out
