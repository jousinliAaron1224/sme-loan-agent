"""5P 與內部評等（F-61、T-HN-047、README 13.5.5；示範內規，評分表是工程預設）。

每個 P 0～100 分（各評分項目的滿分加總 100），總分＝Σ 分數 × policy["score_weights"]，
再查 policy["rating_table"]（總分下限 → 評等 1 最好～10）與 rate_bands_by_rating 得示範利率區間。
每個項目都有 {item, points, max_points, reason, fact_id, fact}：fact_id 指出數字從哪個工具結果來，fact 是那個值。

results（score_credit 的第三個參數）放各工具最新結果；缺的會從 store 重算：
  financials（analyze_financials）、crossval（cross_validate）、need（estimate_credit_need）、
  collateral（evaluate_collateral）、external（get_external_checks）；
  另外可選 case（套過 case_override 的案件）、amount（RM 改過的建議額度，沒給就用 need.requested）。
"""
from __future__ import annotations

from datetime import date

from .collateral import evaluate_collateral
from .crossval import cross_validate
from .external import get_external_checks
from .financials import analyze_financials
from .need import estimate_credit_need
from .store import CreditStore

P_KEYS = ("people", "purpose", "payment", "protection", "perspective")
P_LABELS = {"people": "借款戶（People）", "purpose": "資金用途（Purpose）", "payment": "還款來源（Payment）",
            "protection": "債權保障（Protection）", "perspective": "授信展望（Perspective）"}


def _item(item: str, points: int, max_points: int, reason: str, fact_id: str, fact) -> dict:
    return {"item": item, "points": int(points), "max_points": max_points, "reason": reason, "fact_id": fact_id,
            "fact": fact}


def rating_for(total: float, policy: dict) -> int:
    for row in sorted(policy.get("rating_table") or [], key=lambda r: -r["min_score"]):
        if total >= row["min_score"]:
            return int(row["rating"])
    return 10


def _people(case, borrower, external, as_of_year) -> list[dict]:
    years = as_of_year - int(borrower.get("founded_year") or as_of_year)
    pts = 30 if years >= 10 else 22 if years >= 5 else 15 if years >= 3 else 8
    out = [_item("成立年數", pts, 30, f"成立 {years} 年（≥10 年 30、≥5 年 22、≥3 年 15、其他 8）",
                 "borrower.founded_year", borrower.get("founded_year"))]
    jcic = external.get("jcic") or {}
    rp = jcic.get("responsible_person") or {}
    if rp.get("bounced_checks_12m"):
        pts, why = 0, "負責人近 12 個月有退票"
    elif rp.get("overdue_12m"):
        pts, why = 15, f"負責人近 12 個月有 {rp['overdue_12m']} 次延遲繳款"
    else:
        pts, why = 30, "負責人近 12 個月無逾期、無退票"
    out.append(_item("負責人聯徵", pts, 30, why, "external.jcic.responsible_person.overdue_12m", rp.get("overdue_12m", 0)))
    if jcic.get("rejected_account"):
        pts, why = 0, "企業為拒絕往來戶"
    elif jcic.get("overdue_12m") or jcic.get("bounced_checks_12m"):
        pts, why = 5, "企業近 12 個月有逾期或退票"
    else:
        pts, why = 20, "企業近 12 個月無逾期、無退票"
    out.append(_item("企業聯徵", pts, 20, why, "external.jcic.overdue_12m", jcic.get("overdue_12m", 0)))
    open_suits = [s for s in external.get("lawsuits") or [] if s.get("status") not in ("已和解", "已結案", "勝訴確定")]
    n = len(open_suits) + len(external.get("penalties") or [])
    out.append(_item("訴訟與裁罰", max(0, 20 - 7 * n), 20, f"進行中訴訟與裁罰共 {n} 件（每件扣 7 分）",
                     "external.lawsuits+penalties", n))
    return out


def _purpose(case, need, amount, policy) -> list[dict]:
    code = case.get("purpose_code")
    forbidden = {p["code"] for p in policy.get("forbidden_purposes") or []}
    pts = 0 if code in forbidden else {"inventory_purchase": 50, "payroll_and_operations": 50, "equipment": 45,
                                       "refinance_disclosed": 30}.get(code, 30)
    out = [_item("用途類型", pts, 50, f"用途代碼 {code}（營運週轉、備料 50；設備 45；已揭露借新還舊 30；禁止用途 0）",
                 "case.purpose_code", code)]
    if case.get("facility_type") == "working_capital":
        cap = need.get("wc_cap") or 0
        ratio = round(amount / cap, 4) if cap else None
        if ratio is None:
            pts, why = 0, "週轉金建議上限為 0"
        elif ratio <= 1.0:
            pts, why = 50, "申請額度在週轉金建議上限以內"
        elif ratio <= policy.get("wc_warn_ratio", 1.2):
            pts, why = 35, "申請額度略高於建議上限（≤ 120%）"
        elif ratio <= policy.get("wc_block_ratio", 1.5):
            pts, why = 20, "申請額度高於建議上限（≤ 150%）"
        else:
            pts, why = 5, "申請額度超過建議上限 150%"
        out.append(_item("額度／週轉金建議上限", pts, 50, why, "need.request_to_cap", ratio))
    else:
        ltr = need.get("loan_to_revenue")
        pts = 50 if ltr is not None and ltr <= 0.2 else 35 if ltr is not None and ltr <= policy.get(
            "max_loan_to_revenue", 0.4) else 10
        out.append(_item("營授比", pts, 50, "中長期授信看營授比（≤20% 50、≤40% 35、其他 10）", "need.loan_to_revenue", ltr))
    return out


def _payment(fin, crossval, need) -> list[dict]:
    years = fin.get("years") or []
    last = years[-1] if years else {}
    ic = last.get("interest_coverage")
    pts = 30 if ic is None or ic >= 8 else 22 if ic >= 4 else 12 if ic >= 2 else 0
    out = [_item("利息保障倍數", pts, 30, "≥8 倍或無利息 30、≥4 倍 22、≥2 倍 12、其他 0",
                 f"financials.{last.get('year')}.interest_coverage", ic)]
    dscr = need.get("dscr")
    if dscr is not None:
        pts = 20 if dscr >= 1.5 else 14 if dscr >= 1.2 else 6 if dscr >= 1.0 else 0
        out.append(_item("DSCR", pts, 20, "≥1.5 20、≥1.2 14、≥1.0 6、其他 0", "need.dscr", dscr))
    else:
        nm = last.get("net_margin")
        pts = 0 if nm is None or nm < 0 else 20 if nm >= 0.10 else 14 if nm >= 0.05 else 8
        out.append(_item("淨利率（短期授信不算 DSCR）", pts, 20, "≥10% 20、≥5% 14、≥0 8、虧損 0",
                         f"financials.{last.get('year')}.net_margin", nm))
    growths = [y.get("revenue_growth") for y in years if y.get("revenue_growth") is not None]
    worst = min(growths) if growths else None
    pts = 20 if worst is None or worst >= -0.05 else 12 if worst >= -0.15 else 4
    out.append(_item("營收穩定度", pts, 20, "各年營收成長率最差值 ≥ −5% 20、≥ −15% 12、其他 4",
                     "financials.revenue_growth.min", worst))
    h, m, l = crossval.get("high_count", 0), crossval.get("medium_count", 0), crossval.get("low_count", 0)
    pts = max(0, 30 - 12 * h - 5 * m - 2 * l)
    out.append(_item("三流交叉驗證疑點", pts, 30, f"high {h} 個（各扣 12）、medium {m} 個（各扣 5）、low {l} 個（各扣 2）",
                     "crossval.high_count", h))
    return out


def _protection(collateral, case) -> list[dict]:
    cov = collateral.get("coverage_ratio")
    pts = 0 if not cov else 70 if cov >= 1 else 56 if cov >= 0.8 else 35 if cov >= 0.5 else 20
    out = [_item("擔保與信保涵蓋率", pts, 70, "(擔保放款值＋信保金額)／額度：≥100% 70、≥80% 56、≥50% 35、>0 20、無 0",
                 "collateral.coverage_ratio", cov)]
    g = len(case.get("guarantors") or [])
    out.append(_item("保證人", 30 if g else 10, 30, f"保證人 {g} 位（有 30、無 10）", "case.guarantors", g))
    return out


def _perspective(borrower, fin, policy) -> list[dict]:
    ind = (policy.get("industries") or {}).get(borrower.get("industry_code"), {})
    outlook = int(ind.get("outlook_score", 50))
    out = [_item("產業展望", int(round(outlook * 0.6)), 60, f"{ind.get('label', '產業')}示範展望分 {outlook} × 0.6",
                 f"policy.industries.{borrower.get('industry_code')}.outlook_score", outlook)]
    years = fin.get("years") or []
    g = years[-1].get("revenue_growth") if years else None
    pts = 5 if g is None else 40 if g >= 0.10 else 30 if g >= 0 else 15 if g >= -0.10 else 5
    out.append(_item("營收趨勢", pts, 40, "最近一年營收成長 ≥10% 40、≥0 30、≥ −10% 15、其他 5",
                     f"financials.{years[-1]['year'] if years else ''}.revenue_growth", g))
    return out


def score_credit(store: CreditStore, case_id: str, results: dict | None = None) -> dict:
    results = results or {}
    policy = store.policy
    case = results.get("case") or store.case(case_id)
    override = {k: case[k] for k in ("requested_amount", "secured", "collateral_ids", "guarantors",
                                     "sme_guarantee_requested") if k in case}
    fin = results.get("financials") or analyze_financials(store, case_id)
    cv = results.get("crossval") or cross_validate(store, case_id)
    need = results.get("need") or estimate_credit_need(store, case_id, override)
    coll = results.get("collateral") or evaluate_collateral(store, case_id, override)
    ext = results.get("external") or get_external_checks(store, case_id)
    amount = int(results.get("amount") or need.get("requested") or case.get("requested_amount") or 0)
    borrower = store.borrower(case["customer_id"])
    weights = policy.get("score_weights") or {}
    as_of_year = date.fromisoformat(store.as_of).year
    parts = {
        "people": _people(case, borrower, ext, as_of_year),
        "purpose": _purpose(case, need, amount, policy),
        "payment": _payment(fin, cv, need),
        "protection": _protection(coll, case),
        "perspective": _perspective(borrower, fin, policy),
    }
    scores = {}
    total = 0.0
    for k in P_KEYS:
        s = sum(i["points"] for i in parts[k])
        w = float(weights.get(k, 0.2))
        scores[k] = {"label": P_LABELS[k], "score": s, "weight": w, "items": parts[k]}
        total += s * w
    total = round(total, 2)
    rating = rating_for(total, policy)
    band = (policy.get("rate_bands_by_rating") or {}).get(str(rating), [None, None])
    return {"case_id": case_id, "amount": amount, "scores": scores, "total": total, "rating": rating,
            "rate_band": list(band), "note": "示範內規評分表；評等與利率區間為建議，不代表核貸決定"}
