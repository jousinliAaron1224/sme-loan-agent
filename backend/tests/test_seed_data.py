"""T-HN-004 假資料可重現。"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GENERATOR = REPO / "scripts" / "generate_data.py"


def generate(out: Path, seed: int = 20261203) -> dict[str, bytes]:
    subprocess.run([sys.executable, str(GENERATOR), "--seed", str(seed), "--out", str(out)], check=True, capture_output=True)
    return {p.name: p.read_bytes() for p in sorted(out.glob("*.json"))}


def test_T_HN_004_same_seed_same_data(tmp_path):
    first = generate(tmp_path / "a")
    second = generate(tmp_path / "b")
    assert first and first == second


def test_T_HN_004_committed_seed_matches_generator(tmp_path):
    generated = generate(tmp_path / "c")
    committed = {p.name: p.read_bytes() for p in sorted((REPO / "data" / "seed").glob("*.json"))}
    assert generated == committed, "data/seed 跟產生器不一致：請重跑 python scripts/generate_data.py"


def test_T_HN_004_data_is_obviously_fake():
    import json
    customers = json.loads((REPO / "data" / "seed" / "customers.json").read_text(encoding="utf-8"))
    assert len([c for c in customers if c["type"] == "individual"]) == 20
    assert len([c for c in customers if c["type"] == "business"]) == 10
    for c in customers:
        assert "虛構" in c["name"]
        assert (c.get("national_id") or c.get("tax_id")).startswith("FAKE-")
        assert c["email"].endswith("@example.invalid")
    accounts = json.loads((REPO / "data" / "seed" / "accounts.json").read_text(encoding="utf-8"))
    assert all(a["account_number"].startswith("DEMO-") for a in accounts)
