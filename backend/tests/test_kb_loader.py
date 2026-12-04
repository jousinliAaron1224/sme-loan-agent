"""T-HN-009 知識庫載入與切段（35 份財管文件＋16 份授信文件 F-52＋9 份法遵文件 F-102，共 60 份）。"""
import json
import re
from pathlib import Path

import pytest

from app.kb.chunker import MAX_CHARS, chunk_document
from app.kb.loader import REQUIRED_FIELDS, KBFormatError, load_documents, parse_document
from app.kb.search import KnowledgeBase

KB_DIR = Path(__file__).resolve().parents[2] / "data" / "kb"
SEPARATOR = re.compile(r"^\|[\s:\-|]+\|$")
PASSAGE_ID = re.compile(r"KB-[A-Z]+-[A-Z]*\d{2,3}-\d{2}")
EXPECTED_DOC_IDS = ([f"KB-POL-{i:02d}" for i in range(1, 6)] + [f"KB-PROD-WP{i:03d}" for i in range(1, 25)]
                    + ["KB-DISC-01"] + [f"KB-REG-{i:02d}" for i in range(1, 5)] + ["KB-FAQ-01"])
# 流程 A 授信知識庫（F-52，README 13.4.1）：適用對象是企金 RM
CREDIT_DOC_IDS = ([f"KB-CR-{i:02d}" for i in range(1, 9)] + [f"KB-IND-{i:02d}" for i in range(1, 6)]
                  + [f"KB-REG-{i:02d}" for i in range(5, 8)])
# 流程 C 法遵知識庫（F-102，README 15.4）：適用對象是法遵
COMPLIANCE_DOC_IDS = ([f"KB-REG-{i:02d}" for i in range(8, 12)] + [f"KB-POL-{i:02d}" for i in range(6, 9)]
                      + ["KB-CASE-01", "KB-CASE-02"])
BRANDS = ("華南", "國泰", "富邦", "中信", "玉山", "台新", "兆豐", "第一銀", "合庫", "彰銀", "元大", "永豐")


def table_groups(text: str) -> list[list[str]]:
    groups, current = [], []
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            current.append(line.strip())
        elif current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def test_T_HN_009_documents_parse_with_front_matter():
    docs = load_documents(KB_DIR)
    assert len(docs) == 60
    assert sorted(d.doc_id for d in docs) == sorted(EXPECTED_DOC_IDS + CREDIT_DOC_IDS + COMPLIANCE_DOC_IDS)
    for d in docs:
        for f in REQUIRED_FIELDS:
            assert getattr(d, f), f"{d.path} 缺 {f}"
        assert d.path.startswith(f"{d.doc_id}_"), f"{d.path} 檔名要是 <doc_id>_<名稱>.md"
        assert d.audience == (["rm"] if d.doc_id in CREDIT_DOC_IDS
                              else ["compliance"] if d.doc_id in COMPLIANCE_DOC_IDS else ["advisor"])
        assert d.body.startswith("> 本文件為黑客松示範用虛構資料，與任何真實銀行無關。")
        for brand in BRANDS:
            assert brand not in d.body and brand not in d.title, f"{d.path} 出現真實品牌 {brand}"


def test_T_HN_009_passages_have_ids_and_fit_limit():
    kb = KnowledgeBase.from_dirs(KB_DIR)
    assert kb.passages
    for p in kb.passages:
        assert PASSAGE_ID.fullmatch(p.id) and p.id.startswith(p.doc_id + "-")
        assert p.title and p.heading_path and p.text.strip()
        assert len(p.text) <= MAX_CHARS, f"{p.id} 超過上限"
        assert p.text_index.startswith(p.title)
        for group in table_groups(p.text):
            assert len(group) >= 2 and SEPARATOR.match(group[1]), f"{p.id} 的表格沒有表頭"
    assert len({p.id for p in kb.passages}) == len(kb.passages)


def test_T_HN_009_long_table_is_split_with_header_repeated():
    rows = "\n".join(f"| 項目{i:03d} | 這是一列很長的說明文字，用來測試表格超過上限時的切法 | NT${i * 10} |" for i in range(40))
    doc = parse_document(
        "---\ndoc_id: KB-98\ntitle: 長表格\ncategory: 費用\naudience: [個人]\nversion: v1\neffective_date: 2026-01-01\n---\n"
        f"## 一、費用表\n\n| 項目 | 說明 | 費用 |\n|---|---|---|\n{rows}\n")
    passages = chunk_document(doc)
    assert len(passages) > 1
    for p in passages:
        assert p.kind == "table_rowgroup" and len(p.text) <= MAX_CHARS
        assert p.text.startswith("表格：一、費用表\n| 項目 | 說明 | 費用 |\n|---|---|---|")


def test_T_HN_009_bad_front_matter_is_rejected():
    with pytest.raises(KBFormatError):
        parse_document("---\ndoc_id: KB-97\ntitle: 缺欄位\n---\n內文\n")


# 計畫 2.2 商品表（RR、申購%、經理費%、後收%、配息可能來自本金、閉鎖月、提前贖回損失%、保本）
PRODUCT_SPEC = {
    "WP-001": (1, "0", "0.15", "0", False, 0, "0", False), "WP-002": (1, "0", "0.25", "0", False, 0, "0", False),
    "WP-003": (2, "1.5", "0.8", "0", False, 0, "0", False), "WP-004": (2, "1.5", "1.0", "0", True, 0, "0", False),
    "WP-005": (2, "0.1", "0.15", "0", False, 0, "0", False), "WP-006": (2, "1.0", "0.6", "0", False, 0, "0", False),
    "WP-007": (3, "2.0", "1.5", "0", True, 0, "0", False), "WP-008": (3, "2.0", "1.5", "0", True, 0, "0", False),
    "WP-009": (4, "0", "1.8", "3.0", True, 0, "0", False), "WP-010": (3, "2.0", "1.5", "0", False, 0, "0", False),
    "WP-011": (3, "2.0", "1.6", "0", True, 0, "0", False), "WP-012": (3, "1.5", "1.2", "0", False, 0, "0", False),
    "WP-013": (4, "3.0", "1.5", "0", False, 0, "0", False), "WP-014": (4, "0.1", "0.2", "0", False, 0, "0", False),
    "WP-015": (4, "3.0", "1.5", "0", False, 0, "0", False), "WP-016": (3, "3.0", "1.4", "0", False, 0, "0", False),
    "WP-017": (4, "3.0", "1.6", "0", False, 0, "0", False), "WP-018": (4, "0.1", "0.3", "0", False, 0, "0", False),
    "WP-019": (5, "3.0", "2.0", "0", False, 0, "0", False), "WP-020": (5, "3.0", "1.8", "0", False, 0, "0", False),
    "WP-021": (5, "3.0", "1.9", "0", False, 0, "0", False), "WP-022": (5, "3.0", "1.6", "0", False, 0, "0", False),
    "WP-023": (2, "1.0", "0", "0", False, 60, "3.0", True), "WP-024": (None, "0", "0", "0", False, 0, "0", False),
}
# 計畫 2.4 policy.json 的 required_disclosures 與 banned_phrases
REQUIRED_DISCLOSURES = ["投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書", "配息可能來自本金", "匯率風險",
                        "本建議書由 AI 輔助產生，經理財專員審閱"]
BANNED_PHRASES = ["保證獲利", "穩賺", "穩賺不賠", "零風險", "一定會漲", "穩定配息不會虧損", "保證配息", "無風險", "必賺", "報明牌"]
WEALTH_DIR = KB_DIR.parent / "wealth"


def _cell(body: str, label: str) -> str:
    m = re.search(rf"^\| {re.escape(label)} \| ([^|]+) \|$", body, re.M)
    assert m, f"找不到表格列 {label}"
    return m.group(1).strip()


def _items(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["items"] if isinstance(data, dict) and "items" in data else data


def test_T_HN_009_product_docs_match_shelf():
    """商品說明書的 RR、費用、配息、閉鎖期、提前贖回損失、保本跟計畫 2.2 一致；有 data/wealth/products.json 時也比對。"""
    docs = {d.doc_id: d for d in load_documents(KB_DIR)}
    shelf_file = WEALTH_DIR / "products.json"
    shelf = {p["product_id"]: p for p in _items(shelf_file)} if shelf_file.is_file() else {}
    for pid, (rr, sub, mgmt, dfr, capital, lockup, penalty, protected) in PRODUCT_SPEC.items():
        d = docs[f"KB-PROD-{pid.replace('-', '')}"]
        assert d.title.startswith(pid) and pid in d.body
        assert _cell(d.body, "商品風險等級") == (f"RR{rr}" if rr else "不適用（存款，沒有 RR）")
        assert _cell(d.body, "申購手續費") == f"{sub}%"
        assert _cell(d.body, "經理費（年）") == f"{mgmt}%"
        assert _cell(d.body, "遞延手續費（後收）") == f"{dfr}%"
        assert _cell(d.body, "閉鎖期") == (f"{lockup} 個月" if lockup else "無（0 個月）")
        assert _cell(d.body, "提前贖回損失").startswith(f"{penalty}%")
        assert ("配息可能來自本金" in d.body) == capital
        assert (f"{pid} 是保本商品" in d.body) == protected
        if pid in shelf:
            p = shelf[pid]
            assert p["rr"] == rr and p["doc_id"] == d.doc_id
            fees = p["fees"]
            assert (float(fees["subscription_pct"]), float(fees["management_pct"]), float(fees["deferred_pct"])) \
                == (float(sub), float(mgmt), float(dfr))
            assert p["distribution"]["may_pay_from_capital"] == capital
            assert p["liquidity"]["lockup_months"] == lockup and p["principal_protected"] == protected


def test_T_HN_009_policy_docs_match_policy_json():
    """KB-POL-04 的必要揭露與禁用語跟 policy.json 一字不差；KB-POL-02、03 有適合度與高齡的關鍵數字；法規摘要有出處。"""
    disclosures, banned = REQUIRED_DISCLOSURES, BANNED_PHRASES
    policy_file = WEALTH_DIR / "policy.json"
    if policy_file.is_file():
        policy = json.loads(policy_file.read_text(encoding="utf-8"))
        disclosures = [d["text"] for d in policy["required_disclosures"]]
        banned = policy["banned_phrases"]
    docs = {d.doc_id: d for d in load_documents(KB_DIR)}
    for text in disclosures:
        assert text in docs["KB-POL-04"].body, f"KB-POL-04 缺必要揭露：{text}"
        assert text in docs["KB-DISC-01"].body, f"KB-DISC-01 缺必要揭露：{text}"
    assert "、".join(banned) in docs["KB-POL-04"].body
    for text in ("保守型 | RR1～RR2 | RR2", "穩健型 | RR1～RR4 | RR4", "積極型 | RR1～RR5 | RR5",
                 "3.5 無條件進位 → PRR 4", "2.4 無條件進位 → PRR 3", "≥ 70%", "≤ 30%", "≤ 60%", "365 天"):
        assert text in docs["KB-POL-02"].body, f"KB-POL-02 缺：{text}"
    for text in ("65 歲", "不新推介 RR5", "閉鎖期超過 12 個月", "定存到期", "保單解約", "記錄客戶本人的意願"):
        assert text in docs["KB-POL-03"].body, f"KB-POL-03 缺：{text}"
    for doc_id in ("KB-REG-01", "KB-REG-02", "KB-REG-03", "KB-REG-04"):
        assert "摘要非條文全文" in docs[doc_id].body and "出處" in docs[doc_id].body


def test_T_HN_009_credit_docs_match_policy_credit():
    """授信文件（F-52）的門檻跟 docs/plan-credit-memo.md 3.9、3.10 的 policy_credit 參數一致；法規摘要有出處。"""
    docs = {d.doc_id: d for d in load_documents(KB_DIR)}
    for code in [f"D{i:02d}" for i in range(1, 11)]:
        assert f"| {code} |" in docs["KB-CR-03"].body, f"KB-CR-03 缺文件代碼 {code}"
    expected = {
        "KB-CR-03": ("3,000 萬元",),
        "KB-CR-04": ("分行經理", "區域授信中心", "總行授信審議委員會"),
        "KB-CR-05": ("500 億元", "淨值 15%（75 億元）", "淨值 5%（25 億元）", "淨值 40%（200 億元）", "淨值 10%（50 億元）",
                     "淨值 6%（30 億元）", "淨值 2%（10 億元）", "淨值 15%（75 億元）", "1,000 萬元"),
        "KB-CR-06": ("15%", "120%", "150%", "40%", "DSO＋DIO－DPO", "1 個月營業支出"),
        "KB-CR-07": ("70%（0.7）", "90%（0.9）", "30%（0.3）", "8 成（0.8", "實收資本額 8,000 萬元以下",
                     "經常僱用員工未滿 200 人", "前一年營業額 1 億元以下", "經常僱用員工未滿 100 人"),
        "KB-CR-01": ("本授信報告由 AI 輔助產生，經 RM 審閱；內容為建議，不代表核貸決定",),
    }
    for doc_id, texts in expected.items():
        for text in texts:
            assert text in docs[doc_id].body, f"{doc_id} 缺：{text}"
    for doc_id in ("KB-REG-05", "KB-REG-06", "KB-REG-07"):
        body = docs[doc_id].body
        assert "摘要非條文全文" in body and "出處" in body and "示範用摘要，以主管機關公告為準" in body
    for doc_id in [f"KB-IND-{i:02d}" for i in range(1, 6)]:
        body = docs[doc_id].body
        for metric in ("流動比率", "負債比", "毛利率", "DSO", "DIO", "DPO", "展望："):
            assert metric in body, f"{doc_id} 缺 {metric}"
