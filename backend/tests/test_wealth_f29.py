"""F-29：蒙地卡羅（併 T-HN-019 目標試算）、對話式修改方案與客戶版摘要（併 T-HN-024 mock 端到端）。"""
import pytest

from app.wealth.montecarlo import simulate
from app.wealth.store import WealthError
from test_wealth_e2e import chat, checks, tools_called, wang_draft


# ---- T-HN-019：蒙地卡羅 ----
def test_T_HN_019_monte_carlo_reproducible():
    rets = [0.01, -0.02, 0.005, 0.03, -0.01]
    a = simulate(rets, 120, 1_000_000, monthly_withdrawal=8_000)
    b = simulate(rets, 120, 1_000_000, monthly_withdrawal=8_000)
    assert a == b and a["runs"] == 1000
    assert a["end_value_p10"] <= a["end_value_p50"] <= a["end_value_p90"]


def test_T_HN_019_monte_carlo_zero_volatility_matches_formula():
    # 報酬固定 0：提領 10,000 × 100 個月剛好用完 1,000,000；99 個月不會用完
    assert simulate([0.0], 99, 1_000_000, monthly_withdrawal=10_000)["success_probability"] == 1.0
    r = simulate([0.0], 101, 1_000_000, monthly_withdrawal=10_000)
    assert r["success_probability"] == 0.0 and r["median_depletion_month"] == 100
    # 累積：每月投入 1,000、12 個月、報酬 0 → 12,000；目標 12,000 達成、12,001 不達成
    assert simulate([0.0], 12, 0, monthly_contribution=1_000, target_amount=12_000)["success_probability"] == 1.0
    assert simulate([0.0], 12, 0, monthly_contribution=1_000, target_amount=12_001)["success_probability"] == 0.0


def test_T_HN_019_monte_carlo_needs_data():
    with pytest.raises(WealthError):
        simulate([], 12, 1_000)


# ---- T-HN-024：王建民後續對話 ----
def test_T_HN_024_monte_carlo_turn(client, no_network):
    sid, _ = wang_draft(client)
    events = chat(client, sid, "用蒙地卡羅算一下成功機率")
    call = next(e for e in events if e["type"] == "tool_call" and e["tool"] == "plan_goal")
    assert call["input"]["method"] == "monte_carlo"
    result = next(e for e in events if e["type"] == "tool_result" and e["tool"] == "plan_goal")["result"]
    mc = result["monte_carlo"]
    assert mc["plan_id"] == "P2" and 0 <= mc["success_probability"] <= 1
    text = [e for e in events if e["type"] == "message"][-1]["text"]
    assert "不是保證" in text


def test_T_HN_024_domestic_replan(client, no_network):
    sid, _ = wang_draft(client)
    events = chat(client, sid, "客戶不想碰海外")
    plan = next(e for e in events if e["type"] == "tool_result" and e["tool"] == "build_allocation")["result"]
    assert all(i.get("region") == "台灣" for i in plan["items"] if i["product_id"] != "deposit")
    assert all((i.get("rr") or 0) <= 4 for i in plan["items"])
    results = checks(events)
    assert results and results[-1]["block_count"] == 0 and results[-1]["plan_id"] == plan["plan_id"]


def test_T_HN_024_client_summary_checked(client, no_network):
    from app.main import sessions
    sid, _ = wang_draft(client)
    events = chat(client, sid, "幫我寫客戶版摘要和面談重點")
    assert "get_proposal" in tools_called(events)
    p = sessions.get(sid).proposal
    summary = p.sections["client_summary"]
    assert summary.text and "AI 輔助產生" in summary.text and summary.updated_by == "agent"
    assert p.sections["talking_points"].text
    # 客戶版摘要同樣經過禁用語與數字檢查
    from app.tools.write_section import check_section
    from app.wealth.workbench import wealth_store
    problems = check_section(p, wealth_store(), "這個方案保證獲利，年報酬 12.34%。")
    kinds = " ".join(x["message"] for x in problems)
    assert "保證獲利" in kinds and "12.34" in kinds
