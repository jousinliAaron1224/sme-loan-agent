"""真資料冒煙測試：data/wealth/ 存在時，對王先生（W001）跑完整條引擎不出錯（W1 的資料還沒合併時跳過）。"""
from pathlib import Path

import pytest

from app.config import REPO_ROOT
from app.wealth.allocation import build_allocation
from app.wealth.analytics import analyze_portfolio
from app.wealth.compliance import check_compliance
from app.wealth.store import WealthStore
from app.wealth.stress import run_stress_test

REAL_DIR = REPO_ROOT / "data" / "wealth"


@pytest.fixture(scope="module")
def real():
    if not (REAL_DIR / "products.json").exists():
        pytest.skip("data/wealth/products.json 還沒產生")
    return WealthStore(REAL_DIR)


def test_wealth_real_data_w001_pipeline(real: WealthStore):
    a = analyze_portfolio("W001", real)
    assert a["total_amount_twd"] > 0 and a["prr"]["prr"] is not None
    plan = build_allocation(real, "W001", "建議版",
                            {"WP-013": 0.2, "WP-004": 0.2, "WP-006": 0.2, "WP-001": 0.1, "deposit": 0.3},
                            a["total_amount_twd"])
    st = run_stress_test(real, {it["product_id"]: it["weight"] for it in plan["items"]})
    assert {s["id"] for s in st["scenarios"]} >= {"H2015", "H2020", "H2022", "S-EQ30", "S-RATE", "S-TWD10"}
    ci = {"client": real.client("W001"), "as_of": real.as_of,
          "plan": {"plan_id": "P1", "items": plan["items"], "sells": plan["sells"],
                   "funding_sources": plan["funding_sources"],
                   "remaining_deposits_twd": plan["remaining_deposits_twd"]},
          "sections": {"s2_findings": {"text": "現況 PRR 超過上限。", "addresses": []}},
          "cover_text": "", "disclosure_text": "", "facts": [a, plan, st]}
    r = check_compliance(ci, real)
    assert len(r["results"]) == 15
    assert r["rule_version"]
