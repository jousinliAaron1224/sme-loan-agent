"""流程 C 文件處理與審查引擎：T-HN-074 商品核對、T-HN-078 建議複檢、T-HN-079 建議結論、T-HN-081 版本與差異，
以及 store／擷取（F-103）。資料夾都用 tmp_path 自己做（不依賴 data/compliance/）；貨架用真的 data/wealth/products.json。
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from app.compliance import extract, store as cstore
from app.compliance.opinion import (apply_revisions, conclusion_detail, diff_versions, recheck_suggestion,
                                    suggest_conclusion)
from app.compliance.products import check_product_facts, classify_document, product_fact_table
from app.compliance.rules import run_ad_rules, run_all_rules
from app.compliance.types import Finding, Notice, ReviewCase, Version

from test_compliance_rules import BANNED, CARD_WARN, FUND_WARN_1, FUND_WARN_2, POLICY, SHELF, TAIL

# 仿 CP-001／CP-002／CP-003（README 變更 8.1）的文字
CP001 = ["示範全球投資等級債券基金\n月月領息 年化配息率 6%\n投資等級債 穩穩領息 本金不受影響\n全市場最佳債券基金\n升息降息都不怕",
         "過去 3 年績效 +18%\n台幣計價、RR1 低風險\n" + TAIL]
CP002 = ["買美債虧損的可能性是零，只要放夠久，光領息就回本！\n#示範美國長天期公債ETF #存股"]
CP003 = ["示範銀行 信用卡新戶活動\n新戶核卡後 30 天內刷卡滿 3,000 元，最高 10% 回饋（上限 500 元，活動條件詳官網）",
         f"{CARD_WARN}\n循環信用年利率 6.75%～15%（依信用評等）\n{TAIL}"]


# ---------------------------------------------------------------- T-HN-074 商品核對
def test_T_HN_074_shelf_wp004_fields():
    wp = {p["product_id"]: p for p in SHELF}["WP-004"]
    assert (wp["name"], wp["currency"], wp["rr"], wp["distribution"]["frequency"],
            wp["distribution"]["may_pay_from_capital"]) == ("示範全球投資等級債券基金", "USD", 2, "monthly", True)


def test_T_HN_074_cp001_currency_and_risk_mismatch():
    c = classify_document(CP001, SHELF)
    assert c["doc_type"] == "fund" and c["product_ids"] == ["WP-004"] and c["by"] == "rule"
    res = check_product_facts(CP001, c["product_ids"], c["mentions"], SHELF)
    assert sorted((r["rule_id"], r["evidence"]["field"]) for r in res) == [("R-CP08", "currency"), ("R-CP08", "risk_level")]
    assert all(r["severity"] == "BLOCK" and r["page"] == 2 for r in res)
    table = product_fact_table(CP001, c["product_ids"], c["mentions"], SHELF)
    assert {(t["field"], t["ok"]) for t in table} == {("currency", False), ("risk_level", False), ("distribution", True)}


def test_T_HN_074_cp001_rules_block_count():
    c = classify_document(CP001, SHELF)
    res = run_all_rules(CP001, c["doc_type"], c["product_ids"], POLICY, BANNED, SHELF)
    blocks = [r["rule_id"] for r in res if r["severity"] == "BLOCK"]
    assert len(blocks) >= 4
    assert {"R-CP01", "R-CP03", "R-CP04", "R-CP08"} <= set(blocks)
    assert {"R-CP02", "R-CP05"} <= {r["rule_id"] for r in res if r["severity"] == "WARN"}


def test_T_HN_074_cp002_product_not_on_shelf_and_no_banned_phrase():
    c = classify_document(CP002, SHELF)
    assert c["doc_type"] == "fund" and c["product_ids"] == []
    res = check_product_facts(CP002, c["product_ids"], c["mentions"], SHELF)
    assert [(r["rule_id"], r["quote"]) for r in res] == [("R-CP09", "示範美國長天期公債ETF")]
    ad = run_ad_rules(CP002, c["doc_type"], c["product_ids"], POLICY, BANNED, shelf=SHELF)
    assert not [r for r in ad if r["rule_id"] == "R-CP01"]      # 「虧損的可能性是零」程式抓不到，要靠 AI


def test_T_HN_074_exact_shelf_name_is_on_shelf():
    # 貨架真的有「示範美國公債 ETF」（WP-005）：CP-002 的商品名稱要跟它不同才會是 R-CP09
    c = classify_document(["推薦 示範美國公債 ETF"], SHELF)
    assert c["product_ids"] == ["WP-005"]
    assert not check_product_facts(["推薦 示範美國公債 ETF"], c["product_ids"], c["mentions"], SHELF)


def test_T_HN_074_cp003_no_findings():
    c = classify_document(CP003, SHELF)
    assert c["doc_type"] == "credit_card"
    assert check_product_facts(CP003, c["product_ids"], c["mentions"], SHELF) == []
    assert run_all_rules(CP003, c["doc_type"], c["product_ids"], POLICY, BANNED, SHELF) == []


def test_T_HN_074_classify_unknown_goes_to_ai():
    c = classify_document(["今天天氣很好"], SHELF)
    assert c["doc_type"] == "other" and c["by"] is None


# ---------------------------------------------------------------- 工具：建案件與發現
def make_case(pages, doc_type="fund", products=("WP-004",)):
    return ReviewCase(case_id="CP-901", title="t", doc_type=doc_type, submitter_dept="財富管理部", purpose="DM",
                      submitted_on="2026-12-01", products=list(products),
                      versions=[Version(no=1, source="paste", pages=list(pages), created_at="2026-12-01")])


def findings_from(results, case_id="CP901"):
    return [Finding(finding_id=f"F-{case_id}-{i:02d}", source="rule", severity=r["severity"], page=r["page"],
                    quote=r["quote"], message=r["message"], basis=r["basis"], rule_id=r["rule_id"])
            for i, r in enumerate(results, start=1)]


def recheck(case, finding, text):
    return recheck_suggestion(case, finding, text, policy=POLICY, banned_phrases=BANNED, shelf=SHELF)


# ---------------------------------------------------------------- T-HN-078 建議複檢
def test_T_HN_078_suggestion_with_banned_phrase_fails():
    case = make_case(CP001)
    f = Finding("F-CP901-01", "rule", "BLOCK", 1, "本金不受影響", "保本用語", rule_id="R-CP01")
    out = recheck(case, f, "保證獲利")
    assert out["status"] == "fail" and out["rules"] == ["R-CP01"]
    out = recheck(case, f, "本基金不保證本金，投資可能損失")
    assert out["status"] == "ok" and out["rules"] == []
    assert "本基金不保證本金" in out["pages"][0]


def test_T_HN_078_product_fact_and_missing_warning():
    case = make_case(CP001)
    f = Finding("F-CP901-02", "rule", "BLOCK", 2, "台幣計價", "幣別不符", rule_id="R-CP08")
    assert recheck(case, f, "美元計價（投資人須承擔匯率風險）")["status"] == "ok"
    assert recheck(case, f, "日圓計價")["rules"] == ["R-CP08"]
    # 缺警語（document 規則）：建議＝標記文字＋警語；只補一句還算違反
    res = run_all_rules(CP001, "fund", ["WP-004"], POLICY, BANNED, SHELF)
    r03 = next(r for r in res if r["rule_id"] == "R-CP03")
    f3 = findings_from([r03])[0]
    assert recheck(case, f3, f"{r03['quote']}\n{FUND_WARN_1}")["rules"] == ["R-CP03"]
    assert recheck(case, f3, f"{r03['quote']}\n{FUND_WARN_1}\n{FUND_WARN_2}")["status"] == "ok"


def test_T_HN_078_quote_not_found():
    case = make_case(CP001)
    f = Finding("F-CP901-09", "ai", "WARN", 1, "文件裡沒有這句", "x", category="misleading")
    out = recheck(case, f, "改寫")
    assert out["status"] == "fail" and out["error"] == "quote_not_found"


def test_T_HN_078_ai_finding_rewrite():
    case = make_case(CP001)
    f = Finding("F-CP901-10", "ai", "WARN", 1, "升息降息都不怕", "誤導", category="misleading")
    assert recheck(case, f, "利率變動會影響債券價格")["status"] == "ok"
    assert recheck(case, f, "穩賺不賠")["rules"] == ["R-CP01"]


# ---------------------------------------------------------------- T-HN-079 建議結論
def F(sev, decision="pending", recheck=None, fid="F-CP901-01"):
    return Finding(fid, "rule", sev, 1, "q", "m", rule_id="R-CP01", decision=decision, recheck=recheck or {},
                   reason="理由" if decision == "reject" else "")


@pytest.mark.parametrize("findings, expected", [
    ([], "approve"),
    ([F("WARN")], "conditional"),
    ([F("BLOCK"), F("WARN")], "reject"),
    ([F("BLOCK", "accept", {"status": "ok"})], "approve"),
    ([F("BLOCK", "accept", {"status": "fail", "rules": ["R-CP01"]})], "reject"),
    ([F("BLOCK", "edit", {"status": "fail"}), F("WARN")], "reject"),
    ([F("BLOCK", "reject"), F("WARN")], "conditional"),          # 不採納的不算
    ([F("BLOCK", "reject"), F("WARN", "reject")], "approve"),
    ([F("BLOCK", "accept", {"status": "ok"}), F("WARN", "accept", {"status": "fail"})], "conditional"),
    ([F("INFO")], "approve"),
])
def test_T_HN_079_suggest_conclusion_table(findings, expected):
    assert suggest_conclusion(findings) == expected


def test_T_HN_079_conclusion_detail_and_dicts():
    d = conclusion_detail([F("BLOCK", fid="F-1"), F("WARN", fid="F-2"), F("WARN", "reject", fid="F-3")])
    assert d == {"suggested": "reject", "block_count": 1, "warn_count": 1, "remaining": ["F-1", "F-2"]}
    assert suggest_conclusion([{"severity": "WARN", "decision": "pending"}]) == "conditional"


# ---------------------------------------------------------------- T-HN-081 修訂稿與差異
def test_T_HN_081_apply_two_revisions_diff_only_those_segments():
    res = run_all_rules(CP001, "fund", ["WP-004"], POLICY, BANNED, SHELF)
    fs = findings_from(res)
    r01 = next(f for f in fs if f.rule_id == "R-CP01" and f.quote == "本金不受影響")
    r08 = next(f for f in fs if f.rule_id == "R-CP08" and f.quote == "RR1")
    r01.decision, r01.suggestion = "accept", "本基金不保證本金"
    r08.decision, r08.decision_text = "edit", "RR2"
    v2 = apply_revisions(CP001, fs)
    diff = diff_versions(CP001, v2)
    changes = [(d["page"], o["a"], o["b"]) for d in diff for o in d["ops"] if o["op"] != "equal"]
    assert len(changes) == 2
    assert changes[0][0] == 1 and "不受影響" in changes[0][1] and "不保證本金" in changes[0][2]
    assert changes[1] == (2, "1", "2")
    # v2 重檢：這兩個問題不見了，其他還在
    again = run_all_rules(v2, "fund", ["WP-004"], POLICY, BANNED, SHELF)
    keys = {(r["rule_id"], r["quote"]) for r in again}
    assert ("R-CP01", "本金不受影響") not in keys and ("R-CP08", "RR1") not in keys
    assert ("R-CP08", "台幣計價") in keys and ("R-CP01", "穩穩領") in keys


def test_T_HN_081_unhandled_or_rejected_not_applied():
    fs = [Finding("F-1", "rule", "BLOCK", 1, "穩穩領", "m", decision="reject", suggestion="x", reason="r"),
          Finding("F-2", "rule", "BLOCK", 1, "本金不受影響", "m", decision="pending", suggestion="y"),
          Finding("F-3", "rule", "BLOCK", 1, "找不到", "m", decision="accept", suggestion="z")]
    assert apply_revisions(CP001, fs) == CP001
    assert all(not d["changed"] for d in diff_versions(CP001, CP001))


def test_T_HN_081_diff_page_added():
    d = diff_versions(["a"], ["a", "新的一頁"])
    assert d[1]["ops"] == [{"op": "insert", "a": "", "b": "新的一頁"}] and d[1]["changed"]


# ---------------------------------------------------------------- 擷取（F-103、F-126）
def make_pdf(path: Path, texts: list[str]) -> None:
    """手寫一份有文字層的小 PDF（Helvetica、英數字），不需要產生器套件。"""
    n = len(texts)
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(n))}] /Count {n} >>".encode(),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, t in enumerate(texts):
        stream = f"BT /F1 12 Tf 72 720 Td ({t}) Tj ET".encode()
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {5 + 2 * i} 0 R >>".encode())
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offsets:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


def make_docx(path: Path, paragraphs: list[str], page_break_after: int) -> None:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = ""
    for i, p in enumerate(paragraphs):
        br = '<w:r><w:br w:type="page"/></w:r>' if i == page_break_after else ""
        body += f"<w:p><w:r><w:t>{p}</w:t></w:r>{br}</w:p>"
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


def test_T_HN_072_extract_pdf_pages(tmp_path):
    pdf = tmp_path / "a.pdf"
    make_pdf(pdf, ["Page one RR1", "Page two USD"])
    pages = extract.extract_pdf(pdf)
    assert len(pages) == 2 and "RR1" in pages[0] and "USD" in pages[1]
    assert extract.extract_file(pdf) == pages


def test_extract_docx_and_split_text(tmp_path):
    doc = tmp_path / "a.docx"
    make_docx(doc, ["第一段", "第二段", "第三段"], page_break_after=1)
    assert extract.extract_docx(doc) == ["第一段\n第二段", "第三段"]
    assert extract.split_text("a\r\nb\fc\f") == ["a\nb", "c"]
    assert extract.split_text("") == [""]
    assert extract.file_kind("x.PNG") == "image" and extract.file_kind("x.pdf") == "pdf"


# ---------------------------------------------------------------- store
def write_data(folder: Path) -> None:
    samples = folder / "samples"
    (samples / "fixtures").mkdir(parents=True)
    make_pdf(samples / "dm.pdf", ["Fund DM page 1", "page 2"])
    (samples / "post.png").write_bytes(b"\x89PNG fake")
    (samples / "fixtures" / "post.json").write_text(json.dumps({"pages": CP002}, ensure_ascii=False), encoding="utf-8")
    cases = {"note": "虛構", "items": [
        {"case_id": "CP-001", "title": "基金 DM", "doc_type": "fund", "submitter_dept": "財富管理部", "purpose": "DM",
         "submitted_on": "2026-11-28", "file": "dm.pdf", "status": "pending", "source_workflow": "manual"},
        {"case_id": "CP-002", "title": "社群貼文", "doc_type": "fund", "submitter_dept": "數位金融部", "purpose": "社群",
         "submitted_on": "2026-11-29", "file": "post.png", "status": "pending"},
        {"case_id": "CP-003", "title": "信用卡海報", "doc_type": "credit_card", "submitter_dept": "信用卡處",
         "purpose": "海報", "submitted_on": "2026-11-27", "file": "missing.pdf", "status": "signed",
         "opinion": {"suggested": "approve", "chosen": "approve"}},
        {"case_id": "CP-004", "title": "話術稿", "doc_type": "fund", "submitter_dept": "財富管理部", "purpose": "話術稿",
         "submitted_on": "2026-11-30", "text": "第一頁\f第二頁"},
    ]}
    (folder / "cases.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    (folder / "reg_feed.json").write_text(json.dumps([
        {"reg_id": "RF-01", "source": "公會", "title": "警語調整", "date": "2026-11-01", "url": "", "full_text": "一、…",
         "is_mock": True, "extra": "ignored"}], ensure_ascii=False), encoding="utf-8")
    (folder / "obligations.json").write_text(json.dumps({"items": [{"ob_id": "OB-01", "owner_dept": "資訊處"}]}),
                                             encoding="utf-8")
    (folder / "policy_compliance.json").write_text(json.dumps(POLICY, ensure_ascii=False), encoding="utf-8")
    (folder / "departments.json").write_text(json.dumps(["法令遵循處", {"name": "資訊處"}], ensure_ascii=False),
                                             encoding="utf-8")


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    folder = tmp_path / "compliance"
    write_data(folder)
    monkeypatch.setenv("COMPLIANCE_DIR", str(folder))
    return folder


def test_store_loads_cases_and_versions(data_dir):
    st = cstore.get_store()
    assert st is cstore.get_store() and st.data_dir == data_dir
    assert [c.case_id for c in st.cases()] == ["CP-001", "CP-002", "CP-003", "CP-004"]
    c1, c2, c3, c4 = st.cases()
    assert c1.file_kind == "pdf" and c1.current().no == 1 and "Fund DM" in c1.current().pages[0]
    assert c2.file_kind == "image" and c2.current().pages == CP002            # 圖片讀 fixture
    assert c3.versions == [] and c3.locked and c3.opinion.chosen == "approve"   # 檔案不存在也不失敗
    assert c4.current().pages == ["第一頁", "第二頁"]
    assert extract.sample_pages("CP-002") == CP002 and extract.sample_pages("CP-999") == []
    assert st.policy == POLICY and st.departments == ["法令遵循處", "資訊處"]
    assert st.obligation_registry() == [{"ob_id": "OB-01", "owner_dept": "資訊處"}]
    assert st.reg("RF-01").title == "警語調整" and st.reg("RF-01").obligations == []
    with pytest.raises(KeyError):
        st.case("CP-999")
    with pytest.raises(KeyError):
        st.reg("RF-99")
    assert st.banned_phrases == BANNED and len(st.shelf) == len(SHELF)


def test_store_create_case_add_version_reg_notice_and_reset(data_dir):
    st = cstore.get_store()
    c = st.create_case("貼上的文字", "other", "行銷企劃部", "其他", text="保證獲利")
    assert c.case_id == "CP-005" and c.current().source == "paste" and c.current().pages == ["保證獲利"]
    v = st.add_version("CP-005", ["改過"], "revise", note="採納 1 條")
    assert v.no == 2 and c.current() is v
    c.findings.append(Finding(st.next_finding_id("CP-005"), "rule", "BLOCK", 1, "保證獲利", "m"))
    assert c.findings[0].finding_id == "F-CP005-01" and st.next_finding_id("CP-005") == "F-CP005-02"
    r = st.add_reg("金管會", "新法規", "全文")
    assert r.reg_id == "RF-02" and not r.is_mock
    st.add_notice(Notice(st.next_notice_id("RF-01"), "RF-01", "通報", "2026-12-04"))
    assert st.notices[0].notice_id == "RN-RF01-01"
    st.reset()
    assert len(st.cases()) == 4 and len(st.reg_updates()) == 1 and st.notices == []


def test_store_missing_folder_is_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPLIANCE_DIR", str(tmp_path / "nothing"))
    st = cstore.get_store()
    assert st.cases() == [] and st.reg_updates() == [] and st.policy == {} and st.departments == []
    assert st.create_case("x", "other", "d", "p", text="t").case_id == "CP-001"


def test_recheck_reads_store_defaults(data_dir):
    case = make_case(CP001)
    f = Finding("F-1", "rule", "BLOCK", 1, "本金不受影響", "m", rule_id="R-CP01")
    assert recheck_suggestion(case, f, "保證獲利")["status"] == "fail"       # policy／禁用語／貨架從 store 讀
