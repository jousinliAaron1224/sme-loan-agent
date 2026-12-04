"""T-HN-107 投研假資料：產生器重跑相同、與 repo 一致；新聞跟 market_monthly 2026-11 走勢至少 3 組對應；日期 ≤ 基準日。"""
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GENERATOR = REPO / "scripts" / "generate_research_data.py"
RESEARCH = REPO / "data" / "research"
AS_OF = "2026-11-30"
FILES = ["news", "macro", "house_view_prev", "templates", "reports", "policy_research"]


def generate(out: Path) -> dict[str, bytes]:
    subprocess.run([sys.executable, str(GENERATOR), "--out", str(out)], check=True, capture_output=True)
    return {p.name: p.read_bytes() for p in sorted(out.glob("*.json"))}


def load(name: str):
    return json.loads((RESEARCH / f"{name}.json").read_text(encoding="utf-8"))


def test_T_HN_107_same_seed_same_data_and_matches_repo(tmp_path):
    a, b = generate(tmp_path / "a"), generate(tmp_path / "b")
    assert sorted(a) == sorted(f"{n}.json" for n in FILES)
    assert a == b
    committed = {p.name: p.read_bytes() for p in sorted(RESEARCH.glob("*.json"))}
    assert a == committed, "data/research 跟產生器不一致：請重跑 python scripts/generate_research_data.py"


def test_T_HN_107_marked_fictional_and_no_separate_market_copy():
    for name in FILES:
        assert "虛構" in load(name)["note"] and "模擬資料" in load(name)["note"], name
    assert not list(RESEARCH.glob("market*.json")), "市場數據要沿用 data/wealth/market_monthly.json，不另存"


def test_T_HN_107_news_and_macro_shape_and_dates():
    news = load("news")["items"]
    assert len(news) == 30
    assert [n["news_id"] for n in news] == [f"N-11-{i:02d}" for i in range(1, 31)]
    for n in news:
        assert "2026-11-01" <= n["date"] <= AS_OF
        assert 80 <= len(n["body"]) <= 150
        assert n["title"] and n["topics"] and n["source"].startswith("示範")
    macro = load("macro")["items"]
    assert [m["indicator_id"] for m in macro] == [f"MC-{i:02d}" for i in range(1, len(macro) + 1)]
    assert all(m["released_on"] <= AS_OF and m["name"].startswith("示範") for m in macro)
    cpi = next(m for m in macro if "美國 CPI" in m["name"])
    assert cpi["latest"] > cpi["previous"]          # 審稿員 high 題：CPI 仍高於前值
    for r in load("reports")["items"]:
        assert r["as_of"] <= AS_OF


def test_T_HN_107_news_match_market_moves():
    market = json.loads((REPO / "data" / "wealth" / "market_monthly.json").read_text(encoding="utf-8"))
    idx = market["months"].index("2026-11")
    series = {**market["series"], **market["fx"]}
    matched = set()
    for n in load("news")["items"]:
        for link in n["market_links"]:
            r = series[link["series_id"]][idx]
            assert (r > 0) == (link["direction"] == "up"), (n["news_id"], link)
            matched.add(link["series_id"])
    assert len(matched) >= 3
    assert {"GL_GOV", "GL_IG"} <= matched         # 公債上漲 ↔ 降息預期新聞


def test_T_HN_107_house_view_prev_and_templates():
    hv = load("house_view_prev")
    assert hv["report_id"] == "RS-2026-10"
    assert [i["asset_class"] for i in hv["items"]] == ["tw_equity", "us_equity", "em_equity", "ig_bond", "hy_bond", "usd"]
    assert all(i["view"] in ("overweight", "neutral", "underweight") for i in hv["items"])
    sections = load("templates")["items"][0]["sections"]
    assert [s["no"] for s in sections] == list(range(9))
    assert [s["key"] for s in sections if s["advisor_only"]] == ["talking_points"]
    policy = load("policy_research")
    assert policy["move_sigma"] == 2 and policy["lookback_months"] == 60 and policy["max_revision_rounds"] == 3
    assert policy["review_questions"] == {"min": 3, "max": 6}
    reports = {r["report_id"]: r["status"] for r in load("reports")["items"]}
    assert reports == {"RS-2026-10": "published", "RS-2026-11": "drafting"}
