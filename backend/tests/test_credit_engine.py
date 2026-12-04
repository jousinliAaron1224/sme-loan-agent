"""授信計算引擎：T-HN-041 財務比率、042 週轉金與額度、043 三流交叉驗證、044 文件齊備、
046 同一人／同一關係人限額、047 5P 評等，以及核決層級、外部資料、擔保信保、規則版 AI 審查員。"""
import copy
import json
from pathlib import Path

import pytest

from app.credit.approval import approval_level
from app.credit.collateral import evaluate_collateral, sme_status
from app.credit.compliance import build_results
from app.credit.crossval import run_checks
from app.credit.documents import check_documents, required_documents
from app.credit.external import get_external_checks
from app.credit.financials import analyze_financials, ratios
from app.credit.limits import related_limits
from app.credit.masking import find_unmasked
from app.credit.need import annual_payment, compute_need, estimate_credit_need
from app.credit.reviewer import parse_llm_questions, rule_questions
from app.credit.scoring import rating_for, score_credit
from app.credit.store import CreditError, CreditStore, get_credit_store
from app.credit.terms import propose_terms

REPO = Path(__file__).resolve().parents[2]


def fresh_store() -> CreditStore:
    """可以改內容的獨立 store（不影響共用快取）。"""
    return CreditStore(REPO / "data" / "credit", REPO / "data" / "seed")


# 手算用的小型財報：流動資產 400、流動負債 200
FY = {"year": 2025, "revenue": 3650, "cogs": 1825, "opex": 1000, "depreciation": 100, "interest_expense": 50,
      "net_income": 675, "cash": 100, "receivables": 200, "inventory": 50, "other_current_assets": 50,
      "fixed_assets": 600, "total_assets": 1000, "payables": 100, "short_term_debt": 80,
      "other_current_liabilities": 20, "long_term_debt": 300, "equity": 500}
PREV = {**FY, "year": 2024, "revenue": 3000, "cogs": 1500, "receivables": 150}


# ---------------------------------------------------------------- T-HN-041
def test_T_HN_041_ratios_by_hand():
    r = ratios(FY, PREV)
    assert r["current_assets"] == 400 and r["current_liabilities"] == 200
    assert r["current_ratio"] == 2.0
    assert r["quick_ratio"] == 1.5                     # (100+200)/200
    assert r["debt_ratio"] == 0.5                      # (200+300)/1000
    assert r["ebit"] == 725                            # 3650-1825-1000-100
    assert r["interest_coverage"] == 14.5              # 725/50
    assert r["revenue_growth"] == round(3650 / 3000 - 1, 4)
    assert r["gross_margin"] == 0.5 and r["net_margin"] == round(675 / 3650, 4)
    assert r["dso"] == 20.0                            # 200/3650*365
    assert r["dio"] == 10.0                            # 50/1825*365
    assert r["dpo"] == 20.0                            # 100/1825*365
    assert r["cycle_days"] == 10.0
    assert r["working_capital"] == 200


def test_T_HN_041_zero_interest_and_no_prev():
    r = ratios({**FY, "interest_expense": 0})
    assert r["interest_coverage"] is None and r["revenue_growth"] is None


def test_T_HN_041_analyze_financials_cr001():
    res = analyze_financials(get_credit_store(), "CR-001")
    assert [y["year"] for y in res["years"]] == [2023, 2024, 2025]
    dso_flags = [f for f in res["flags"] if f["metric"] == "dso" and f["year"] == 2025]
    assert dso_flags and dso_flags[0]["change"] == 35.0
    json.dumps(res)


# ---------------------------------------------------------------- T-HN-042
def _need(**kw):
    args = dict(fin_latest=FY, fin_prev=PREV, vat_annual={2024: 3000, 2025: 3300}, has_x01_x02=False,
                short_debt_bank=0, short_debt_other=0, requested=100, policy={"growth_cap": 0.15},
                case={"facility_type": "working_capital", "tenor_months": 12}, other_loans_total=0, bank_loans_total=0)
    args.update(kw)
    return compute_need(**args)


def test_T_HN_042_formula_by_hand():
    n = _need(short_debt_bank=10, short_debt_other=5)
    # 營收成長 21.7% → 上限 15%；預估營收 3650×1.15 ≈ 4197
    forecast = round(3650 * (1 + 0.15))
    assert n["revenue_basis"] == "financials" and n["applied_growth"] == 0.15
    assert n["forecast_revenue"] == forecast and 4197 <= forecast <= 4198
    assert n["cycle_days"] == 10.0                                      # DSO 20＋DIO 10－DPO 20
    wc_need = round(forecast / 365 * 10)
    assert n["wc_need"] == wc_need == 115
    assert n["safe_cash"] == round((1825 + 1000) / 12) == 235
    assert n["excess_cash"] == 0                                        # 現金 100 < 安全現金
    assert n["existing_short_debt"] == 15
    assert n["wc_cap"] == wc_need - 15 == 100
    assert n["request_to_cap"] == 1.0
    assert n["loan_to_revenue"] == round(100 / 3650, 4)
    assert n["dscr"] is None
    assert [s["step"] for s in n["steps"]] == list(range(1, 16))


def test_T_HN_042_uses_vat_when_x01_or_x02():
    n = _need(has_x01_x02=True)
    assert n["revenue_basis"] == "vat_401" and n["basis_revenue"] == 3300
    assert n["growth"] == 0.1 and n["forecast_revenue"] == 3630        # 3300×1.10


def test_T_HN_042_cap_not_negative_and_excess_cash():
    n = _need(short_debt_bank=10_000)
    assert n["wc_cap"] == 0 and n["request_to_cap"] is None
    rich = _need(fin_latest={**FY, "cash": 1235})                       # 超額現金 1235－235＝1000
    assert rich["excess_cash"] == 1000 and rich["wc_cap"] == 0


def test_T_HN_042_loan_to_revenue_and_dscr():
    n = _need(requested=1200, other_loans_total=300, bank_loans_total=325,
              case={"facility_type": "capex", "tenor_months": 60}, policy={"growth_cap": 0.15,
                                                                         "dscr_rate_assumption": 0.03},
              existing_annual_debt_service=40)
    assert n["loan_to_revenue"] == round((325 + 300 + 1200) / 3650, 4)
    service = round(annual_payment(1200, 0.03, 60)) + 40
    assert n["annual_debt_service"] == service
    assert n["dscr"] == round((675 + 100 + 50) / service, 4)
    assert annual_payment(1200, 0.0, 12) == 1200


def test_T_HN_042_cr001_estimate_matches_compute():
    s = get_credit_store()
    n = estimate_credit_need(s, "CR-001")
    assert n["has_x01_x02"] and n["revenue_basis"] == "vat_401"
    assert n["wc_cap"] == n["wc_need"] - n["existing_short_debt"] - n["excess_cash"]
    n2 = estimate_credit_need(s, "CR-001", {"requested_amount": 3_500_000})
    assert n2["wc_cap"] == n["wc_cap"] and n2["requested"] == 3_500_000


# ---------------------------------------------------------------- T-HN-043
def _months(inflow_2024: int, inflow_2025: int, adb_prev=1_000_000, adb_last3=1_000_000):
    out = []
    for y in (2024, 2025, 2026):
        for m in range(1, 13):
            ym = f"{y}-{m:02d}"
            if ym > "2026-11":
                break
            inflow = inflow_2024 // 12 if y == 2024 else inflow_2025 // 12 if y == 2025 else inflow_2025 // 12
            adb = adb_last3 if ym >= "2026-09" else adb_prev
            out.append({"month": ym, "inflow": inflow, "outflow": inflow, "end_balance": adb, "avg_daily_balance": adb})
    return out


def _vat(s2024: int, s2025: int):
    return [{"year": y, "bimonth": b, "sales": total // 6, "purchases": 0}
            for y, total in ((2024, s2024), (2025, s2025)) for b in range(1, 7)]


BASE_PREV = {"year": 2024, "revenue": 12_000_000, "cogs": 7_300_000, "receivables": 1_200_000, "inventory": 1_000_000,
             "payables": 600_000}
BASE_LATEST = {"year": 2025, "revenue": 13_200_000, "cogs": 8_030_000, "receivables": 1_320_000,
               "inventory": 1_100_000, "payables": 660_000}
POLICY = {"crossval": {"x01_diff": 0.10, "x02_gap": 0.20, "x03_ratio": 0.5, "x04_gap": 0.20, "x04_dso_days": 30,
                       "x05_margin_change": 0.08, "x06_dio_days": 45, "x07_drop": 0.40}}


def _run(prev=None, latest=None, vat=None, monthly=None):
    return run_checks([prev or BASE_PREV, latest or BASE_LATEST], vat or _vat(12_000_000, 13_200_000),
                      monthly or _months(12_000_000, 13_200_000), POLICY, "2026-11-30")


def _check(res, fid):
    return next(c for c in res["checks"] if c["finding_id"] == fid)


def test_T_HN_043_baseline_triggers_nothing():
    res = _run()
    assert [c["finding_id"] for c in res["checks"]] == [f"X-0{i}" for i in range(1, 8)]
    assert res["findings"] == [] and res["high_count"] == res["medium_count"] == res["low_count"] == 0
    for c in res["checks"]:
        assert c["note"] == "待 RM 查證" and c["possible_causes"] and not c["triggered"]


def test_T_HN_043_x01():
    res = _run(vat=_vat(12_000_000, 11_400_000))                       # 13.2M vs 11.4M → +15.8%
    c = _check(res, "X-01")
    assert c["triggered"] and c["severity"] == "high"
    assert c["a"]["value"] == 13_200_000 and c["b"]["value"] == 11_400_000
    assert c["diff"] == 1_800_000 and c["diff_pct"] == round(1_800_000 / 11_400_000, 4)
    assert not _check(_run(vat=_vat(12_000_000, 12_300_000)), "X-01")["triggered"]   # 7.3%


def test_T_HN_043_x02():
    res = _run(monthly=_months(12_000_000, 10_920_000))                # 營收 +10%、入帳 −9% → 差 19pp（不觸發）
    assert not _check(res, "X-02")["triggered"]
    res = _run(monthly=_months(12_000_000, 10_560_000))                # 入帳 −12% → 差 22pp
    c = _check(res, "X-02")
    assert c["triggered"] and c["severity"] == "high"
    assert c["a"]["value"] == 0.1 and c["b"]["value"] == -0.12 and c["diff"] == 0.22


def test_T_HN_043_x03():
    res = _run(monthly=_months(6_000_000, 6_000_000))                  # 入帳只有銷項的 45%
    c = _check(res, "X-03")
    assert c["triggered"] and c["severity"] == "medium" and c["diff_pct"] == round(6_000_000 / 13_200_000, 4)
    assert not _check(_run(), "X-03")["triggered"]


def test_T_HN_043_x04_by_growth_and_by_dso():
    res = _run(latest={**BASE_LATEST, "receivables": 1_800_000})      # 應收 +50% vs 營收 +10%
    c = _check(res, "X-04")
    assert c["triggered"] and c["a"]["value"] == 0.5 and c["b"]["value"] == 0.1 and c["diff"] == 0.4
    # 只看 DSO：前一年 100 天 → 今年 131 天（+31），應收成長 −34.5% vs 營收 −50%（差 15.5pp < 20pp）也要觸發
    res = _run(prev={**BASE_PREV, "receivables": 3_287_671},
               latest={**BASE_LATEST, "receivables": 2_153_425, "revenue": 6_000_000},
               vat=_vat(12_000_000, 6_000_000), monthly=_months(12_000_000, 6_000_000))
    c = _check(res, "X-04")
    assert c["diff"] < 0.20 and c["detail"]["dso_change"] == 31.0 and c["triggered"]
    assert not _check(_run(), "X-04")["triggered"]


def test_T_HN_043_x05():
    res = _run(latest={**BASE_LATEST, "cogs": 6_600_000})              # 毛利率 39.2% → 50%
    c = _check(res, "X-05")
    assert c["triggered"] and c["severity"] == "medium" and c["b"]["value"] == 0.5
    assert not _check(_run(latest={**BASE_LATEST, "cogs": 7_500_000}), "X-05")["triggered"]


def test_T_HN_043_x06():
    res = _run(latest={**BASE_LATEST, "inventory": 2_200_000})         # DIO 50 → 100 天
    c = _check(res, "X-06")
    assert c["triggered"] and c["a"]["value"] == 50.0 and c["b"]["value"] == 100.0 and c["diff"] == 50.0
    assert not _check(_run(latest={**BASE_LATEST, "inventory": 1_900_000}), "X-06")["triggered"]


def test_T_HN_043_x07():
    res = _run(monthly=_months(12_000_000, 13_200_000, adb_prev=1_000_000, adb_last3=500_000))
    c = _check(res, "X-07")
    assert c["triggered"] and c["severity"] == "low" and c["a"]["value"] == 1_000_000 and c["b"]["value"] == 500_000
    assert res["low_count"] == 1
    res = _run(monthly=_months(12_000_000, 13_200_000, adb_prev=1_000_000, adb_last3=700_000))
    assert not _check(res, "X-07")["triggered"]


# ---------------------------------------------------------------- T-HN-044
def test_T_HN_044_required_documents_by_case():
    policy = get_credit_store().policy
    base = {"secured": False, "sme_guarantee_requested": False, "guarantors": []}
    codes = lambda case, total=1_000_000: [d["code"] for d in required_documents(case, policy, total)]  # noqa: E731
    assert codes(base) == ["D01", "D02", "D03", "D04", "D05", "D07"]
    assert "D06" in codes({**base, "secured": True})
    assert "D08" not in codes(base, 29_999_999) and "D08" in codes(base, 30_000_000)
    assert "D09" in codes({**base, "sme_guarantee_requested": True})
    assert "D10" in codes({**base, "guarantors": [{"name": "x"}]})
    for d in required_documents({**base, "secured": True}, policy, 30_000_000):
        assert d["reason"] and d["basis"] == "KB-CR-03"


def test_T_HN_044_check_documents_missing_with_reason():
    s = get_credit_store()
    res = check_documents(s, "CR-003")
    assert not res["complete"] and [m["code"] for m in res["missing"]] == ["D05", "D07"]
    assert all(m["reason"] and m["name"] for m in res["missing"])
    big = check_documents(s, "CR-001", {"requested_amount": 30_000_000})   # 達 3,000 萬門檻 → 缺 D08
    assert [m["code"] for m in big["missing"]] == ["D08"]
    assert check_documents(s, "CR-001")["complete"]


# ---------------------------------------------------------------- T-HN-046
def test_T_HN_046_limits_with_small_net_worth():
    s = fresh_store()
    s._borrowers["B010"]["same_related_parties"] = [{"name": "x", "relation": "配偶", "credit_balance": 1_000_000}]
    s._borrowers["B010"]["related_companies"] = [{"name": "y", "tax_id": "FAKE-TAX-R010", "relation": "負責人相同",
                                                  "credit_balance": 2_000_000}]
    policy = {**s.policy, "bank_net_worth": 100_000_000}
    res = related_limits(s, "CR-001", 5_000_000, False, policy)
    by = {c["kind"]: c for c in res["checks"]}
    assert by["same_person_total"]["limit"] == 15_000_000 and by["same_person_total"]["total_with_case"] == 5_000_000
    assert by["same_person_unsecured"]["limit"] == 5_000_000 and by["same_person_unsecured"]["ok"]   # 剛好等於上限
    assert by["same_related_total"]["total_with_case"] == 8_000_000 and by["same_related_total"]["limit"] == 40_000_000
    assert by["same_related_unsecured"]["limit"] == 10_000_000 and by["same_related_unsecured"]["ok"]
    assert by["same_group_total"]["total_with_case"] == 7_000_000
    assert by["same_group_unsecured"]["limit"] == 15_000_000
    assert res["ok"]
    over = related_limits(s, "CR-001", 5_000_001, False, policy)
    assert not over["ok"] and not {c["kind"]: c for c in over["checks"]}["same_person_unsecured"]["ok"]
    secured = related_limits(s, "CR-001", 8_000_000, True, policy)       # 擔保不算進無擔保合計
    assert {c["kind"]: c for c in secured["checks"]}["same_person_unsecured"]["total_with_case"] == 0
    # 本行既有貸款也算「含本案」：B001 有 4,480,612 元
    b1 = related_limits(s, "CR-004", 1_000_000, False, policy)
    assert {c["kind"]: c for c in b1["checks"]}["same_person_total"]["total_with_case"] == 5_480_612


# ---------------------------------------------------------------- T-HN-047
def test_T_HN_047_score_fixed_and_explained():
    s = get_credit_store()
    r1 = score_credit(s, "CR-001", {})
    r2 = score_credit(s, "CR-001", {})
    assert r1 == r2
    assert set(r1["scores"]) == {"people", "purpose", "payment", "protection", "perspective"}
    total = 0.0
    for p in r1["scores"].values():
        assert sum(i["max_points"] for i in p["items"]) == 100
        assert p["score"] == sum(i["points"] for i in p["items"])
        for i in p["items"]:
            assert i["reason"] and i["fact_id"] and 0 <= i["points"] <= i["max_points"]
        total += p["score"] * p["weight"]
    assert r1["total"] == round(total, 2)
    assert r1["rating"] == rating_for(r1["total"], s.policy)
    assert r1["rate_band"] == s.policy["rate_bands_by_rating"][str(r1["rating"])]
    assert (r1["total"], r1["rating"]) == (73.1, 4)
    lower = score_credit(s, "CR-001", {"amount": 3_500_000})
    assert lower["total"] > r1["total"]                                  # 額度在上限內，用途分數提高


def test_T_HN_047_rating_table():
    policy = get_credit_store().policy
    assert rating_for(100, policy) == 1 and rating_for(85, policy) == 1 and rating_for(84.99, policy) == 2
    assert rating_for(70, policy) == 4 and rating_for(39.9, policy) == 10


# ---------------------------------------------------------------- 核決層級（KB-CR-04）
@pytest.mark.parametrize("amount,secured,rating,level", [
    (10_000_000, True, 6, "分行經理"),
    (10_000_001, True, 6, "區域授信中心"),
    (5_000_000, False, 6, "分行經理"),
    (5_000_001, False, 6, "區域授信中心"),
    (50_000_000, True, 6, "區域授信中心"),
    (50_000_001, True, 6, "總行授信審議委員會"),
    (30_000_001, False, 6, "總行授信審議委員會"),
    (3_000_000, False, 7, "區域授信中心"),       # 評等 7～8 分行經理無權限
    (30_000_000, True, 8, "區域授信中心"),
    (30_000_001, True, 8, "總行授信審議委員會"),
    (1_000_000, True, 9, "總行授信審議委員會"),  # 9～10 一律總行
])
def test_approval_level_table(amount, secured, rating, level):
    assert approval_level(get_credit_store().policy, amount, secured, rating) == level


# ---------------------------------------------------------------- 外部資料、擔保信保、條件
def test_external_checks_stop_on_rejected_account():
    s = fresh_store()
    assert get_external_checks(s, "CR-001")["stop"] is False
    s._jcic["B010"]["rejected_account"] = True
    res = get_external_checks(s, "CR-001")
    assert res["stop"] and res["stop_reason"] and res["simulated"]
    assert any("負責人" in w for w in res["warnings"])


def test_collateral_and_sme():
    s = get_credit_store()
    c1 = evaluate_collateral(s, "CR-001")
    assert c1["guarantee_ratio"] == 0.8 and c1["guaranteed_amount"] == 4_000_000 and c1["coverage_ratio"] == 0.8
    assert c1["sme"]["eligible"] and not find_unmasked(c1)
    c2 = evaluate_collateral(s, "CR-002", {"secured": True, "collateral_ids": ["CL-B006-TD"]})
    assert c2["items"][0]["loan_value"] == round(9_500_000 * 0.9) and c2["collateral_loan_value"] >= 8_000_000
    assert "CL-B006-TD" in c2["available_collaterals"]
    big = {"sme_category": "manufacturing", "capital": 90_000_000, "employees": 250}
    assert not sme_status(big, 50_000_000, s.policy)["eligible"]
    assert sme_status({**big, "employees": 199}, 50_000_000, s.policy)["eligible"]
    other = {"sme_category": "other", "capital": 1, "employees": 120}
    assert not sme_status(other, 100_000_001, s.policy)["eligible"]
    assert sme_status(other, 100_000_000, s.policy)["eligible"]


def test_terms_keeps_amount_and_conditions():
    s = get_credit_store()
    need = estimate_credit_need(s, "CR-001")
    score = score_credit(s, "CR-001", {})
    t = propose_terms(s, "CR-001", 9_000_000, need, score, conditions=["主要收款帳戶移入本行", "主要收款帳戶移入本行"])
    assert t["amount"] == 9_000_000 and t["note"] == "建議，不是核准"
    assert t["conditions"].count("主要收款帳戶移入本行") == 1
    assert t["approval_level"] == approval_level(s.policy, 9_000_000, False, score["rating"])
    assert t["rate_band"] == score["rate_band"]


def test_store_errors_and_all_outputs_json_and_masked():
    s = get_credit_store()
    with pytest.raises(CreditError):
        s.case("CR-999")
    with pytest.raises(CreditError):
        s.collaterals(["CL-NOPE"])
    for c in s.cases():
        r = build_results(s, c["case_id"])
        json.dumps(r, ensure_ascii=False)
        assert not find_unmasked(r), c["case_id"]


# ---------------------------------------------------------------- 規則版 AI 審查員
def _view(amount=None, override=None):
    return build_results(get_credit_store(), "CR-001", override, amount)


def test_reviewer_rule_questions_cr001():
    policy = get_credit_store().policy
    view = _view(3_500_000)
    before = copy.deepcopy(view)
    qs = rule_questions(view, policy)
    assert view == before                                               # 唯讀
    assert len(qs) == 4 and [q["severity"] for q in qs].count("high") == 2
    assert [q["question_id"] for q in qs] == ["Q1", "Q2", "Q3", "Q4"]
    assert qs[0]["section_id"] == "c6_findings" and "14%" in qs[0]["question"]
    assert "12%" in qs[1]["question"]
    assert all(q["evidence"] for q in qs)
    qs5 = rule_questions(_view(5_000_000), policy)                     # 額度偏高多一題
    assert len(qs5) == 5 and any(q["section_id"] == "c7_need" for q in qs5)


def test_reviewer_min_and_max():
    policy = get_credit_store().policy
    qs = rule_questions(build_results(get_credit_store(), "CR-002", {"secured": True, "collateral_ids": ["CL-B006-TD"]}),
                        policy)
    assert len(qs) == policy["review_questions"]["min"]
    assert len(rule_questions({}, {"review_questions": {"min": 3, "max": 8}})) == 3
    many = {"crossval": {"findings": [
        {"finding_id": "X-01", "severity": "high", "a": {"label": "a", "value": 1}, "b": {"label": "b", "value": 1},
         "diff": 0, "diff_pct": 0}] * 10}}
    assert len(rule_questions(many, {"review_questions": {"min": 3, "max": 8}})) == 8


def test_reviewer_parse_llm_questions():
    text = '說明文字\n```json\n{"questions": [{"question": "差額從哪裡來？", "severity": "HIGH", "section_id": "c6_findings",' \
           ' "evidence": [{"label": "財報營收", "value": 61339290}]}, {"question": "還款來源？", "severity": "low"}]}\n```'
    qs = parse_llm_questions(text)
    assert [q["question_id"] for q in qs] == ["Q1", "Q2"]
    assert qs[0]["severity"] == "high" and qs[1]["section_id"] == "c6_findings" and qs[1]["evidence"] == []
    for bad in ["不是 JSON", "[]", '[{"question": "x", "severity": "urgent"}]', '[{"severity": "high"}]',
                '{"questions": "x"}']:
        with pytest.raises(CreditError):
            parse_llm_questions(bad)
