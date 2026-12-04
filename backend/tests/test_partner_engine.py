"""客戶端（app.partner，F-213）計算引擎：照抄組員 sme-loan-agent 的 backend/tests/test_engine.py（來源見 data/partner/SOURCE.md），
改 import（app.x → app.partner.x）與路徑（/api/x → /api/partner/x、data/ → data/partner/）。一律 mock、斷網可跑。
"""
import copy

import pytest

from app.partner.engine import assess, crossval, documents, financials, guarantee, need, products, store
from app.partner.engine.text import clean, clean_text, wan

SME01 = {"code": "T", "amount_max": 10_000_000, "tenor_months_max": 36, "rate_range": [2.4, 3.6],
         "sme_guarantee": {"required": True, "ratio": 0.8, "fee_rate_range": [0.005, 0.015]}}


def test_monthly_payment():
    assert guarantee.monthly_payment(1_200_000, 0, 12) == 100_000
    # 100 萬、年利率 12%、12 期：標準等額本息 88,849
    assert guarantee.monthly_payment(1_000_000, 12, 12) == 88_849
    assert guarantee.monthly_payment(0, 3, 12) == 0


def test_guarantee_estimate():
    e = guarantee.estimate(SME01, 5_000_000, 12)
    assert e["fee_range"] == [20_000, 60_000]  # 0.5%／1.5% × 500 萬 × 8 成 × 1 年
    assert e["guaranteed_amount"] == 4_000_000
    assert e["interest_range"] == [p * 12 - 5_000_000 for p in e["monthly_range"]]
    assert e["total_cost_range"] == [e["interest_range"][0] + 20_000, e["interest_range"][1] + 60_000]
    with pytest.raises(ValueError):
        guarantee.estimate(SME01, 10_000_001, 12)
    with pytest.raises(ValueError):
        guarantee.estimate(SME01, 5_000_000, 37)


def test_product_match():
    prof = {"purpose": "working_capital", "amount": 5_000_000, "years": 5, "has_collateral": False, "employees": 13, "is_sme": True, "tenor_months": 12}
    assert [p["code"] for p in products.match(store.products(), prof)] == ["SME-01", "SME-03"]
    assert products.match(store.products(), prof | {"has_collateral": True})[0]["code"] == "SME-05"
    assert "SME-04" in [p["code"] for p in products.match(store.products(), prof | {"employees": 5, "amount": 800_000})]
    assert products.match(store.products(), prof | {"amount": 99_000_000}) == []


def test_product_follows_json():
    ps = copy.deepcopy(store.products())
    ps[0]["amount_max"] = 1_000_000
    prof = {"purpose": "working_capital", "amount": 5_000_000, "years": 10, "has_collateral": False, "employees": 13, "is_sme": True}
    assert products.match(ps, prof) == []


@pytest.mark.parametrize("today,want", [
    ("2026-12-04", ["2026-09/10", "2026-07/08"]), ("2026-11-14", ["2026-07/08", "2026-05/06"]),
    ("2026-11-15", ["2026-09/10", "2026-07/08"]), ("2027-01-15", ["2026-11/12", "2026-09/10"]),
    ("2027-01-14", ["2026-09/10", "2026-07/08"])])
def test_latest_vat_periods(today, want):
    assert documents.latest_vat_periods(today, 2) == want


def test_checklist():
    c = assess.effective_case("CR-001", {"product_code": "SME-01"})
    cl = assess.doc_list(c, {})
    assert [i["code"] for i in cl["items"]] == ["D01", "D02", "D03", "D04", "D05", "D07", "D09", "D10"]
    assert cl["missing"] == 8
    cl = assess.doc_list(c, {"D05": {"file": "x", "periods": ["2026-05/06", "2026-07/08"]}})
    d05 = next(i for i in cl["items"] if i["code"] == "D05")
    assert d05["status"] == "expired" and d05["todo"] == "待補文件：401 營業稅申報書（2026 年 9–10 月），取得管道：記帳士"
    big = assess.effective_case("CR-001", {"product_code": "SME-05", "requested_amount": 30_000_000})
    assert "D08" in [i["code"] for i in assess.doc_list(big, {})["items"]]


def _fin(**kw):
    base = dict(year=2025, source="tax_return", revenue=1000, cogs=600, opex=200, depreciation=50, interest_expense=10, net_income=100, cash=100,
                receivables=100, inventory=60, other_current_assets=0, fixed_assets=0, total_assets=1000, payables=60, short_term_debt=50,
                other_current_liabilities=0, long_term_debt=100, equity=700)
    return base | kw


def _vat(total, year):
    return [{"year": year, "bimonth": i, "sales": total // 6} for i in range(1, 7)]


def test_crossval_thresholds():
    fin = [_fin(year=2024), _fin()]
    mon = [{"month": f"{y}-{m:02d}", "inflow": 80, "avg_daily_balance": 100} for y in (2024, 2025) for m in range(1, 13)]
    pol = store.policy()
    r = crossval.run(fin, _vat(996, 2024) + _vat(996, 2025), mon, pol)
    assert r["findings"] == []
    r = crossval.run(fin, _vat(996, 2024) + _vat(840, 2025), mon, pol)  # 差 19%
    assert [f["id"] for f in r["findings"]] == ["X-01"]
    r = crossval.run([_fin(year=2024, receivables=40), _fin()], _vat(996, 2024) + _vat(996, 2025), mon, pol)
    assert [f["id"] for f in r["findings"]] == ["X-04"]


def test_cr001_numbers():
    r = assess.run(assess.effective_case("CR-001", {"product_code": "SME-01"}))
    assert r["crossval"]["flows"] == {"revenue": 61_339_290, "vat": 53_800_000, "inflow": 47_791_482}
    assert [f["id"] for f in r["crossval"]["findings"]] == ["X-01", "X-02", "X-04"]
    assert r["need"]["wc_cap"] == 3_196_065 and r["need"]["basis"] == "401 銷售額"
    assert {k: v["score"] for k, v in r["fivep"]["parts"].items()} == {"people": 77, "purpose": 55, "payment": 71, "protection": 86, "perspective": 73}
    assert {k: v["light"] for k, v in r["fivep"]["parts"].items()} == {"people": "green", "purpose": "red", "payment": "red", "protection": "green", "perspective": "green"}
    lower = assess.run(assess.effective_case("CR-001", {"product_code": "SME-01", "requested_amount": 3_800_000}))
    assert lower["fivep"]["parts"]["purpose"]["light"] == "green"


def test_need_formula():
    fin = [_fin(year=2024, revenue=1000), _fin(revenue=1200)]
    n = need.compute(fin, [], {"findings": []}, 10, 20, 20, {"requested_amount": 50, "facility_type": "working_capital", "tenor_months": 12}, store.policy())
    assert n["forecast"] == 1380  # 成長 20% 以 15% 計
    cycle = 100 / 1200 * 365 + 60 / 600 * 365 - 60 / 600 * 365
    assert n["cycle_days"] == round(cycle, 1) and n["wc_need"] == round(1380 / 365 * cycle)
    assert n["wc_cap"] == max(0, n["wc_need"] - 30 - n["excess_cash"])


def test_ratios():
    r = financials.rows([_fin(year=2024, revenue=800), _fin()])[-1]
    assert r["revenue_growth"] == 0.25 and r["gross_margin"] == 0.4 and r["interest_coverage"] == 15 and r["debt_ratio"] == 0.21


def test_clean_and_mask():
    assert clean_text("匠心木作家具行（虛構）") == "匠心木作家具行"
    assert clean_text("FAKE-ID-V0512432") == "V*****32" and clean_text("FAKE-TAX-B010") == "******10"
    s = str(clean([store.borrower(f"B{i:03d}") for i in range(1, 11)]) + clean(store.cases()))
    assert "虛構" not in s and "FAKE" not in s
    assert wan(5_000_000) == "500 萬元"
