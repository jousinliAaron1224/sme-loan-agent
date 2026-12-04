"""營運週轉金與額度試算（F-59、T-HN-042、README 13.5.4，工程預設）。

1. 預估年營收＝最近一年營收 ×（1＋min(近一年成長率, growth_cap)）；
   **有 X-01 或 X-02 疑點時**，改用最近一年 401 銷項合計，成長率也用 401 算。
2. 營運週轉天數＝DSO＋DIO－DPO（DSO 用財報營收；DIO、DPO 用銷貨成本；小於 0 當 0）。
3. 營運週轉金需求＝預估營收／365 × 營運週轉天數。
4. 安全現金＝safe_cash_months（1）個月營業支出＝(銷貨成本＋營業費用)／12；超額現金＝max(0, 現金－安全現金)。
5. 週轉金建議上限 wc_cap＝max(0, 需求－現有短期借款（本行＋他行）－超額現金)。
6. 申請／上限 request_to_cap＝申請額度／wc_cap（wc_cap＝0 → None）。
7. 營授比 loan_to_revenue＝(本行既有貸款＋他行借款＋本案)／最近一年營收。
8. 中長期（capex、term_loan）：DSCR＝(淨利＋折舊＋利息費用)／年還本付息額；
   年還本付息額＝本案依 dscr_rate_assumption（3%）按月本息平均攤還的年付款＋本行既有貸款年付款。短期週轉金 dscr＝None。
每個中間值都放進 steps（一筆一個 fact），報告與審查員都能引用。金額整數、比率 4 位小數、天數 1 位小數。
"""
from __future__ import annotations

from .crossval import cross_validate, vat_annual as _vat_annual
from .financials import days
from .store import CreditStore

MEDIUM_LONG = ("capex", "term_loan")


def _vat_get(vat_annual: dict, year: int):
    if year in vat_annual:
        return vat_annual[year]
    return vat_annual.get(str(year))


def annual_payment(principal: float, rate: float, months: int) -> float:
    """按月本息平均攤還的年付款。"""
    if principal <= 0 or months <= 0:
        return 0.0
    r = rate / 12
    if r == 0:
        return principal / months * 12
    monthly = principal * r / (1 - (1 + r) ** -months)
    return monthly * 12


def compute_need(fin_latest: dict, fin_prev: dict | None, vat_annual: dict, has_x01_x02: bool,
                 short_debt_bank: int, short_debt_other: int, requested: int, policy: dict, case: dict,
                 other_loans_total: int, bank_loans_total: int, existing_annual_debt_service: int = 0) -> dict:
    cap = float(policy.get("growth_cap", 0.15))
    y = fin_latest["year"]
    latest_rev = int(fin_latest["revenue"])
    fin_growth = latest_rev / fin_prev["revenue"] - 1 if fin_prev and fin_prev.get("revenue") else 0.0
    vat_latest, vat_prev = _vat_get(vat_annual, y), _vat_get(vat_annual, y - 1)
    use_vat = bool(has_x01_x02 and vat_latest)
    if use_vat:
        basis_rev = int(vat_latest)
        growth = vat_latest / vat_prev - 1 if vat_prev else fin_growth
        basis_label = f"{y} 年 401 銷項合計（有 X-01／X-02 疑點，改用 401）"
    else:
        basis_rev = latest_rev
        growth = fin_growth
        basis_label = f"{y} 年財報營收"
    applied = min(growth, cap)
    forecast = int(round(basis_rev * (1 + applied)))
    dso, dio, dpo = days(fin_latest)
    cycle_raw = (dso or 0) + (dio or 0) - (dpo or 0)
    cycle = max(0.0, cycle_raw)
    wc_need = int(round(forecast / 365 * cycle))
    existing_short = int(short_debt_bank) + int(short_debt_other)
    months = float(policy.get("safe_cash_months", 1))
    safe_cash = int(round((fin_latest["cogs"] + fin_latest["opex"]) / 12 * months))
    excess = max(0, int(fin_latest["cash"]) - safe_cash)
    wc_cap = max(0, wc_need - existing_short - excess)
    req = int(requested)
    request_to_cap = round(req / wc_cap, 4) if wc_cap > 0 else None
    ltr = round((int(bank_loans_total) + int(other_loans_total) + req) / latest_rev, 4) if latest_rev else None
    dscr = None
    debt_service = None
    facility = case.get("facility_type")
    if facility in MEDIUM_LONG:
        rate = float(policy.get("dscr_rate_assumption", 0.03))
        debt_service = int(round(annual_payment(req, rate, int(case.get("tenor_months") or 12)))) + \
            int(existing_annual_debt_service)
        cash_flow = int(fin_latest["net_income"] + fin_latest["depreciation"] + fin_latest["interest_expense"])
        dscr = round(cash_flow / debt_service, 4) if debt_service else None

    steps = [
        {"step": 1, "label": "預估基礎營收", "value": basis_rev, "formula": basis_label},
        {"step": 2, "label": "近一年成長率", "value": round(growth, 4),
         "formula": "401 銷項今年／去年－1" if use_vat else "財報營收今年／去年－1"},
        {"step": 3, "label": "採用成長率", "value": round(applied, 4), "formula": f"min(近一年成長率, {cap})"},
        {"step": 4, "label": "預估年營收", "value": forecast, "formula": "基礎營收 ×（1＋採用成長率）"},
        {"step": 5, "label": "DSO（天）", "value": None if dso is None else round(dso, 1), "formula": "應收帳款／營收×365"},
        {"step": 6, "label": "DIO（天）", "value": None if dio is None else round(dio, 1), "formula": "存貨／銷貨成本×365"},
        {"step": 7, "label": "DPO（天）", "value": None if dpo is None else round(dpo, 1), "formula": "應付帳款／銷貨成本×365"},
        {"step": 8, "label": "營運週轉天數", "value": round(cycle, 1), "formula": "DSO＋DIO－DPO（小於 0 當 0）"},
        {"step": 9, "label": "營運週轉金需求", "value": wc_need, "formula": "預估年營收／365 × 營運週轉天數"},
        {"step": 10, "label": "現有短期借款（本行＋他行）", "value": existing_short,
         "formula": f"本行 {int(short_debt_bank)}＋他行 {int(short_debt_other)}"},
        {"step": 11, "label": "安全現金", "value": safe_cash, "formula": f"(銷貨成本＋營業費用)／12 × {months:g} 個月"},
        {"step": 12, "label": "超額現金", "value": excess, "formula": "max(0, 現金－安全現金)"},
        {"step": 13, "label": "週轉金建議上限", "value": wc_cap, "formula": "max(0, 需求－現有短期借款－超額現金)"},
        {"step": 14, "label": "申請額度／建議上限", "value": request_to_cap, "formula": "申請額度／週轉金建議上限"},
        {"step": 15, "label": "營授比", "value": ltr, "formula": "(本行既有貸款＋他行借款＋本案)／最近一年營收"},
    ]
    if facility in MEDIUM_LONG:
        steps.append({"step": 16, "label": "DSCR", "value": dscr,
                      "formula": "(淨利＋折舊＋利息費用)／年還本付息額（本案＋本行既有貸款）"})
    return {
        "steps": steps,
        "forecast_revenue": forecast,
        "revenue_basis": "vat_401" if use_vat else "financials",
        "basis_revenue": basis_rev,
        "latest_revenue": latest_rev,
        "growth": round(growth, 4),
        "applied_growth": round(applied, 4),
        "dso": None if dso is None else round(dso, 1),
        "dio": None if dio is None else round(dio, 1),
        "dpo": None if dpo is None else round(dpo, 1),
        "cycle_days": round(cycle, 1),
        "wc_need": wc_need,
        "existing_short_debt": existing_short,
        "short_debt_bank": int(short_debt_bank),
        "short_debt_other": int(short_debt_other),
        "safe_cash": safe_cash,
        "excess_cash": excess,
        "wc_cap": wc_cap,
        "requested": req,
        "request_to_cap": request_to_cap,
        "bank_loans_total": int(bank_loans_total),
        "other_loans_total": int(other_loans_total),
        "loan_to_revenue": ltr,
        "annual_debt_service": debt_service,
        "dscr": dscr,
        "assumptions": {
            "growth_cap": cap, "safe_cash_months": months,
            "wc_warn_ratio": policy.get("wc_warn_ratio", 1.2), "wc_block_ratio": policy.get("wc_block_ratio", 1.5),
            "max_loan_to_revenue": policy.get("max_loan_to_revenue", 0.4),
            "dscr_rate_assumption": policy.get("dscr_rate_assumption", 0.03) if facility in MEDIUM_LONG else None,
            "note": "工程預設；有 X-01 或 X-02 疑點時預估營收改用 401 銷項",
        },
    }


def need_inputs(store: CreditStore, case: dict) -> dict:
    """從 store 組 compute_need 需要的輸入（estimate_credit_need 與合規檢查共用）。"""
    cid = case["customer_id"]
    fin = store.financials(cid)
    cv = cross_validate(store, case["case_id"])
    has = any(f["finding_id"] in ("X-01", "X-02") for f in cv["findings"])
    loans = store.bank_loans(cid)
    jcic = store.jcic(cid)
    others = jcic.get("other_bank_loans") or []
    return {
        "fin_latest": fin[-1], "fin_prev": fin[-2] if len(fin) > 1 else None,
        "vat_annual": _vat_annual(store.vat(cid)), "has_x01_x02": has,
        "short_debt_bank": sum(int(ln["outstanding"]) for ln in loans if "週轉金" in (ln.get("type") or "")),
        "short_debt_other": sum(int(o["balance"]) for o in others if o.get("short_term")),
        "other_loans_total": sum(int(o["balance"]) for o in others),
        "bank_loans_total": sum(int(ln["outstanding"]) for ln in loans),
        "existing_annual_debt_service": sum(int(ln.get("monthly_payment") or 0) * 12 for ln in loans),
    }


def estimate_credit_need(store: CreditStore, case_id: str, case_override: dict | None = None) -> dict:
    case = store.merged_case(case_id, case_override)
    inp = need_inputs(store, case)
    res = compute_need(inp["fin_latest"], inp["fin_prev"], inp["vat_annual"], inp["has_x01_x02"],
                       inp["short_debt_bank"], inp["short_debt_other"], int(case["requested_amount"]), store.policy,
                       case, inp["other_loans_total"], inp["bank_loans_total"], inp["existing_annual_debt_service"])
    return {"case_id": case_id, "customer_id": case["customer_id"], "facility_type": case.get("facility_type"),
            "has_x01_x02": inp["has_x01_x02"], **res}
