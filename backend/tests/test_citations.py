"""T-HN-013 引用合法：不在這一輪搜尋結果裡的引用 ID 會被標成無效（固定字串，不需要模型）。"""
from app.kb.citations import find_citations, validate_citations


def test_T_HN_013_invalid_citations_are_flagged():
    known = {"KB-POL-02-02": {"id": "KB-POL-02-02", "text": "穩健型 RR1～RR4"}}
    text = "穩健型上限 RR4 [KB-POL-02-02]，WP-007 每月配息 [KB-PROD-WP007-04]。"
    result = validate_citations(text, known)
    assert [(c["id"], c["valid"]) for c in result] == [("KB-POL-02-02", True), ("KB-PROD-WP007-04", False)]
    assert result[0]["passage"]["text"] == "穩健型 RR1～RR4" and result[1]["passage"] is None


def test_T_HN_013_find_citations_formats():
    text = ("A [KB-POL-02-03, KB-PROD-WP007-02] B [KB-POL-02-03] C KB-REG-01-01（沒有括號不算） D [1] "
            "E [KB-POL-02]（只有文件代號、沒有段號不算） F [KB-DISC-01-04；KB-FAQ-01-01]")
    assert find_citations(text) == ["KB-POL-02-03", "KB-PROD-WP007-02", "KB-DISC-01-04", "KB-FAQ-01-01"]
    assert find_citations("") == []
