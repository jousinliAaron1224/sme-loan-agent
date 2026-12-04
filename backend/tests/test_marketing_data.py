"""T-HN-093 行銷假資料：產生器重跑相同、跟 repo 一致；W001～W010 跟 data/wealth 一致；比例在範圍內；標虛構。"""
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GENERATOR = REPO / "scripts" / "generate_marketing_data.py"
MK = REPO / "data" / "marketing"
WEALTH = REPO / "data" / "wealth"
AS_OF = date(2026, 11, 30)
FILES = ["advisors", "campaign_history", "campaigns", "channels", "customers", "policy_marketing", "segments"]


def generate(out: Path) -> dict[str, bytes]:
    subprocess.run([sys.executable, str(GENERATOR), "--out", str(out)], check=True, capture_output=True)
    return {p.name: p.read_bytes() for p in sorted(out.glob("*.json"))}


def load(folder: Path, name: str):
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))


def items(folder: Path, name: str) -> list[dict]:
    return load(folder, name)["items"]


def test_T_HN_093_same_seed_same_data_and_committed(tmp_path):
    first = generate(tmp_path / "a")
    second = generate(tmp_path / "b")
    assert sorted(first) == [f"{n}.json" for n in FILES]
    assert first == second
    committed = {p.name: p.read_bytes() for p in sorted(MK.glob("*.json"))}
    assert first == committed, "data/marketing 跟產生器不一致：請重跑 python scripts/generate_marketing_data.py"


def test_T_HN_093_counts_and_fictional():
    custs = items(MK, "customers")
    assert len(custs) == 1200
    assert len({c["customer_id"] for c in custs}) == 1200
    assert [c["customer_id"] for c in custs[:10]] == [f"W{i:03d}" for i in range(1, 11)]
    assert len(items(MK, "segments")) == 12
    assert [s["segment_id"] for s in items(MK, "segments")] == [f"SG{i:02d}" for i in range(1, 13)]
    assert [a["advisor_id"] for a in items(MK, "advisors")] == [f"A{i:03d}" for i in range(1, 7)]
    assert len(items(MK, "campaign_history")) == 8
    assert {c["channel"] for c in items(MK, "channels")} == {"advisor", "line", "sms", "edm"}
    assert items(MK, "campaigns")[0]["campaign_id"] == "MK-001" and items(MK, "campaigns")[0]["status"] == "planning"
    for name in FILES:
        assert "虛構" in load(MK, name)["note"], name
    for c in custs:
        assert "（虛構）" in c["name"]
    for a in items(MK, "advisors"):
        assert "虛構" not in a["name"]   # F-254：行員姓名不加「（虛構）」


def test_T_HN_093_wealth_clients_consistent():
    wc = {c["customer_id"]: c for c in items(WEALTH, "clients")}
    holdings = items(WEALTH, "holdings")
    products = {p["product_id"]: p for p in items(WEALTH, "products")}
    mk = {c["customer_id"]: c for c in items(MK, "customers")}
    for cid, w in wc.items():
        m = mk[cid]
        b = date.fromisoformat(w["birth_date"])
        assert m["name"] == w["name"] and m["birth_date"] == w["birth_date"]
        assert m["age"] == AS_OF.year - b.year - ((AS_OF.month, AS_OF.day) < (b.month, b.day))
        assert m["risk_profile"] == w["kyc"]["risk_profile"]
        assert m["kyc_expiry"] == w["kyc"]["expires_on"]
        assert m["advisor_id"] == "A001"
        hs = [h for h in holdings if h["customer_id"] == cid]
        assert m["aum"] == sum(h["amount_twd"] for h in hs) == w["investable_assets"]
        tds = sorted((h["maturity_date"], h["amount_twd"]) for h in hs if h["deposit_type"] == "time")
        assert [(t["date"], t["amount"]) for t in m["td_maturities"]] == tds
        held = sorted({h["product_id"] for h in hs if h["product_id"] != "deposit"})
        assert m["held_products"] == held
        by_class: dict[str, int] = {}
        for h in hs:
            cls = "deposit" if h["product_id"] == "deposit" else products[h["product_id"]]["asset_class"]
            by_class[cls] = by_class.get(cls, 0) + h["amount_twd"]
        for cls, amt in by_class.items():
            assert abs(m["holdings_summary"][cls] - amt / m["aum"]) < 1e-4, (cid, cls)


def test_T_HN_093_ratios_in_range():
    custs = items(MK, "customers")
    n = len(custs)
    opt = sum(c["opt_out"] for c in custs) / n
    no_consent = sum(not c["marketing_consent"] for c in custs) / n
    expired = sum(1 for c in custs if c["kyc_expiry"] and c["kyc_expiry"] < AS_OF.isoformat()) / n
    assert 0.06 <= opt <= 0.10, opt
    assert 0.08 <= no_consent <= 0.12, no_consent
    assert 0.04 <= expired <= 0.08, expired


def test_T_HN_093_customer_fields():
    keys = {"customer_id", "name", "birth_date", "age", "segment", "advisor_id", "aum", "cash_ratio", "td_maturities",
            "risk_profile", "kyc_expiry", "holdings_summary", "held_products", "marketing_consent", "opt_out",
            "channels", "last_contacts", "last_txn_date"}
    for c in items(MK, "customers"):
        assert keys <= set(c), c["customer_id"]
        assert "advisor" in c["channels"]
        assert 0 <= c["cash_ratio"] <= 1
        assert abs(sum(c["holdings_summary"].values()) - 1) < 0.002, c["customer_id"]
        for x in c["last_contacts"]:
            assert 0 <= (AS_OF - date.fromisoformat(x["date"])).days < 90
