"""流程 E 引擎：T-HN-108 市場快照、T-HN-109 顯著變動、T-HN-110 規則逐條、T-HN-111 觀點變更、
T-HN-112 事實與觀點分區、T-HN-117 規則不經模型。"""
import ast
import json
import math
import statistics
import subprocess
import sys
from pathlib import Path

import pytest

from app.research import charts, moves, rules, snapshot
from app.research import store as rstore
from app.research.types import Fact, HouseView, Section, ViewItem

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
RESEARCH_DIR = BACKEND / "app" / "research"


@pytest.fixture()
def store():
    return rstore.reset()


def _market():
    return json.loads((REPO / "data" / "wealth" / "market_monthly.json").read_text(encoding="utf-8"))


def good_report(store):
    """一份通過全部規則的 RS-2026-11（理專版）。"""
    rep = store.report("RS-2026-11")
    rep.add_facts(snapshot.snapshot_facts(snapshot.get_market_snapshot(store=store)))
    rep.add_facts([Fact(**f) for f in moves.detect_moves(store=store)["facts"]])
    rep.add_facts([Fact(**f) for f in snapshot.risk_scenarios(store=store)["facts"]])
    spec = charts.make_chart("returns", store=store)
    rep.charts = [spec]
    rep.add_facts([charts.chart_fact(spec)])
    s = {x.key: x for x in rep.sections}
    s["highlights"].fact_text = ("• 示範全球科技股指數 11 月上漲 13.19%[D-TECH-1M]。\n"
                                 "• 示範全球投資等級債指數 11 月上漲 3.33%[D-GL_IG-1M]。\n"
                                 "• 示範多重資產指數本月偏離平均約 2.3 個標準差[MV-01]。")
    s["market_review"].fact_text = "示範美國股票指數 11 月上漲 9.04%[D-US_EQ-1M]。示範黃金指數下跌 1.48%。[D-GOLD-1M]"
    s["market_review"].view_text = "我們認為美股上漲 9.04% 後評價偏高，短線波動可能放大[N-11-27]。"
    s["moves"].fact_text = "示範全球公債指數上漲 3.04%，與降息有關[MV-02][N-11-03]。示範多重資產指數的變動原因待觀察。"
    s["house_view"].view_text = "投資等級債由中立調為加碼：降息後殖利率下滑，債券價格受惠[N-11-03][MC-03]。"
    rep.house_view = store.initial_house_view()
    ig = rep.house_view.item("ig_bond")
    ig.view, ig.reason, ig.evidence = "overweight", "降息循環開始，信用利差收斂", ["N-11-03", "MC-03", "D-GL_IG-1M"]
    return rep


def result(rep, store, rule_id, edition="advisor"):
    return next(r for r in rules.check_research(rep, store, edition)["results"] if r["rule_id"] == rule_id)


# ---------------------------------------------------------------- T-HN-108 市場快照
def test_T_HN_108_snapshot_matches_hand_calc(store):
    snap = snapshot.get_market_snapshot(store=store)
    assert snap["as_of"] == "2026-11-30" and snap["series_count"] == 14
    m = _market()
    i = m["months"].index("2026-11")
    for sid in ("GL_IG", "TECH", "USDTWD"):
        rs = ({**m["series"], **m["fx"]})[sid]
        row = next(r for r in snap["rows"] if r["series_id"] == sid)
        last12 = rs[i - 11:i + 1]
        nav, peak, mdd = 1.0, 1.0, 0.0
        for r in last12:
            nav *= 1 + r
            peak = max(peak, nav)
            mdd = min(mdd, nav / peak - 1)
        assert row["return_1m"] == pytest.approx(rs[i], abs=1e-6)
        assert row["return_3m"] == pytest.approx(math.prod(1 + r for r in rs[i - 2:i + 1]) - 1, abs=1e-6)
        assert row["return_ytd"] == pytest.approx(math.prod(1 + r for r in rs[i - 10:i + 1]) - 1, abs=1e-6)
        assert row["return_1y"] == pytest.approx(math.prod(1 + r for r in last12) - 1, abs=1e-6)
        assert row["vol_1y"] == pytest.approx(statistics.stdev(last12) * math.sqrt(12), abs=1e-6)
        assert row["mdd_1y"] == pytest.approx(mdd, abs=1e-6)
        assert row["fact_ids"]["1M"] == f"D-{sid}-1M"
    ranks = sorted(r["rank_1m"] for r in snap["rows"])
    assert ranks == list(range(1, 15))
    assert next(r for r in snap["rows"] if r["rank_1m"] == 1)["series_id"] == "TECH"
    ids = {f["fact_id"] for f in snap["facts"]}
    assert "D-GL_IG-1M" in ids and "D-USDTWD-MDD" in ids and len(ids) == 14 * 7


def test_T_HN_108_snapshot_for_previous_month(store):
    snap = snapshot.get_market_snapshot("2026-10-31", store)
    m = _market()
    assert next(r for r in snap["rows"] if r["series_id"] == "TECH")["return_1m"] == pytest.approx(
        m["series"]["TECH"][m["months"].index("2026-10")], abs=1e-6)


# ---------------------------------------------------------------- T-HN-109 顯著變動
def test_T_HN_109_zscore_threshold_fixture():
    hist = [0.01, -0.01] * 30                         # 平均 0、母體標準差 0.01
    series = {"UP": hist + [0.025], "FLAT": hist + [0.015], "DOWN": hist + [-0.021], "CASH": hist + [0.05]}
    checked, triggered = moves.zscore_moves(series, 60, sigma=2, lookback=60, ddof=0, exclude=["CASH"])
    z = {c["series_id"]: c["z"] for c in checked}
    assert z["UP"] == pytest.approx(2.5) and z["FLAT"] == pytest.approx(1.5) and z["DOWN"] == pytest.approx(-2.1)
    assert [t["series_id"] for t in triggered] == ["UP", "DOWN"]
    assert "CASH" not in z


def test_T_HN_109_combo_signals_fixture():
    sigs = [{"signal_id": "CS-01", "name": "股債同跌", "rule": "all_below", "series": ["EQ", "BD"], "threshold": -0.01},
            {"signal_id": "CS-02", "name": "匯率大幅變動", "rule": "abs_at_least", "series": ["FX"], "threshold": 0.02}]
    hit = moves.combo_signals({"EQ": -0.03, "BD": -0.012, "FX": 0.01}, sigs)
    assert [h["signal_id"] for h in hit] == ["CS-01"] and hit[0]["direction"] == "down"
    assert moves.combo_signals({"EQ": -0.03, "BD": -0.005, "FX": -0.025}, sigs)[0]["signal_id"] == "CS-02"
    assert moves.combo_signals({"EQ": 0.02, "BD": 0.01, "FX": 0.0}, sigs) == []


def test_T_HN_109_november_has_two_moves(store):
    res = moves.detect_moves(store=store)
    got = [(m["move_id"], m["series_ids"][0], m["kind"]) for m in res["moves"]]
    assert got == [("MV-01", "MULTI", "sigma"), ("MV-02", "GL_GOV", "sigma")]
    assert all(abs(m["z"]) >= 2 for m in res["moves"])
    assert {f["fact_id"] for f in res["facts"]} == {"MV-01", "MV-02"}


def test_T_HN_109_charts_are_specs(store):
    for preset, cid in charts.PRESETS.items():
        spec = charts.make_chart(preset, store=store)
        assert spec.chart_id == cid and spec.as_of == "2026-11-30" and spec.source
        assert all(len(s["values"]) == len(spec.categories) for s in spec.series)
    with pytest.raises(rstore.ResearchError):
        charts.make_chart("pie", store=store)


# ---------------------------------------------------------------- T-HN-110 規則逐條
def test_T_HN_110_good_report_passes_all(store):
    res = rules.check_research(good_report(store), store)
    assert res["block_count"] == 0 and res["warn_count"] == 0, [r for r in res["results"] if r["status"] == "fail"]
    assert [r["rule_id"] for r in res["results"]] == [f"R-RS{i:02d}" for i in range(1, 11)]


def test_T_HN_110_rs01_untraced_number(store):
    rep = good_report(store)
    rep.section("highlights").fact_text += "示範台灣股票指數上漲 77.7%[D-TW_EQ-1M]。"
    r = result(rep, store, "R-RS01")
    assert r["status"] == "fail" and "77.7%" in r["evidence"]["untraced"]["s1"]


def test_T_HN_110_rs03_dates(store):
    rep = good_report(store)
    rep.add_facts([Fact("N-12-01", "news", "十二月新聞", 0, as_of="2026-12-05")])
    rep.section("macro_events").fact_text = "十二月有新消息[N-12-01]。"
    assert result(rep, store, "R-RS03")["status"] == "fail"
    rep = good_report(store)
    rep.add_facts(snapshot.snapshot_facts(snapshot.get_market_snapshot("2026-10-31", store))[:1])
    r = result(rep, store, "R-RS03")
    assert r["status"] == "fail" and r["evidence"]["mismatch"]


def test_T_HN_110_rs04_forecast(store):
    rep = good_report(store)
    rep.section("market_review").view_text = "我們認為美股科技指數年底可望上看新高[N-11-27]。"
    r = result(rep, store, "R-RS04")
    assert r["status"] == "fail" and r["severity"] == "BLOCK"
    rep.section("market_review").view_text = "本報告不提供目標價，科技股波動可能放大[N-11-27]。"
    assert result(rep, store, "R-RS04")["status"] == "pass"


def test_T_HN_110_rs05_certainty(store):
    rep = good_report(store)
    rep.section("talking_points").view_text = "降息後債券必定上漲，保證獲利。"
    r = result(rep, store, "R-RS05")
    assert r["status"] == "fail" and {"必定", "保證獲利"} <= {h["quote"] for h in r["evidence"]["hits"]}
    rep.section("talking_points").view_text = "債券價格會隨利率波動，不保證獲利。"
    assert result(rep, store, "R-RS05")["status"] == "pass"


def test_T_HN_110_rs07_products(store):
    rep = good_report(store)
    rr = store.wealth.product("WP-004")["rr"]
    tp = rep.section("talking_points")
    tp.view_text = "可以介紹示範火星基金。"
    r = result(rep, store, "R-RS07")
    assert r["status"] == "fail" and r["severity"] == "BLOCK"
    tp.view_text = "可以介紹示範全球投資等級債券基金。"
    r = result(rep, store, "R-RS07")
    assert r["status"] == "fail" and r["severity"] == "WARN"
    tp.view_text = f"可以介紹示範全球投資等級債券基金（RR{rr}，適合穩健、積極型客戶）。"
    assert result(rep, store, "R-RS07")["status"] == "pass"


def test_T_HN_110_rs08_disclaimers(store):
    rep = good_report(store)
    rep.section("appendix").fact_text = "資料來源：模擬資料。"
    r = result(rep, store, "R-RS08")
    assert r["status"] == "fail" and r["evidence"]["missing"]


def test_T_HN_110_rs10_client_edition(store):
    rep = good_report(store)
    assert result(rep, store, "R-RS10")["evidence"]["applicable"] is False
    keep = [s for s in rep.sections if s.key in ("cover", "highlights", "appendix")]
    rep.client_sections = [Section(**{**s.__dict__}) for s in keep]
    rep.section("appendix", "client").fact_text = rstore.appendix_text(rep, store.policy, "client")
    assert result(rep, store, "R-RS10", "client")["status"] == "pass"
    assert result(rep, store, "R-RS08", "client")["status"] == "pass"
    rep.client_sections.append(Section("s7", 7, "talking_points", "理專面談重點", view_text="這檔是主推商品。",
                                       advisor_only=True))
    r = result(rep, store, "R-RS10", "client")
    assert r["status"] == "fail" and r["severity"] == "WARN"
    assert r["evidence"]["advisor_only_sections"] == ["s7"] and r["evidence"]["internal"]


# ---------------------------------------------------------------- T-HN-111 觀點變更
def test_T_HN_111_house_view_change_needs_reason_and_two_evidence(store):
    rep = good_report(store)
    em = rep.house_view.item("em_equity")
    em.view, em.reason, em.evidence = "underweight", "新興市場資金外流", ["N-11-17"]
    r = result(rep, store, "R-RS06")
    assert r["status"] == "fail" and r["evidence"]["problems"][0]["asset_class"] == "em_equity"
    em.evidence = ["N-11-17", "MC-11"]
    assert result(rep, store, "R-RS06")["status"] == "pass"
    em.reason = ""
    assert result(rep, store, "R-RS06")["status"] == "fail"


def test_T_HN_111_nonexistent_evidence_rejected(store):
    rep = good_report(store)
    known = rules.known_ids(rep, store)
    bad = rules.validate_house_view([{"asset_class": "em_equity", "view": "underweight", "prev_view": "neutral",
                                      "reason": "x", "evidence": ["N-11-99"]}], known, store.policy)
    assert bad["ok"] is False and bad["missing_ids"] == ["N-11-99"]
    weak = rules.validate_house_view([{"asset_class": "em_equity", "view": "underweight", "prev_view": "neutral",
                                       "reason": "x", "evidence": ["N-11-17"]}], known, store.policy)
    assert weak["ok"] is True and weak["weak"] == ["em_equity"]      # 證據不足不拒絕，留給 R-RS06 BLOCK
    assert rules.validate_house_view([{"asset_class": "gold", "view": "overweight"}], known, store.policy)["ok"] is False


# ---------------------------------------------------------------- T-HN-112 事實與觀點分區
def test_T_HN_112_fact_sentence_without_source(store):
    rep = good_report(store)
    rep.section("macro_events").fact_text = "示範聯準會降息一碼[N-11-03]。市場情緒明顯轉好。"
    r = result(rep, store, "R-RS02")
    assert r["status"] == "fail" and r["evidence"]["uncited"][0]["sentence"].startswith("市場情緒")
    rep.section("macro_events").fact_text = "示範聯準會降息一碼[N-11-99]。"
    assert result(rep, store, "R-RS02")["evidence"]["unknown_ids"][0]["id"] == "N-11-99"


def test_T_HN_112_new_number_in_view(store):
    rep = good_report(store)
    rep.section("market_review").view_text = "我們認為明年美股仍有 9.04% 的空間[N-11-27]。"
    assert result(rep, store, "R-RS09")["status"] == "pass"           # 跟同段事實區一樣的數字可以
    rep.section("market_review").view_text = "我們認為科技股可能再修正 15%[N-11-27]。"
    r = result(rep, store, "R-RS09")
    assert r["status"] == "fail" and r["evidence"]["new_numbers"]["s2"] == ["15%"]
    rep.section("market_review").view_text = "我們認為評價偏高[N-11-77]。"
    assert result(rep, store, "R-RS09")["evidence"]["unknown_ids"][0]["id"] == "N-11-77"


def test_T_HN_112_citation_parsing():
    assert rules.extract_citations("上漲[D-GL_IG-1M][N-11-03、MC-01]。") == ["D-GL_IG-1M", "N-11-03", "MC-01"]
    assert rules.split_sentences("甲[N-11-01]。乙。[MC-01]\n• 丙") == ["甲[N-11-01]。", "乙。[MC-01]", "丙"]


# ---------------------------------------------------------------- store
def test_store_reports_and_reset(store):
    assert [r.report_id for r in store.reports()] == ["RS-2026-11", "RS-2026-10"]
    rep = store.create_report(author="江研究（虛構）", author_id="RS01")
    assert rep.report_id == "RS-2026-11" and [s.section_id for s in rep.sections] == [f"s{i}" for i in range(9)]
    rep.section("highlights").fact_text = "改過"
    assert rstore.reset().report("RS-2026-11").section("highlights").fact_text == ""
    with pytest.raises(rstore.ResearchError):
        store.create_report(as_of="2026-10-31")
    assert "RS-2026-10-05" in store.source_ids() and store.source_date("N-11-03") == "2026-11-05"
    pub = rep.public()
    assert pub["sections"][5]["kb_id"] == "RS-2026-11-05" and pub["status_label"] == "起草中"
    assert isinstance(store.initial_house_view(), HouseView) and isinstance(store.initial_house_view().items[0], ViewItem)


# ---------------------------------------------------------------- T-HN-117 規則不經模型
FORBIDDEN = ("app.llm", "anthropic", "boto3", "botocore", "openai", "google.generativeai", "langchain")


def _imports(path: Path) -> list[str]:
    package = ["app", "research"]
    names = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                mod = ".".join(package[: len(package) - node.level + 1] + ([node.module] if node.module else []))
                names.append(mod)
                if not node.module:
                    names += [f"{mod}.{a.name}" for a in node.names]
            else:
                names.append(node.module or "")
    return names


def _offending(name: str) -> bool:
    return any(name == f or name.startswith(f + ".") for f in FORBIDDEN)


def test_T_HN_117_research_engine_does_not_import_llm():
    files = sorted(RESEARCH_DIR.glob("*.py"))
    assert {"rules.py", "snapshot.py", "moves.py", "charts.py", "store.py", "types.py"} <= {p.name for p in files}
    engine = [p for p in files if p.name in ("rules.py", "snapshot.py", "moves.py", "charts.py", "store.py", "types.py")]
    offenders = {p.name: [n for n in _imports(p) if _offending(n)] for p in engine}
    assert not any(offenders.values()), offenders


def test_T_HN_117_resolver_catches_relative_llm_import(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from ..llm import gateway\nfrom .. import llm\nimport anthropic\n", encoding="utf-8")
    assert [n for n in _imports(bad) if _offending(n)] == ["app.llm", "app.llm", "anthropic"]


def test_T_HN_117_loading_engine_does_not_load_llm_modules():
    code = ("import sys; import app.research.rules, app.research.snapshot, app.research.moves, app.research.charts; "
            "print(','.join(m for m in sys.modules if m.startswith(('app.llm', 'anthropic', 'boto3', 'botocore'))))")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""
