"""T-HN-017 財管假資料：可重現、與 repo 內容一致、欄位齊全、示範客戶符合劇本設定。"""
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GENERATOR = REPO / "scripts" / "generate_wealth_data.py"
WEALTH = REPO / "data" / "wealth"
AS_OF = date(2026, 11, 30)
FILES = ["advisors", "clients", "holdings", "products", "market_monthly", "policy", "scenarios"]
INDEX_IDS = ["TWD_MM", "USD_MM", "GL_GOV", "GL_IG", "GL_HY", "EM_BOND", "GL_EQ", "US_EQ", "TW_EQ",
             "EM_SINGLE", "TECH", "GOLD", "MULTI"]


def generate(out: Path, seed: int = 20261203) -> dict[str, bytes]:
    subprocess.run([sys.executable, str(GENERATOR), "--seed", str(seed), "--out", str(out)], check=True, capture_output=True)
    return {p.name: p.read_bytes() for p in sorted(out.glob("*.json"))}


def load(name: str):
    return json.loads((WEALTH / f"{name}.json").read_text(encoding="utf-8"))


def age_on(birth: str, on: date) -> int:
    b = date.fromisoformat(birth)
    return on.year - b.year - ((on.month, on.day) < (b.month, b.day))


def test_T_HN_017_same_seed_same_data(tmp_path):
    first = generate(tmp_path / "a")
    second = generate(tmp_path / "b")
    assert sorted(first) == sorted(f"{n}.json" for n in FILES)
    assert first == second


def test_T_HN_017_committed_matches_generator(tmp_path):
    generated = generate(tmp_path / "c")
    committed = {p.name: p.read_bytes() for p in sorted(WEALTH.glob("*.json"))}
    assert generated == committed, "data/wealth 跟產生器不一致：請重跑 python scripts/generate_wealth_data.py"


def test_T_HN_017_every_file_marked_fictional():
    for name in FILES:
        assert "虛構" in load(name)["note"], name
    for c in load("clients")["items"]:
        assert "（虛構）" in c["name"]
    for a in load("advisors")["items"]:
        assert "虛構" not in a["name"]   # F-254：行員姓名不加「（虛構）」


def test_T_HN_017_products_complete():
    products = load("products")["items"]
    assert len(products) == 24
    assert [p["product_id"] for p in products] == [f"WP-{i:03d}" for i in range(1, 25)]
    keys = {"product_id", "name", "type", "asset_class", "region", "currency", "rr", "index_id", "fees",
            "distribution", "liquidity", "principal_protected", "doc_id"}
    for p in products:
        assert keys <= set(p), p["product_id"]
        assert set(p["fees"]) == {"subscription_pct", "management_pct", "deferred_pct"}
        assert set(p["distribution"]) == {"frequency", "may_pay_from_capital"}
        assert set(p["liquidity"]) == {"redemption_days", "lockup_months", "maturity_months", "early_redemption_penalty_pct"}
        assert re.fullmatch(r"KB-PROD-WP\d{3}", p["doc_id"])
        assert p["doc_id"] == "KB-PROD-" + p["product_id"].replace("-", "")
        assert p["index_id"] in INDEX_IDS
        assert p["asset_class"] in {"cash", "bond", "multi_asset", "equity", "commodity", "structured", "deposit"}
        assert p["rr"] is None or 1 <= p["rr"] <= 5
    by_id = {p["product_id"]: p for p in products}
    assert by_id["WP-024"]["rr"] is None
    assert by_id["WP-019"]["rr"] == 5 and by_id["WP-019"]["index_id"] == "EM_SINGLE"
    assert by_id["WP-023"]["principal_protected"] is True and by_id["WP-023"]["liquidity"]["lockup_months"] == 60
    assert by_id["WP-009"]["fees"]["deferred_pct"] == 3.0


def test_T_HN_017_demo_clients():
    clients = {c["customer_id"]: c for c in load("clients")["items"]}
    assert sorted(clients) == [f"W{i:03d}" for i in range(1, 11)]
    w1, w2, w3 = clients["W001"], clients["W002"], clients["W003"]
    as_of = AS_OF.isoformat()

    assert w1["name"] == "王建民（虛構）"
    assert age_on(w1["birth_date"], AS_OF) == 66
    assert w1["kyc"]["risk_profile"] == "穩健" and w1["kyc"]["previous_profile"] == "積極"
    assert w1["kyc"]["expires_on"] == "2027-03-10" and w1["kyc"]["expires_on"] > as_of
    assert w1["investable_assets"] == 8_000_000

    assert w2["kyc"]["risk_profile"] == "積極"
    assert w2["kyc"]["expires_on"] == "2026-06-01" and w2["kyc"]["expires_on"] < as_of

    assert w3["kyc"]["risk_profile"] == "保守" and w3["kyc"]["expires_on"] > as_of
    goal = w3["goals"][0]
    assert goal["type"] == "education" and goal["target_amount"] == 3_000_000 and goal["years"] == 12


def test_T_HN_017_holdings_and_random_clients():
    clients = load("clients")["items"]
    holdings = load("holdings")["items"]
    product_ids = {p["product_id"] for p in load("products")["items"]}
    for c in clients:
        mine = [h for h in holdings if h["customer_id"] == c["customer_id"]]
        assert mine, c["customer_id"]
        assert c["investable_assets"] == sum(h["amount_twd"] for h in mine)
        deposits = sum(h["amount_twd"] for h in mine if h["product_id"] == "deposit")
        assert c["emergency_fund_months"] == round(deposits / c["monthly_expense"], 1)
        for h in mine:
            assert h["product_id"] == "deposit" or h["product_id"] in product_ids
            assert (h["deposit_type"] is not None) == (h["product_id"] == "deposit")
    w001 = [h for h in holdings if h["customer_id"] == "W001"]
    assert any(h["product_id"] == "WP-019" and h["amount_twd"] == 4_000_000 for h in w001)
    assert any(h["deposit_type"] == "time" and h["maturity_date"] == "2026-12-20" for h in w001)

    rest = [c for c in clients if c["customer_id"] >= "W004"]
    assert len(rest) == 7
    assert {c["kyc"]["risk_profile"] for c in rest} == {"保守", "穩健", "積極"}
    for c in rest:
        assert 28 <= age_on(c["birth_date"], AS_OF) <= 75
        assert c["kyc"]["expires_on"] > AS_OF.isoformat()
    assert any(h["funding_source"] == "loan" for h in holdings)


def test_T_HN_017_market_series():
    market = load("market_monthly")
    months = market["months"]
    assert len(months) == 191 and months[0] == "2011-01" and months[-1] == "2026-11"
    assert list(market["series"]) == INDEX_IDS
    assert set(market["fx"]) == {"USDTWD"}
    for series in list(market["series"].values()) + list(market["fx"].values()):
        assert len(series) == 191

    def cum(key: str, start: str, end: str) -> float:
        g = 1.0
        for r in market["series"][key][months.index(start):months.index(end) + 1]:
            g *= 1 + r
        return g - 1

    assert -0.30 <= cum("GL_EQ", "2020-02", "2020-03") <= -0.20
    for key in ["GL_GOV", "GL_IG", "GL_HY", "EM_BOND", "GL_EQ", "US_EQ", "TW_EQ", "EM_SINGLE", "TECH"]:
        assert cum(key, "2022-01", "2022-12") < 0, key
    assert cum("EM_SINGLE", "2015-08", "2015-08") < -0.08 and cum("EM_BOND", "2015-08", "2015-08") < -0.03


def test_T_HN_017_policy_and_scenarios():
    policy = load("policy")
    assert policy["version"] == "WP-2026.12-demo"
    assert policy["risk_limits"] == {"保守": 2, "穩健": 4, "積極": 5}
    assert len(policy["banned_phrases"]) == 10
    scenarios = load("scenarios")
    assert [s["id"] for s in scenarios["historical"]] == ["H2015", "H2020", "H2022"]
    assert [s["id"] for s in scenarios["hypothetical"]] == ["S-EQ30", "S-RATE", "S-TWD10"]
