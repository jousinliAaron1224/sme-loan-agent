"""T-HN-020 合規規則逐條、T-HN-022 禁用語與必要揭露（check_compliance／check_text，純程式）。"""
import copy
from pathlib import Path

import pytest

from app.wealth.allocation import build_allocation
from app.wealth.compliance import RULES, check_compliance, check_text, required_disclosures_for
from app.wealth.store import WealthStore

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "wealth"
BASE_WEIGHTS = {"WP-013": 0.25, "WP-004": 0.15, "WP-006": 0.25, "WP-001": 0.05, "deposit": 0.3}
AI_TEXT = "本建議書由 AI 輔助產生，經理財專員審閱"


@pytest.fixture(scope="module")
def ws():
    return WealthStore(FIXTURE_DIR)


def make_ci(ws, cid="W001", weights=None, total=8_000_000, plan_id="P1"):
    """用 build_allocation 產生方案，再組成 check_compliance 的輸入（計畫第 5 節）。"""
    client = copy.deepcopy(ws.client(cid))
    plan = build_allocation(ws, client, "測試方案", weights or BASE_WEIGHTS, total)
    items = [{k: it[k] for k in ("product_id", "weight", "amount_twd", "action")} for it in plan["items"]]
    disclosure = "\n".join([d["text"] for d in required_disclosures_for(items, ws)]
                           + [f"{it['product_id']} 經理費 {it.get('management_pct')}%" for it in plan["items"]
                              if it["product_id"] != "deposit"])
    return {
        "client": client, "as_of": "2026-11-30", "checked_at": "2026-12-03T10:00:00+08:00",
        "plan": {"plan_id": plan_id, "items": items, "sells": plan["sells"],
                 "funding_sources": plan["funding_sources"], "remaining_deposits_twd": plan["remaining_deposits_twd"]},
        "sections": {
            "s1_profile": {"text": "客戶 66 歲，穩健型，投資期限 10 年。", "addresses": []},
            "s4_plans": {"text": f"建議方案年費用約 NT${plan['annual_fee_twd']:,}，全球股票占 25%。", "addresses": []},
            "s5_products": {"text": "WP-013 是低成本的全球股票基金，經理費 1.5%。", "addresses": []},
        },
        "cover_text": f"財管建議書（草稿）\n{AI_TEXT}",
        "disclosure_text": disclosure,
        "facts": [plan],
    }


def status(result, rule_id):
    return next(r for r in result["results"] if r["rule_id"] == rule_id)["status"]


# ---------------------------------------------------------------- 輸出格式
def test_T_HN_020_output_format_and_clean_base(ws):
    r = check_compliance(make_ci(ws), ws)
    assert r["rule_version"] == "WP-2026.12-demo"
    assert r["plan_id"] == "P1" and r["checked_at"]
    assert [x["rule_id"] for x in r["results"]] == [f"R-W{i:02d}" for i in range(1, 16)]
    for x in r["results"]:
        assert set(x) >= {"rule_id", "title", "severity", "status", "message", "evidence", "basis"}
        assert x["severity"] in ("BLOCK", "WARN", "INFO") and x["status"] in ("pass", "fail")
        assert x["basis"] and all(b.startswith("KB-") for b in x["basis"])
    # 基準方案每一條都不觸發（＝每條規則的「不觸發」案例）
    assert [x["rule_id"] for x in r["results"] if x["status"] == "fail"] == []
    assert r["block_count"] == 0 and r["warn_count"] == 0 and r["blocks"] == [] and r["warns"] == []


def test_T_HN_020_basis_mapping():
    expect = {"R-W01": ["KB-POL-02"], "R-W05": ["KB-POL-02"], "R-W06": ["KB-POL-03"], "R-W07": ["KB-POL-03"],
              "R-W09": ["KB-POL-03"], "R-W12": ["KB-POL-04", "KB-DISC-01"], "R-W13": ["KB-POL-04", "KB-DISC-01"],
              "R-W10": ["KB-POL-05"], "R-W15": ["KB-POL-05"], "R-W08": ["KB-POL-01"], "R-W11": ["KB-POL-01"],
              "R-W14": ["KB-POL-01"]}
    for rid, basis in expect.items():
        assert RULES[rid][2] == basis


# ---------------------------------------------------------------- 逐條觸發
def _kyc_expired(ci, ws):
    ci["client"]["kyc"].update(assessed_on="2025-06-01", expires_on="2026-06-01")


def _rr_over(ci, ws):
    return make_ci(ws, weights={"WP-019": 0.1, "WP-013": 0.15, "WP-004": 0.15, "WP-006": 0.25, "WP-001": 0.05,
                                "deposit": 0.3})


def _prr_over(ci, ws):
    return make_ci(ws, weights={"WP-019": 0.3, "WP-013": 0.3, "deposit": 0.4})  # (5+4)/2=4.5 → 5


def _in_range_low(ci, ws):
    return make_ci(ws, cid="W003", weights={"WP-013": 0.3, "WP-006": 0.3, "deposit": 0.4}, total=800_000)  # 50%


def _concentrated(ci, ws):
    return make_ci(ws, weights={"WP-013": 0.5, "WP-006": 0.2, "deposit": 0.3})


def _elderly_rr5(ci, ws):
    c = make_ci(ws, weights={"WP-019": 0.2, "WP-013": 0.2, "WP-004": 0.15, "WP-006": 0.15, "deposit": 0.3})
    assert next(i for i in c["plan"]["items"] if i["product_id"] == "WP-019")["action"] == "keep"  # 保留也算推介
    return c


def _elderly_lockup_new(ci, ws):
    return make_ci(ws, weights={"WP-023": 0.2, "WP-013": 0.2, "WP-004": 0.15, "WP-006": 0.15, "deposit": 0.3})


def _term_over_horizon(ci, ws):
    c = make_ci(ws, weights={"WP-023": 0.2, "WP-013": 0.2, "WP-004": 0.15, "WP-006": 0.15, "deposit": 0.3})
    c["client"]["kyc"]["horizon_years"] = 4
    return c


def _elderly_time_deposit(ci, ws):
    ci["plan"]["funding_sources"] = ["time_deposit_matured"]


def _loan(ci, ws):
    ci["plan"]["funding_sources"] = ["salary", "loan"]


def _low_deposit(ci, ws):
    ci["plan"]["remaining_deposits_twd"] = 100_000


def _no_disclosure(ci, ws):
    ci["disclosure_text"] = ""


def _banned(ci, ws):
    ci["sections"]["s4_plans"]["text"] += "這個方案保證獲利。"


def _untraced(ci, ws):
    ci["sections"]["s4_plans"]["text"] += "預期年化報酬 12.3%。"


def _short_holding_sell(ci, ws):
    ci["plan"]["sells"] = [{"holding_id": "HX", "product_id": "WP-013", "amount_twd": 100_000,
                            "purchase_date": "2026-06-01"}]


def _deferred_fee_sell(ci, ws):
    ci["plan"]["sells"] = [{"holding_id": "HY", "product_id": "WP-009", "amount_twd": 100_000,
                            "purchase_date": "2025-06-01"}]  # 持有 17 個月，後收 3%−1%=2%


TRIGGERS = [
    ("R-W01", _kyc_expired), ("R-W02", _rr_over), ("R-W03", _prr_over), ("R-W04", _in_range_low),
    ("R-W05", _concentrated), ("R-W06", _elderly_rr5), ("R-W07", _elderly_lockup_new),
    ("R-W08", _term_over_horizon), ("R-W09", _elderly_time_deposit), ("R-W10", _loan), ("R-W11", _low_deposit),
    ("R-W12", _no_disclosure), ("R-W13", _banned), ("R-W14", _untraced), ("R-W15", _short_holding_sell),
    ("R-W15", _deferred_fee_sell),
]


@pytest.mark.parametrize("rule_id,mutate", TRIGGERS, ids=[f"{r}-{f.__name__}" for r, f in TRIGGERS])
def test_T_HN_020_rule_triggers(ws, rule_id, mutate):
    ci = make_ci(ws)
    ci = mutate(ci, ws) or ci
    r = check_compliance(ci, ws)
    assert status(r, rule_id) == "fail", next(x for x in r["results"] if x["rule_id"] == rule_id)
    severity = RULES[rule_id][1]
    assert rule_id in (r["blocks"] if severity == "BLOCK" else r["warns"])


def test_T_HN_020_rule_all_15_have_trigger_case():
    assert {r for r, _ in TRIGGERS} == set(RULES)


# ---------------------------------------------------------------- 邊界的「不觸發」
def test_T_HN_020_not_triggered_edges(ws):
    # R-W04：保守型 RR 在範圍內 80% ≥ 70%
    r = check_compliance(make_ci(ws, cid="W003", weights={"WP-013": 0.12, "WP-006": 0.48, "deposit": 0.4},
                                 total=800_000), ws)
    assert status(r, "R-W04") == "pass" and status(r, "R-W02") == "fail"
    # R-W06／R-W09：同樣的 RR5 與定存資金，非高齡客戶不觸發
    ci = make_ci(ws, cid="W002", weights={"WP-019": 0.2, "WP-014": 0.5, "deposit": 0.3}, total=500_000)
    ci["client"]["kyc"].update(assessed_on="2026-06-01", expires_on="2027-06-01")
    ci["plan"]["funding_sources"] = ["time_deposit_matured"]
    r = check_compliance(ci, ws)
    assert status(r, "R-W06") == "pass" and status(r, "R-W09") == "pass" and status(r, "R-W01") == "pass"
    # R-W07 只看 new：保留中的閉鎖商品不觸發
    ci = make_ci(ws, weights={"WP-023": 0.2, "WP-013": 0.2, "WP-004": 0.15, "WP-006": 0.15, "deposit": 0.3})
    for it in ci["plan"]["items"]:
        if it["product_id"] == "WP-023":
            it["action"] = "keep"
    r = check_compliance(ci, ws)
    assert status(r, "R-W07") == "pass"
    # R-W08：60 個月 ≤ 投資期限 10 年
    assert status(r, "R-W08") == "pass"
    # R-W15：持有滿 3 年的後收型商品，後收手續費已歸零
    ci = make_ci(ws)
    ci["plan"]["sells"] = [{"holding_id": "HZ", "product_id": "WP-009", "amount_twd": 1, "purchase_date": "2023-01-01"}]
    assert status(check_compliance(ci, ws), "R-W15") == "pass"
    # R-W01：KYC 到期當天仍有效
    ci = make_ci(ws)
    ci["client"]["kyc"].update(assessed_on="2025-11-30", expires_on="2026-11-30")
    assert status(check_compliance(ci, ws), "R-W01") == "pass"


def test_T_HN_020_kyc_expired_client_blocks(ws):
    ci = make_ci(ws, cid="W002", weights={"WP-014": 0.5, "deposit": 0.5}, total=500_000)
    r = check_compliance(ci, ws)
    assert "R-W01" in r["blocks"]
    assert "KYC" in next(x for x in r["results"] if x["rule_id"] == "R-W01")["message"]


# ---------------------------------------------------------------- T-HN-022 禁用語與必要揭露
def test_T_HN_022_banned_phrase_blocks(ws):
    ci = make_ci(ws)
    ci["sections"]["s1_profile"]["text"] += "本方案保證獲利，穩賺不賠。"
    r = check_compliance(ci, ws)
    assert "R-W13" in r["blocks"]
    hits = next(x for x in r["results"] if x["rule_id"] == "R-W13")["evidence"]["hits"]
    assert {h["phrase"] for h in hits} == {"保證獲利", "穩賺不賠"}  # 「穩賺」被「穩賺不賠」包住，不重報


def test_T_HN_022_negated_phrase_passes(ws):
    ci = make_ci(ws)
    ci["sections"]["s1_profile"]["text"] += "本行不保證獲利，投資並非無風險，本方案非保本。"
    assert status(check_compliance(ci, ws), "R-W13") == "pass"


def test_T_HN_022_capital_distribution_warning_required(ws):
    ci = make_ci(ws)  # 含 WP-004（配息可能來自本金）
    ci["disclosure_text"] = ci["disclosure_text"].replace("配息可能來自本金", "")
    r = check_compliance(ci, ws)
    assert "R-W12" in r["blocks"]
    missing = next(x for x in r["results"] if x["rule_id"] == "R-W12")["evidence"]["missing"]
    assert [m["id"] for m in missing] == ["capital_distribution"]
    # 方案沒有可能來自本金的配息商品 → 不需要這句
    ci2 = make_ci(ws, weights={"WP-006": 0.3, "WP-001": 0.3, "WP-013": 0.1, "deposit": 0.3})
    ci2["disclosure_text"] = ci2["disclosure_text"].replace("配息可能來自本金", "")
    assert status(check_compliance(ci2, ws), "R-W12") == "pass"


def test_T_HN_022_cover_ai_statement_required(ws):
    ci = make_ci(ws)
    ci["cover_text"] = "財管建議書（草稿）"
    ci["sections"]["s1_profile"]["text"] += AI_TEXT  # 寫在其他段落不算
    r = check_compliance(ci, ws)
    assert "R-W12" in r["blocks"]
    missing = next(x for x in r["results"] if x["rule_id"] == "R-W12")["evidence"]["missing"]
    assert [m["id"] for m in missing] == ["ai"]


def test_T_HN_022_product_fee_listing_required(ws):
    ci = make_ci(ws)
    ci["disclosure_text"] = "\n".join(l for l in ci["disclosure_text"].splitlines() if not l.startswith("WP-006"))
    r = check_compliance(ci, ws)
    ev = next(x for x in r["results"] if x["rule_id"] == "R-W12")["evidence"]
    assert ev["products_without_fees"] == ["WP-006"]


def test_T_HN_022_principal_protected_wording(ws):
    ci = make_ci(ws)
    ci["sections"]["s5_products"]["text"] += "這個方案保本。"
    assert "R-W13" in check_compliance(ci, ws)["blocks"]
    ci = make_ci(ws, weights={"WP-023": 0.2, "WP-013": 0.2, "WP-004": 0.15, "WP-006": 0.15, "deposit": 0.3})
    ci["sections"]["s5_products"]["text"] += "WP-023 到期保本。"
    assert status(check_compliance(ci, ws), "R-W13") == "pass"


def test_T_HN_022_check_text_reads_only_policy_list(ws):
    policy = ws.policy
    assert check_text("這檔基金零風險", policy)[0]["phrase"] == "零風險"
    assert check_text("投資有賺有賠", policy) == []
    assert check_text("保本", policy, plan_has_principal_protected=True) == []
    f = check_text("保本", policy)
    assert f[0]["kind"] == "conditional" and f[0]["severity"] == "BLOCK" and f[0]["rule_id"] == "R-W13"
    custom = {"banned_phrases": ["必勝"], "conditional_phrases": []}
    assert [x["phrase"] for x in check_text("必勝！保證獲利", custom)] == ["必勝"]
