"""5P 評分（依 policy["score_weights"]）。每個項目附理由與出處。燈號：≥70 綠、≥50 黃、其餘紅；
任一項目得分低於三成時最多黃燈，一成以下為紅燈。"""
from __future__ import annotations

from .text import pct, wan

KEYS = ("people", "purpose", "payment", "protection", "perspective")
LABELS = {"people": "借款戶 People", "purpose": "資金用途 Purpose", "payment": "還款來源 Payment",
          "protection": "債權保障 Protection", "perspective": "授信展望 Perspective"}
PLAIN = {"people": "借款戶信用", "purpose": "資金用途", "payment": "還款來源", "protection": "債權保障", "perspective": "授信展望"}
NOTE = {"people": "公司與負責人的信用紀錄", "purpose": "借款的具體用途", "payment": "償還借款的資金來源", "protection": "擔保品與保證",
        "perspective": "產業與營運前景"}


def light_of(score: float) -> str:
    return "green" if score >= 70 else "yellow" if score >= 50 else "red"


def _i(key, label, pts, mx, reason, source):
    return {"key": key, "label": label, "points": int(pts), "max": mx, "reason": reason, "source": source,
            "light": light_of(pts / mx * 100)}


def coverage(case: dict, collaterals: list[dict], ratio: float, policy: dict) -> dict:
    items = [{"type": c["type"], "description": c["description"], "owner": c["owner"], "lien_rank": c["lien_rank"],
              "appraised": c["appraised_value"], "ltv": policy["collateral_ltv"].get(c["type"], 0),
              "loan_value": round(c["appraised_value"] * policy["collateral_ltv"].get(c["type"], 0))} for c in collaterals]
    amt = int(case["requested_amount"])
    g = round(amt * ratio) if case.get("sme_guarantee_requested") else 0
    total = sum(i["loan_value"] for i in items) + g
    return {"items": items, "guarantee_ratio": ratio if g else 0, "guaranteed": g, "covered": total,
            "ratio": round(total / amt, 4) if amt else 0}


def score(case: dict, borrower: dict, jcic: dict, external: dict, fin_rows: list[dict], crossval: dict, need: dict,
          cov: dict, policy: dict, today: str) -> dict:
    last = fin_rows[-1]
    years = int(today[:4]) - int(borrower["founded_year"])
    rp = jcic["responsible_person"]
    parts: dict[str, list[dict]] = {}

    late, bounced = rp["overdue_12m"], rp["bounced_checks_12m"]
    bad = jcic["overdue_12m"] + jcic["bounced_checks_12m"]
    suits = [s for s in external["lawsuits"] if s["status"] not in ("已和解", "已結案")]
    n_ext = len(suits) + len(external["penalties"])
    parts["people"] = [
        _i("years", "成立年數", 30 if years >= 10 else 22 if years >= 5 else 15 if years >= 3 else 8, 30,
           f"成立 {years} 年", "公司登記資料"),
        _i("owner_credit", "負責人信用", 0 if bounced else 15 if late else 30, 30,
           f"近 12 個月退票 {bounced} 次、延遲繳款 {late} 次", "聯徵"),
        _i("company_credit", "企業信用", 0 if jcic["rejected_account"] else 5 if bad else 20, 20,
           f"近 12 個月逾期或退票 {bad} 次", "聯徵"),
        _i("external", "訴訟與裁罰", max(0, 20 - 7 * n_ext), 20, f"進行中訴訟與裁罰 {n_ext} 件", "公開資訊")]

    forbidden = {p["code"] for p in policy["forbidden_purposes"]}
    code = case["purpose_code"]
    parts["purpose"] = [_i("purpose", "用途類型", 0 if code in forbidden else 45 if code == "equipment" else 50, 50,
                           case["purpose_text"], "授信申請書")]
    if need["is_wc"]:
        r = need["request_to_cap"]
        pts = 0 if r is None else 50 if r <= 1 else 35 if r <= policy["wc_warn_ratio"] else 20 if r <= policy[
            "wc_block_ratio"] else 5
        parts["purpose"].append(_i("cap", "申請額度與試算需求", pts, 50,
                                   f"申請 {wan(need['requested'])}，試算需求 {wan(need['wc_cap'])}", "財報、401、聯徵"))
    else:
        r = need["loan_to_revenue"]
        parts["purpose"].append(_i("ltr", "總借款占營收", 50 if r <= 0.2 else 35 if r <= policy["max_loan_to_revenue"] else 10,
                                   50, f"總借款占年營收 {pct(r)}", "財報、聯徵"))

    ic = last["interest_coverage"]
    growths = [r["revenue_growth"] for r in fin_rows if r["revenue_growth"] is not None]
    worst = min(growths)
    parts["payment"] = [_i("icr", "利息保障倍數", 30 if ic is None or ic >= 8 else 22 if ic >= 4 else 12 if ic >= 2 else 0, 30,
                           f"{last['year']} 年 {ic:.1f} 倍" if ic is not None else "無利息費用", "財報")]
    if need["dscr"] is not None:
        d = need["dscr"]
        parts["payment"].append(_i("dscr", "DSCR", 20 if d >= 1.5 else 14 if d >= 1.2 else 6 if d >= 1 else 0, 20,
                                   f"DSCR {d:.2f} 倍", "財報"))
    else:
        nm = last["net_margin"]
        parts["payment"].append(_i("margin", "淨利率", 20 if nm >= .1 else 14 if nm >= .05 else 8 if nm >= 0 else 0, 20,
                                   f"{last['year']} 年淨利率 {pct(nm)}", "財報"))
    parts["payment"] += [
        _i("stable", "營收穩定度", 20 if worst >= -.05 else 12 if worst >= -.15 else 4, 20, f"近三年最低營收成長 {pct(worst)}", "財報"),
        _i("crossval", "交叉比對", max(0, 30 - 12 * crossval["high"] - 5 * crossval["medium"] - 2 * crossval["low"]), 30,
           f"{len(crossval['findings'])} 項有差異", "財報、401、存摺")]

    c = cov["ratio"]
    g = len(case.get("guarantors") or [])
    parts["protection"] = [
        _i("cover", "擔保與信保涵蓋", 70 if c >= 1 else 56 if c >= .8 else 35 if c >= .5 else 20 if c else 0, 70,
           f"涵蓋申請額度 {pct(c, 0)}", "擔保品資料、信保規則"),
        _i("guarantor", "保證人", 30 if g else 10, 30, f"{g} 位", "保證人資料")]

    ind = policy["industries"].get(borrower["industry_code"], {"outlook_score": 50})
    rg = last["revenue_growth"]
    parts["perspective"] = [
        _i("industry", "產業展望", round(ind["outlook_score"] * .6), 60, f"{borrower['industry_label']}景氣{'樂觀' if ind['outlook_score'] >= 65 else '中性' if ind['outlook_score'] >= 55 else '保守'}",
           "產業概況"),
        _i("trend", "營收趨勢", 40 if rg >= .1 else 30 if rg >= 0 else 15 if rg >= -.1 else 5, 40, f"{last['year']} 年營收成長 {pct(rg)}",
           "財報")]

    out, total = {}, 0.0
    for k in KEYS:
        s = sum(i["points"] for i in parts[k])
        lt = light_of(s)
        worst_item = min(i["points"] / i["max"] for i in parts[k])
        if worst_item <= .1:
            lt = "red"
        elif lt == "green" and worst_item < .3:
            lt = "yellow"
        total += s * policy["score_weights"][k]
        out[k] = {"label": LABELS[k], "plain": PLAIN[k], "score": s, "light": lt, "items": parts[k]}
    cnt = {c: sum(v["light"] == c for v in out.values()) for c in ("red", "yellow", "green")}
    return {"parts": out, "total": round(total, 1), "lights": cnt}
