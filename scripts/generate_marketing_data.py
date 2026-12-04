#!/usr/bin/env python3
"""產生行銷假資料（F-131，README 16.3）。固定亂數種子，重跑結果完全一樣；只用 Python 標準函式庫。

用法：python scripts/generate_marketing_data.py [--seed 20261204] [--out data/marketing] [--wealth data/wealth]
輸出七個 JSON 檔：customers、segments、advisors、campaign_history、channels、policy_marketing、campaigns。
- 客戶 1,200 位：W001～W010 從 data/wealth/ 的 clients.json、holdings.json 換算（年齡、KYC、持有部位一致，
  T-HN-093）；其他 M0001～M1190 用固定種子隨機產生。
- 比例（工程預設）：opt_out 約 8%、marketing_consent=false 約 10%、KYC 過期約 6%、未做風險屬性評估約 5%，
  讓漏斗每一層都看得到剔除。
- 客群 SG01～SG12 是虛構分類（不是華南真實客群），依 segments.json 的條件「第一個符合」指派。
所有姓名都含「（虛構）」；資料是模擬的，不對應任何真實客戶或銀行。
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

DEFAULT_SEED = 20261204
AS_OF = date(2026, 11, 30)
NOTE = "虛構示範資料，模擬資料不代表真實客戶或市場"
N_CUSTOMERS = 1200
REPO = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# 比例與分布（工程預設）
# ---------------------------------------------------------------------------
P_OPT_OUT = 0.08
P_NO_CONSENT = 0.10
P_KYC_EXPIRED = 0.06            # 有做風險屬性評估的人裡面
P_NO_PROFILE = 0.05             # 沒做投資風險屬性評估（只有存款）
P_DORMANT = 0.07
P_TD = 0.80                     # 有定存
P_TD_SOON = 0.60                # 定存在未來 60 天內到期（年底定存潮）
CONTACTS_30D = [(0, 0.60), (1, 0.28), (2, 0.09), (3, 0.03)]
CONTACTS_31_90D = [(0, 0.45), (1, 0.35), (2, 0.15), (3, 0.05)]
AGE_BANDS = [((25, 34), 0.18), ((35, 44), 0.22), ((45, 54), 0.23), ((55, 64), 0.20), ((65, 82), 0.17)]
AUM_TIERS_WAN = [((10, 100), 0.30), ((100, 300), 0.32), ((300, 1000), 0.27), ((1000, 3000), 0.11)]   # 萬元
ADVISOR_WEIGHTS = [("A001", 0.13), ("A002", 0.29), ("A003", 0.17), ("A004", 0.15), ("A005", 0.14), ("A006", 0.12)]
CHANNEL_P = {"line": 0.65, "sms": 0.85, "edm": 0.55}
CLASSES = ("deposit", "cash", "bond", "equity", "multi_asset", "commodity", "structured")

SURNAMES = list("陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴周徐蘇葉莊呂江何蕭羅高")
GIVEN = ["志明", "淑芬", "雅婷", "家豪", "怡君", "俊宏", "美玲", "冠宇", "宜蓁", "承翰", "佩珊", "建宏", "欣怡", "宗翰",
         "雅琪", "明哲", "惠婷", "柏翰", "思妤", "國華", "麗華", "文雄", "秀英", "淑惠", "嘉玲", "信宏", "玉玲", "志偉",
         "婉婷", "彥廷", "芳瑜", "政達", "美惠", "俊傑", "詩涵", "子軒", "郁婷", "冠廷", "靜宜", "宏達", "瑞芬", "正雄",
         "雅雯", "家銘", "怡萱", "文彬", "淑貞", "建志", "琬婷", "明德", "秀蘭", "哲瑋", "筱涵", "耀文", "素珍", "偉倫",
         "佳蓉", "啟明", "雅惠", "博文"]

ADVISORS = [
    {"advisor_id": "A001", "name": "周理專", "branch": "示範分行（虛構）", "is_demo_user": True},
    {"advisor_id": "A002", "name": "吳理專", "branch": "示範東區分行（虛構）", "is_demo_user": False},
    {"advisor_id": "A003", "name": "孫理專", "branch": "示範西區分行（虛構）", "is_demo_user": False},
    {"advisor_id": "A004", "name": "馬理專", "branch": "示範南區分行（虛構）", "is_demo_user": False},
    {"advisor_id": "A005", "name": "朱理專", "branch": "示範北區分行（虛構）", "is_demo_user": False},
    {"advisor_id": "A006", "name": "胡理專", "branch": "示範中區分行（虛構）", "is_demo_user": False},
]

# 示範客群（虛構分類）：priority 小的先比對，第一個符合的就是客戶的客群；SG05 沒有條件＝其他都不符合時的歸屬。
SEGMENTS = [
    ("SG01", "小資族・穩健", "35 歲以下、資產 100 萬以下、不屬積極型", 8,
     [("age", "lt", 35), ("aum", "lt", 1_000_000), ("risk_profile", "ne", "積極")]),
    ("SG02", "小資族・積極", "35 歲以下、積極型", 9, [("age", "lt", 35), ("risk_profile", "eq", "積極")]),
    ("SG03", "青年置產族", "35 歲以下、資產 100 萬以上", 11, [("age", "lt", 35)]),
    ("SG04", "科技新貴・積極", "28～49 歲、積極型、資產 300 萬以上", 5,
     [("age", "between", [28, 49]), ("risk_profile", "eq", "積極"), ("aum", "gte", 3_000_000)]),
    ("SG05", "雙薪家庭・穩健", "其他客群都不符合的中壯年客戶", 99, []),
    ("SG06", "子女教育族", "35～54 歲、資產 300 萬以下", 10, [("age", "between", [35, 54]), ("aum", "lt", 3_000_000)]),
    ("SG07", "企業主・高資產", "資產 1,000 萬以上", 4, [("aum", "gte", 10_000_000)]),
    ("SG08", "存款族・保守", "保守型或未評估、現金比例 60% 以上", 7,
     [("risk_profile", "in", ["保守", "未評估"]), ("cash_ratio", "gte", 0.6)]),
    ("SG09", "退休準備族", "55～64 歲", 6, [("age", "between", [55, 64])]),
    ("SG10", "退休族・保守", "65 歲以上、保守型或未評估", 2, [("age", "gte", 65), ("risk_profile", "in", ["保守", "未評估"])]),
    ("SG11", "退休族・穩健", "65 歲以上、穩健或積極型", 3, [("age", "gte", 65)]),
    ("SG12", "沉睡客戶", "180 天以上沒有交易也沒有行銷接觸", 1, [("days_since_activity", "gte", 180)]),
]

CHANNELS = [
    {"channel": "advisor", "label": "理專電話／面談", "unit_cost": 150, "fixed_cost": 0, "mass": False,
     "note": "理專時間成本（工程預設）"},
    {"channel": "line", "label": "LINE 官方帳號", "unit_cost": 0.6, "fixed_cost": 3000, "mass": True,
     "note": "每則訊息費＋圖文製作（工程預設）"},
    {"channel": "sms", "label": "簡訊", "unit_cost": 1.2, "fixed_cost": 0, "mass": True, "note": "每則簡訊（工程預設）"},
    {"channel": "edm", "label": "EDM 電子郵件", "unit_cost": 0.15, "fixed_cost": 12000, "mass": True,
     "note": "每封寄送＋版型設計（工程預設）"},
]

# 通路基準回應率／轉換率（佔觸及；工程預設），客群再乘上固定倍率
BASE_RATES = {"advisor": (0.19, 0.045), "line": (0.07, 0.012), "sms": (0.035, 0.006), "edm": (0.02, 0.003)}
AVG_NEW_ASSETS = {"bond_fund": 600_000, "equity_fund": 450_000, "multi_asset_fund": 520_000, "money_market": 800_000,
                  "balanced_fund": 500_000, "none": 0}
HISTORY = [
    ("MKH-01", "年初定存轉配置", "2025-01", "bond_fund", "advisor", ["SG05", "SG08", "SG09", "SG10"]),
    ("MKH-02", "定期定額開戶禮", "2025-03", "equity_fund", "line", ["SG01", "SG02", "SG03", "SG04"]),
    ("MKH-03", "KYC 到期更新提醒", "2025-05", "none", "sms", ["SG01", "SG05", "SG06", "SG09", "SG10", "SG11"]),
    ("MKH-04", "多重資產收益說明會", "2025-07", "multi_asset_fund", "edm", ["SG05", "SG06", "SG09", "SG11"]),
    ("MKH-05", "美元資金停泊", "2025-09", "money_market", "line", ["SG05", "SG07", "SG08"]),
    ("MKH-06", "年底定存到期・債券配置", "2025-11", "bond_fund", "advisor", ["SG04", "SG06", "SG07", "SG12"]),
    ("MKH-07", "新春資產健診", "2026-03", "balanced_fund", "advisor", ["SG05", "SG09", "SG10", "SG11"]),
    ("MKH-08", "全球股票基金新上架", "2026-06", "equity_fund", "edm", ["SG02", "SG04", "SG07"]),
]

POLICY = {
    "note": "示範內規與工程預設（虛構銀行），數字之後要再討論",
    "version": "MK-2026.12-demo",
    "bank_name": "示範銀行",
    "bank_aliases": ["本行"],  # 第五份 F-345：文案寫「本行」也算有本行名稱（R-MK10）
    "max_contacts_30d": 2,
    "contact_window_days": 30,
    "max_leads_per_advisor": 40,
    "elderly_age_source": "data/wealth/policy.json 的 elderly_age（不另存一份）",
    "sms_max_chars": 70,
    "opt_out_text": {
        "line": "不想再收到行銷訊息，請點選單「拒收行銷訊息」",
        "sms": "拒收請回覆N",
        "edm": "如不想再收到本行行銷郵件，請點此取消訂閱",
    },
    "opt_out_keywords": ["拒收", "取消訂閱", "退訂", "拒絕行銷"],
    "min_history_samples": 100,
    "contact_due_days": 14,
    "opportunity_rules": {
        "OP-01": {"td_within_days": 60, "cash_ratio_gt": 0.4, "product_ids": ["WP-004"], "tag": "年底定存"},
        "OP-02": {"kyc_within_days": 30, "tag": "KYC 更新"},
        "OP-03": {"single_class_gt": 0.6, "classes": ["bond", "equity", "multi_asset", "commodity", "structured"],
                  "tag": "配置健診"},
        "OP-04": {"listed_within_days": 90, "tag": "新商品"},
        "OP-05": {"inactive_days": 180, "tag": "喚醒"},
    },
    "new_listings": [
        {"product_id": "WP-016", "listed_on": "2026-10-15"},
        {"product_id": "WP-012", "listed_on": "2026-05-01"},
    ],
    "enhanced_explanation": {"lockup_months_gte": 12, "maturity_months_gte": 12,
                             "early_redemption_penalty_gt": 0, "asset_classes": ["structured"]},
    "return_patterns": [r"\d+(\.\d+)?\s*[%％]", r"年化", r"報酬率", r"配息率", r"殖利率"],
    "age_buckets": [[0, 34, "35 歲以下"], [35, 44, "35～44"], [45, 54, "45～54"], [55, 64, "55～64"], [65, 200, "65 歲以上"]],
    "aum_buckets": [[0, 999_999, "100 萬以下"], [1_000_000, 2_999_999, "100～300 萬"],
                    [3_000_000, 9_999_999, "300～1,000 萬"], [10_000_000, 10**12, "1,000 萬以上"]],
}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def weighted(rng: random.Random, pairs):
    x = rng.random()
    acc = 0.0
    for value, w in pairs:
        acc += w
        if x < acc:
            return value
    return pairs[-1][0]


def age_on(birth: date, on: date) -> int:
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def load_items(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return raw["items"] if isinstance(raw, dict) else raw


def _match(facts: dict, field: str, op: str, value) -> bool:
    """跟 backend/app/marketing/segment.py 的比對規則相同（測試會對照）。"""
    v = facts.get(field)
    if v is None:
        return False
    if op == "eq":
        return v == value
    if op == "ne":
        return v != value
    if op == "lt":
        return v < value
    if op == "lte":
        return v <= value
    if op == "gt":
        return v > value
    if op == "gte":
        return v >= value
    if op == "between":
        return value[0] <= v <= value[1]
    if op == "in":
        return v in value
    if op == "not_in":
        return v not in value
    raise ValueError(op)


def assign_segment(facts: dict) -> str:
    for code, _name, _desc, _prio, conds in sorted(SEGMENTS, key=lambda s: s[3]):
        if all(_match(facts, f, o, v) for f, o, v in conds):
            return code
    return "SG05"


def summary_from_amounts(amounts: dict[str, int], aum: int) -> dict[str, float]:
    return {k: round(amounts.get(k, 0) / aum, 4) for k in CLASSES}


def days_since_activity(last_txn: str, contacts: list[dict]) -> int:
    latest = max([date.fromisoformat(last_txn)] + [date.fromisoformat(c["date"]) for c in contacts])
    return (AS_OF - latest).days


def finish(c: dict) -> dict:
    """補上客群（依條件指派）。"""
    facts = {"age": c["age"], "aum": c["aum"], "cash_ratio": c["cash_ratio"],
             "risk_profile": c["risk_profile"] or "未評估",
             "days_since_activity": days_since_activity(c["last_txn_date"], c["last_contacts"])}
    c["segment"] = assign_segment(facts)
    return c


# ---------------------------------------------------------------------------
# W001～W010：從財管資料換算
# ---------------------------------------------------------------------------
def wealth_customers(wealth_dir: Path) -> list[dict]:
    clients = load_items(wealth_dir / "clients.json")
    holdings = load_items(wealth_dir / "holdings.json")
    products = {p["product_id"]: p for p in load_items(wealth_dir / "products.json")}
    out = []
    for c in clients:
        cid = c["customer_id"]
        hs = [h for h in holdings if h["customer_id"] == cid]
        amounts: dict[str, int] = {}
        tds, held = [], []
        for h in hs:
            if h["product_id"] == "deposit":
                cls = "deposit"
                if h.get("deposit_type") == "time" and h.get("maturity_date"):
                    tds.append({"date": h["maturity_date"], "month": h["maturity_date"][:7], "amount": h["amount_twd"]})
            else:
                cls = products[h["product_id"]]["asset_class"]
                cls = "deposit" if cls == "deposit" else cls
                held.append(h["product_id"])
            amounts[cls] = amounts.get(cls, 0) + h["amount_twd"]
        aum = sum(h["amount_twd"] for h in hs)
        kyc = c["kyc"]
        out.append(finish({
            "customer_id": cid, "name": c["name"], "birth_date": c["birth_date"],
            "age": age_on(date.fromisoformat(c["birth_date"]), AS_OF),
            "advisor_id": "A001", "aum": aum,
            "cash_ratio": round((amounts.get("deposit", 0) + amounts.get("cash", 0)) / aum, 4),
            "td_maturities": sorted(tds, key=lambda t: t["date"]),
            "risk_profile": kyc["risk_profile"], "kyc_expiry": kyc.get("expires_on"),
            "holdings_summary": summary_from_amounts(amounts, aum), "held_products": sorted(set(held)),
            "marketing_consent": True, "opt_out": False,
            "channels": ["advisor", "line", "sms", "edm"],
            "last_contacts": [], "last_txn_date": "2026-11-12", "source": "wealth",
        }))
    return out


# ---------------------------------------------------------------------------
# M0001～：隨機客戶
# ---------------------------------------------------------------------------
def random_customer(rng: random.Random, k: int, shelf: list[dict], risk_limits: dict, used: set[str]) -> dict:
    cid = f"M{k:04d}"
    while True:
        name = rng.choice(SURNAMES) + rng.choice(GIVEN)
        if name not in used:
            used.add(name)
            break
    lo, hi = weighted(rng, AGE_BANDS)
    age = rng.randint(lo, hi)
    birth = date(AS_OF.year - age, rng.randint(1, 11), rng.randint(1, 28))
    # 風險屬性
    if rng.random() < P_NO_PROFILE:
        profile = None
    elif age >= 65:
        profile = weighted(rng, [("保守", 0.55), ("穩健", 0.38), ("積極", 0.07)])
    elif age < 35:
        profile = weighted(rng, [("保守", 0.20), ("穩健", 0.40), ("積極", 0.40)])
    else:
        profile = weighted(rng, [("保守", 0.32), ("穩健", 0.45), ("積極", 0.23)])
    if profile is None:
        kyc_expiry = None
    elif rng.random() < P_KYC_EXPIRED:
        kyc_expiry = (AS_OF - timedelta(days=rng.randint(1, 150))).isoformat()
    else:
        kyc_expiry = (AS_OF + timedelta(days=rng.randint(1, 364))).isoformat()
    # 資產（萬元）
    tlo, thi = weighted(rng, AUM_TIERS_WAN if age >= 35 else [((10, 100), 0.6), ((100, 300), 0.3), ((300, 1000), 0.1)])
    aum_wan = rng.randint(tlo, thi)
    has_td = rng.random() < (P_TD if age >= 35 else 0.5)
    cash_ratio = rng.uniform(0.35, 0.95) if has_td else rng.uniform(0.05, 0.6)
    if profile is None:
        cash_ratio = 1.0
    cash_wan = max(1, round(aum_wan * cash_ratio))
    mm_wan = round(cash_wan * rng.uniform(0.0, 0.3)) if profile is not None and rng.random() < 0.3 else 0
    dep_wan = cash_wan - mm_wan
    amounts = {"deposit": dep_wan * 10000, "cash": mm_wan * 10000}
    held = []
    if mm_wan:
        held.append(rng.choice([p["product_id"] for p in shelf if p["asset_class"] == "cash"]))
    invest_wan = aum_wan - cash_wan
    if invest_wan > 0 and profile is not None:
        eligible = [p for p in shelf if p["asset_class"] != "cash" and p["rr"] <= risk_limits[profile]]
        picks = rng.sample(eligible, min(len(eligible), rng.randint(1, 3)))
        weights = [rng.random() + 0.2 for _ in picks]
        left = invest_wan
        for j, (p, w) in enumerate(zip(picks, weights)):
            part = left if j == len(picks) - 1 else round(invest_wan * w / sum(weights))
            part = min(part, left)
            left -= part
            if part > 0:
                amounts[p["asset_class"]] = amounts.get(p["asset_class"], 0) + part * 10000
                held.append(p["product_id"])
    elif invest_wan > 0:
        amounts["deposit"] += invest_wan * 10000
    aum = sum(amounts.values())
    # 定存（金額不超過存款的 90%）
    tds = []
    if has_td and amounts["deposit"] >= 100000:
        n = 1 if rng.random() < 0.75 else 2
        budget = int(amounts["deposit"] * 0.9)
        for j in range(n):
            if rng.random() < P_TD_SOON:
                d = AS_OF + timedelta(days=rng.randint(1, 60))
            else:
                d = AS_OF + timedelta(days=rng.randint(61, 365))
            amt = max(10000, round(budget / n * rng.uniform(0.5, 1.0) / 10000) * 10000)
            tds.append({"date": d.isoformat(), "month": d.strftime("%Y-%m"), "amount": amt})
    # 行銷接觸（近 90 天）與交易
    dormant = rng.random() < P_DORMANT
    contacts = []
    if not dormant:
        for _ in range(weighted(rng, CONTACTS_30D)):
            contacts.append(AS_OF - timedelta(days=rng.randint(0, 29)))
        for _ in range(weighted(rng, CONTACTS_31_90D)):
            contacts.append(AS_OF - timedelta(days=rng.randint(30, 89)))
    contact_rows = []
    for d in sorted(contacts, reverse=True):
        ch = rng.choice(["advisor", "line", "sms", "edm"])
        camp = "MK-002" if d >= date(2026, 11, 2) else ("MK-003" if d >= date(2026, 9, 15) else "MKH-08")
        contact_rows.append({"date": d.isoformat(), "channel": ch, "campaign_id": camp})
    last_txn = AS_OF - timedelta(days=rng.randint(181, 700) if dormant else rng.randint(0, 120))
    channels = ["advisor"] + [ch for ch in ("line", "sms", "edm") if rng.random() < CHANNEL_P[ch]]
    return finish({
        "customer_id": cid, "name": name + "（虛構）", "birth_date": birth.isoformat(), "age": age,
        "advisor_id": weighted(rng, ADVISOR_WEIGHTS), "aum": aum,
        "cash_ratio": round((amounts["deposit"] + amounts["cash"]) / aum, 4),
        "td_maturities": sorted(tds, key=lambda t: t["date"]),
        "risk_profile": profile, "kyc_expiry": kyc_expiry,
        "holdings_summary": summary_from_amounts(amounts, aum), "held_products": sorted(set(held)),
        "marketing_consent": rng.random() >= P_NO_CONSENT, "opt_out": rng.random() < P_OPT_OUT,
        "channels": channels, "last_contacts": contact_rows, "last_txn_date": last_txn.isoformat(),
        "source": "generated",
    })


# ---------------------------------------------------------------------------
# 其他檔案
# ---------------------------------------------------------------------------
def build_history(rng: random.Random) -> list[dict]:
    seg_mult = {code: round(rng.uniform(0.7, 1.3), 2) for code, *_ in SEGMENTS}
    unit = {c["channel"]: c for c in CHANNELS}
    out = []
    for hid, theme, month, ptype, ch, segs in HISTORY:
        results = []
        for s in segs:
            reached = rng.randint(60, 360)
            r, cv = BASE_RATES[ch]
            responded = round(reached * min(0.9, r * seg_mult[s] * rng.uniform(0.85, 1.15)))
            converted = min(responded, round(reached * cv * seg_mult[s] * rng.uniform(0.8, 1.2)))
            avg = AVG_NEW_ASSETS[ptype]
            new_assets = round(converted * avg * rng.uniform(0.8, 1.2) / 10000) * 10000
            results.append({"segment": s, "reached": reached, "responded": responded, "converted": converted,
                            "new_assets": new_assets})
        reached = sum(x["reached"] for x in results)
        out.append({
            "history_id": hid, "theme": theme, "month": month, "product_type": ptype, "channel": ch,
            "segments": segs, "reached": reached,
            "responded": sum(x["responded"] for x in results), "converted": sum(x["converted"] for x in results),
            "new_assets": sum(x["new_assets"] for x in results),
            "cost": round(reached * unit[ch]["unit_cost"] + unit[ch]["fixed_cost"]),
            "results": results,
        })
    return out


def build_campaigns() -> list[dict]:
    return [
        {"campaign_id": "MK-001", "title": "年底定存到期・穩健配置", "tag": "年底定存", "purpose": "reallocate",
         "product_ids": ["WP-004"], "budget": 180000, "period_start": "2026-12-07", "period_end": "2027-01-31",
         "channels": ["advisor", "line", "sms", "edm"], "status": "planning", "owner": "MK01",
         "created_at": "2026-12-01T09:00:00+08:00", "opportunity_id": "OP-01",
         "segment": {"conditions": [], "count": 0},
         "compliance": {"status": "none", "case_id": None},
         "approval": {"status": "none", "by": "", "at": "", "comment": ""}, "dispatch": {}},
        {"campaign_id": "MK-002", "title": "KYC 到期更新邀約（11 月）", "tag": "KYC 更新", "purpose": "kyc_update",
         "product_ids": [], "budget": 30000, "period_start": "2026-11-02", "period_end": "2026-12-15",
         "channels": ["advisor", "sms"], "status": "dispatched", "owner": "MK01",
         "created_at": "2026-10-28T10:00:00+08:00", "opportunity_id": "OP-02",
         "segment": {"conditions": [{"field": "kyc_days_left", "op": "between", "value": [0, 45],
                                     "label": "KYC 0～45 天內到期"}], "count": 128},
         "compliance": {"status": "approve", "case_id": "CP-002"},
         "approval": {"status": "approved", "by": "MK02", "at": "2026-10-30T15:00:00+08:00", "comment": ""},
         "dispatch": {"at": "2026-11-02T09:00:00+08:00", "by": "MK02",
                      "by_advisor": {"A001": 17, "A002": 31, "A003": 21, "A004": 18, "A005": 16, "A006": 12},
                      "queued": 0, "task_count": 115,
                      "progress": {"todo": 41, "contacted": 52, "interested": 14, "not_needed": 8}}},
        {"campaign_id": "MK-003", "title": "新春資產健診（試辦）", "tag": "資產健診", "purpose": "checkup",
         "product_ids": [], "budget": 60000, "period_start": "2026-09-15", "period_end": "2026-10-31",
         "channels": ["advisor", "edm"], "status": "closed", "owner": "MK01",
         "created_at": "2026-09-08T10:00:00+08:00", "opportunity_id": "OP-03",
         "segment": {"conditions": [{"field": "max_class_ratio", "op": "gt", "value": 0.6,
                                     "label": "單一資產類別 > 60%"}], "count": 210},
         "compliance": {"status": "conditional", "case_id": "CP-001"},
         "approval": {"status": "approved", "by": "MK02", "at": "2026-09-12T11:00:00+08:00", "comment": ""},
         "dispatch": {"at": "2026-09-15T09:00:00+08:00", "by": "MK02",
                      "by_advisor": {"A001": 24, "A002": 40, "A003": 30, "A004": 26, "A005": 22, "A006": 19},
                      "queued": 12, "task_count": 161,
                      "progress": {"todo": 0, "contacted": 98, "interested": 37, "not_needed": 26}}},
    ]


def build(seed: int, wealth_dir: Path) -> dict[str, object]:
    rng = random.Random(seed)
    products = load_items(wealth_dir / "products.json")
    wpolicy = json.loads((wealth_dir / "policy.json").read_text(encoding="utf-8"))
    shelf = [p for p in products if p.get("rr") is not None and p["asset_class"] != "deposit"]
    customers = wealth_customers(wealth_dir)
    used = {c["name"].replace("（虛構）", "") for c in customers}
    for k in range(1, N_CUSTOMERS - len(customers) + 1):
        customers.append(random_customer(rng, k, shelf, wpolicy["risk_limits"], used))
    history = build_history(random.Random(seed + 1))
    segments = [{"segment_id": code, "name": name, "description": desc, "priority": prio,
                 "conditions": [{"field": f, "op": o, "value": v} for f, o, v in conds]}
                for code, name, desc, prio, conds in SEGMENTS]
    as_of = AS_OF.isoformat()
    return {
        "customers": {"note": NOTE, "as_of": as_of, "items": customers},
        "segments": {"note": NOTE + "；客群是虛構分類，不是華南銀行的真實客群", "items": segments},
        "advisors": {"note": NOTE, "items": ADVISORS},
        "campaign_history": {"note": NOTE, "items": history},
        "channels": {"note": NOTE + "；單位成本是工程預設", "items": CHANNELS},
        "policy_marketing": {**POLICY, "note": POLICY["note"] + "；" + NOTE},
        "campaigns": {"note": NOTE, "as_of": as_of, "items": build_campaigns()},
    }


def write(data: dict[str, object], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, obj in data.items():
        text = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        (out / f"{name}.json").write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=REPO / "data" / "marketing")
    parser.add_argument("--wealth", type=Path, default=REPO / "data" / "wealth")
    args = parser.parse_args()
    data = build(args.seed, args.wealth)
    write(data, args.out)
    counts = {k: len(v["items"]) for k, v in data.items() if isinstance(v, dict) and "items" in v}  # type: ignore[arg-type]
    print(f"已寫入 {args.out}：{counts}")


if __name__ == "__main__":
    main()
