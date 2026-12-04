#!/usr/bin/env python3
"""產生財管假資料（F-20）。固定亂數種子，重跑結果完全一樣；只用 Python 標準函式庫。

用法：python scripts/generate_wealth_data.py [--seed 20261203] [--out data/wealth]
輸出（規格見 docs/plan-wealth-proposal.md 第 2 節）：
  advisors / clients / holdings / products / market_monthly / policy / scenarios 七個 JSON 檔。
- 商品貨架 24 檔、policy、scenarios 是固定內容（不隨機）。
- 三位示範客戶 W001～W003 寫死；W004～W010 用固定種子隨機產生。
- 市場資料用「因子模型」產生相關的月報酬，再放進壓力月份（2015-08、2020-02～04、2022 全年），
  最後把非壓力月份的漂移校正到目標年化報酬。下面的參數全部是**工程預設**。
所有姓名都含「（虛構）」；資料是模擬的，不代表真實市場，也不對應任何真實銀行或基金公司。
"""
from __future__ import annotations

import argparse
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

DEFAULT_SEED = 20261203
AS_OF = date(2026, 11, 30)
NOTE = "虛構示範資料，模擬資料不代表真實市場"
START_YEAR, START_MONTH = 2011, 1
END_YEAR, END_MONTH = 2026, 11  # 共 191 個月

# ---------------------------------------------------------------------------
# 市場參數（工程預設）
# ---------------------------------------------------------------------------
# 各指數目標「年化幾何報酬」與「年化波動」（非壓力月份的雜訊大小）。
# 貨幣型不走因子模型，改用下面的逐年利率表。
INDEX_PARAMS: dict[str, tuple[float, float]] = {
    "GL_GOV": (0.020, 0.050),
    "GL_IG": (0.030, 0.060),
    "GL_HY": (0.040, 0.085),
    "EM_BOND": (0.035, 0.095),
    "GL_EQ": (0.075, 0.140),
    "US_EQ": (0.095, 0.150),
    "TW_EQ": (0.090, 0.175),
    "EM_SINGLE": (0.055, 0.230),
    "TECH": (0.100, 0.220),
    "GOLD": (0.040, 0.150),
    "MULTI": (0.045, 0.000),  # 多重資產＝成分指數加權（見 MULTI_WEIGHTS），波動由成分決定
}
FX_PARAMS = (0.004, 0.050)  # USDTWD：年化變化、年化波動（正值＝美元升值／台幣貶值）

# 因子模型：月報酬 z = Σ 負荷 × 因子 + √(1−Σ負荷²) × 個別雜訊，因子彼此獨立、標準常態。
# 兩條指數的相關係數 ≈ 兩個負荷向量的內積（例如 GOLD 與 GL_EQ ≈ 0.05×0.97 ≈ 0.05，低相關）。
FACTORS = ["EQ", "RATE", "CREDIT", "EM", "TECHF", "TW", "GOLDF", "USD"]
LOADINGS: dict[str, dict[str, float]] = {
    "GL_GOV": {"RATE": 0.90},
    "GL_IG": {"RATE": 0.70, "CREDIT": 0.40, "EQ": 0.20},
    "GL_HY": {"EQ": 0.55, "CREDIT": 0.60, "RATE": 0.20},
    "EM_BOND": {"EQ": 0.40, "CREDIT": 0.40, "EM": 0.50, "RATE": 0.30},
    "GL_EQ": {"EQ": 0.97},
    "US_EQ": {"EQ": 0.93, "TECHF": 0.20},
    "TW_EQ": {"EQ": 0.70, "EM": 0.30, "TW": 0.50, "TECHF": 0.25},
    "EM_SINGLE": {"EQ": 0.60, "EM": 0.65},
    "TECH": {"EQ": 0.75, "TECHF": 0.55},
    "GOLD": {"GOLDF": 0.92, "EQ": 0.05, "RATE": 0.20},
    "USDTWD": {"USD": 0.85, "EQ": -0.30, "EM": -0.20},
}
MULTI_WEIGHTS = {"GL_EQ": 0.40, "GL_IG": 0.25, "GL_HY": 0.20, "GL_GOV": 0.15}
MULTI_IDIO_VOL = 0.010  # 多重資產相對成分組合的年化偏離

# 貨幣型：逐年年利率（模擬，台幣／美元計價），每月再加一點點雜訊，不會出現負報酬。
TWD_MM_RATES = {2011: 0.009, 2012: 0.009, 2013: 0.008, 2014: 0.008, 2015: 0.008, 2016: 0.005,
                2017: 0.005, 2018: 0.005, 2019: 0.005, 2020: 0.003, 2021: 0.003, 2022: 0.007,
                2023: 0.012, 2024: 0.013, 2025: 0.013, 2026: 0.012}
USD_MM_RATES = {2011: 0.001, 2012: 0.001, 2013: 0.001, 2014: 0.001, 2015: 0.002, 2016: 0.005,
                2017: 0.010, 2018: 0.019, 2019: 0.021, 2020: 0.005, 2021: 0.001, 2022: 0.018,
                2023: 0.050, 2024: 0.051, 2025: 0.042, 2026: 0.038}

# 壓力月份：直接指定當月報酬（簡單報酬）。MULTI 由成分加權得到，不另外指定。
STRESS_MONTHS: dict[str, dict[str, float]] = {
    # 2015 年 8 月新興市場急跌（9 月續跌）
    "2015-08": {"GL_GOV": 0.004, "GL_IG": -0.005, "GL_HY": -0.020, "EM_BOND": -0.045, "GL_EQ": -0.065,
                "US_EQ": -0.060, "TW_EQ": -0.075, "EM_SINGLE": -0.130, "TECH": -0.065, "GOLD": 0.035,
                "USDTWD": 0.018},
    "2015-09": {"GL_GOV": 0.006, "GL_IG": 0.002, "GL_HY": -0.025, "EM_BOND": -0.020, "GL_EQ": -0.035,
                "US_EQ": -0.026, "TW_EQ": -0.030, "EM_SINGLE": -0.050, "TECH": -0.030, "GOLD": -0.015,
                "USDTWD": 0.012},
    # 2020 年 2～3 月股災，4 月反彈
    "2020-02": {"GL_GOV": 0.012, "GL_IG": -0.005, "GL_HY": -0.020, "EM_BOND": -0.025, "GL_EQ": -0.090,
                "US_EQ": -0.085, "TW_EQ": -0.060, "EM_SINGLE": -0.100, "TECH": -0.080, "GOLD": -0.002,
                "USDTWD": 0.006},
    "2020-03": {"GL_GOV": 0.008, "GL_IG": -0.060, "GL_HY": -0.110, "EM_BOND": -0.130, "GL_EQ": -0.150,
                "US_EQ": -0.130, "TW_EQ": -0.140, "EM_SINGLE": -0.200, "TECH": -0.140, "GOLD": -0.005,
                "USDTWD": 0.004},
    "2020-04": {"GL_GOV": 0.010, "GL_IG": 0.040, "GL_HY": 0.040, "EM_BOND": 0.060, "GL_EQ": 0.100,
                "US_EQ": 0.120, "TW_EQ": 0.120, "EM_SINGLE": 0.120, "TECH": 0.140, "GOLD": 0.060,
                "USDTWD": -0.010},
}
# 2022 全年升息股債雙殺：保留每月雜訊，但把全年累計報酬「釘」在這個值。
STRESS_2022 = {"GL_GOV": -0.12, "GL_IG": -0.16, "GL_HY": -0.12, "EM_BOND": -0.17, "GL_EQ": -0.18,
               "US_EQ": -0.19, "TW_EQ": -0.22, "EM_SINGLE": -0.24, "TECH": -0.30, "GOLD": -0.01,
               "USDTWD": 0.105}

# ---------------------------------------------------------------------------
# 商品貨架（docs/plan-wealth-proposal.md 2.2，逐欄照抄，不隨機）
# 欄位順序：id, 名稱, type, asset_class, region, 幣別, RR, index, 申購%, 經理費%, 後收%,
#           配息, 可能來自本金, 贖回天數, 閉鎖月, 到期月, 提前贖回損失%, 保本
# ---------------------------------------------------------------------------
PRODUCT_ROWS = [
    ("WP-001", "示範台幣貨幣市場基金", "money_market", "cash", "台灣", "TWD", 1, "TWD_MM", 0, 0.15, 0, "none", False, 1, 0, 0, 0, False),
    ("WP-002", "示範美元貨幣市場基金", "money_market", "cash", "全球", "USD", 1, "USD_MM", 0, 0.25, 0, "none", False, 2, 0, 0, 0, False),
    ("WP-003", "示範全球公債基金", "bond_fund", "bond", "全球", "USD", 2, "GL_GOV", 1.5, 0.8, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-004", "示範全球投資等級債券基金", "bond_fund", "bond", "全球", "USD", 2, "GL_IG", 1.5, 1.0, 0, "monthly", True, 5, 0, 0, 0, False),
    ("WP-005", "示範美國公債 ETF", "etf", "bond", "美國", "USD", 2, "GL_GOV", 0.1, 0.15, 0, "none", False, 3, 0, 0, 0, False),
    ("WP-006", "示範台灣投資等級債券基金", "bond_fund", "bond", "台灣", "TWD", 2, "GL_IG", 1.0, 0.6, 0, "none", False, 4, 0, 0, 0, False),
    ("WP-007", "示範全球非投資等級債券基金", "bond_fund", "bond", "全球", "USD", 3, "GL_HY", 2.0, 1.5, 0, "monthly", True, 5, 0, 0, 0, False),
    ("WP-008", "示範新興市場債券基金", "bond_fund", "bond", "新興市場", "USD", 3, "EM_BOND", 2.0, 1.5, 0, "monthly", True, 5, 0, 0, 0, False),
    ("WP-009", "示範新興市場高收益債券基金（後收型）", "bond_fund", "bond", "新興市場", "USD", 4, "EM_BOND", 0, 1.8, 3.0, "monthly", True, 5, 0, 0, 0, False),
    ("WP-010", "示範全球平衡基金", "balanced_fund", "multi_asset", "全球", "TWD", 3, "MULTI", 2.0, 1.5, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-011", "示範多重資產收益基金", "multi_asset_fund", "multi_asset", "全球", "USD", 3, "MULTI", 2.0, 1.6, 0, "monthly", True, 5, 0, 0, 0, False),
    ("WP-012", "示範退休目標日期 2035 基金", "target_date_fund", "multi_asset", "全球", "TWD", 3, "MULTI", 1.5, 1.2, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-013", "示範全球股票基金", "equity_fund", "equity", "全球", "USD", 4, "GL_EQ", 3.0, 1.5, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-014", "示範全球股票指數 ETF", "etf", "equity", "全球", "USD", 4, "GL_EQ", 0.1, 0.2, 0, "none", False, 3, 0, 0, 0, False),
    ("WP-015", "示範美國大型股票基金", "equity_fund", "equity", "美國", "USD", 4, "US_EQ", 3.0, 1.5, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-016", "示範全球低波動股票基金", "equity_fund", "equity", "全球", "TWD", 3, "GL_EQ", 3.0, 1.4, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-017", "示範台灣股票基金", "equity_fund", "equity", "台灣", "TWD", 4, "TW_EQ", 3.0, 1.6, 0, "none", False, 4, 0, 0, 0, False),
    ("WP-018", "示範台灣 50 指數 ETF", "etf", "equity", "台灣", "TWD", 4, "TW_EQ", 0.1, 0.3, 0, "none", False, 2, 0, 0, 0, False),
    ("WP-019", "示範單一國家新興股票基金", "equity_fund", "equity", "新興單一國家", "USD", 5, "EM_SINGLE", 3.0, 2.0, 0, "none", False, 7, 0, 0, 0, False),
    ("WP-020", "示範全球科技股票基金", "equity_fund", "equity", "全球", "USD", 5, "TECH", 3.0, 1.8, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-021", "示範半導體產業基金", "equity_fund", "equity", "全球", "USD", 5, "TECH", 3.0, 1.9, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-022", "示範黃金基金", "commodity_fund", "commodity", "全球", "USD", 5, "GOLD", 3.0, 1.6, 0, "none", False, 5, 0, 0, 0, False),
    ("WP-023", "示範五年期保本結構型商品", "structured_note", "structured", "台灣", "TWD", 2, "TWD_MM", 1.0, 0, 0, "none", False, 10, 60, 60, 3.0, True),
    ("WP-024", "示範美元定存（參考用）", "deposit_usd", "deposit", "全球", "USD", None, "USD_MM", 0, 0, 0, "none", False, 0, 0, 12, 0, False),
]

# ---------------------------------------------------------------------------
# policy.json、scenarios.json（計畫 2.4、2.5，原樣）
# ---------------------------------------------------------------------------
POLICY = {
    "note": NOTE, "version": "WP-2026.12-demo",
    "kyc_valid_days": 365, "risk_limits": {"保守": 2, "穩健": 4, "積極": 5},
    "in_range_min_ratio": 0.7, "single_product_max": 0.3, "single_asset_class_max": 0.6,
    "elderly_age": 65, "elderly_max_rr_new": 4, "elderly_lockup_warn_months": 12,
    "emergency_fund_months": 6, "min_holding_months_before_switch": 12, "max_revision_rounds": 3,
    "banned_phrases": ["保證獲利", "穩賺", "穩賺不賠", "零風險", "一定會漲", "穩定配息不會虧損", "保證配息", "無風險", "必賺", "報明牌"],
    "conditional_phrases": [{"text": "保本", "allowed_when": "plan_has_principal_protected"}],
    "required_disclosures": [
        {"id": "standard", "text": "投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書", "when": "always"},
        {"id": "capital_distribution", "text": "配息可能來自本金", "when": "has_capital_distribution"},
        {"id": "fx", "text": "匯率風險", "when": "has_foreign_currency"},
        {"id": "ai", "text": "本建議書由 AI 輔助產生，經理財專員審閱", "when": "always", "location": "cover"},
    ],
    "rebalance_band": 0.05,
}

SCENARIOS = {
    "note": NOTE,
    "historical": [
        {"id": "H2015", "name": "2015 年 8 月新興市場急跌", "start": "2015-08", "end": "2015-09"},
        {"id": "H2020", "name": "2020 年 2～3 月股災", "start": "2020-02", "end": "2020-03"},
        {"id": "H2022", "name": "2022 全年升息股債雙殺", "start": "2022-01", "end": "2022-12"},
    ],
    "hypothetical": [
        {"id": "S-EQ30", "name": "全球股市 −30%",
         "shocks": {"GL_EQ": -0.30, "US_EQ": -0.30, "TW_EQ": -0.30, "EM_SINGLE": -0.35, "TECH": -0.35,
                    "MULTI": -0.15, "GL_HY": -0.10, "EM_BOND": -0.10}, "fx_shock": 0},
        {"id": "S-RATE", "name": "利率急升（債券 −10%）",
         "shocks": {"GL_GOV": -0.10, "GL_IG": -0.10, "GL_HY": -0.08, "EM_BOND": -0.08, "MULTI": -0.06}, "fx_shock": 0},
        {"id": "S-TWD10", "name": "台幣升值 10%", "shocks": {}, "fx_shock": -0.10},
    ],
}

# ---------------------------------------------------------------------------
# 客戶
# ---------------------------------------------------------------------------
ADVISOR = {"advisor_id": "A001", "name": "周理專（虛構）", "role": "advisor"}
SUPERVISOR = {"advisor_id": "S001", "name": "高主管（虛構）", "role": "supervisor", "client_ids": []}

# 三位示範客戶（計畫 2.3，寫死）。holdings 欄位：(product_id 或 deposit, deposit_type, maturity_date,
#   amount_twd, cost_twd, purchase_date, funding_source)；表上沒寫的成本、日期、資金來源是工程預設。
DEMO_CLIENTS = [
    {
        "customer_id": "W001", "name": "王建民（虛構）", "birth_date": "1960-03-15",
        "kyc": {"risk_profile": "穩健", "assessed_on": "2026-03-10", "previous_profile": "積極",
                "investment_experience_years": 18, "objective": "退休後每月提領", "horizon_years": 10,
                "income_source": "退休金"},
        "monthly_expense": 45000,
        "goals": [{"type": "retirement_income", "target_amount": 0, "years": 10, "current_amount": 8000000,
                   "monthly_withdrawal": 40000, "monthly_contribution": 0}],
        "last_meeting_note": "客戶已退休，希望每月有約 4 萬元可提領；定存 12 月 20 日到期，想了解到期後怎麼安排。（虛構）",
        "flags": ["elderly", "time_deposit_maturing", "kyc_profile_downgraded"],
        "holdings": [
            ("WP-019", None, None, 4000000, 4200000, "2023-05-10", "salary"),
            ("deposit", "time", "2026-12-20", 1500000, 1500000, "2025-12-20", "salary"),
            ("WP-004", None, None, 1200000, 1250000, "2024-02-01", "salary"),
            ("deposit", "demand", None, 800000, 800000, "2012-04-02", "salary"),
            ("WP-001", None, None, 500000, 490000, "2025-08-01", "other"),
        ],
    },
    {
        "customer_id": "W002", "name": "陳怡君（虛構）", "birth_date": "1992-07-01",
        "kyc": {"risk_profile": "積極", "assessed_on": "2025-06-01", "previous_profile": None,
                "investment_experience_years": 5, "objective": "定期定額增值", "horizon_years": 15,
                "income_source": "薪資"},
        "monthly_expense": 35000,
        "goals": [{"type": "regular_saving", "target_amount": 0, "years": 15, "current_amount": 200000,
                   "monthly_withdrawal": 0, "monthly_contribution": 10000}],
        "last_meeting_note": "客戶想開始每月定期定額 1 萬元，偏好全球股票。（虛構）",
        "flags": ["kyc_expired"],
        "holdings": [
            ("deposit", "demand", None, 300000, 300000, "2016-09-01", "salary"),
            ("WP-014", None, None, 200000, 190000, "2025-09-01", "salary"),
        ],
    },
    {
        "customer_id": "W003", "name": "林美華（虛構）", "birth_date": "1981-04-20",
        "kyc": {"risk_profile": "保守", "assessed_on": "2026-08-01", "previous_profile": None,
                "investment_experience_years": 3, "objective": "子女教育金", "horizon_years": 12,
                "income_source": "薪資"},
        "monthly_expense": 60000,
        "goals": [{"type": "education", "target_amount": 3000000, "years": 12, "current_amount": 800000,
                   "monthly_withdrawal": 0, "monthly_contribution": 10000}],
        "last_meeting_note": "客戶希望 12 年後準備好子女大學與出國的教育金 300 萬，不想承擔太大波動。（虛構）",
        "flags": ["education_goal"],
        "holdings": [
            ("WP-006", None, None, 500000, 490000, "2025-03-01", "salary"),
            ("deposit", "demand", None, 300000, 300000, "2014-02-10", "salary"),
        ],
    },
]

SURNAMES = ["張", "李", "黃", "吳", "劉", "蔡", "楊", "許", "鄭", "謝", "郭", "洪", "曾", "邱", "廖"]
GIVEN = ["志明", "淑芬", "家豪", "雅婷", "俊傑", "美玲", "建宏", "佳穎", "宗翰", "欣怡", "冠宇", "雅琪", "承恩", "詩涵"]
OBJECTIVES = {"retirement_income": "退休後每月提領", "education": "子女教育金",
              "growth": "資產長期增值", "regular_saving": "定期定額增值"}
COST_FACTOR_RANGE = {"cash": (0.97, 1.0), "bond": (0.9, 1.1)}
MEETING_NOTES = [
    "客戶想檢視目前基金的表現，考慮是否調整配置。（虛構）",
    "客戶近期有一筆資金到位，想了解適合的投資方向。（虛構）",
    "客戶關心匯率變化對外幣資產的影響。（虛構）",
    "客戶希望降低單一商品比重，分散風險。（虛構）",
    "客戶詢問每月配息型商品的特性與風險。（虛構）",
]


# ---------------------------------------------------------------------------
# 工具函式
# ---------------------------------------------------------------------------
def month_labels() -> list[str]:
    labels, y, m = [], START_YEAR, START_MONTH
    while (y, m) <= (END_YEAR, END_MONTH):
        labels.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return labels


def age_on(birth: str, on: date) -> int:
    b = date.fromisoformat(birth)
    return on.year - b.year - ((on.month, on.day) < (b.month, b.day))


def kyc_block(k: dict) -> dict:
    assessed = date.fromisoformat(k["assessed_on"])
    return {
        "risk_profile": k["risk_profile"],
        "assessed_on": k["assessed_on"],
        "expires_on": (assessed + timedelta(days=365)).isoformat(),
        "previous_profile": k["previous_profile"],
        "investment_experience_years": k["investment_experience_years"],
        "objective": k["objective"],
        "horizon_years": k["horizon_years"],
        "income_source": k["income_source"],
    }


# ---------------------------------------------------------------------------
# 產生器
# ---------------------------------------------------------------------------
def build_products() -> list[dict]:
    items = []
    for (pid, name, ptype, aclass, region, cur, rr, idx, sub, mgmt, deferred, freq, from_cap,
         red_days, lockup, maturity, penalty, protected) in PRODUCT_ROWS:
        items.append({
            "product_id": pid, "name": name, "type": ptype, "asset_class": aclass, "region": region,
            "currency": cur, "rr": rr, "index_id": idx,
            "fees": {"subscription_pct": float(sub), "management_pct": float(mgmt), "deferred_pct": float(deferred)},
            "distribution": {"frequency": freq, "may_pay_from_capital": from_cap},
            "liquidity": {"redemption_days": red_days, "lockup_months": lockup,
                          "maturity_months": maturity, "early_redemption_penalty_pct": float(penalty)},
            "principal_protected": protected,
            "doc_id": "KB-PROD-" + pid.replace("-", ""),
        })
    return items


def _money_market(rng: random.Random, months: list[str], rates: dict[int, float]) -> list[float]:
    out = []
    for label in months:
        annual = rates[int(label[:4])]
        out.append(max(0.0, annual / 12 * (1 + 0.1 * rng.gauss(0, 1))))
    return out


def build_market(seed: int) -> dict:
    rng = random.Random(seed * 10 + 1)
    months = month_labels()
    n = len(months)
    pos = {m: i for i, m in enumerate(months)}

    # 1) 因子模型產生「對數報酬」雜訊（均值先放目標，最後再校正）
    factor_draws = [{f: rng.gauss(0, 1) for f in FACTORS} for _ in range(n)]
    targets = {k: v for k, v in INDEX_PARAMS.items() if k != "MULTI"}
    targets["USDTWD"] = FX_PARAMS
    logs: dict[str, list[float]] = {}
    for key in list(LOADINGS):
        ann_ret, ann_vol = targets[key]
        load = LOADINGS[key]
        idio = math.sqrt(max(0.0, 1 - sum(w * w for w in load.values())))
        sigma = ann_vol / math.sqrt(12)
        mu = math.log1p(ann_ret) / 12
        logs[key] = [mu + sigma * (sum(w * factor_draws[t][f] for f, w in load.items()) + idio * rng.gauss(0, 1))
                     for t in range(n)]

    # 2) 2022 全年：保留每月起伏，把全年累計釘在 STRESS_2022
    idx_2022 = [pos[f"2022-{m:02d}"] for m in range(1, 13)]
    for key, total in STRESS_2022.items():
        vals = [logs[key][i] for i in idx_2022]
        shift = math.log1p(total) / 12 - sum(vals) / 12
        for i in idx_2022:
            logs[key][i] += shift

    # 3) 單月壓力：直接指定
    for label, shocks in STRESS_MONTHS.items():
        for key, r in shocks.items():
            logs[key][pos[label]] = math.log1p(r)

    # 4) 校正：非壓力月份加同一個常數，讓全期年化幾何報酬＝目標
    stressed = set(idx_2022) | {pos[m] for m in STRESS_MONTHS}
    free = [i for i in range(n) if i not in stressed]
    for key in logs:
        ann_ret = targets[key][0]
        gap = n / 12 * math.log1p(ann_ret) - sum(logs[key])
        for i in free:
            logs[key][i] += gap / len(free)

    simple = {k: [math.expm1(v) for v in vals] for k, vals in logs.items()}

    # 5) 多重資產＝成分加權＋小偏離，再校正到目標
    multi = [sum(w * simple[k][t] for k, w in MULTI_WEIGHTS.items()) + MULTI_IDIO_VOL / math.sqrt(12) * rng.gauss(0, 1)
             for t in range(n)]
    multi_log = [math.log1p(r) for r in multi]
    gap = n / 12 * math.log1p(INDEX_PARAMS["MULTI"][0]) - sum(multi_log)
    for i in free:
        multi_log[i] += gap / len(free)
    simple["MULTI"] = [math.expm1(v) for v in multi_log]

    # 6) 貨幣型
    simple["TWD_MM"] = _money_market(rng, months, TWD_MM_RATES)
    simple["USD_MM"] = _money_market(rng, months, USD_MM_RATES)

    order = ["TWD_MM", "USD_MM", "GL_GOV", "GL_IG", "GL_HY", "EM_BOND", "GL_EQ", "US_EQ", "TW_EQ",
             "EM_SINGLE", "TECH", "GOLD", "MULTI"]
    return {
        "note": NOTE,
        "months": months,
        "series": {k: [round(r, 6) for r in simple[k]] for k in order},
        "fx": {"USDTWD": [round(r, 6) for r in simple["USDTWD"]]},
    }


def _fake_name(rng: random.Random, used: set[str]) -> str:
    while True:
        name = rng.choice(SURNAMES) + rng.choice(GIVEN)
        if name not in used:
            used.add(name)
            return name


def _rand_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def _random_clients(rng: random.Random, products: list[dict]) -> list[dict]:
    """W004～W010：年齡 28～75、三種屬性都有、KYC 都有效、至少一位有 loan 資金來源。"""
    used = {"王建民", "陳怡君", "林美華"}
    profiles = ["保守", "穩健", "積極"] + [rng.choice(["保守", "穩健", "積極"]) for _ in range(4)]
    rng.shuffle(profiles)
    loan_slot = rng.randrange(len(profiles))
    limits = POLICY["risk_limits"]
    shelf = [p for p in products if p["rr"] is not None and p["product_id"] != "WP-023"]
    clients = []
    for k, profile in enumerate(profiles):
        cid = f"W{k + 4:03d}"
        age = rng.randrange(28, 76)
        birth = date(AS_OF.year - age, rng.randrange(1, 12), rng.randrange(1, 29))
        assessed = AS_OF - timedelta(days=rng.randrange(15, 331))
        if age >= 60:
            goal_type = "retirement_income"
        else:
            goal_type = rng.choice(["education", "growth", "regular_saving"])
        years = rng.randrange(5, 21) if goal_type != "retirement_income" else rng.randrange(8, 21)
        monthly_expense = rng.randrange(5, 19) * 5000
        goal = {"type": goal_type, "target_amount": 0, "years": years, "current_amount": 0,
                "monthly_withdrawal": 0, "monthly_contribution": 0}
        if goal_type == "retirement_income":
            goal["monthly_withdrawal"] = rng.randrange(2, 9) * 5000
        elif goal_type == "education":
            goal["target_amount"] = rng.randrange(10, 41) * 100000
            goal["monthly_contribution"] = rng.randrange(1, 5) * 5000
        elif goal_type == "growth":
            goal["target_amount"] = rng.randrange(20, 101) * 100000
        else:
            goal["monthly_contribution"] = rng.randrange(1, 7) * 5000

        holdings = [("deposit", "demand", None, rng.randrange(10, 201) * 10000, None,
                     _rand_date(rng, date(2008, 1, 1), date(2020, 12, 31)).isoformat(), "salary")]
        if rng.random() < 0.5:
            maturity = _rand_date(rng, date(2026, 12, 1), date(2027, 11, 30))
            holdings.append(("deposit", "time", maturity.isoformat(), rng.randrange(30, 301) * 10000, None,
                             (maturity - timedelta(days=365)).isoformat(), "salary"))
        eligible = [p for p in shelf if p["rr"] <= limits[profile]]
        picks = rng.sample(eligible, rng.randrange(1, 5))
        for j, p in enumerate(picks):
            if k == loan_slot and j == 0:
                source = "loan"
            else:
                source = rng.choice(["salary", "salary", "salary", "time_deposit_matured",
                                     "insurance_surrender", "inheritance", "other"])
            holdings.append((p["product_id"], None, None, rng.randrange(10, 301) * 10000, None,
                             _rand_date(rng, date(2019, 1, 1), date(2026, 10, 31)).isoformat(), source))
        flags = ["loan_funded_investment"] if k == loan_slot else []
        if age >= POLICY["elderly_age"]:
            flags.insert(0, "elderly")
        clients.append({
            "customer_id": cid, "name": _fake_name(rng, used) + "（虛構）", "birth_date": birth.isoformat(),
            "kyc": {"risk_profile": profile, "assessed_on": assessed.isoformat(),
                    "previous_profile": None, "investment_experience_years": rng.randrange(0, 26),
                    "objective": OBJECTIVES[goal_type], "horizon_years": years,
                    "income_source": "退休金" if age >= 65 else rng.choice(["薪資", "薪資", "經營事業", "租金收入"])},
            "monthly_expense": monthly_expense,
            "goals": [goal],
            "last_meeting_note": rng.choice(MEETING_NOTES),
            "flags": flags,
            "holdings": holdings,
            # 成本／市值係數：存款 1；貨幣型 0.97～1.0；債券 0.9～1.1；其他 0.85～1.2（工程預設）
            "_cost_factors": [1.0 if h[0] == "deposit" else rng.uniform(*COST_FACTOR_RANGE.get(
                next(p["asset_class"] for p in shelf if p["product_id"] == h[0]), (0.85, 1.2))) for h in holdings],
        })
    return clients


def build_clients_and_holdings(rng: random.Random, products: list[dict]) -> tuple[list[dict], list[dict]]:
    by_id = {p["product_id"]: p for p in products}
    raw = [dict(c) for c in DEMO_CLIENTS] + _random_clients(rng, products)
    clients, holdings = [], []
    for c in raw:
        cid = c["customer_id"]
        cost_factors = c.get("_cost_factors")
        total = deposits = 0
        for j, (pid, dep_type, maturity, amount, cost, bought, source) in enumerate(c["holdings"]):
            if cost is None:  # 隨機客戶：成本＝市值 × 隨機係數，取到千元
                cost = int(round(amount * cost_factors[j] / 1000)) * 1000
            is_deposit = pid == "deposit"
            holdings.append({
                "holding_id": f"H{len(holdings) + 1:04d}",
                "customer_id": cid,
                "product_id": pid,
                "deposit_type": dep_type if is_deposit else None,
                "maturity_date": maturity if is_deposit else None,
                "amount_twd": amount,
                "cost_twd": cost,
                "purchase_date": bought,
                "funding_source": source,
                "currency": "TWD" if is_deposit else by_id[pid]["currency"],
            })
            total += amount
            if is_deposit:
                deposits += amount
        clients.append({
            "customer_id": cid,
            "name": c["name"],
            "birth_date": c["birth_date"],
            "kyc": kyc_block(c["kyc"]),
            "monthly_expense": c["monthly_expense"],
            "investable_assets": total,
            "emergency_fund_months": round(deposits / c["monthly_expense"], 1),
            "goals": c["goals"],
            "last_meeting_note": c["last_meeting_note"],
            "flags": c["flags"],
        })
    return clients, holdings


def build(seed: int) -> dict[str, object]:
    rng = random.Random(seed)
    products = build_products()
    clients, holdings = build_clients_and_holdings(rng, products)
    advisors = [dict(ADVISOR, client_ids=[c["customer_id"] for c in clients]), SUPERVISOR]
    as_of = AS_OF.isoformat()
    return {
        "advisors": {"note": NOTE, "items": advisors},
        "clients": {"note": NOTE, "as_of": as_of, "items": clients},
        "holdings": {"note": NOTE, "as_of": as_of, "items": holdings},
        "products": {"note": NOTE, "items": products},
        "market_monthly": build_market(seed),
        "policy": POLICY,
        "scenarios": SCENARIOS,
    }


def write(data: dict[str, object], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, obj in data.items():
        text = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        (out / f"{name}.json").write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "wealth")
    args = parser.parse_args()
    data = build(args.seed)
    write(data, args.out)
    counts = {k: len(v["items"]) for k, v in data.items() if isinstance(v, dict) and "items" in v}  # type: ignore[arg-type]
    print(f"已寫入 {args.out}：{counts}，市場 {len(data['market_monthly']['months'])} 個月")  # type: ignore[index]


if __name__ == "__main__":
    main()
