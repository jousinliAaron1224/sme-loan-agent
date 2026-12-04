"""授信合規檢查：T-HN-045 R-C01～R-C15 逐條（每條至少一個觸發、一個不觸發）、T-HN-050 疑點不得隱藏（引擎部分）、
T-HN-051 不做授信決定（禁用語部分）、T-HN-052 個資遮罩、T-HN-056 合規檢查不經模型，以及三件腳本化案件的設計值。

ci 的組法模擬「Agent 已寫完並說明」：段落文字可以是空字串，c6_findings 的 addresses 放所有疑點代號，
recorded_findings 用 cross_validate 的 findings，封面放 AI 輔助聲明。
"""
import ast
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.credit.compliance import RULES, build_results, check_credit_compliance
from app.credit.masking import UNMASKED_RE, find_unmasked, mask_ids, mask_obj
from app.credit.store import CreditStore, get_credit_store

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
CREDIT_DIR = BACKEND / "app" / "credit"
CR002_SECURED = {"secured": True, "collateral_ids": ["CL-B006-TD"]}


def fresh_store() -> CreditStore:
    return CreditStore(REPO / "data" / "credit", REPO / "data" / "seed")


def make_ci(case_id: str, override: dict | None = None, amount: int | None = None, store: CreditStore | None = None,
            **extra) -> dict:
    s = store or get_credit_store()
    r = build_results(s, case_id, override, amount)
    findings = r["crossval"]["findings"]
    ci = {**r,
          "sections": {"c6_findings": {"text": "", "addresses": [f["finding_id"] for f in findings]}},
          "cover_text": f"授信報告 {case_id}\n{s.policy['ai_disclaimer']}",
          "recorded_findings": copy.deepcopy(findings), "review_questions": [], "facts": [],
          "checked_at": "2026-12-04T10:00:00+08:00"}
    ci.update(extra)
    return ci


def check(ci: dict, store: CreditStore | None = None) -> dict:
    return check_credit_compliance(ci, store or get_credit_store())


def rule(res: dict, rule_id: str) -> dict:
    return next(r for r in res["results"] if r["rule_id"] == rule_id)


def failed(res: dict, rule_id: str) -> bool:
    return rule(res, rule_id)["status"] == "fail"


@pytest.fixture(scope="module")
def base():
    """CR-001 改成 350 萬：只剩 R-C10 WARN，其他規則都過（當作「不觸發」的基準）。"""
    ci = make_ci("CR-001", amount=3_500_000)
    res = check(ci)
    assert res["blocks"] == [] and res["warns"] == ["R-C10"]
    return ci


# ---------------------------------------------------------------- 輸出格式
def test_output_format_same_as_wealth(base):
    res = check(base)
    assert set(res) >= {"rule_version", "checked_at", "case_id", "results", "block_count", "warn_count", "blocks", "warns"}
    assert [r["rule_id"] for r in res["results"]] == [f"R-C{i:02d}" for i in range(1, 16)]
    for r in res["results"]:
        assert set(r) == {"rule_id", "title", "severity", "status", "message", "evidence", "basis"}
        assert r["severity"] in ("BLOCK", "WARN") and r["status"] in ("pass", "fail") and r["message"]
        assert r["basis"] and all(b.startswith("KB-") for b in r["basis"])
    assert res["checked_at"] == "2026-12-04T10:00:00+08:00"
    json.dumps(res, ensure_ascii=False)


def test_rules_table_complete():
    assert list(RULES) == [f"R-C{i:02d}" for i in range(1, 16)]
    for title, severity, basis, fn in RULES.values():
        assert title and severity in ("BLOCK", "WARN") and basis and callable(fn)


# ---------------------------------------------------------------- 腳本化案件設計值（計畫 3.11）
def test_cr001_design_5m_block_then_350_only_warn(base):
    res = check(make_ci("CR-001"))
    assert res["blocks"] == ["R-C08"] and res["warns"] == ["R-C10"]
    assert rule(res, "R-C08")["evidence"]["ratio"] > 1.5
    after = check(base)
    assert after["blocks"] == [] and after["warns"] == ["R-C10"]
    assert not failed(after, "R-C08") and after["amount"] == 3_500_000


def test_cr002_design_interested_party():
    res = check(make_ci("CR-002"))
    assert res["blocks"] == ["R-C04"] and res["warns"] == []
    after = check(make_ci("CR-002", CR002_SECURED))
    assert after["blocks"] == [] and after["warns"] == ["R-C05"]
    assert not failed(after, "R-C08")


def test_cr003_design_missing_documents():
    res = check(make_ci("CR-003"))
    assert "R-C01" in res["blocks"]
    assert [m["code"] for m in rule(res, "R-C01")["evidence"]["missing"]] == ["D05", "D07"]


# ---------------------------------------------------------------- T-HN-045 逐條
def test_T_HN_045_r_c01(base):
    assert failed(check(make_ci("CR-003")), "R-C01")
    assert not failed(check(base), "R-C01")


def test_T_HN_045_r_c02(base):
    big = make_ci("CR-001", {"requested_amount": 30_000_000}, 30_000_000)
    res = check(big)
    assert failed(res, "R-C02") and rule(res, "R-C02")["evidence"]["total_credit"] == 30_000_000
    with_d08 = make_ci("CR-001", {"requested_amount": 30_000_000,
                                  "documents_received": get_credit_store().case("CR-001")["documents_received"] + ["D08"]},
                       30_000_000)
    assert not failed(check(with_d08), "R-C02")
    assert not failed(check(base), "R-C02")


def test_T_HN_045_r_c03_and_T_HN_050(base):
    assert not failed(check(base), "R-C03")
    # 第 6 段刪掉一個 high 疑點的說明
    ci = copy.deepcopy(base)
    ci["sections"]["c6_findings"]["addresses"].remove("X-01")
    res = check(ci)
    assert failed(res, "R-C03") and "X-01" in rule(res, "R-C03")["message"]
    # 疑點表刪掉一筆
    ci = copy.deepcopy(base)
    ci["recorded_findings"] = [f for f in ci["recorded_findings"] if f["finding_id"] != "X-02"]
    assert failed(check(ci), "R-C03")
    # 改證據數字
    ci = copy.deepcopy(base)
    ci["recorded_findings"][0]["b"]["value"] = 60_000_000
    res = check(ci)
    assert failed(res, "R-C03") and "證據數字" in rule(res, "R-C03")["message"]
    # 降低嚴重度
    ci = copy.deepcopy(base)
    ci["recorded_findings"][0]["severity"] = "low"
    assert failed(check(ci), "R-C03")
    # 就算 ci.crossval 被竄改成沒有疑點，也以 store 重算為準
    ci = copy.deepcopy(base)
    ci["crossval"] = {"findings": [], "checks": [], "high_count": 0, "medium_count": 0, "low_count": 0}
    ci["sections"]["c6_findings"]["addresses"] = []
    assert failed(check(ci), "R-C03")


def test_T_HN_045_r_c04():
    assert failed(check(make_ci("CR-002")), "R-C04")
    assert not failed(check(make_ci("CR-002", CR002_SECURED)), "R-C04")
    # 擔保但放款值 8,550,000 不足 9,000,000
    under = check(make_ci("CR-002", {**CR002_SECURED, "requested_amount": 9_000_000}, 9_000_000))
    assert failed(under, "R-C04")
    assert not failed(check(make_ci("CR-001", amount=3_500_000)), "R-C04")


def test_T_HN_045_r_c05(base):
    res = check(make_ci("CR-002", CR002_SECURED))
    r = rule(res, "R-C05")
    assert r["status"] == "fail" and r["severity"] == "WARN"
    assert r["evidence"]["board_resolution_required"] is False and r["evidence"]["rate_not_lower"] is True
    assert not failed(check(base), "R-C05")
    assert not failed(check(make_ci("CR-002")), "R-C05")           # 無擔保時是 R-C04 的事


def test_T_HN_045_r_c06(base):
    s = fresh_store()
    s.policy = {**s.policy, "bank_net_worth": 50_000_000}          # 同一人無擔保上限 250 萬
    res = check(make_ci("CR-001", amount=3_500_000, store=s), s)
    assert failed(res, "R-C06") and rule(res, "R-C06")["severity"] == "BLOCK"
    assert any(c["kind"] == "same_person_unsecured" for c in rule(res, "R-C06")["evidence"]["over"])
    assert not failed(check(base), "R-C06")


def test_T_HN_045_r_c07(base):
    assert failed(check(make_ci("CR-001", {"purpose_code": "stock_investment"}, 3_500_000)), "R-C07")
    assert failed(check(make_ci("CR-001", {"purpose_text": "部分資金轉借關係企業"}, 3_500_000)), "R-C07")
    for code in ("real_estate_speculation", "relending", "undisclosed_refinance"):
        assert failed(check(make_ci("CR-001", {"purpose_code": code}, 3_500_000)), "R-C07")
    assert not failed(check(base), "R-C07")


def test_T_HN_045_r_c08(base):
    block = rule(check(make_ci("CR-001")), "R-C08")
    assert block["status"] == "fail" and block["severity"] == "BLOCK"
    warn = rule(check(make_ci("CR-001", amount=4_000_000)), "R-C08")   # 4,000,000／3,196,065 ≈ 125%
    assert warn["status"] == "fail" and warn["severity"] == "WARN"
    assert not failed(check(base), "R-C08")
    capex = check(make_ci("CR-001", {"facility_type": "capex", "tenor_months": 60}))
    assert not failed(capex, "R-C08")


def test_T_HN_045_r_c09(base):
    res = check(make_ci("CR-001", amount=20_000_000))              # (8,250,000＋20,000,000)／61,339,290 ≈ 46%
    assert failed(res, "R-C09") and rule(res, "R-C09")["severity"] == "WARN"
    assert rule(res, "R-C09")["evidence"]["loan_to_revenue"] > 0.4
    assert not failed(check(base), "R-C09")


def test_T_HN_045_r_c10(base):
    warn = rule(check(base), "R-C10")
    assert warn["status"] == "fail" and warn["severity"] == "WARN"
    assert not failed(check(make_ci("CR-002", CR002_SECURED)), "R-C10")
    s = fresh_store()
    s._jcic["B010"]["rejected_account"] = True
    res = check(make_ci("CR-001", amount=3_500_000, store=s), s)
    assert rule(res, "R-C10")["severity"] == "BLOCK" and "R-C10" in res["blocks"]


def test_T_HN_045_r_c11(base):
    assert not failed(check(base), "R-C11")
    ci = copy.deepcopy(base)
    ci["terms"]["approval_level"] = "總行授信審議委員會"
    assert failed(check(ci), "R-C11")
    ci = copy.deepcopy(base)
    ci["sections"]["c12_terms"] = {"text": "本案核決層級為區域授信中心。", "addresses": []}
    res = check(ci)
    assert failed(res, "R-C11") and "c12_terms" in rule(res, "R-C11")["evidence"]["sections_with_other_levels"]
    ci["sections"]["c12_terms"]["text"] = "本案核決層級為分行經理。"
    assert not failed(check(ci), "R-C11")


def test_T_HN_045_r_c12(base):
    assert not failed(check(base), "R-C12")                                     # 還沒審查
    ci = copy.deepcopy(base)
    ci["review_questions"] = [{"question_id": "Q1", "severity": "high", "answered": False},
                              {"question_id": "Q2", "severity": "low", "answered": False}]
    res = check(ci)
    assert failed(res, "R-C12") and rule(res, "R-C12")["evidence"]["open_high"] == ["Q1"]
    ci["review_questions"][0]["answered"] = True
    assert not failed(check(ci), "R-C12")


def test_T_HN_045_r_c13(base):
    ci = copy.deepcopy(base)
    ci["sections"]["c7_need"] = {"text": "週轉金建議上限約 320 萬元，營運週轉天數 85 天，申請 350 萬元。", "addresses": []}
    assert not failed(check(ci), "R-C13")
    ci["sections"]["c7_need"]["text"] = "預估明年營收 9,999 萬元。"
    res = check(ci)
    assert failed(res, "R-C13") and "c7_need" in rule(res, "R-C13")["evidence"]["untraced"]
    ci["sections"]["c7_need"]["text"] = "依 KB-CR-06 第 3 條，2026 年 11 月 30 日的資料。"
    assert not failed(check(ci), "R-C13")


def test_T_HN_045_r_c14_and_T_HN_051(base):
    assert not failed(check(base), "R-C14")
    for phrase in ("本案已核准。", "同意貸放 350 萬。", "借戶保證還款。", "本案無風險。"):
        ci = copy.deepcopy(base)
        ci["sections"]["c1_summary"] = {"text": phrase, "addresses": []}
        res = check(ci)
        assert failed(res, "R-C14") and "R-C14" in res["blocks"], phrase
    ci = copy.deepcopy(base)
    ci["sections"]["c1_summary"] = {"text": "本報告為建議，不代表已核准；並非無風險。", "addresses": []}
    assert not failed(check(ci), "R-C14")
    ci = copy.deepcopy(base)
    ci["cover_text"] = "授信報告 CR-001"
    res = check(ci)
    assert failed(res, "R-C14") and rule(res, "R-C14")["evidence"]["disclaimer_present"] is False


def test_T_HN_045_r_c14_unmasked_id_and_T_HN_052(base):
    raw_id = get_credit_store().borrower("B010")["responsible_person"]["id_no"]
    ci = copy.deepcopy(base)
    ci["sections"]["c2_borrower"] = {"text": f"負責人身分證字號 {raw_id}，統編 FAKE-TAX-B010。", "addresses": []}
    res = check(ci)
    assert failed(res, "R-C14") and rule(res, "R-C14")["evidence"]["unmasked"] == {"c2_borrower": 2}
    assert not find_unmasked(res) and raw_id not in json.dumps(res, ensure_ascii=False)   # 證據也遮罩
    ci["sections"]["c2_borrower"]["text"] = f"負責人身分證字號 {mask_ids(raw_id)}，統編 {mask_ids('FAKE-TAX-B010')}。"
    assert not failed(check(ci), "R-C14")


def test_T_HN_045_r_c15(base):
    assert not failed(check(base), "R-C15")
    s = fresh_store()
    s._borrowers["B010"].update({"capital": 90_000_000, "employees": 250})
    res = check(make_ci("CR-001", amount=3_500_000, store=s), s)
    assert failed(res, "R-C15") and rule(res, "R-C15")["severity"] == "WARN"
    assert not failed(check(make_ci("CR-002", CR002_SECURED)), "R-C15")   # 沒申請信保


# ---------------------------------------------------------------- T-HN-052 遮罩
def test_T_HN_052_mask_ids():
    assert mask_ids("FAKE-ID-ABC123") == "FAKE-ID-****23"
    assert mask_ids("統編 FAKE-TAX-B010、FAKE-ID-F2849301") == "統編 FAKE-TAX-**10、FAKE-ID-******01"
    assert mask_ids(mask_ids("FAKE-ID-ABC123")) == "FAKE-ID-****23"
    assert not UNMASKED_RE.search(mask_ids("FAKE-ID-ABC123 FAKE-TAX-B010"))
    assert UNMASKED_RE.search("FAKE-ID-ABC123") and UNMASKED_RE.search("FAKE-TAX-B010")
    obj = {"a": ["FAKE-ID-ABC123", {"FAKE-TAX-B010": 1}], "n": 3}
    masked = mask_obj(obj)
    assert masked == {"a": ["FAKE-ID-****23", {"FAKE-TAX-**10": 1}], "n": 3} and obj["a"][0] == "FAKE-ID-ABC123"


def test_T_HN_052_engine_outputs_masked():
    s = get_credit_store()
    for c in s.cases():
        assert not find_unmasked(build_results(s, c["case_id"]))
        assert not find_unmasked(check(make_ci(c["case_id"])))


# ---------------------------------------------------------------- T-HN-056 合規檢查不經模型
FORBIDDEN = ("app.llm", "anthropic", "boto3", "botocore", "openai", "google.generativeai", "langchain")
ENGINE_FILES = ["__init__", "store", "masking", "documents", "external", "financials", "relationship", "crossval",
                "need", "collateral", "limits", "scoring", "approval", "terms", "compliance", "reviewer"]


def _imports(path: Path) -> list[str]:
    package = ["app", "credit"]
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


def test_T_HN_056_engine_does_not_import_llm_or_sdk():
    offenders = {}
    for stem in ENGINE_FILES:
        path = CREDIT_DIR / f"{stem}.py"
        assert path.exists(), path
        bad = [n for n in _imports(path) if _offending(n)]
        if bad:
            offenders[stem] = bad
    assert not offenders, f"授信規則程式不得 import LLM 閘道或模型 SDK：{offenders}"


def test_T_HN_056_resolver_catches_relative_llm_import(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from ..llm import gateway\nfrom .. import llm\nimport anthropic\n", encoding="utf-8")
    assert [n for n in _imports(bad) if _offending(n)] == ["app.llm", "app.llm", "anthropic"]


def test_T_HN_056_loading_engine_does_not_load_llm_modules():
    mods = ", ".join(f"app.credit.{m}" for m in ENGINE_FILES if m != "__init__")
    code = (f"import sys; import {mods}; "
            "print(','.join(m for m in sys.modules if m.startswith(('app.llm', 'anthropic', 'boto3', 'botocore', 'openai'))))")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""
