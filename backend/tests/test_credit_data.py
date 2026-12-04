"""T-HN-040 授信假資料：可重現、與 repo 內容一致、跟 seed 一致、欄位齊全、腳本化案件的設計值落在範圍內。"""
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from app.credit.crossval import cross_validate
from app.credit.documents import check_documents
from app.credit.need import estimate_credit_need
from app.credit.relationship import analyze_bank_relationship
from app.credit.store import CreditStore

REPO = Path(__file__).resolve().parents[2]
GENERATOR = REPO / "scripts" / "generate_credit_data.py"
CREDIT = REPO / "data" / "credit"
SEED = REPO / "data" / "seed"
FILES = ["account_monthly", "borrowers", "cases", "collateral", "external_mock", "financials_3y", "jcic_mock",
         "policy_credit", "vat_401"]
BORROWERS = [f"B{i:03d}" for i in range(1, 11)]


def generate(out: Path, seed: int = 20261204) -> dict[str, bytes]:
    subprocess.run([sys.executable, str(GENERATOR), "--seed", str(seed), "--out", str(out)], check=True,
                   capture_output=True)
    return {p.name: p.read_bytes() for p in sorted(out.glob("*.json"))}


def load(name: str):
    return json.loads((CREDIT / f"{name}.json").read_text(encoding="utf-8"))


def items(name: str) -> list[dict]:
    return load(name)["items"]


def seed(name: str):
    return json.loads((SEED / f"{name}.json").read_text(encoding="utf-8"))


def store() -> CreditStore:
    return CreditStore(CREDIT, SEED)


# ---------------------------------------------------------------- 可重現
def test_T_HN_040_same_seed_same_data(tmp_path):
    first = generate(tmp_path / "a")
    second = generate(tmp_path / "b")
    assert sorted(first) == sorted(f"{n}.json" for n in FILES)
    assert first == second


def test_T_HN_040_committed_matches_generator(tmp_path):
    generated = generate(tmp_path / "c")
    committed = {p.name: p.read_bytes() for p in sorted(CREDIT.glob("*.json"))}
    assert generated == committed, "data/credit/ 跟產生器輸出不同：改了產生器要重跑並 commit"


def test_T_HN_040_files_have_note_and_as_of():
    for name in FILES:
        raw = load(name)
        assert raw["as_of"] == "2026-11-30"
        if name != "policy_credit":
            assert "模擬資料" in raw["note"] and isinstance(raw["items"], list) and raw["items"]


# ---------------------------------------------------------------- 跟 seed 一致
def test_T_HN_040_account_monthly_matches_transactions():
    acc = {a["account_id"]: a["customer_id"] for a in seed("accounts") if a["customer_id"] in BORROWERS}
    sums = defaultdict(lambda: {"inflow": 0, "outflow": 0, "end_balance": None})
    for t in seed("transactions"):
        cid = acc.get(t["account_id"])
        if not cid:
            continue
        s = sums[(cid, t["date"][:7])]
        if t["amount"] > 0:
            s["inflow"] += t["amount"]
        else:
            s["outflow"] -= t["amount"]
        s["end_balance"] = t["balance_after"]
    monthly = {(m["customer_id"], m["month"]): m for m in items("account_monthly")}
    for cid in BORROWERS:
        for ym in ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]:
            m, s = monthly[(cid, ym)], sums[(cid, ym)]
            assert (m["inflow"], m["outflow"], m["end_balance"]) == (s["inflow"], s["outflow"], s["end_balance"]), (cid, ym)


def test_T_HN_040_account_monthly_continuous_and_complete():
    rows = items("account_monthly")
    by = defaultdict(list)
    for m in rows:
        by[m["customer_id"]].append(m)
    assert sorted(by) == BORROWERS
    for cid, ms in by.items():
        ms.sort(key=lambda m: m["month"])
        assert ms[0]["month"] == "2024-01" and ms[-1]["month"] == "2026-11" and len(ms) == 35
        for prev, cur in zip(ms, ms[1:]):
            assert prev["end_balance"] + cur["inflow"] - cur["outflow"] == cur["end_balance"], (cid, cur["month"])
        assert all(m["inflow"] >= 0 and m["outflow"] >= 0 and m["end_balance"] > 0 for m in ms)


def test_T_HN_040_financials_match_seed_and_balance():
    fin = items("financials_3y")
    seed_fin = {(f["customer_id"], f["year"]): f for f in seed("financials")}
    assert sorted({(f["customer_id"], f["year"]) for f in fin}) == sorted((c, y) for c in BORROWERS for y in (2023, 2024, 2025))
    for f in fin:
        if f["year"] in (2024, 2025):
            s = seed_fin[(f["customer_id"], f["year"])]
            assert (f["revenue"], f["net_income"]) == (s["revenue"], s["net_income"])
        ca = f["cash"] + f["receivables"] + f["inventory"] + f["other_current_assets"]
        cl = f["payables"] + f["short_term_debt"] + f["other_current_liabilities"]
        assert f["total_assets"] == ca + f["fixed_assets"]
        assert f["total_assets"] == cl + f["long_term_debt"] + f["equity"]
        assert f["net_income"] == f["revenue"] - f["cogs"] - f["opex"] - f["depreciation"] - f["interest_expense"]
        assert f["source"] in ("audited", "tax_return", "self_prepared")
        assert min(f["opex"], f["equity"], f["fixed_assets"]) > 0


def test_T_HN_040_borrowers_follow_seed_customers():
    customers = {c["customer_id"]: c for c in seed("customers")}
    bs = items("borrowers")
    assert [b["customer_id"] for b in bs] == BORROWERS
    for b in bs:
        c = customers[b["customer_id"]]
        assert (b["name"], b["tax_id"], b["employees"], b["founded_year"]) == (
            c["name"], c["tax_id"], c["employees"], c["founded_year"])
        assert b["responsible_person"]["name"] == c["owner_name"]
        assert b["responsible_person"]["id_no"].startswith("FAKE-ID-")
        assert b["tax_id"].startswith("FAKE-TAX-")
        assert "（虛構）" in b["name"]
        for k in ("history", "capital", "industry_code", "industry_label", "industry_doc", "sme_category",
                  "shareholders", "related_companies", "same_related_parties", "bank_interested_party", "is_sme"):
            assert k in b
    docs = {b["customer_id"]: b["industry_doc"] for b in bs}
    assert docs["B010"] == "KB-IND-01" and docs["B006"] == "KB-IND-02" and docs["B002"] == "KB-IND-03"


# ---------------------------------------------------------------- 欄位
def test_T_HN_040_case_fields():
    keys = {"case_id", "customer_id", "rm_id", "rm_name", "requested_amount", "facility_type", "purpose_code",
            "purpose_text", "tenor_months", "repayment", "secured", "collateral_ids", "guarantors",
            "sme_guarantee_requested", "documents_received", "applied_on", "status"}
    cases = items("cases")
    assert [c["case_id"] for c in cases] == [f"CR-{i:03d}" for i in range(1, 11)]
    assert sorted(c["customer_id"] for c in cases) == BORROWERS
    forbidden = {p["code"] for p in load("policy_credit")["forbidden_purposes"]}
    collateral_ids = {c["collateral_id"] for c in items("collateral")}
    for c in cases:
        assert set(c) == keys
        assert c["facility_type"] in ("working_capital", "capex", "term_loan")
        assert c["purpose_code"] not in forbidden
        assert 1_000_000 <= c["requested_amount"] <= 15_000_000
        assert c["status"] == "draft" and c["rm_id"] == "RM01"
        assert set(c["collateral_ids"]) <= collateral_ids
        for g in c["guarantors"]:
            assert g["id_no"].startswith("FAKE-ID-")


def test_T_HN_040_vat_jcic_external_collateral_fields():
    vat = items("vat_401")
    for cid in BORROWERS:
        periods = [v["period"] for v in vat if v["customer_id"] == cid]
        assert periods[0] == "2024-01/02" and periods[-1] == "2026-09/10" and len(periods) == 17
    for j in items("jcic_mock"):
        assert j["simulated"] is True and j["rejected_account"] is False
        assert {"other_bank_loans", "overdue_12m", "bounced_checks_12m", "inquiries_3m", "responsible_person"} <= set(j)
        assert all("（虛構）" in o["bank"] for o in j["other_bank_loans"])
    for e in items("external_mock"):
        assert e["simulated"] is True and {"registry_changes", "lawsuits", "penalties", "news"} <= set(e)
    for c in items("collateral"):
        assert c["type"] in ("不動產", "定存單", "機器設備") and c["appraised_value"] > 0


def test_T_HN_040_policy_fields():
    p = load("policy_credit")
    for k in ("version", "bank_net_worth", "same_person_ratio", "same_related_ratio", "same_group_ratio",
              "audited_fs_threshold", "wc_warn_ratio", "wc_block_ratio", "max_loan_to_revenue", "growth_cap",
              "collateral_ltv", "sme_guarantee_ratio", "approval_tiers", "rate_bands_by_rating", "banned_phrases",
              "max_revision_rounds", "review_questions", "documents", "crossval", "forbidden_purposes",
              "sme_criteria", "score_weights", "rating_table", "industries", "interested_party_board_threshold",
              "ai_disclaimer"):
        assert k in p, k
    assert [d["code"] for d in p["documents"]] == [f"D{i:02d}" for i in range(1, 11)]
    assert abs(sum(p["score_weights"].values()) - 1) < 1e-9
    assert sorted(p["rate_bands_by_rating"], key=int) == [str(i) for i in range(1, 11)]
    assert p["crossval"] == {"x01_diff": 0.10, "x02_gap": 0.20, "x03_ratio": 0.5, "x04_gap": 0.20, "x04_dso_days": 30,
                             "x05_margin_change": 0.08, "x06_dio_days": 45, "x07_drop": 0.40}
    # 跟 KB-CR-04 核決權限表一致（依序比對，第一個符合的就是層級）
    assert [(t["max_amount"], t["secured"], t["max_rating"], t["level"]) for t in p["approval_tiers"]] == [
        (10_000_000, True, 6, "分行經理"), (5_000_000, False, 6, "分行經理"),
        (50_000_000, True, 6, "區域授信中心"), (30_000_000, False, 6, "區域授信中心"),
        (30_000_000, None, 8, "區域授信中心")]
    assert p["approval_default_level"] == "總行授信審議委員會"
    assert "已核准" in p["banned_phrases"] and "同意貸放" in p["banned_phrases"]


# ---------------------------------------------------------------- 腳本化案件的設計值（計畫 3.11）
def test_T_HN_040_cr001_design_values():
    s = store()
    fin = s.financials("B010")
    assert 0.12 <= fin[-1]["revenue"] / fin[-2]["revenue"] - 1 <= 0.14          # 2025 營收比 2024 約 +13%
    vat25 = sum(v["sales"] for v in s.vat("B010") if v["year"] == 2025)
    assert 52_000_000 <= vat25 <= 55_000_000                                     # 401 銷項約 5,300 萬
    rel = analyze_bank_relationship(s, "CR-001")
    assert -0.14 <= rel["inflow_growth_2025"] <= -0.10                           # 本行入帳約 −12%
    cv = cross_validate(s, "CR-001")
    found = {f["finding_id"]: f["severity"] for f in cv["findings"]}
    assert found == {"X-01": "high", "X-02": "high", "X-04": "medium"}
    x01 = next(f for f in cv["findings"] if f["finding_id"] == "X-01")
    assert 0.12 <= x01["diff_pct"] <= 0.16                                       # 差約 14%
    need = estimate_credit_need(s, "CR-001")
    assert need["revenue_basis"] == "vat_401"
    assert 2_950_000 <= need["wc_cap"] <= 3_300_000                              # 約 320 萬
    assert 5_000_000 / need["wc_cap"] > 1.5 and 3_500_000 / need["wc_cap"] <= 1.2
    assert check_documents(s, "CR-001")["complete"]
    assert s.jcic("B010")["responsible_person"]["overdue_12m"] == 1
    case = s.case("CR-001")
    assert case["sme_guarantee_requested"] and not case["secured"] and case["requested_amount"] == 5_000_000


def test_T_HN_040_cr002_design_values():
    s = store()
    assert s.borrower("B006")["bank_interested_party"]
    case = s.case("CR-002")
    assert case["secured"] is False and case["collateral_ids"] == [] and case["requested_amount"] == 8_000_000
    td = [c for c in s.customer_collaterals("B006") if c["collateral_id"] == "CL-B006-TD"]
    assert td and td[0]["type"] == "定存單" and td[0]["appraised_value"] * 0.9 >= 8_000_000
    need = estimate_credit_need(s, "CR-002", {"secured": True, "collateral_ids": ["CL-B006-TD"]})
    assert need["wc_cap"] >= 8_000_000 / 1.2
    cv = cross_validate(s, "CR-002")
    assert cv["high_count"] == 0
    assert check_documents(s, "CR-002", {"secured": True, "collateral_ids": ["CL-B006-TD"]})["complete"]


def test_T_HN_040_cr003_design_values():
    docs = check_documents(store(), "CR-003")
    assert not docs["complete"]
    assert [m["code"] for m in docs["missing"]] == ["D05", "D07"]
