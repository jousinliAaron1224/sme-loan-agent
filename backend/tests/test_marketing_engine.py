"""T-HN-094～098 行銷引擎：商機、客群條件、名單規則與漏斗、不能加回、成效預估；以及引擎不經模型、派發與回寫。"""
import ast
from datetime import date
from pathlib import Path

import pytest

from app.marketing import store as mstore
from app.marketing.copy_rules import check_copy
from app.marketing.estimate import estimate_campaign, primary_channel, rates_for
from app.marketing.opportunities import suggest_opportunities
from app.marketing.screening import screen_audience
from app.marketing.segment import SegmentError, build_segment
from app.marketing.store import MarketingError
from app.marketing.types import Copy

MK_DIR = Path(__file__).resolve().parents[1] / "app" / "marketing"
MK001 = [{"field": "age", "op": "between", "value": [35, 64]},
         {"field": "td_maturity_days", "op": "between", "value": [1, 60]},
         {"field": "cash_ratio", "op": "gt", "value": 0.4}]


@pytest.fixture()
def st():
    s = mstore.reset()
    yield s
    s.reset()


def clean(s, n=1, **kw):
    """找 n 位不會被任何規則擋的客戶（可再加條件）。"""
    out = []
    for c in s.customers():
        if (not c["opt_out"] and c["marketing_consent"] and c["risk_profile"] in ("穩健", "積極")
                and c["kyc_expiry"] and c["kyc_expiry"] >= s.as_of and s.contacts_within(c["customer_id"]) < 2
                and all(c.get(k) == v for k, v in kw.items())):
            out.append(c)
        if len(out) == n:
            return out
    raise AssertionError("找不到符合的客戶")


def first(s, pred):
    return next(c for c in s.customers() if pred(c))


# ---------------------------------------------------------------- T-HN-094
def test_T_HN_094_opportunity_counts_match_direct_count(st):
    a = st.as_of_date
    ops = {o.op_id: o for o in suggest_opportunities(st)}
    assert 3 <= len(ops) <= 5

    def d(x):
        return date.fromisoformat(x)
    want = {
        "OP-01": sum(1 for c in st.customers() if c["cash_ratio"] > 0.4
                     and any(0 < (d(t["date"]) - a).days <= 60 for t in c["td_maturities"])),
        "OP-02": sum(1 for c in st.customers() if c["kyc_expiry"] and 0 <= (d(c["kyc_expiry"]) - a).days <= 30),
        "OP-03": sum(1 for c in st.customers() if max(c["holdings_summary"][k] for k in
                     ("bond", "equity", "multi_asset", "commodity", "structured")) > 0.6),
        "OP-04": sum(1 for c in st.customers() if c["risk_profile"] in ("穩健", "積極")      # WP-016 是 RR3
                     and c["kyc_expiry"] and c["kyc_expiry"] >= st.as_of),
        "OP-05": sum(1 for c in st.customers()
                     if (a - max([d(c["last_txn_date"])] + [d(x["date"]) for x in c["last_contacts"]])).days >= 180),
    }
    for op_id, n in want.items():
        assert ops[op_id].count == n, op_id
        assert str(n) in ops[op_id].reason
    assert ops["OP-01"].product_ids == ["WP-004"] and ops["OP-02"].product_ids == []
    # 商機帶的條件拿去建客群，人數一樣（OP-04 除外：它多了「KYC 有效」，條件是 kyc_days_left ≥ 0）
    for op_id in ("OP-01", "OP-02", "OP-03", "OP-04", "OP-05"):
        assert build_segment(st, [c.public() for c in ops[op_id].conditions]).count == ops[op_id].count, op_id


# ---------------------------------------------------------------- T-HN-095
@pytest.mark.parametrize("bad", [
    {"field": "salary", "op": "gt", "value": 1},                 # 不支援的欄位
    {"field": "age", "op": "in", "value": [30]},                 # 數字欄位不能用 in
    {"field": "age", "op": "like", "value": 30},                 # 不支援的運算子
    {"field": "age", "op": "between", "value": [64, 35]},        # 下限 > 上限
    {"field": "age", "op": "gt", "value": "三十"},               # 型別錯
    {"field": "cash_ratio", "op": "gt", "value": 40},            # 比例要 0～1
    {"field": "risk_profile", "op": "gt", "value": "穩健"},      # 文字欄位不能比大小
    {"field": "held_products", "op": "eq", "value": "WP-004"},   # 清單欄位只能 in／not_in
    "age > 30",                                                  # 不是結構化條件
])
def test_T_HN_095_invalid_conditions_rejected(st, bad):
    with pytest.raises(SegmentError):
        build_segment(st, [bad])


def test_T_HN_095_valid_conditions_count(st):
    seg = build_segment(st, MK001)
    a = st.as_of_date
    want = sorted(c["customer_id"] for c in st.customers() if 35 <= c["age"] <= 64 and c["cash_ratio"] > 0.4
                  and min([(date.fromisoformat(t["date"]) - a).days for t in c["td_maturities"]
                           if date.fromisoformat(t["date"]) > a] or [999]) <= 60)
    assert sorted(seg.customer_ids) == want and seg.count == len(want) > 0
    assert [c.label for c in seg.conditions] == ["年齡 35～64 歲", "定存到期天數 1～60 天", "現金比例 > 40%"]
    assert sum(r["count"] for r in seg.profile["age"]) == seg.count
    assert sum(r["count"] for r in seg.profile["risk_profile"]) == seg.count
    assert build_segment(st, [{"field": "held_products", "op": "in", "value": ["WP-004"]}]).count == sum(
        1 for c in st.customers() if "WP-004" in c["held_products"])
    assert build_segment(st, [{"field": "risk_profile", "op": "in", "value": "未評估"}]).count == sum(
        1 for c in st.customers() if c["risk_profile"] is None)
    assert build_segment(st, []).count == 1200


# ---------------------------------------------------------------- T-HN-096
def _rules(funnel):
    return {e.customer_id: e.rule_id for e in funnel.excluded}


def test_T_HN_096_rule_by_rule(st):
    ok = clean(st)[0]
    opt = first(st, lambda c: c["opt_out"])
    noprof = first(st, lambda c: c["risk_profile"] is None and not c["opt_out"])
    cons = first(st, lambda c: c["risk_profile"] == "保守" and not c["opt_out"] and c["kyc_expiry"] >= st.as_of
                 and st.contacts_within(c["customer_id"]) < 2)
    exp = first(st, lambda c: c["risk_profile"] and c["kyc_expiry"] < st.as_of and not c["opt_out"])
    busy = first(st, lambda c: st.contacts_within(c["customer_id"]) >= 2 and not c["opt_out"]
                 and c["risk_profile"] in ("穩健", "積極") and c["kyc_expiry"] >= st.as_of)
    one = first(st, lambda c: st.contacts_within(c["customer_id"]) == 1 and not c["opt_out"]
                and c["risk_profile"] in ("穩健", "積極") and c["kyc_expiry"] >= st.as_of)
    ids = [x["customer_id"] for x in (ok, opt, noprof, cons, exp, busy, one)]
    f = screen_audience(st, ids, ["WP-004"], ["advisor", "line", "sms", "edm"])
    r = _rules(f)
    assert r[opt["customer_id"]] == "R-MK01"
    assert r[noprof["customer_id"]] == "R-MK02"           # 未做風險屬性評估 → 任何有 RR 的商品都不適合
    assert cons["customer_id"] not in r                   # 保守 RR2 ≥ WP-004 RR2
    assert r[exp["customer_id"]] == "R-MK03"
    assert r[busy["customer_id"]] == "R-MK05"
    assert one["customer_id"] not in r and ok["customer_id"] not in r
    assert [e.customer_id for e in f.kyc_update] == [exp["customer_id"]]
    assert {e.rule_id: e.can_add_back for e in f.excluded} == {"R-MK01": False, "R-MK02": False,
                                                               "R-MK03": False, "R-MK05": True}
    # R-MK02：保守（RR2）碰到 RR4 商品
    assert _rules(screen_audience(st, [cons["customer_id"]], ["WP-013"], ["advisor"])) == {cons["customer_id"]: "R-MK02"}


def test_T_HN_096_channel_restrictions(st):
    old = first(st, lambda c: c["age"] >= 65 and not c["opt_out"] and c["marketing_consent"]
                and c["risk_profile"] in ("穩健", "積極") and c["kyc_expiry"] >= st.as_of
                and st.contacts_within(c["customer_id"]) < 2 and len(c["channels"]) > 1)
    nocon = first(st, lambda c: not c["marketing_consent"] and not c["opt_out"] and c["risk_profile"] in ("穩健", "積極")
                  and c["kyc_expiry"] >= st.as_of and st.contacts_within(c["customer_id"]) < 2 and len(c["channels"]) > 1)
    chans = ["advisor", "line", "sms", "edm"]
    # R-MK04：高齡＋WP-023（五年期結構型）→ 只剩理專；同一人＋WP-004 不限縮
    f = screen_audience(st, [old["customer_id"]], ["WP-023"], chans)
    assert f.leads[0].channels == ["advisor"] and f.leads[0].restrictions == ["R-MK04"]
    f = screen_audience(st, [old["customer_id"]], ["WP-004"], chans)
    assert f.leads[0].restrictions == [] and len(f.leads[0].channels) > 1
    # R-MK06：未同意行銷 → 只剩理專；同意的人不限縮（上面那位）
    f = screen_audience(st, [nocon["customer_id"]], ["WP-004"], chans)
    assert f.leads[0].channels == ["advisor"] and f.leads[0].restrictions == ["R-MK06"]


def test_T_HN_096_per_advisor_cap(st):
    a001 = clean(st, 3, advisor_id="A002")
    st.policy["max_leads_per_advisor"] = 2
    f = screen_audience(st, [c["customer_id"] for c in a001], ["WP-004"], ["advisor"])
    assert f.final == 2 and len(f.queued) == 1 and f.by_advisor == {"A002": 2} and f.by_advisor_queued == {"A002": 1}
    st.policy["max_leads_per_advisor"] = 3
    f = screen_audience(st, [c["customer_id"] for c in a001], ["WP-004"], ["advisor"])
    assert f.final == 3 and f.queued == []


def test_T_HN_096_funnel_sums_mk001(st):
    camp = st.set_segment("MK-001", MK001)
    f = camp.funnel
    assert f.matched == camp.segment.count == f.steps[0].remaining
    prev = f.matched
    for s in f.steps[1:]:
        if s.kind == "restrict":
            assert s.remaining == prev
        else:
            assert s.remaining == prev - s.removed
        prev = s.remaining
    assert f.final == len(f.leads) == prev
    assert f.matched == f.final + len(f.queued) + len(f.excluded)
    excl = {s.rule_id: s.removed for s in f.steps if s.kind == "exclude"}
    for rule in ("R-MK01", "R-MK02", "R-MK03", "R-MK05"):
        assert excl[rule] > 0, f"漏斗 {rule} 要看得到剔除"
        assert excl[rule] == sum(1 for e in f.excluded if e.rule_id == rule)
    assert max(f.by_advisor.values()) <= st.policy["max_leads_per_advisor"]
    assert sum(f.by_advisor.values()) == f.final
    assert all("○" in l.name for l in f.leads)


# ---------------------------------------------------------------- T-HN-097
def test_T_HN_097_add_back(st):
    camp = st.set_segment("MK-001", MK001)
    by_rule = {}
    for e in camp.funnel.excluded:
        by_rule.setdefault(e.rule_id, e.customer_id)
    for rule in ("R-MK01", "R-MK02", "R-MK03"):
        with pytest.raises(MarketingError) as ei:
            st.add_back("MK-001", by_rule[rule], "客戶主動來電詢問")
        assert ei.value.code == "forbidden_add_back"
    busy = by_rule["R-MK05"]
    with pytest.raises(MarketingError) as ei:
        st.add_back("MK-001", busy, "  ")
    assert ei.value.code == "reason_required"
    before = camp.funnel.final + len(camp.funnel.queued)
    camp = st.add_back("MK-001", busy, "客戶上週來電表示有興趣")
    lead = next(l for l in camp.funnel.leads + camp.funnel.queued if l.customer_id == busy)
    assert lead.added_back and lead.reason == "客戶上週來電表示有興趣"
    assert camp.funnel.final + len(camp.funnel.queued) == before + 1
    # 不在排除清單的人
    with pytest.raises(MarketingError):
        st.add_back("MK-001", camp.funnel.leads[0].customer_id, "理由")
    # 加回後客戶變成拒絕行銷 → 重算時 R-MK01 照擋
    st.customer(busy)["opt_out"] = True
    camp = st.recompute("MK-001")
    assert {e.customer_id: e.rule_id for e in camp.funnel.excluded}[busy] == "R-MK01"


# ---------------------------------------------------------------- T-HN-098
def test_T_HN_098_estimate_by_hand(st):
    camp = st.set_segment("MK-001", MK001)
    est, f = camp.estimate, camp.funnel
    hist = [dict(r, channel=h["channel"]) for h in st.history() for r in h["results"]]
    resp = conv = 0.0
    low = set()
    for l in f.leads:
        ch = primary_channel(l.channels, camp.channels)
        rows = [r for r in hist if r["segment"] == l.segment and r["channel"] == ch]
        if sum(r["reached"] for r in rows) < 100:
            rows = [r for r in hist if r["channel"] == ch]
            low.add(l.segment)
        n = sum(r["reached"] for r in rows)
        resp += sum(r["responded"] for r in rows) / n
        conv += sum(r["converted"] for r in rows) / n
    assert est.reach == f.final
    assert est.responses == round(resp) and est.conversions == round(conv)
    assert est.response_rate == round(est.responses / est.reach, 4)
    bond = [h for h in st.history() if h["product_type"] == "bond_fund"]
    avg = sum(h["new_assets"] for h in bond) / sum(h["converted"] for h in bond)
    assert est.new_assets == int(round(conv * avg, -4))
    chans = {c["channel"]: c for c in st.channels().values()}
    cost = sum(chans[ch]["unit_cost"] * sum(1 for l in f.leads if ch in l.channels) + chans[ch]["fixed_cost"]
               for ch in camp.channels)
    assert est.cost == round(cost)
    assert est.fee_revenue == round(est.new_assets * 0.015)
    assert est.roi == round((est.fee_revenue - est.cost) / est.cost, 4)
    assert set(est.low_sample_segments) == low and est.low_sample == bool(low)
    assert set(est.explain) >= {"reach", "responses", "conversions", "new_assets", "cost", "fee_revenue", "roi"}


def test_T_HN_098_low_sample_flag(st):
    # SG03 從來沒有用理專通路做過 → 樣本少，用 advisor 全部客群的比率
    r = rates_for(st, "SG03", "advisor")
    assert r["low_sample"] and r["samples"] == 0 and r["source"] == "advisor（全部客群）"
    lead_ids = [c["customer_id"] for c in clean(st, 3, segment="SG03")]
    f = screen_audience(st, lead_ids, ["WP-004"], ["advisor"])
    est = estimate_campaign(st, f, ["WP-004"], ["advisor"], 10000)
    assert est.low_sample and est.low_sample_segments == ["SG03"]
    assert est.by_group[0]["note"] == "樣本少，參考用"


# ---------------------------------------------------------------- 其他：不經模型、文案規則、派發與回寫
def test_marketing_engine_does_not_import_llm():
    forbidden = ("app.llm", "anthropic", "boto3", "botocore", "openai", "google.generativeai", "langchain")
    for path in sorted(MK_DIR.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [("." * node.level) + (node.module or "")]
            for n in names:
                assert not any(n.startswith(f) for f in forbidden) and not n.startswith("..llm"), (path.name, n)


def test_copy_rules(st):
    pol, shelf = st.policy, st.products()
    good = "【示範銀行】定存到期了嗎？歡迎預約理專聊聊資金安排。拒收請回覆N"
    assert check_copy("sms", good, pol, shelf) == []
    assert [r["rule_id"] for r in check_copy("sms", "定存到期了嗎？歡迎預約理專。", pol, shelf)] == ["R-MK10"]
    assert "SMS_LENGTH" in [r["rule_id"] for r in check_copy("sms", good + "字" * 50, pol, shelf)]
    bad = "【示範銀行】示範全球投資等級債券基金近一年 6.2% 報酬，快來申購！拒收請回覆N"
    assert [r["rule_id"] for r in check_copy("line", bad, pol, shelf)] == ["R-MK11"]
    assert check_copy("advisor", "示範全球投資等級債券基金近一年 6.2%", pol, shelf) == []


def test_dispatch_tasks_and_opt_out_writeback(st):
    camp = st.set_segment("MK-001", MK001)
    assert st.dispatch_blockers("MK-001")
    with pytest.raises(MarketingError):
        st.dispatch("MK-001", "MK02")
    camp.approval["status"] = "approved"
    camp.compliance["status"] = "conditional"
    st.put_copy("MK-001", Copy(channel="line", text="v1"))
    st.put_copy("MK-001", Copy(channel="line", text="v2", by="compliance"))
    assert camp.copies["line"].version == 2 and camp.copies["line"].history[0]["text"] == "v1"
    camp = st.dispatch("MK-001", "MK02")
    assert camp.status == "dispatched" and camp.dispatch["task_count"] == camp.funnel.final
    mine = st.tasks("A001")
    assert len(mine) == camp.funnel.by_advisor["A001"] <= 40
    assert all(t.tag == "年底定存" for t in mine)
    tags = st.customer_tags(["W006"])
    assert tags["W006"][0]["tag"] == "年底定存"
    t = next(t for t in mine if t.customer_id == "W006")
    st.mark_task(t.task_id, "not_needed", opt_out=True, by="A001")
    assert st.customer("W006")["opt_out"] is True
    assert camp.dispatch["progress"]["not_needed"] == 1
    f = screen_audience(st, ["W006"], ["WP-004"], ["advisor"])
    assert _rules(f) == {"W006": "R-MK01"}
    assert st.reset() is None and st.customer("W006")["opt_out"] is False and st.tasks() == []
