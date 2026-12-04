"""T-HN-021 數字追溯：抽數字、正規化、排除不算數字的片段、容許四捨五入到顯示位數。"""
import pytest

from app.wealth.numbers import collect_facts, extract_numbers, untraced_numbers


def values(text):
    return [(e["value"], e["kind"]) for e in extract_numbers(text)]


@pytest.mark.parametrize("text,value,kind", [
    ("800 萬", 8_000_000, "amount"),
    ("約800萬元", 8_000_000, "amount"),
    ("1.2 億", 120_000_000, "amount"),
    ("3 千萬", 30_000_000, "amount"),
    ("1,234", 1234, "number"),
    ("NT$1,234,567", 1_234_567, "amount"),
    ("12,000 元", 12_000, "amount"),
    ("4.5%", 0.045, "percent"),
    ("4.5％", 0.045, "percent"),
    ("10 年", 10, "years"),
    ("6 個月", 6, "months"),
    ("66 歲", 66, "age"),
    ("5 個營業日", 5, "days"),
])
def test_T_HN_021_extract_and_normalize(text, value, kind):
    got = values(text)
    assert len(got) == 1
    assert got[0][0] == pytest.approx(value)
    assert got[0][1] == kind


@pytest.mark.parametrize("text", [
    "資料日期 2026-11-30",
    "2026/11/30 評估",
    "2026 年 3 月評估",
    "定存 12/20 到期",
    "12 月 20 日到期",
    "依金消法第 10 條",
    "請見第 2 段",
    "商品 WP-007",
    "出處 KB-POL-02-03、KB-PROD-WP007-02",
    "觸發 R-W05",
    "測試 T-HN-018",
    "屬於 RR4，RR1～RR2",
    "方案 PRR 4",
    "示範退休目標日期 2035 基金",
    "2022 全年股債雙殺",
    "客戶 W001、持有 H0001",
    "1. 第一點\n(2) 第二點",
])
def test_T_HN_021_excluded_not_numbers(text):
    assert extract_numbers(text) == []
    assert untraced_numbers(text, []) == []


def test_T_HN_021_untraced_number_is_caught():
    text = "建議方案年化報酬 12.3%，最大回撤 −8.1%，投入 NT$2,000,000。"
    assert untraced_numbers(text, [0.045, -0.081, 2_000_000]) == ["12.3%"]


def test_T_HN_021_rounding_to_displayed_digits_passes():
    assert untraced_numbers("約 800 萬", [7_996_512]) == []
    assert untraced_numbers("4.5%", [0.04512]) == []
    assert untraced_numbers("年化 4.5%", collect_facts({"r": 0.04512})) == []
    assert untraced_numbers("NT$1,234,567", [1_234_567.4]) == []
    assert untraced_numbers("可撐 9.5 年", [9.46]) == []
    # 四捨五入後不同 → 抓到
    assert untraced_numbers("4.5%", [0.0456]) == ["4.5%"]
    assert untraced_numbers("約 800 萬", [7_940_000]) == ["800 萬"]


def test_T_HN_021_sign_and_unit_conversions():
    assert untraced_numbers("最大跌幅 25.3%", [-0.2531]) == []
    assert untraced_numbers("投資期限 10 年", [120]) == []     # 120 個月
    assert untraced_numbers("緊急預備金 6 個月", [6]) == []
    assert untraced_numbers("申購手續費 0 元", []) == []       # 0 一律通過


def test_T_HN_021_age_must_be_traced():
    assert untraced_numbers("王先生 66 歲", []) == ["66 歲"]
    assert untraced_numbers("王先生 66 歲", [66]) == []


def test_T_HN_021_mixed_text_only_flags_real_numbers():
    text = ("依 KB-POL-02-03 與金消法第 10 條，WP-019（RR5）占 50%，資料日期 2026-11-30，"
            "定存 12/20 到期，觸發 R-W06，方案 PRR 4，年化報酬 4.5%，約 800 萬。")
    assert untraced_numbers(text, [0.5, 0.04512, 7_996_512]) == []
    assert untraced_numbers(text, [0.5, 7_996_512]) == ["4.5%"]


def test_T_HN_021_collect_facts_walks_nested_and_percent():
    facts = collect_facts({"a": [0.045, 1, True, None, "2026-11-30"], "b": {"c": 2_000_000, "d": [{"e": 2.5}]}})
    assert 0.045 in facts and pytest.approx(4.5) in facts
    assert 1 in facts and 2_000_000 in facts and 2.5 in facts and 250 in facts
    assert 100 not in facts   # 整數不乘 100（True 不算數字）
    assert len(facts) == len(set(round(f, 10) for f in facts))
