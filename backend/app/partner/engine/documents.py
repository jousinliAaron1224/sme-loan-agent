"""文件清單與齊備檢查（D01–D10，依據 KB-CR-03）。"""
from __future__ import annotations

from datetime import date

GROUPS = ["銀行表格", "記帳士或會計師", "公司自備"]


def flags(case: dict, total_credit: int, policy: dict) -> dict:
    return {"always": True, "secured": bool(case.get("secured")),
            "audited_threshold": total_credit >= policy["audited_fs_threshold"],
            "sme_guarantee": bool(case.get("sme_guarantee_requested")), "guarantor": bool(case.get("guarantors"))}


REASONS = {"always": "每件申請必備", "secured": "有擔保品之方案", "audited_threshold": "總授信達 3,000 萬元",
           "sme_guarantee": "申請信保之方案", "guarantor": "有保證人"}


def latest_vat_periods(today: str, n: int) -> list[str]:
    """到 today 為止應該已申報的最近 n 期（單月 15 日前申報前兩個月）。新到舊。"""
    d = date.fromisoformat(today)
    out: list[str] = []
    y, b = d.year, 6
    while len(out) < n:
        due = date(y + 1, 1, 15) if b == 6 else date(y, b * 2 + 1, 15)
        if due <= d:
            out.append(f"{y}-{b * 2 - 1:02d}/{b * 2:02d}")
        b -= 1
        if b == 0:
            y, b = y - 1, 6
    return out


def plain_period(p: str) -> str:
    y, m = p.split("-")
    a, b = m.split("/")
    return f"{y} 年 {int(a)}–{int(b)} 月"


def span(periods: list[str]) -> str:
    """連續的 401 期別合成一段：["2026-05/06", "2026-07/08"] → 2026 年 5–8 月。"""
    ps = sorted(periods)
    if not ps:
        return ""
    y0, y1 = ps[0][:4], ps[-1][:4]
    a, b = int(ps[0][5:7]), int(ps[-1][8:10])
    return f"{y0} 年 {a}–{b} 月" if y0 == y1 and b - a + 1 == 2 * len(ps) else "、".join(plain_period(x) for x in ps)


def mismatch(plain: dict, doc: dict, today: str) -> tuple[str, str]:
    """(已上傳的內容, 應有的內容)：給畫面與對話說明哪裡不對。"""
    rule = plain.get("freshness") or {}
    if rule.get("kind") == "vat_periods":
        return span(doc.get("periods") or []), span(latest_vat_periods(today, rule["count"]))
    if rule.get("kind") == "months" and doc.get("date"):
        return f"文件日期 {doc['date']}", f"{rule['max']} 個月內"
    return "", ""


def freshness(plain: dict, doc: dict, today: str) -> tuple[bool, str]:
    """(是否有效, 缺少的期別)。"""
    rule = plain.get("freshness") or {}
    kind = rule.get("kind")
    if kind == "vat_periods":
        need = latest_vat_periods(today, rule["count"])
        lack = [p for p in need if p not in (doc.get("periods") or [])]
        return not lack, "、".join(plain_period(p) for p in sorted(lack))
    if kind == "months" and doc.get("date"):
        d, t = date.fromisoformat(doc["date"]), date.fromisoformat(today)
        months = (t.year - d.year) * 12 + t.month - d.month
        return months <= rule["max"], f"{rule['max']} 個月內"
    return True, ""


def checklist(case: dict, docs: dict, policy: dict, plain: dict, today: str, total_credit: int) -> dict:
    """case：套過方案的案件；docs：{code: {file, date, periods}}。"""
    fl = flags(case, total_credit, policy)
    extra = set(case.get("documents_extra") or [])
    items = []
    for d in policy["documents"]:
        if not (fl.get(d["when"]) or d["code"] in extra):
            continue
        p, doc = plain[d["code"]], docs.get(d["code"])
        status, lack, got, need = "missing", "", "", ""
        if doc:
            ok, lack = freshness(p, doc, today)
            status = "received" if ok else "expired"
            got, need = mismatch(p, doc, today) if not ok else ("", "")
        period = lack or "、".join(plain_period(x) for x in sorted(latest_vat_periods(today, 2)))
        items.append({"code": d["code"], "name": p["name"], "plain_name": p["plain_name"], "desc": p.get("desc", ""), "where": p["where"],
                      "group": p["group"], "prefill": p.get("prefill", False), "status": status,
                      "reason": REASONS[d["when"]], "basis": d["basis"], "file": (doc or {}).get("file"),
                      "lack": lack, "got": got, "need": need, "todo": "" if status == "received" else p["ask"].format(period=period)})
    missing = [i for i in items if i["status"] == "missing"]
    expired = [i for i in items if i["status"] == "expired"]
    return {"items": items, "missing": len(missing), "expired": len(expired),
            "received": len(items) - len(missing) - len(expired), "total": len(items),
            "complete": not missing and not expired, "total_credit": total_credit}
