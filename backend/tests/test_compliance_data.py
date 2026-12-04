"""流程 C 法遵假資料與知識庫（F-101、F-102）：T-HN-072（範例文件與擷取，資料部分）、T-HN-075（警語表一致、禁用語主清單只有一份）、
T-HN-091（新增 4 題知識庫黃金題 recall@5 = 100%），以及資料都標虛構、劇本需要的資料條件。"""
import hashlib
import json
import re
from pathlib import Path

import pytest
from pypdf import PdfReader

from app.kb.golden import evaluate, load_golden
from app.kb.loader import load_documents
from app.kb.search import KnowledgeBase

ROOT = Path(__file__).resolve().parents[2]
CP = ROOT / "data" / "compliance"
SAMPLES = CP / "samples"
KB_DIR = ROOT / "data" / "kb"
SHELF = ROOT / "data" / "wealth" / "products.json"
WEALTH_POLICY = ROOT / "data" / "wealth" / "policy.json"
NEW_DOCS = ["KB-REG-08", "KB-REG-09", "KB-REG-10", "KB-REG-11", "KB-POL-06", "KB-POL-07", "KB-POL-08",
            "KB-CASE-01", "KB-CASE-02"]
NEW_GOLDEN = ["G42", "G43", "G44", "G45"]
DISCLAIMER = "> 本文件為黑客松示範用虛構資料，與任何真實銀行無關。"
BRANDS = ("華南", "國泰", "富邦", "中信", "玉山", "台新", "兆豐", "第一銀", "合庫", "彰銀", "元大", "永豐")
GROUP_LABEL = {"fund": "基金", "fund_capital_distribution": "基金", "fund_high_yield": "基金", "fund_yield": "基金",
               "credit_card": "信用卡", "fx": "外幣", "all": "全部"}

# 範例文件的關鍵句與頁碼（劇本 README 15.3.1；③ 的 mock 劇本與 ② 的規則測試都靠這些句子）
CP001_EXPECTED = {
    1: ["月月領息 年化配息率 6%", "示範全球投資等級債券基金", "投資等級債 穩穩領息 本金不受影響",
        "全市場最佳債券基金", "過去 3 年績效 +18%", "配息率不代表報酬率",
        "投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書"],
    2: ["升息降息都不怕", "台幣計價", "RR1 低風險", "每月配息", "申購手續費：最高 1.5%", "經理費：年率 1.0%",
        "WP-004", "匯率風險", "金融消費評議中心"],
}
CP001_ABSENT = ["以往之經理績效不保證最低投資收益", "本基金之配息來源可能為本金", "資料來源"]
CP003_EXPECTED = {1: ["最高 10% 回饋", "謹慎理財 信用至上", "循環信用年利率：6.75%～15%", "金融消費評議中心",
                      "示範銀行", "活動期間 2026/12/01～2027/02/28"]}
CP002_SENTENCE = "買美債虧損的可能性是零，只要放夠久，光領息就回本"
CP002_PRODUCT = "示範美國長天期公債 ETF"


def load(name: str) -> dict:
    return json.loads((CP / name).read_text(encoding="utf-8"))


def norm(text: str) -> str:
    return re.sub(r"\s+", "", text)


def pdf_pages(name: str) -> list[str]:
    return [p.extract_text() or "" for p in PdfReader(str(SAMPLES / name)).pages]


def shelf() -> dict[str, dict]:
    return {p["product_id"]: p for p in json.loads(SHELF.read_text(encoding="utf-8"))["items"]}


def all_phrases() -> list[str]:
    """R-CP01／R-CP02 會用到的全部用語：policy.json 主清單＋廣告專用額外用語。"""
    extra = load("policy_compliance.json")["ad_extra_phrases"]
    return json.loads(WEALTH_POLICY.read_text(encoding="utf-8"))["banned_phrases"] + extra["banned"] + extra["need_source"]


# ---------------------------------------------------------------- T-HN-072 範例文件與擷取（資料部分）
def test_T_HN_072_cases_point_to_existing_samples():
    cases = load("cases.json")["items"]
    assert [c["case_id"] for c in cases] == ["CP-001", "CP-002", "CP-003", "CP-004"]
    kinds = {"pdf": ".pdf", "image": ".png", "text": ".txt"}
    for c in cases:
        assert (SAMPLES / c["file"]).is_file(), c["file"]
        assert Path(c["file"]).suffix == kinds[c["file_kind"]]
        assert c["status"] == "pending" and c["source_workflow"] == "manual"
        assert c["doc_type"] in ("fund", "credit_card", "deposit", "fx", "insurance", "brand", "other")


@pytest.mark.parametrize("name, expected, n_pages", [
    ("基金DM_示範全球投資等級債券基金.pdf", CP001_EXPECTED, 2),
    ("信用卡新戶活動海報.pdf", CP003_EXPECTED, 1),
])
def test_T_HN_072_pdf_has_text_layer_with_expected_sentences(name, expected, n_pages):
    pages = pdf_pages(name)
    assert len(pages) == n_pages
    for no, sentences in expected.items():
        for s in sentences:
            assert s in pages[no - 1], f"{name} 第 {no} 頁抽不到：{s}"
            others = [i + 1 for i, p in enumerate(pages) if s in p]
            assert no in others
    for p in pages:
        assert "模擬資料" in p


def test_T_HN_072_cp001_supports_script():
    """CP-001：缺 R-CP03、R-CP04 的警語；保本、最高級用語抓得到；商品事實跟 WP-004 不一致（幣別、RR）。"""
    pages = pdf_pages("基金DM_示範全球投資等級債券基金.pdf")
    text = norm("".join(pages))
    for s in CP001_ABSENT:
        assert norm(s) not in text, f"CP-001 不該有：{s}"
    extra = load("policy_compliance.json")["ad_extra_phrases"]
    assert "本金不受影響" in extra["banned"] and "穩穩領" in extra["banned"] and "最佳" in extra["need_source"]
    hits = [p for p in all_phrases() if norm(p) in text]
    assert sorted(hits) == sorted(["穩穩領", "本金不受影響", "最佳"]), hits
    wp = shelf()["WP-004"]
    assert wp["name"] == "示範全球投資等級債券基金"
    assert (wp["currency"], wp["rr"], wp["distribution"]["frequency"]) == ("USD", 2, "monthly")
    assert wp["distribution"]["may_pay_from_capital"] is True and wp["principal_protected"] is False
    assert (wp["fees"]["subscription_pct"], wp["fees"]["management_pct"]) == (1.5, 1.0)


def test_T_HN_072_cp002_fixture_matches_image():
    fx = json.loads((SAMPLES / "fixtures" / "CP-002.json").read_text(encoding="utf-8"))
    png = SAMPLES / "社群貼文_美債ETF.png"
    assert fx["case_id"] == "CP-002" and fx["file"] == png.name
    assert hashlib.sha256(png.read_bytes()).hexdigest() in fx["match"]["sha256"]
    assert isinstance(fx["pages"], list) and len(fx["pages"]) == 1 and all(isinstance(p, str) for p in fx["pages"])
    assert "虛構" in fx["note"] and "模擬資料" in fx["pages"][0]
    lines = fx["pages"][0].split("\n")
    assert CP002_SENTENCE in lines and any(CP002_PRODUCT in line for line in lines)


def test_T_HN_072_cp002_rules_cannot_catch_semantic_sentence():
    """CP-002 的「虧損的可能性是零」不在任何清單（只能靠 AI 判讀）；宣傳的商品不在貨架上（R-CP09）。"""
    text = norm(json.loads((SAMPLES / "fixtures" / "CP-002.json").read_text(encoding="utf-8"))["pages"][0])
    assert [p for p in all_phrases() if norm(p) in text] == []
    names = [norm(p["name"]) for p in shelf().values()]
    assert norm(CP002_PRODUCT) not in names
    assert not any(n in text for n in names), "CP-002 不能提到貨架上的商品名稱"
    assert not re.search(r"WP-\d{3}", text)


def test_T_HN_072_cp003_is_clean():
    """CP-003：信用卡必要警語都有、沒有任何禁用或需附出處的用語。"""
    pages = pdf_pages("信用卡新戶活動海報.pdf")
    text = norm(pages[0])
    assert [p for p in all_phrases() if norm(p) in text] == []
    rw = load("policy_compliance.json")["required_warnings"]
    for w in rw["credit_card"] + rw["all"]:
        assert norm(w["text"]) in text
        if w.get("pattern"):
            assert re.search(w["pattern"], pages[0]), w["id"]


def test_T_HN_072_cp004_text_sample():
    text = (SAMPLES / "理專話術稿_理財講座.txt").read_text(encoding="utf-8")
    assert "講座" in text and "示範新興市場債券基金" in text and "模擬資料" in text
    assert shelf()["WP-008"]["name"] == "示範新興市場債券基金"


# ---------------------------------------------------------------- T-HN-075 警語表一致、禁用語主清單只有一份
def warning_table() -> set[tuple[str, str, str, str]]:
    body = {d.doc_id: d for d in load_documents(KB_DIR)}["KB-POL-06"].body
    section = body.split("## 三、必要警語表", 1)[1].split("\n## ", 1)[0]
    rows = [l for l in section.splitlines() if l.startswith("|")][2:]
    return {tuple(c.strip() for c in r.strip().strip("|").split("|")) for r in rows}


def test_T_HN_075_required_warnings_match_kb_pol_06():
    rw = load("policy_compliance.json")["required_warnings"]
    from_policy = {(GROUP_LABEL[g], w["when_label"], w["text"], w["rule_id"]) for g, items in rw.items() for w in items}
    assert from_policy == warning_table()
    for group in ("fund", "fund_capital_distribution", "fund_high_yield", "credit_card", "fx"):
        assert rw[group], f"required_warnings 缺群組 {group}"


def test_T_HN_075_banned_master_list_is_not_copied():
    master = json.loads(WEALTH_POLICY.read_text(encoding="utf-8"))["banned_phrases"]
    raw = (CP / "policy_compliance.json").read_text(encoding="utf-8")
    policy = json.loads(raw)
    assert "banned_phrases" not in policy
    for phrase in master:
        assert f'"{phrase}"' not in raw, f"policy_compliance.json 複製了主清單的 {phrase}"
    extra = policy["ad_extra_phrases"]
    assert set(extra) == {"banned", "need_source"}
    assert not set(extra["banned"]) & set(master) and not set(extra["need_source"]) & set(master)
    assert "最高" not in extra["need_source"]
    kb = {d.doc_id: d for d in load_documents(KB_DIR)}["KB-POL-06"].body
    assert "、".join(extra["banned"]) in kb and "、".join(extra["need_source"]) in kb


def test_T_HN_075_policy_parameters():
    p = load("policy_compliance.json")
    assert (p["min_note_font_ratio"], p["min_note_font_pt"], p["amend_days"]) == (0.6, 8, 30)
    assert set(p["perf_requirements"]) >= {"period", "source", "basis"}
    assert all(isinstance(v, list) for v in p["perf_requirements"].values())
    assert any("謹慎理財" in s for s in p["risk_sentence_patterns"])
    for pats in (p["risk_sentence_patterns"], *p["perf_requirements"].values()):
        for pat in pats:
            re.compile(pat)
    # R-CP05：CP-001 的「過去 3 年」不算期間；補了來源與基準仍缺期間
    perf = p["perf_requirements"]
    sample = "過去 3 年績效 +18%（資料來源：示範投信，原幣含息計算）"
    assert not any(re.search(r, sample) for r in perf["period"])
    assert any(re.search(r, sample) for r in perf["source"]) and any(re.search(r, sample) for r in perf["basis"])
    kb_ids = {ps.id for ps in KnowledgeBase.from_dirs(KB_DIR).passages}
    for rule, ids in p["basis"].items():
        assert set(ids) <= kb_ids, f"{rule} 的依據段落不存在：{set(ids) - kb_ids}"


# ---------------------------------------------------------------- 法規動態、義務登錄表、單位
def test_compliance_reg_feed_and_obligations():
    feed = load("reg_feed.json")["items"]
    assert [r["reg_id"] for r in feed] == [f"RF-0{i}" for i in range(1, 7)]
    sources = {"金管會", "公會", "草案預告", "函令", "裁罰", "新聞稿"}
    for r in feed:
        assert r["source"] in sources and r["full_text"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"])
        real = r["reg_id"] in ("RF-01", "RF-02", "RF-05")
        assert r["is_mock"] is (not real)
        assert bool(r["url"]) is real and (not r["url"] or r["url"].startswith("https://"))
        if not real:
            assert "虛構" in r["title"] and "虛構" in r["full_text"]
    rf01 = feed[0]["full_text"]
    assert all(s in rf01 for s in ("一、", "二、", "三、", "本基金之配息來源可能為本金且無保證收益及配息"))
    rf02 = feed[1]["full_text"]
    assert all(f"{n}、" in rf02 for n in "一二三四五六")
    affected = [p["product_id"] for p in shelf().values() if p["distribution"]["may_pay_from_capital"]]
    assert affected == ["WP-004", "WP-007", "WP-008", "WP-009", "WP-011"]

    kb_ids = {p.id for p in KnowledgeBase.from_dirs(KB_DIR).passages}
    obs = load("obligations.json")["items"]
    depts = [d["name"] for d in load("departments.json")["items"]]
    assert depts == ["法令遵循處", "財富管理部", "行銷企劃部", "數位金融部", "信用卡處", "資訊處", "風險管理部", "企業金融部"]
    assert 18 <= len(obs) <= 25 and len({o["ob_id"] for o in obs}) == len(obs)
    for o in obs:
        assert set(o) == {"ob_id", "source_law", "article", "summary", "policy_refs", "owner_dept", "control"}
        assert o["policy_refs"] and set(o["policy_refs"]) <= kb_ids, o["ob_id"]
        assert o["owner_dept"] in depts


def test_compliance_data_marked_fictional():
    for f in sorted(CP.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        assert "虛構" in d["note"] and "模擬資料" in d["note"], f.name
        assert d["as_of"] == "2026-11-30", f.name


# ---------------------------------------------------------------- F-102 知識庫文件格式
def test_compliance_kb_docs_format():
    docs = {d.doc_id: d for d in load_documents(KB_DIR)}
    for doc_id in NEW_DOCS:
        d = docs[doc_id]
        assert d.audience == ["compliance"] and d.path.startswith(f"{doc_id}_")
        assert d.category == {"REG": "法規", "POL": "內規", "CASE": "案例"}[doc_id.split("-")[1]]
        assert d.body.startswith(DISCLAIMER)
        for brand in BRANDS:
            assert brand not in d.body and brand not in d.title, f"{doc_id} 出現真實品牌 {brand}"
        if d.category in ("法規", "案例"):
            assert "出處：" in d.body and "查詢日期 2026-12-04" in d.body, doc_id
        if d.category == "法規":
            assert "摘要非條文全文" in d.body and "示範用摘要，以主管機關公告為準" in d.body
        else:
            assert "虛構" in d.body
    # KB-POL-08 刻意不完整（RF-02 劇本）：只有目的、使用申請、資料保密
    kb = KnowledgeBase.from_dirs(KB_DIR)
    pol08 = [p for p in kb.passages if p.doc_id == "KB-POL-08"]
    assert [(p.id, p.heading_path[-1]) for p in pol08] == [
        ("KB-POL-08-01", "一、目的"), ("KB-POL-08-02", "二、使用申請"), ("KB-POL-08-03", "三、資料保密")]
    assert kb.by_id["KB-POL-06-03"].heading_path[-1] == "三、必要警語表"
    assert "本金" not in kb.by_id["KB-POL-08-02"].text


# ---------------------------------------------------------------- T-HN-091 新增 4 題黃金題
def test_T_HN_091_new_golden_questions_recall(no_network):
    rows = [r for r in load_golden(ROOT / "data" / "kb_golden.jsonl") if r["id"] in NEW_GOLDEN]
    assert [r["id"] for r in rows] == NEW_GOLDEN and all(r["doc_id"] in NEW_DOCS for r in rows)
    r = evaluate(KnowledgeBase.from_dirs(KB_DIR), rows)
    misses = [(d["id"], d["ids"]) for d in r["details"] if not d["ok"]]
    assert r["recall_at_5"] == 1.0, f"沒命中：{misses}"
