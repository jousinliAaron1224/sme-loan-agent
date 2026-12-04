"""企業開戶引擎（純函式）：實質受益人辨識、應備文件、內部計分。資料只來自客戶本次提供的內容。"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ...config import DATA_DIR

BASE = DATA_DIR / "biz-account"


@lru_cache(maxsize=1)
def policy() -> dict:
    return json.loads((BASE / "policy.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def documents() -> dict[str, dict]:
    return {d["code"]: d for d in json.loads((BASE / "documents.json").read_text(encoding="utf-8"))["items"]}


def identify_ubo(shareholders: list[dict], officers: list[str], exempt: bool = False, threshold: float | None = None) -> dict:
    """shareholders：[{name, pct, natural}]；法人股東可帶 holders（其股東，算一層間接持股）。
    回 {method: ownership|senior_management|exempt, owners:[{name, pct}]}。持股要「超過」門檻，等於不算。"""
    if exempt:
        return {"method": "exempt", "owners": []}
    th = policy()["ubo_threshold_pct"] if threshold is None else threshold
    pct: dict[str, float] = {}
    for h in shareholders:
        p = float(h.get("pct") or 0)
        if h.get("natural", True):
            pct[h["name"]] = pct.get(h["name"], 0) + p
        for sub in h.get("holders") or []:  # 法人股東的自然人股東：間接持股＝相乘（一層）
            if sub.get("natural", True):
                pct[sub["name"]] = pct.get(sub["name"], 0) + p * float(sub.get("pct") or 0) / 100
    owners = [{"name": n, "pct": round(p, 1)} for n, p in pct.items() if p > th + 1e-9]
    if owners:
        return {"method": "ownership", "owners": sorted(owners, key=lambda x: -x["pct"])}
    return {"method": "senior_management", "owners": [{"name": n, "pct": None} for n in officers if n]}


def aml_risk(answers: dict, capital: int | None = None, months_since_founded: int | None = None) -> str:
    """示範內規計分：low／medium／high。只供內部決定文件，不回傳客戶端。"""
    r = policy()["risk"]
    w = r["weights"]
    score = 0
    score += w["offshore"] if answers.get("offshore") == "有" else 0
    score += w["pep"] if answers.get("pep") == "是" else 0
    score += w["cash"] if answers.get("cash") == "有" else 0
    if months_since_founded is not None and months_since_founded < r["new_company_months"]:
        score += w["new_company"]
    vol = next((o for o in policy()["volume_options"] if o["label"] == answers.get("volume")), None)
    if capital and vol and vol["max"] is None and capital * r["volume_capital_ratio"] < 10_000_000:
        score += w["volume_mismatch"]  # 每月往來 1,000 萬元以上，資本額卻很小
    return "high" if score >= r["high_from"] else "medium" if score >= r["medium_from"] else "low"


def refuse_reasons(info: dict) -> list[str]:
    """婉拒情形的內部檢查（示範）：拒絕提供身分文件、文件均為影本等。客戶端只顯示「將由本行人員與您聯繫」。"""
    out = []
    if info.get("refuse_id_docs"):
        out.append("refuse_id_docs")
    if info.get("copies_only"):
        out.append("copies_only")
    return out


def document_checklist(org_type: str, ubo: dict, rep: str, agent: bool = False, risk: str = "low") -> list[str]:
    """依組織型態、實質受益人、辦理人、內部計分產生文件代碼（順序固定）。"""
    codes = ["BA01", "BA04", "BA06", "BA07"]
    if org_type in ("有限公司", "股份有限公司"):
        codes.append("BA02")
        if org_type == "股份有限公司":
            codes.append("BA03")
    else:
        codes.append("BA08")
        if org_type == "合夥":
            codes += ["BA09", "BA10"]
    if any(o["name"] != rep for o in ubo.get("owners", [])):
        codes.append("BA05")
    if agent:
        codes += ["BA11", "BA12"]
    if risk == "high":
        codes.append("BA13")
    return sorted(codes)


def business_days(start: str, n: int) -> list[str]:
    """start 之後的 n 個工作天（YYYY-MM-DD）。"""
    from datetime import date, timedelta
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            out.append(d.isoformat())
    return out
