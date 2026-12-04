"""T-HN-018 PRR、T-HN-019 健檢指標與目標試算（財管引擎純函式，用 fixtures/wealth 小型資料集）。"""
import math
from pathlib import Path

import pytest

from app.wealth.allocation import build_allocation
from app.wealth.analytics import analyze_portfolio, ceil_tol, performance, prr
from app.wealth.planning import plan_goal
from app.wealth.screening import search_products
from app.wealth.store import WealthError, WealthStore
from app.wealth.stress import run_stress_test

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "wealth"

PRODUCTS = {
    "R1": {"product_id": "R1", "asset_class": "cash", "rr": 1},
    "R2": {"product_id": "R2", "asset_class": "bond", "rr": 2},
    "R3": {"product_id": "R3", "asset_class": "bond", "rr": 3},
    "R4": {"product_id": "R4", "asset_class": "equity", "rr": 4},
    "R5": {"product_id": "R5", "asset_class": "equity", "rr": 5},
    "USD_DEP": {"product_id": "USD_DEP", "asset_class": "deposit", "rr": None},
}


@pytest.fixture(scope="module")
def ws():
    return WealthStore(FIXTURE_DIR)


# ---------------------------------------------------------------- T-HN-018 PRR
def test_T_HN_018_prr_rounds_up_3_5_to_4():
    r = prr({"R3": 0.5, "R4": 0.5}, PRODUCTS)
    assert r["weighted_rr"] == pytest.approx(3.5)
    assert r["prr"] == 4


def test_T_HN_018_prr_rounds_up_2_4_to_3():
    r = prr({"R2": 0.6, "R3": 0.4}, PRODUCTS)
    assert r["weighted_rr"] == pytest.approx(2.4)
    assert r["prr"] == 3


def test_T_HN_018_prr_integer_not_rounded_up():
    assert prr({"R2": 0.7, "R4": 0.3, }, PRODUCTS)["prr"] == 3  # 2.6 → 3
    assert prr({"R2": 0.5, "R3": 0.25, "R1": 0.25}, PRODUCTS)["prr"] == 2  # 剛好 2.0
    # 浮點誤差：0.1+0.2+0.7 這類加總算出 2.0000000000000004 也不能進位成 3
    assert prr({"R2": 0.1, "R1": 0.2, "R3": 0.2, "R4": 0.0, "R5": 0.0, "USD_DEP": 0.5}, PRODUCTS)["prr"] == 2
    assert ceil_tol(2.0000000001) == 2
    assert ceil_tol(3.0000001) == 4
    assert ceil_tol(4.0) == 4


def test_T_HN_018_prr_weights_must_sum_to_one():
    with pytest.raises(WealthError):
        prr({"R2": 0.5, "R3": 0.4}, PRODUCTS)
    with pytest.raises(WealthError):
        prr({"R2": 0.6, "R3": 0.6}, PRODUCTS)
    prr({"R2": 0.6, "R3": 0.4000000001}, PRODUCTS)  # 容差內


def test_T_HN_018_prr_deposits_excluded_from_denominator(ws):
    r = prr({"R3": 0.35, "R4": 0.35, "deposit": 0.2, "USD_DEP": 0.1}, PRODUCTS)
    assert r["weighted_rr"] == pytest.approx(3.5)
    assert r["prr"] == 4
    assert r["rated_weight"] == pytest.approx(0.7)
    assert set(r["excluded"]) == {"deposit", "USD_DEP"}
    # 用真的商品資料：WP-024 美元定存 rr=null 也不算分母
    r2 = prr({"WP-013": 0.5, "WP-006": 0.25, "WP-024": 0.25}, ws)
    assert r2["weighted_rr"] == pytest.approx((0.5 * 4 + 0.25 * 2) / 0.75)
    assert r2["prr"] == 4
    assert prr({"deposit": 1.0}, PRODUCTS)["prr"] is None


# ---------------------------------------------------------------- T-HN-019 健檢指標
def test_T_HN_019_performance_small_series():
    r = performance([0.1, -0.2, 0.05])
    assert r["months"] == 3
    assert r["annual_return"] == pytest.approx((1.1 * 0.8 * 1.05) ** 4 - 1, abs=1e-6)
    mean = (0.1 - 0.2 + 0.05) / 3
    var = ((0.1 - mean) ** 2 + (-0.2 - mean) ** 2 + (0.05 - mean) ** 2) / 2
    assert r["annual_volatility"] == pytest.approx(math.sqrt(var) * math.sqrt(12), abs=1e-6)
    assert r["annual_volatility"] == pytest.approx(0.556776, abs=1e-5)  # 手算
    assert r["max_drawdown"] == pytest.approx(-0.2)                    # 1.1 → 0.88
    assert r["worst_12m"] is None                                      # 不足 12 個月


def test_T_HN_019_max_drawdown_from_peak_and_worst_12m():
    rs = [0.01] * 6 + [-0.05] + [0.01] * 5 + [0.02]   # 13 個月
    r = performance(rs)
    assert r["worst_12m"] == pytest.approx(1.01 ** 11 * 0.95 - 1, abs=1e-6)  # 第 1～12 月
    assert r["max_drawdown"] == pytest.approx(-0.05, abs=1e-9)
    # 連跌兩個月：回撤是累積的
    assert performance([0.1, -0.1, -0.1, 0.5])["max_drawdown"] == pytest.approx(0.9 * 0.9 - 1)
    # 一路上漲沒有回撤
    assert performance([0.01, 0.02])["max_drawdown"] == 0


def test_T_HN_019_analyze_portfolio_flags_wang(ws):
    a = analyze_portfolio("W001", ws)
    assert a["total_amount_twd"] == 8_000_000
    assert a["age"] == 66 and a["is_elderly"]
    assert a["kyc"]["valid"]
    # PRR：(4,000,000×5 + 1,200,000×2 + 500,000×1) / 5,700,000 = 4.0175… → 5 > 穩健上限 4
    assert a["prr"]["weighted_rr"] == pytest.approx(22_900_000 / 5_700_000, abs=1e-6)
    assert a["prr"]["prr"] == 5 and a["prr_exceeds_limit"]
    assert [p["product_id"] for p in a["over_limit_products"]] == ["WP-019"]
    assert [g["key"] for g in a["concentration"]["products_over"]] == ["WP-019"]
    assert a["annual_fees"]["total_twd"] == 80_000 + 12_000 + 750
    assert a["deposits"]["total_twd"] == 2_300_000
    assert a["deposits"]["months_of_expense"] == pytest.approx(2_300_000 / 45_000, abs=0.01)
    assert a["historical"]["months"] == len(ws.months)
    assert analyze_portfolio("W002", ws)["kyc"]["valid"] is False


def test_T_HN_019_product_returns_formula(ws):
    # 美元商品：(1+指數)×(1+匯率)−1−經理費/12
    idx = ws.index_series["GL_EQ"][3]
    fx = ws.fx_series["USDTWD"][3]
    assert ws.product_returns("WP-013")[3] == pytest.approx((1 + idx) * (1 + fx) - 1 - 0.015 / 12)
    # 台幣商品不乘匯率；結構型固定每月 0.015/12
    assert ws.product_returns("WP-006")[3] == pytest.approx(ws.index_series["GL_IG"][3] - 0.006 / 12)
    assert all(r == pytest.approx(0.015 / 12) for r in ws.product_returns("WP-023"))


# ---------------------------------------------------------------- T-HN-019 目標試算
def test_T_HN_019_future_value_zero_return():
    r = plan_goal("regular_saving", years=10, current_amount=1_000_000, monthly_contribution=10_000, assumed_return=0)
    assert r["projected_value"] == 2_200_000
    assert r["total_contribution"] == 2_200_000
    assert r["assumptions"]["assumed_annual_return"] == 0


def test_T_HN_019_future_value_and_annuity():
    r = plan_goal("growth", years=10, current_amount=1_000_000, monthly_contribution=10_000, assumed_return=0.06)
    i = 1.06 ** (1 / 12) - 1
    expected = 1_000_000 * 1.06 ** 10 + 10_000 * (1.06 ** 10 - 1) / i
    assert r["projected_value"] == round(expected)
    assert r["assumptions"]["monthly_rate"] == pytest.approx(i, abs=1e-8)


def test_T_HN_019_education_gap_and_required_contribution():
    r = plan_goal("education", target_amount=3_000_000, years=12, current_amount=800_000,
                  monthly_contribution=10_000, assumed_return=0.02)
    i = 1.02 ** (1 / 12) - 1
    n = 144
    fv = 800_000 * 1.02 ** 12 + 10_000 * ((1 + i) ** n - 1) / i
    assert r["projected_value"] == round(fv)
    assert r["gap"] == round(3_000_000 - fv)
    assert not r["sufficient"]
    need = (3_000_000 - 800_000 * 1.02 ** 12) / (((1 + i) ** n - 1) / i)
    assert r["required_monthly_contribution"] == round(need)
    # 二分法找到的報酬，代回去剛好達標
    rr = r["required_annual_return"]
    j = (1 + rr) ** (1 / 12) - 1
    assert 800_000 * (1 + rr) ** 12 + 10_000 * ((1 + j) ** n - 1) / j == pytest.approx(3_000_000, rel=1e-5)  # 報酬四捨五入到 6 位小數


def test_T_HN_019_already_sufficient():
    r = plan_goal("education", target_amount=1_000_000, years=5, current_amount=2_000_000, assumed_return=0.0)
    assert r["sufficient"] and r["gap"] == 0 and r["surplus"] == 1_000_000
    assert r["required_monthly_contribution"] == 0
    assert r["required_annual_return"] == 0.0
    w = plan_goal("retirement_income", years=10, current_amount=10_000_000, monthly_withdrawal=40_000)
    assert w["sufficient"] and w["gap"] == 0 and w["required_principal"] == 4_800_000


def test_T_HN_019_withdrawal_years_zero_return():
    r = plan_goal("retirement_income", years=10, current_amount=1_200_000, monthly_withdrawal=40_000,
                  assumed_return=0.0)
    assert r["months_sustainable"] == 30
    assert r["years_sustainable"] == 2.5
    assert r["required_principal"] == 4_800_000 and r["gap"] == 3_600_000


def test_T_HN_019_withdrawal_years_with_return_matches_simulation():
    pv, w, ann = 3_000_000, 40_000, 0.03
    i = (1 + ann) ** (1 / 12) - 1
    bal, months = pv, 0
    while True:  # 手算：每月先計息再提領，能足額提領才算一個月
        bal = bal * (1 + i)
        if bal < w:
            break
        bal -= w
        months += 1
    r = plan_goal("retirement_income", years=10, current_amount=pv, monthly_withdrawal=w, assumed_return=ann)
    assert r["months_sustainable"] == months
    assert r["years_sustainable"] == round(months / 12, 1)
    assert r["required_principal"] == round(w * (1 - (1 + i) ** -120) / i)


def test_T_HN_019_withdrawal_sustainable_indefinitely():
    r = plan_goal("retirement_income", years=10, current_amount=10_000_000, monthly_withdrawal=10_000,
                  assumed_return=0.05)
    assert r["sustainable_indefinitely"] and r["months_sustainable"] is None


def test_T_HN_019_plan_goal_rejects_bad_input():
    with pytest.raises(WealthError):
        plan_goal("lottery")
    with pytest.raises(WealthError):
        plan_goal("retirement_income", years=10, current_amount=100)
    with pytest.raises(WealthError):
        plan_goal("growth", years=-1)


# ---------------------------------------------------------------- 篩選、配置、壓力測試（介面）
def test_wealth_search_products_filters(ws):
    ids = [p["product_id"] for p in search_products(ws, max_rr=2)]
    assert "WP-013" not in ids and "WP-019" not in ids
    assert {"WP-001", "WP-004", "WP-006", "WP-023", "WP-024"} <= set(ids)
    ids = [p["product_id"] for p in search_products(ws, max_rr=2, max_lockup_months=12, currencies=["TWD"])]
    assert ids == ["WP-001", "WP-006"]
    assert all(p["doc_id"].startswith("KB-PROD-") for p in search_products(ws))
    assert [p["product_id"] for p in search_products(ws, distribution="monthly", exclude=["WP-009"])] == ["WP-004"]


def test_wealth_build_allocation_amounts_actions_sells(ws):
    plan = build_allocation(ws, "W001", "建議版", {"WP-013": 0.2, "WP-004": 0.3, "WP-006": 0.2, "deposit": 0.3},
                            8_000_000)
    amounts = {it["product_id"]: it["amount_twd"] for it in plan["items"]}
    assert amounts == {"WP-013": 1_600_000, "WP-004": 2_400_000, "WP-006": 1_600_000, "deposit": 2_400_000}
    actions = {it["product_id"]: it["action"] for it in plan["items"]}
    assert actions["WP-013"] == "new" and actions["WP-004"] == "keep"
    sold = {s["product_id"]: s["amount_twd"] for s in plan["sells"]}
    assert sold == {"WP-019": 4_000_000, "WP-001": 500_000}
    assert plan["prr"]["prr"] == 3
    assert plan["remaining_deposits_twd"] == 2_400_000
    with pytest.raises(WealthError):
        build_allocation(ws, "W001", "x", {"WP-013": 0.5, "WP-004": 0.4}, 8_000_000)
    with pytest.raises(WealthError):
        build_allocation(ws, "W001", "x", {"WP-999": 1.0}, 8_000_000)


def test_wealth_build_allocation_uses_time_deposit_first(ws):
    plan = build_allocation(ws, "W001", "x", {"WP-013": 0.3, "WP-004": 0.3, "WP-006": 0.3, "deposit": 0.1}, 8_000_000)
    assert plan["remaining_deposits_twd"] == 800_000
    assert plan["deposits_used"][0]["deposit_type"] == "time"
    assert "time_deposit_matured" in plan["funding_sources"]


def test_wealth_stress_historical_and_hypothetical(ws):
    r = run_stress_test(ws, {"WP-013": 1.0})
    by_id = {s["id"]: s for s in r["scenarios"]}
    path = ws.product_returns("WP-013")
    m = ws.months
    v1 = 1_000_000 * (1 + path[m.index("2020-02")])
    v2 = v1 * (1 + path[m.index("2020-03")])
    h = by_id["H2020"]
    assert h["worst_value"] == round(min(v1, v2))
    assert h["loss_pct"] == pytest.approx(min(v1, v2) / 1_000_000 - 1, abs=1e-6)
    # 回到原點月數：從情境第一個月起算
    v, t = v2, m.index("2020-03")
    while v < 1_000_000:
        t += 1
        v *= 1 + path[t]
    assert h["months_to_recover"] == t - m.index("2020-02") + 1
    # 期末才下跌、之後沒資料 → null；期間內沒跌 → 0
    assert by_id["H-LATE"]["months_to_recover"] == 0
    late = {s["id"]: s for s in run_stress_test(ws, {"WP-019": 1.0})["scenarios"]}["H-LATE"]
    assert late["worst_value"] < 1_000_000 and late["months_to_recover"] is None
    # 假設情境：美元股票 −30%；台幣升值 10%
    assert by_id["S-EQ30"]["worst_value"] == 700_000
    assert by_id["S-TWD10"]["worst_value"] == 900_000


def test_wealth_stress_structured_and_deposit_unshocked(ws):
    r = run_stress_test(ws, {"WP-023": 0.5, "WP-024": 0.25, "deposit": 0.25}, amount=2_000_000)
    for s in r["scenarios"]:
        if s["type"] == "hypothetical":
            assert s["worst_value"] == 2_000_000
    assert r["notes"] and r["notes"][0]["product_id"] == "WP-023"
