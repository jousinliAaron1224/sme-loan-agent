"""流程 C 程式規則（README 15.5）：T-HN-073 規則逐條、T-HN-077 規則不經模型。

文字都是測試自己寫的小段落（不依賴 data/compliance/）；貨架用真的 data/wealth/products.json。
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.compliance.products import check_product_facts, classify_document
from app.compliance.rules import find_quote, normalize, required_warnings_check, run_ad_rules

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
COMPLIANCE_DIR = BACKEND / "app" / "compliance"
SHELF = json.loads((REPO / "data" / "wealth" / "products.json").read_text(encoding="utf-8"))["items"]
BANNED = json.loads((REPO / "data" / "wealth" / "policy.json").read_text(encoding="utf-8"))["banned_phrases"]

FUND_WARN_1 = "以往之經理績效不保證基金之最低投資收益"
FUND_WARN_2 = "投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書"
CAPITAL_WARN = "本基金之配息來源可能為本金"
HY_WARN = "本基金主要投資於非投資等級之高風險債券"
CARD_WARN = "謹慎理財 信用至上"
POLICY = {
    "ad_extra_phrases": {"banned": ["穩穩領", "本金不受影響", "不會虧"], "need_source": ["最佳", "第一", "唯一", "零風險"]},
    "required_warnings": {"fund": [FUND_WARN_1, FUND_WARN_2], "fund_capital_distribution": [CAPITAL_WARN],
                          "fund_high_yield": [HY_WARN], "credit_card": [CARD_WARN], "fx": ["匯率風險"]},
}
TAIL = "示範銀行 客服專線 0800-000-000；金融消費評議中心 0800-789-885"


def run(pages, doc_type="fund", products=(), policy=POLICY):
    return run_ad_rules(list(pages), doc_type, list(products), policy, BANNED, shelf=SHELF)


def hits(results, rule_id):
    return [r for r in results if r["rule_id"] == rule_id]


# ---------------------------------------------------------------- 共用：正規化、找原文
def test_T_HN_073_normalize_and_find_quote_returns_original_text():
    assert normalize("ＲＲ１　低 風險\n") == "rr1低風險"
    pages = ["第一頁沒有", "穩穩\n領息　ＲＲ１"]
    assert find_quote(pages, "穩穩領息 RR1") == (2, "穩穩\n領息　ＲＲ１")
    assert find_quote(pages, "不存在的句子") is None


def test_T_HN_073_result_format_and_deterministic():
    pages = ["本基金保證獲利", TAIL]
    a, b = run(pages), run(pages)
    assert a == b
    r = hits(a, "R-CP01")[0]
    assert set(r) >= {"rule_id", "severity", "message", "evidence", "basis", "page", "quote"}
    assert r["basis"] and all(x.startswith("KB-") for x in r["basis"])


# ---------------------------------------------------------------- R-CP01
def test_T_HN_073_cp01_banned_phrases_quote_is_original_and_page_correct():
    res = run(["第一頁介紹", "本基金 保證　獲利，穩穩領息", TAIL])
    got = {(r["page"], r["quote"]) for r in hits(res, "R-CP01")}
    assert (2, "保證　獲利") in got          # 主清單（policy.json）；原始文字含全形空白
    assert (2, "穩穩領") in got             # ad_extra_phrases 的「禁用」組
    assert all(r["severity"] == "BLOCK" for r in hits(res, "R-CP01"))


def test_T_HN_073_cp01_negation_and_longest_match():
    assert not hits(run(["本基金不保證獲利，並非無風險", TAIL]), "R-CP01")
    res = hits(run(["這檔穩賺不賠", TAIL]), "R-CP01")
    assert [r["quote"] for r in res] == ["穩賺不賠"]


# ---------------------------------------------------------------- R-CP02
def test_T_HN_073_cp02_superlative_without_source():
    r = hits(run(["全市場最佳債券基金", TAIL]), "R-CP02")
    assert r and r[0]["quote"] == "最佳" and r[0]["page"] == 1 and r[0]["severity"] == "WARN"


def test_T_HN_073_cp02_with_source_and_date_or_not_superlative():
    assert not hits(run(["最佳債券基金（資料來源：示範評比，2026/11/30）", TAIL]), "R-CP02")
    assert not hits(run(["第一次申購享優惠", TAIL]), "R-CP02")
    # 同時在 R-CP01 清單裡的詞不重複報（主清單有「零風險」）
    assert not hits(run(["零風險", TAIL]), "R-CP02")


# ---------------------------------------------------------------- R-CP03、R-CP04
def test_T_HN_073_cp03_fund_warnings_missing():
    res = hits(run(["示範台灣投資等級債券基金 介紹", TAIL], products=["WP-006"]), "R-CP03")
    assert len(res) == 1 and res[0]["severity"] == "BLOCK" and res[0]["scope"] == "document"
    assert res[0]["evidence"]["missing"] == [FUND_WARN_1, FUND_WARN_2]
    assert res[0]["page"] == 2 and res[0]["quote"] == TAIL       # 標在文件最後一行


def test_T_HN_073_cp03_present_with_different_punctuation_or_not_fund():
    text = f"示範台灣投資等級債券基金\n{FUND_WARN_1}。投資一定有風險 基金投資有賺有賠、申購前應詳閱公開說明書"
    assert not hits(run([text, TAIL], products=["WP-006"]), "R-CP03")
    assert not hits(run(["信用卡新戶活動", TAIL], doc_type="credit_card"), "R-CP03")


def test_T_HN_073_cp04_capital_distribution_warning_after_name():
    res = hits(run(["月配息 示範全球投資等級債券基金", TAIL], products=["WP-004"]), "R-CP04")
    assert len(res) == 1 and res[0]["quote"] == "示範全球投資等級債券基金" and res[0]["page"] == 1
    assert res[0]["evidence"]["missing"] == [CAPITAL_WARN]
    # 非投資等級債：兩句都要
    res = hits(run(["示範全球非投資等級債券基金", TAIL], products=["WP-007"]), "R-CP04")
    assert res[0]["evidence"]["missing"] == [CAPITAL_WARN, HY_WARN]


def test_T_HN_073_cp04_not_triggered():
    ok = run([f"示範全球投資等級債券基金（{CAPITAL_WARN}）", TAIL], products=["WP-004"])
    assert not hits(ok, "R-CP04")
    assert not hits(run(["示範台灣投資等級債券基金", TAIL], products=["WP-006"]), "R-CP04")  # 不配息


# ---------------------------------------------------------------- R-CP05
def test_T_HN_073_cp05_performance_without_period_source_basis():
    res = hits(run(["說明", "過去 3 年績效 +18%", TAIL]), "R-CP05")
    assert res and res[0]["quote"] == "過去 3 年績效 +18%" and res[0]["page"] == 2
    assert res[0]["evidence"]["missing"] == ["期間", "資料來源", "計算基準"]


def test_T_HN_073_cp05_complete_performance_note():
    text = "過去 3 年績效 +18%（資料來源：示範投信；資料期間 2023/11/30～2026/11/30；以新臺幣計算含息報酬）"
    assert not hits(run([text, TAIL]), "R-CP05")


# ---------------------------------------------------------------- R-CP06
def test_T_HN_073_cp06_rate_without_risk_sentence_on_same_page():
    res = hits(run(["一年期定存年利率 1.6%", f"{FUND_WARN_2}\n{TAIL}"], doc_type="deposit"), "R-CP06")
    assert res and res[0]["page"] == 1 and "1.6%" in res[0]["quote"]


def test_T_HN_073_cp06_risk_sentence_present():
    assert not hits(run([f"年化配息率 6%，{FUND_WARN_2}", TAIL]), "R-CP06")
    custom = {**POLICY, "risk_sentence_patterns": ["存款保險"]}      # 樣式從 policy 讀
    assert not hits(run(["一年期定存年利率 1.6%，受存款保險保障", TAIL], doc_type="deposit", policy=custom), "R-CP06")
    assert hits(run(["一年期定存年利率 1.6%，投資一定有風險", TAIL], doc_type="deposit", policy=custom), "R-CP06")


def test_T_HN_073_cp06_document_scope_option():
    pages = ["年化配息率 6%", f"{FUND_WARN_2}\n{TAIL}"]
    assert hits(run(pages), "R-CP06")
    assert not hits(run(pages, policy={**POLICY, "risk_disclosure_scope": "document"}), "R-CP06")


# ---------------------------------------------------------------- R-CP07
def test_T_HN_073_cp07_rate_not_annual_and_distribution_disclaimer():
    res = hits(run(["優惠利率 1.6%", TAIL], doc_type="deposit"), "R-CP07")
    assert res and res[0]["quote"] == "利率 1.6%" and res[0]["evidence"]["kind"] == "annual_rate"
    res = hits(run(["年化配息率 6%", TAIL]), "R-CP07")
    assert res and res[0]["quote"] == "年化配息率 6%" and res[0]["evidence"]["kind"] == "distribution_rate"


def test_T_HN_073_cp07_not_triggered():
    assert not hits(run(["優惠年利率 1.6%", TAIL], doc_type="deposit"), "R-CP07")
    assert not hits(run(["年化配息率 6%（配息率不代表報酬率）", TAIL]), "R-CP07")
    assert not hits(run(["優惠利率 1.6%", TAIL], doc_type="credit_card"), "R-CP07")   # 只看存款、基金、外幣


# ---------------------------------------------------------------- R-CP08、R-CP09（商品核對）
def test_T_HN_073_cp08_product_fact_mismatch_and_match():
    pages = ["示範全球投資等級債券基金", "台幣計價、RR1 低風險、月月領息"]
    res = check_product_facts(pages, ["WP-004"], None, SHELF)
    got = {(r["rule_id"], r["evidence"]["field"], r["page"], r["quote"]) for r in res}
    assert got == {("R-CP08", "currency", 2, "台幣計價"), ("R-CP08", "risk_level", 2, "RR1")}
    assert not check_product_facts(["示範全球投資等級債券基金 美元計價 RR2 月配息"], ["WP-004"], None, SHELF)


def test_T_HN_073_cp08_principal_and_fee():
    res = check_product_facts(["示範全球股票基金 保本 免手續費"], ["WP-013"], None, SHELF)
    assert {r["evidence"]["field"] for r in res} == {"principal_protected", "subscription_fee"}
    assert not check_product_facts(["示範全球股票基金 非保本"], ["WP-013"], None, SHELF)


def test_T_HN_073_cp09_product_not_on_shelf():
    pages = ["限時推薦 示範美國長天期公債 ETF"]
    c = classify_document(pages, SHELF)
    res = check_product_facts(pages, c["product_ids"], c["mentions"], SHELF)
    assert [(r["rule_id"], r["quote"], r["page"]) for r in res] == [("R-CP09", "示範美國長天期公債 ETF", 1)]
    on_shelf = classify_document(["示範全球公債基金 介紹（示範銀行代銷基金）"], SHELF)
    assert not check_product_facts(["x"], on_shelf["product_ids"], on_shelf["mentions"], SHELF)
    assert on_shelf["product_ids"] == ["WP-003"]


# ---------------------------------------------------------------- R-CP11
def test_T_HN_073_cp11_bank_name_and_complaint_channel():
    res = hits(run(["一般形象廣告"], doc_type="brand"), "R-CP11")
    assert res and res[0]["evidence"]["missing"] == ["本行名義（示範銀行）", "本行客服申訴管道", "金融消費評議中心"]
    assert not hits(run(["一般形象廣告", TAIL], doc_type="brand"), "R-CP11")


# ---------------------------------------------------------------- R-CP12
def test_T_HN_073_cp12_credit_card():
    res = hits(run(["新戶刷卡最高 10% 回饋", TAIL], doc_type="credit_card"), "R-CP12")
    assert res and res[0]["severity"] == "BLOCK"
    assert res[0]["evidence"]["missing"] == [CARD_WARN, "循環信用年利率區間"]
    ok = ["新戶刷卡最高 10% 回饋", f"謹慎理財　信用至上；循環信用年利率 6.75%～15%\n{TAIL}"]
    assert not hits(run(ok, doc_type="credit_card"), "R-CP12")


# ---------------------------------------------------------------- R-CP13
def test_T_HN_073_cp13_fx_risk():
    res = hits(run(["美元定存 優惠年利率 4%", TAIL], doc_type="deposit"), "R-CP13")
    assert res and res[0]["severity"] == "WARN"
    assert not hits(run(["美元定存 優惠年利率 4%，須承擔匯率風險", TAIL], doc_type="deposit"), "R-CP13")
    assert not hits(run(["台幣定存 優惠年利率 1.6%", TAIL], doc_type="deposit"), "R-CP13")


# ---------------------------------------------------------------- R-CP14
def test_T_HN_073_cp14_education_with_product():
    res = hits(run(["週六理財講座：現場介紹示範新興市場債券基金", TAIL], doc_type="other"), "R-CP14")
    assert res and res[0]["quote"] == "示範新興市場債券基金" and res[0]["evidence"]["product_id"] == "WP-008"
    assert not hits(run(["週六理財講座：認識資產配置", TAIL], doc_type="other"), "R-CP14")
    assert not hits(run(["現場介紹示範新興市場債券基金", TAIL], doc_type="other"), "R-CP14")


# ---------------------------------------------------------------- R-CP15
def test_T_HN_073_cp15_pii_masked():
    res = hits(run(["聯絡人 A123456789 手機 0912-345-678 FAKE-ID-F2849301", TAIL], doc_type="other"), "R-CP15")
    assert {r["evidence"]["kind"] for r in res} == {"身分證字號", "手機號碼", "示範身分證字號"}
    dumped = json.dumps(res, ensure_ascii=False)
    for raw in ("A123456789", "0912-345-678", "F2849301"):
        assert raw not in dumped
    assert "FAKE-ID-******01" in dumped
    assert not hits(run(["客服專線 0800-000-000", TAIL], doc_type="other"), "R-CP15")


# ---------------------------------------------------------------- 必要警語表
def test_T_HN_073_required_warnings_check():
    rows = required_warnings_check([f"示範全球投資等級債券基金 {FUND_WARN_1}"], "fund", ["WP-004"], POLICY, shelf=SHELF)
    assert [(r["text"], r["ok"], r["rule_id"]) for r in rows] == [
        (FUND_WARN_1, True, "R-CP03"), (FUND_WARN_2, False, "R-CP03"), (CAPITAL_WARN, False, "R-CP04")]
    # 清單寫法也接受（[{"group", "text"}]）與中文群組名
    alt = {"required_warnings": [{"group": "基金", "text": FUND_WARN_1}]}
    assert required_warnings_check(["x"], "fund", [], alt)[0]["rule_id"] == "R-CP03"


def test_T_HN_073_missing_policy_does_not_crash():
    assert isinstance(run_ad_rules(["保證獲利"], "fund", [], {}, BANNED), list)
    assert run_ad_rules([], "other", [], {}, []) is not None


# ---------------------------------------------------------------- T-HN-077 規則不經模型
FORBIDDEN = ("app.llm", "anthropic", "boto3", "botocore", "openai", "google.generativeai", "langchain")


def _imports(path: Path) -> list[str]:
    package = ["app", "compliance"]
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


def test_T_HN_077_rule_files_exist():
    for stem in ("rules", "products", "opinion", "extract", "store", "text", "catalog", "types"):
        assert (COMPLIANCE_DIR / f"{stem}.py").exists(), stem


def test_T_HN_077_compliance_does_not_import_llm_or_sdk():
    offenders = {}
    for path in sorted(COMPLIANCE_DIR.rglob("*.py")):
        bad = [n for n in _imports(path) if _offending(n)]
        if bad:
            offenders[path.name] = bad
    assert not offenders, f"法遵規則程式不得 import LLM 閘道或模型 SDK：{offenders}"


def test_T_HN_077_resolver_catches_relative_llm_import(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from ..llm import gateway\nfrom .. import llm\nimport anthropic\n", encoding="utf-8")
    assert [n for n in _imports(bad) if _offending(n)] == ["app.llm", "app.llm", "anthropic"]


def test_T_HN_077_loading_engine_does_not_load_llm_modules():
    mods = ", ".join(f"app.compliance.{m}" for m in ("rules", "products", "opinion", "extract", "store", "text"))
    code = (f"import sys; import {mods}; "
            "print(','.join(m for m in sys.modules if m.startswith(('app.llm', 'anthropic', 'boto3', 'botocore', 'openai'))))")
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == ""


@pytest.mark.parametrize("rule_id", ["R-CP01", "R-CP02", "R-CP03", "R-CP04", "R-CP05", "R-CP06", "R-CP07",
                                     "R-CP11", "R-CP12", "R-CP13", "R-CP14", "R-CP15"])
def test_T_HN_073_every_ad_rule_registered(rule_id):
    from app.compliance.rules import AD_RULES
    assert rule_id in AD_RULES
