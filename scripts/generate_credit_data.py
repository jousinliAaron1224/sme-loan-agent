#!/usr/bin/env python3
"""產生授信假資料（F-51）。固定亂數種子，重跑結果完全一樣；只用 Python 標準函式庫。

用法：python scripts/generate_credit_data.py [--seed 20261204] [--out data/credit]
輸出（規格見 docs/plan-credit-memo.md 第 3 節）：
  cases / borrowers / financials_3y / vat_401 / account_monthly / jcic_mock / external_mock /
  collateral / policy_credit 九個 JSON 檔。
- 借戶是既有企業客戶 B001～B010；名稱、負責人、產業、員工數沿用 data/seed/customers.json。
- financials_3y 的 2024、2025 營收與淨利「等於」data/seed/financials.json；資產負債表保證平衡。
- account_monthly 的 2026-06～11 從 data/seed/transactions.json 算出來（不另外亂數）；
  更早的月份從 2026-05 月底餘額往回推，所以每個月「上月餘額＋入帳－出帳＝本月餘額」都成立。
- 三件腳本化案件（CR-001 B010、CR-002 B006、CR-003 B002）照計畫 3.11 的設計值調整；
  CR-001 的他行短期借款由下面的 calibrate_b010_other_short() 反推，讓週轉金建議上限落在約 3,200,000。
所有名稱都含「（虛構）」；身分證字號一律 FAKE-ID- 開頭。下面的參數全部是**工程預設**。
"""
from __future__ import annotations

import argparse
import calendar
import json
import random
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SEED_DIR = REPO / "data" / "seed"
DEFAULT_SEED = 20261204
AS_OF = "2026-11-30"
NOTE = "虛構示範資料，模擬資料"
BORROWERS = [f"B{i:03d}" for i in range(1, 11)]
YEARS = (2023, 2024, 2025)
TXN_MONTHS = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]

# 產業對照（seed 的 industry 文字 → 授信用代碼），KB-IND-01～05 對應現有企業客戶
INDUSTRY = {
    "B001": ("food_mfg", "食品製造", "KB-IND-05", "manufacturing"),
    "B002": ("food_service", "餐飲", "KB-IND-03", "other"),
    "B003": ("metal_mfg", "金屬製品製造", None, "manufacturing"),
    "B004": ("design", "文創設計", None, "other"),
    "B005": ("logistics", "物流運輸", "KB-IND-04", "other"),
    "B006": ("agri_wholesale", "農產品批發", "KB-IND-02", "other"),
    "B007": ("medical", "醫療服務", None, "other"),
    "B008": ("renovation", "室內裝修", None, "other"),
    "B009": ("hospitality", "旅宿業", None, "other"),
    "B010": ("furniture", "家具製造", "KB-IND-01", "manufacturing"),
}
INDUSTRY_OUTLOOK = {  # 示範展望分（0～100，工程預設）
    "furniture": ("家具製造", 55), "agri_wholesale": ("農產品批發", 65), "food_service": ("餐飲", 60),
    "logistics": ("物流運輸", 70), "food_mfg": ("食品製造", 68), "metal_mfg": ("金屬製品製造", 58),
    "design": ("文創設計", 50), "medical": ("醫療服務", 75), "renovation": ("室內裝修", 52),
    "hospitality": ("旅宿業", 62),
}
# 營運週期天數基準（DSO, DIO, DPO），工程預設；服務業存貨天數低
CYCLE_BASE = {
    "food_mfg": (45, 40, 40), "food_service": (10, 12, 30), "metal_mfg": (65, 70, 50), "design": (60, 8, 30),
    "logistics": (55, 3, 35), "agri_wholesale": (40, 35, 30), "medical": (35, 10, 30), "renovation": (70, 20, 45),
    "hospitality": (12, 6, 30), "furniture": (50, 55, 55),
}

DOCUMENTS = [
    ("D01", "授信申請書", "always"),
    ("D02", "公司登記資料", "always"),
    ("D03", "負責人身分證明", "always"),
    ("D04", "最近三年財務報表", "always"),
    ("D05", "最近兩期 401 營業稅申報書", "always"),
    ("D06", "擔保品權狀與估價報告（擔保授信）", "secured"),
    ("D07", "同一關係人資料表", "always"),
    ("D08", "會計師查核報告（總授信 ≥ 3,000 萬）", "audited_threshold"),
    ("D09", "信保送保申請書（申請信保）", "sme_guarantee"),
    ("D10", "保證人資料（有保證人）", "guarantor"),
]
ALWAYS_DOCS = [c for c, _, w in DOCUMENTS if w == "always"]

# CR-001 設計值（計畫 3.11）
B010_VAT_2024 = 53_000_000
B010_VAT_2025 = 53_800_000          # 財報 61,339,290 比 401 多約 14%（X-01 high）
B010_INFLOW_DROP = -0.12            # 本行入帳 2025 比 2024 約 −12%（X-02 high）
B010_TARGET_WC_CAP = 3_200_000      # 週轉金建議上限約 320 萬
SAFE_CASH_MONTHS = 1                # 安全現金＝1 個月營業支出（銷貨成本＋營業費用）
GROWTH_CAP = 0.15


def load_seed(name: str):
    return json.loads((SEED_DIR / f"{name}.json").read_text(encoding="utf-8"))


def month_list(start: str, end: str) -> list[str]:
    y, m = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    out = []
    while (y, m) <= (ey, em):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def fake_id(rng: random.Random) -> str:
    return "FAKE-ID-" + rng.choice("ABCDEFGHJKLMNPQRSTUVXYWZIO") + "".join(rng.choice("0123456789") for _ in range(7))


# ---------------------------------------------------------------------------
# 借戶
# ---------------------------------------------------------------------------
def build_borrowers(rng: random.Random, customers: dict[str, dict], fin_seed: dict) -> list[dict]:
    out = []
    surnames = ["林", "陳", "張", "黃", "周", "蔡", "許", "曾"]
    for cid in BORROWERS:
        c = customers[cid]
        code, label, doc, category = INDUSTRY[cid]
        capital = {"B010": 10_000_000, "B006": 12_000_000, "B002": 15_000_000}.get(
            cid, rng.randrange(5, 31) * 1_000_000)
        owner = c["owner_name"]
        owner_pct = rng.choice([60, 70, 80, 100]) if cid not in ("B010", "B006") else (80 if cid == "B010" else 70)
        shareholders = [{"name": owner, "pct": owner_pct}]
        if owner_pct < 100:
            shareholders.append({"name": f"{rng.choice(surnames)}姓股東（虛構）", "pct": 100 - owner_pct})
        related_companies = []
        if cid in ("B001", "B005", "B009", "B010") or rng.random() < 0.2:
            related_companies.append({
                "name": f"{owner[0]}氏投資有限公司（虛構）", "tax_id": f"FAKE-TAX-R{cid[1:]}",
                "relation": "負責人相同", "credit_balance": rng.randrange(0, 31) * 100_000,
            })
        same_related = [{"name": f"{owner[0]}○○（虛構）", "relation": "配偶",
                         "credit_balance": rng.randrange(0, 21) * 50_000}]
        interested = None
        if cid == "B006":
            interested = {"relation": "負責人為本行某分行職員之二親等血親（虛構）",
                          "note": "依 KB-CR-05 判定為本行利害關係人；只能承作擔保授信，條件不得優於同類授信對象"}
        prev_rev = next(f["revenue"] for f in fin_seed[cid] if f["year"] == 2025)
        if category == "manufacturing":
            is_sme = capital <= 80_000_000 or c["employees"] < 200
        else:
            is_sme = prev_rev <= 100_000_000 or c["employees"] < 100
        history = {
            "B010": "2021 年由負責人創立，自有工坊製作實木家具並經營門市與網路通路（虛構）",
            "B006": "2021 年成立，向契作農戶收購有機蔬果，批發給超市與餐廳（虛構）",
            "B002": "2018 年成立，經營自家烘豆與連鎖咖啡門市（虛構）",
        }.get(cid, f"{c['founded_year']} 年成立，主要經營{c['industry']}（虛構）")
        out.append({
            "customer_id": cid, "name": c["name"], "tax_id": c["tax_id"], "history": history,
            "founded_year": c["founded_year"], "capital": capital, "employees": c["employees"],
            "industry_code": code, "industry_label": label, "industry_doc": doc, "sme_category": category,
            "responsible_person": {"name": owner, "id_no": fake_id(rng),
                                   "title": "董事長" if "股份" in c["name"] else "負責人"},
            "shareholders": shareholders, "related_companies": related_companies,
            "same_related_parties": same_related, "bank_interested_party": interested, "is_sme": is_sme,
        })
    return out


# ---------------------------------------------------------------------------
# 財報（三年）
# ---------------------------------------------------------------------------
def build_financials(rng: random.Random, fin_seed: dict, borrowers: dict, bank_loans: dict,
                     other_short: dict) -> list[dict]:
    out = []
    for cid in BORROWERS:
        seed = {f["year"]: f for f in fin_seed[cid]}
        code = borrowers[cid]["industry_code"]
        dso0, dio0, dpo0 = CYCLE_BASE[code]
        g23 = rng.uniform(0.02, 0.10)
        rev = {2024: seed[2024]["revenue"], 2025: seed[2025]["revenue"]}
        rev[2023] = int(round(rev[2024] / (1 + g23)))
        ni = {2024: seed[2024]["net_income"], 2025: seed[2025]["net_income"]}
        ni[2023] = int(round(rev[2023] * (ni[2024] / rev[2024]) * rng.uniform(0.9, 1.05)))
        cogs = {2024: seed[2024]["cost_of_goods"], 2025: seed[2025]["cost_of_goods"]}
        if cid == "B006":  # 讓毛利率變化 < 8 個百分點（CR-002 沒有疑點）
            cogs[2024] = int(round(rev[2024] * 0.56))
        cogs[2023] = int(round(rev[2023] * (cogs[2024] / rev[2024]) * rng.uniform(0.98, 1.02)))
        cash = {2024: seed[2024]["cash"], 2025: seed[2025]["cash"]}
        cash[2023] = int(round(cash[2024] * rng.uniform(0.8, 1.2)))
        if cid == "B010":
            dso = {2023: 48, 2024: 50, 2025: 85}     # X-04：DSO +35 天、應收成長遠高於營收
            dio = {2023: 54, 2024: 55, 2025: 58}
            dpo = {2023: 55, 2024: 55, 2025: 58}
        elif cid == "B006":
            dso = {2023: 39, 2024: 40, 2025: 41}
            dio = {2023: 34, 2024: 35, 2025: 35}
            dpo = {2023: 30, 2024: 30, 2025: 30}
        else:
            dso = {y: dso0 + rng.randint(-5, 5) for y in YEARS}
            dio = {y: max(1, dio0 + rng.randint(-5, 5)) for y in YEARS}
            dpo = {y: dpo0 + rng.randint(-5, 5) for y in YEARS}
        source = {"B001": "audited", "B005": "audited"}.get(cid, "tax_return")
        bank_short = bank_loans.get(cid, 0)
        for y in YEARS:
            short_debt = (bank_short if y == 2025 else int(bank_short * 1.2)) + (other_short.get(cid, 0) if y == 2025
                                                                                 else int(other_short.get(cid, 0) * 0.9))
            ltd = int(round(rev[y] * rng.uniform(0.03, 0.10) / 10_000) * 10_000)
            interest = int(round((short_debt + ltd) * rng.uniform(0.025, 0.035)))
            dep = int(round(rev[y] * rng.uniform(0.01, 0.025)))
            opex = rev[y] - cogs[y] - dep - interest - ni[y]
            receivables = int(round(rev[y] * dso[y] / 365))
            inventory = int(round(cogs[y] * dio[y] / 365))
            other_ca = int(round(rev[y] * rng.uniform(0.01, 0.03)))
            payables = int(round(cogs[y] * dpo[y] / 365))
            other_cl = int(round(rev[y] * rng.uniform(0.02, 0.04)))
            ca = cash[y] + receivables + inventory + other_ca
            cl = payables + short_debt + other_cl
            ta = seed[y]["total_assets"] if y in seed else int(round(seed[2024]["total_assets"] / (1 + g23)))
            fixed = ta - ca
            if fixed < 0.15 * ta:
                fixed = int(round(ca * 0.3))
            ta = ca + fixed
            tl_target = seed[y]["total_liabilities"] if y in seed else int(round(seed[2024]["total_liabilities"] * 0.95))
            ltd = max(ltd, tl_target - cl) if tl_target - cl < ta * 0.6 else ltd
            equity = ta - cl - ltd
            if equity <= ta * 0.1:  # 淨值太低就把長期借款調低
                ltd = max(0, ta - cl - int(ta * 0.3))
                equity = ta - cl - ltd
            out.append({
                "customer_id": cid, "year": y, "source": source if y < 2025 or source == "audited" else "tax_return",
                "revenue": rev[y], "cogs": cogs[y], "opex": opex, "depreciation": dep, "interest_expense": interest,
                "net_income": ni[y], "cash": cash[y], "receivables": receivables, "inventory": inventory,
                "other_current_assets": other_ca, "fixed_assets": fixed, "total_assets": ta, "payables": payables,
                "short_term_debt": short_debt, "other_current_liabilities": other_cl, "long_term_debt": ltd,
                "equity": equity,
            })
    return out


def wc_cap_for(fy: dict, vat_latest: int, vat_prev: int, short_debt_total: int) -> float:
    """跟 backend/app/credit/need.py 同一套公式（有 X-01／X-02 時用 401 推估營收），只給產生器反推用。"""
    growth = min(vat_latest / vat_prev - 1, GROWTH_CAP)
    forecast = vat_latest * (1 + growth)
    dso = fy["receivables"] / fy["revenue"] * 365
    dio = fy["inventory"] / fy["cogs"] * 365
    dpo = fy["payables"] / fy["cogs"] * 365
    need = forecast / 365 * max(0.0, dso + dio - dpo)
    safe = (fy["cogs"] + fy["opex"]) / 12 * SAFE_CASH_MONTHS
    excess = max(0.0, fy["cash"] - safe)
    return need - short_debt_total - excess


def calibrate_b010_other_short(fin: list[dict]) -> int:
    fy = next(f for f in fin if f["customer_id"] == "B010" and f["year"] == 2025)
    room = wc_cap_for(fy, B010_VAT_2025, B010_VAT_2024, 0)
    return int(round((room - B010_TARGET_WC_CAP) / 10_000) * 10_000)


# ---------------------------------------------------------------------------
# 401 營業稅（每兩個月）
# ---------------------------------------------------------------------------
def build_vat(rng: random.Random, fin: list[dict]) -> list[dict]:
    out = []
    by = {(f["customer_id"], f["year"]): f for f in fin}
    for cid in BORROWERS:
        annual = {}
        for y in (2024, 2025):
            f = by[(cid, y)]
            if cid == "B010":
                annual[y] = B010_VAT_2024 if y == 2024 else B010_VAT_2025
            else:
                annual[y] = int(round(f["revenue"] * rng.uniform(0.975, 1.02)))
        g = annual[2025] / annual[2024] - 1
        annual[2026] = int(round(annual[2025] * (1 + max(-0.05, min(g, 0.12)))))
        for y in (2024, 2025, 2026):
            f = by[(cid, min(y, 2025))]
            cost_ratio = f["cogs"] / f["revenue"]
            weights = [1 + rng.uniform(-0.1, 0.1) for _ in range(6)]
            total_w = sum(weights)
            sales = [int(round(annual[y] * w / total_w)) for w in weights]
            sales[-1] += annual[y] - sum(sales)  # 年度合計剛好等於設計值
            periods = 5 if y == 2026 else 6      # 2026 只到 09/10 期
            for b in range(periods):
                m1 = b * 2 + 1
                out.append({
                    "customer_id": cid, "year": y, "bimonth": b + 1, "period": f"{y}-{m1:02d}/{m1 + 1:02d}",
                    "sales": sales[b], "purchases": int(round(sales[b] * cost_ratio * rng.uniform(0.92, 1.05))),
                })
    return out


# ---------------------------------------------------------------------------
# 本行帳戶每月（2026-06～11 從交易算）
# ---------------------------------------------------------------------------
def txn_months(accounts: list[dict], txns: list[dict]) -> tuple[dict, dict]:
    """回 (每月 {inflow, outflow, end_balance, avg_daily_balance}, 期初餘額)；只算企業客戶的帳戶。"""
    acc_cid = {a["account_id"]: a["customer_id"] for a in accounts if a["customer_id"] in BORROWERS}
    per_cid: dict[str, list[dict]] = {}
    for t in txns:
        cid = acc_cid.get(t["account_id"])
        if cid:
            per_cid.setdefault(cid, []).append(t)
    result: dict[tuple[str, str], dict] = {}
    opening: dict[str, int] = {}
    for cid, ts in per_cid.items():
        bal = ts[0]["balance_after"] - ts[0]["amount"]
        opening[cid] = bal
        by_day: dict[str, int] = {}
        for t in ts:
            by_day[t["date"]] = t["balance_after"]
        for ym in TXN_MONTHS:
            y, m = map(int, ym.split("-"))
            inflow = sum(t["amount"] for t in ts if t["date"].startswith(ym) and t["amount"] > 0)
            outflow = -sum(t["amount"] for t in ts if t["date"].startswith(ym) and t["amount"] < 0)
            days = calendar.monthrange(y, m)[1]
            daily = []
            for d in range(1, days + 1):
                key = f"{ym}-{d:02d}"
                if key in by_day:
                    bal = by_day[key]
                daily.append(bal)
            result[(cid, ym)] = {"inflow": inflow, "outflow": outflow, "end_balance": bal,
                                 "avg_daily_balance": int(round(sum(daily) / days))}
    return result, opening


def build_monthly(rng: random.Random, fin: list[dict], accounts: list[dict], txns: list[dict]) -> list[dict]:
    real, opening = txn_months(accounts, txns)
    rev = {(f["customer_id"], f["year"]): f["revenue"] for f in fin}
    out = []
    gen_months = month_list("2024-01", "2026-05")
    for cid in BORROWERS:
        h2_avg = sum(real[(cid, ym)]["inflow"] for ym in TXN_MONTHS) / len(TXN_MONTHS)
        if cid == "B010":
            inflow_2024 = rev[(cid, 2024)] * 1.0
            inflow_2025 = inflow_2024 * (1 + B010_INFLOW_DROP)
        else:
            k = rng.uniform(0.80, 0.95)
            inflow_2024 = rev[(cid, 2024)] * k
            inflow_2025 = inflow_2024 * (rev[(cid, 2025)] / rev[(cid, 2024)]) * (1 + rng.uniform(-0.03, 0.03))
        inflows: dict[str, int] = {}
        for y, annual in ((2024, inflow_2024), (2025, inflow_2025)):
            w = [1 + rng.uniform(-0.12, 0.12) for _ in range(12)]
            vals = [int(round(annual * x / sum(w))) for x in w]
            vals[-1] += int(round(annual)) - sum(vals)
            for m in range(12):
                inflows[f"{y}-{m + 1:02d}"] = vals[m]
        base26 = (inflow_2025 / 12 + h2_avg) / 2
        for m in range(1, 6):
            inflows[f"2026-{m:02d}"] = int(round(base26 * (1 + rng.uniform(-0.08, 0.08))))
        # 月底餘額從 2026-05（＝6 月第一筆交易前的餘額）往回推
        end_bal: dict[str, int] = {"2026-05": opening[cid]}
        prev_months = ["2023-12"] + gen_months[:-1]
        floor = max(200_000, int(opening[cid] * 0.3))
        for ym, prev in zip(reversed(gen_months), reversed(prev_months)):
            end_bal[prev] = max(floor, int(round(end_bal[ym] * (1 + rng.uniform(-0.06, 0.06)))))
        for ym, prev in zip(gen_months, prev_months):
            outflow = end_bal[prev] + inflows[ym] - end_bal[ym]
            if outflow < 0:  # 理論上不會發生（入帳遠大於餘額變化）；保險起見把入帳補足
                inflows[ym] -= outflow
                outflow = 0
            adb = int(round((end_bal[prev] + end_bal[ym]) / 2 * (1 + rng.uniform(-0.03, 0.03))))
            out.append({"customer_id": cid, "month": ym, "inflow": inflows[ym], "outflow": outflow,
                        "end_balance": end_bal[ym], "avg_daily_balance": adb})
        for ym in TXN_MONTHS:
            out.append({"customer_id": cid, "month": ym, **real[(cid, ym)]})
    return out


# ---------------------------------------------------------------------------
# 聯徵、外部資料、擔保品
# ---------------------------------------------------------------------------
def build_jcic(rng: random.Random, other_short: dict) -> list[dict]:
    out = []
    for cid in BORROWERS:
        loans = []
        if cid == "B010":
            first = int(round(other_short[cid] * 0.6 / 10_000) * 10_000)
            loans = [{"bank": "他行甲（虛構）", "type": "短期週轉金", "balance": first, "short_term": True},
                     {"bank": "他行乙（虛構）", "type": "短期週轉金", "balance": other_short[cid] - first,
                      "short_term": True}]
        elif other_short.get(cid):
            loans = [{"bank": "他行甲（虛構）", "type": "短期週轉金", "balance": other_short[cid], "short_term": True}]
        if cid not in ("B010", "B006") and rng.random() < 0.4:
            loans.append({"bank": "他行丙（虛構）", "type": "中期設備貸款",
                          "balance": rng.randrange(10, 41) * 100_000, "short_term": False})
        rp = {"overdue_12m": 0, "bounced_checks_12m": 0, "note": "近 12 個月無逾期、無退票（模擬）"}
        if cid == "B010":
            rp = {"overdue_12m": 1, "bounced_checks_12m": 0,
                  "note": "近 12 個月信用卡延遲繳款 1 次，已結清（模擬）"}
        out.append({
            "customer_id": cid, "other_bank_loans": loans, "overdue_12m": 0, "bounced_checks_12m": 0,
            "rejected_account": False, "inquiries_3m": 1 if cid in ("B010", "B006", "B002") else rng.randint(0, 2),
            "responsible_person": rp, "simulated": True,
        })
    return out


def build_external(rng: random.Random) -> list[dict]:
    out = []
    for cid in BORROWERS:
        changes = [{"date": f"2025-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}", "item": "資本額變更（增資）"}]
        if rng.random() < 0.4:
            changes.append({"date": f"2024-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}", "item": "營業地址變更"})
        lawsuits, penalties = [], []
        news = [{"date": f"2026-{rng.randint(1, 10):02d}-{rng.randint(1, 28):02d}",
                 "title": f"（虛構）{INDUSTRY[cid][1]}業者參加年度產業展", "tone": "neutral"}]
        if cid == "B008":
            lawsuits.append({"date": "2025-08-12", "type": "民事：工程款給付", "amount": 850_000, "status": "已和解"})
        if cid == "B005":
            penalties.append({"date": "2025-05-20", "agency": "勞動主管機關（虛構）", "kind": "勞動", "amount": 20_000})
        if cid == "B009":
            news.append({"date": "2026-07-15", "title": "（虛構）旅宿業淡季訂房率下滑", "tone": "negative"})
        out.append({"customer_id": cid, "registry_changes": sorted(changes, key=lambda x: x["date"]),
                    "lawsuits": lawsuits, "penalties": penalties, "news": news, "simulated": True})
    return out


def build_collateral(customers: dict[str, dict]) -> list[dict]:
    rows = [
        ("CL-B006-TD", "B006", "定存單", 9_500_000, "本行一年期定存單，存單在本行保管（虛構）"),
        ("CL-B001-RE", "B001", "不動產", 18_000_000, "新北市工業區廠房（虛構）"),
        ("CL-B003-EQ", "B003", "機器設備", 6_000_000, "CNC 加工機三台（虛構）"),
        ("CL-B009-RE", "B009", "不動產", 30_000_000, "台中市旅館建物與土地（虛構）"),
        ("CL-B005-EQ", "B005", "機器設備", 4_500_000, "冷鏈貨車六輛（虛構）"),
    ]
    return [{"collateral_id": cid, "customer_id": owner, "type": t, "appraised_value": v, "lien_rank": 1,
             "owner": customers[owner]["name"], "description": d} for cid, owner, t, v, d in rows]


# ---------------------------------------------------------------------------
# 案件
# ---------------------------------------------------------------------------
def wc_cap_financials(fin: list[dict], cid: str, short_total: int) -> float:
    """沒有 X-01／X-02 時的週轉金建議上限（用財報營收；公式同 need.py）。"""
    prev = next(f for f in fin if f["customer_id"] == cid and f["year"] == 2024)
    fy = next(f for f in fin if f["customer_id"] == cid and f["year"] == 2025)
    forecast = fy["revenue"] * (1 + min(fy["revenue"] / prev["revenue"] - 1, GROWTH_CAP))
    dso = fy["receivables"] / fy["revenue"] * 365
    dio = fy["inventory"] / fy["cogs"] * 365
    dpo = fy["payables"] / fy["cogs"] * 365
    need = forecast / 365 * max(0.0, dso + dio - dpo)
    excess = max(0.0, fy["cash"] - (fy["cogs"] + fy["opex"]) / 12 * SAFE_CASH_MONTHS)
    return max(0.0, need - short_total - excess)


def build_cases(rng: random.Random, borrowers: dict, fin: list[dict], collateral: list[dict],
                short_debt: dict[str, int]) -> list[dict]:
    wc_caps = {cid: wc_cap_financials(fin, cid, short_debt.get(cid, 0)) for cid in BORROWERS}
    rp = {cid: b["responsible_person"] for cid, b in borrowers.items()}
    base = {"rm_id": "RM01", "rm_name": "陳經理（虛構）", "status": "draft"}
    cases = [
        {"case_id": "CR-001", "customer_id": "B010", **base, "requested_amount": 5_000_000,
         "facility_type": "working_capital", "purpose_code": "inventory_purchase",
         "purpose_text": "購置原木與板材備料，因應年底與農曆年前訂單旺季（虛構）", "tenor_months": 12,
         "repayment": "按月付息、到期還本", "secured": False, "collateral_ids": [],
         "guarantors": [{"name": rp["B010"]["name"], "relation": "負責人", "id_no": rp["B010"]["id_no"]}],
         "sme_guarantee_requested": True,
         "documents_received": ["D01", "D02", "D03", "D04", "D05", "D07", "D09", "D10"], "applied_on": "2026-11-20"},
        {"case_id": "CR-002", "customer_id": "B006", **base, "requested_amount": 8_000_000,
         "facility_type": "working_capital", "purpose_code": "inventory_purchase",
         "purpose_text": "支付契作農戶收購貨款與冷藏倉儲費用（虛構）", "tenor_months": 12,
         "repayment": "按月付息、到期還本", "secured": False, "collateral_ids": [], "guarantors": [],
         "sme_guarantee_requested": False,
         "documents_received": ["D01", "D02", "D03", "D04", "D05", "D06", "D07"], "applied_on": "2026-11-22"},
        {"case_id": "CR-003", "customer_id": "B002", **base, "requested_amount": 3_000_000,
         "facility_type": "working_capital", "purpose_code": "payroll_and_operations",
         "purpose_text": "支付門市人事與營運費用（虛構）", "tenor_months": 12,
         "repayment": "按月付息、到期還本", "secured": False, "collateral_ids": [], "guarantors": [],
         "sme_guarantee_requested": False,
         "documents_received": ["D01", "D02", "D03", "D04"], "applied_on": "2026-11-25"},
    ]
    rev25 = {f["customer_id"]: f["revenue"] for f in fin if f["year"] == 2025}
    coll_by = {}
    for c in collateral:
        coll_by.setdefault(c["customer_id"], []).append(c["collateral_id"])
    others = ["B001", "B003", "B004", "B005", "B007", "B008", "B009"]
    for i, cid in enumerate(others):
        facility = rng.choice(["working_capital", "working_capital", "working_capital", "capex", "term_loan"])
        amount = rng.randrange(10, 151) * 100_000
        amount = max(1_000_000, min(amount, int(rev25[cid] * 0.25 / 100_000) * 100_000))
        # 週轉金案件的金額落在週轉金建議上限的 60%～110%；上限不到 100 萬就改成中長期設備貸款（讓隨機案件看起來合理）
        cap = wc_caps.get(cid, 0)
        ratio = rng.uniform(0.6, 1.1)
        if facility == "working_capital":
            if cap < 1_000_000:
                facility = "capex"
            else:
                amount = max(1_000_000, int(cap * ratio / 100_000) * 100_000)
        if facility == "working_capital":
            purpose = rng.choice(["inventory_purchase", "payroll_and_operations"])
            text = "購料備貨（虛構）" if purpose == "inventory_purchase" else "支付人事與營運費用（虛構）"
            tenor, repay = 12, "按月付息、到期還本"
        elif facility == "capex":
            purpose, text, tenor, repay = "equipment", "購置營業用設備（虛構）", 60, "按月本息平均攤還"
        else:
            purpose, text = "refinance_disclosed", "償還他行既有借款（已揭露）（虛構）"
            tenor, repay = rng.choice([36, 60, 84]), "按月本息平均攤還"
        secured = bool(coll_by.get(cid)) and rng.random() < 0.7
        sme = (not secured) and borrowers[cid]["is_sme"] and rng.random() < 0.5
        guarantors = ([{"name": rp[cid]["name"], "relation": "負責人", "id_no": rp[cid]["id_no"]}]
                      if rng.random() < 0.6 else [])
        docs = list(ALWAYS_DOCS)
        if secured:
            docs.append("D06")
        if sme:
            docs.append("D09")
        if guarantors:
            docs.append("D10")
        cases.append({
            "case_id": f"CR-{i + 4:03d}", "customer_id": cid, **base, "requested_amount": amount,
            "facility_type": facility, "purpose_code": purpose, "purpose_text": text, "tenor_months": tenor,
            "repayment": repay, "secured": secured, "collateral_ids": coll_by.get(cid, []) if secured else [],
            "guarantors": guarantors, "sme_guarantee_requested": sme, "documents_received": sorted(docs),
            "applied_on": (date(2026, 11, 1) + timedelta(days=rng.randint(0, 27))).isoformat(),
        })
    key_order = ["case_id", "customer_id", "rm_id", "rm_name", "requested_amount", "facility_type", "purpose_code",
                 "purpose_text", "tenor_months", "repayment", "secured", "collateral_ids", "guarantors",
                 "sme_guarantee_requested", "documents_received", "applied_on", "status"]
    return [{k: c[k] for k in key_order} for c in cases]


# ---------------------------------------------------------------------------
# 示範授信內規（固定內容）
# ---------------------------------------------------------------------------
def build_policy() -> dict:
    return {
        "version": "credit-policy-2026.12-demo",
        "as_of": AS_OF,
        "note": "示範內規，不是法規原文；數字為工程預設",
        "bank_net_worth": 50_000_000_000,
        "same_person_ratio": {"legal_total": 0.15, "legal_unsecured": 0.05},
        "same_related_ratio": {"total": 0.40, "unsecured": 0.10, "natural_total": 0.06, "natural_unsecured": 0.02},
        "same_group_ratio": {"total": 0.40, "unsecured": 0.15},
        "audited_fs_threshold": 30_000_000,
        "wc_warn_ratio": 1.2,
        "wc_block_ratio": 1.5,
        "max_loan_to_revenue": 0.4,
        "growth_cap": GROWTH_CAP,
        "safe_cash_months": SAFE_CASH_MONTHS,
        "dscr_rate_assumption": 0.03,
        "collateral_ltv": {"不動產": 0.7, "定存單": 0.9, "機器設備": 0.3},
        "sme_guarantee_ratio": 0.8,
        "sme_criteria": {"manufacturing": {"capital_max": 80_000_000, "employees_max": 200},
                         "other": {"revenue_max": 100_000_000, "employees_max": 100}},
        "documents": [{"code": c, "name": n, "when": w, "basis": "KB-CR-03"} for c, n, w in DOCUMENTS],
        "crossval": {"x01_diff": 0.10, "x02_gap": 0.20, "x03_ratio": 0.5, "x04_gap": 0.20, "x04_dso_days": 30,
                     "x05_margin_change": 0.08, "x06_dio_days": 45, "x07_drop": 0.40},
        "forbidden_purposes": [
            {"code": "stock_investment", "label": "購買股票或其他有價證券", "keywords": ["買股票", "投資股票", "炒股"]},
            {"code": "real_estate_speculation", "label": "不動產投機", "keywords": ["炒房", "不動產投機", "投資房地產"]},
            {"code": "relending", "label": "轉借他人", "keywords": ["轉借", "借給他人"]},
            {"code": "undisclosed_refinance", "label": "未揭露的借新還舊", "keywords": ["借新還舊"]},
        ],
        "score_weights": {"people": 0.2, "purpose": 0.15, "payment": 0.3, "protection": 0.2, "perspective": 0.15},
        "rating_table": [{"min_score": s, "rating": r} for s, r in
                         [(85, 1), (80, 2), (75, 3), (70, 4), (65, 5), (60, 6), (55, 7), (50, 8), (40, 9), (0, 10)]],
        "industries": {k: {"label": v[0], "outlook_score": v[1]} for k, v in INDUSTRY_OUTLOOK.items()},
        # 跟 KB-CR-04 核決權限表一致：依序比對、第一個符合的就是層級；「以下」含本數；
        # secured=None 表示不分擔保；只有信保或保證人的案件算無擔保；都不符合 → 總行授信審議委員會
        "approval_tiers": [
            {"max_amount": 10_000_000, "secured": True, "max_rating": 6, "level": "分行經理"},
            {"max_amount": 5_000_000, "secured": False, "max_rating": 6, "level": "分行經理"},
            {"max_amount": 50_000_000, "secured": True, "max_rating": 6, "level": "區域授信中心"},
            {"max_amount": 30_000_000, "secured": False, "max_rating": 6, "level": "區域授信中心"},
            {"max_amount": 30_000_000, "secured": None, "max_rating": 8, "level": "區域授信中心"},
        ],
        "approval_default_level": "總行授信審議委員會",
        "rate_bands_by_rating": {
            "1": [2.2, 2.6], "2": [2.4, 2.8], "3": [2.6, 3.0], "4": [2.8, 3.3], "5": [3.0, 3.6],
            "6": [3.3, 4.0], "7": [3.7, 4.5], "8": [4.2, 5.2], "9": [4.8, 6.0], "10": [5.5, 7.0],
        },
        "interested_party_board_threshold": 10_000_000,
        "banned_phrases": ["已核准", "同意貸放", "保證還款", "無風險", "一定核貸", "核貸無虞", "穩過", "保證核貸"],
        "ai_disclaimer": "本授信報告由 AI 輔助產生，經 RM 審閱；內容為建議，不代表核貸決定",
        "max_revision_rounds": 3,
        "review_questions": {"min": 3, "max": 8},
    }


# ---------------------------------------------------------------------------
def generate(seed: int) -> dict[str, object]:
    rng = random.Random(seed)
    customers = {c["customer_id"]: c for c in load_seed("customers")}
    fin_seed: dict[str, list[dict]] = {}
    for f in load_seed("financials"):
        fin_seed.setdefault(f["customer_id"], []).append(f)
    bank_loans: dict[str, int] = {}
    bank_wc: dict[str, int] = {}  # 本行「週轉金」類貸款（need.py 當作短期借款）
    for ln in load_seed("loans"):
        if ln["customer_id"] in BORROWERS:
            bank_loans[ln["customer_id"]] = bank_loans.get(ln["customer_id"], 0) + ln["outstanding"]
            if "週轉金" in ln["type"]:
                bank_wc[ln["customer_id"]] = bank_wc.get(ln["customer_id"], 0) + ln["outstanding"]

    borrower_list = build_borrowers(rng, customers, fin_seed)
    borrowers = {b["customer_id"]: b for b in borrower_list}
    # 他行短期借款：B006 固定 150 萬；B010 先放 0，算完財報再反推；其他隨機
    other_short = {"B006": 1_500_000, "B010": 0}
    for cid in BORROWERS:
        if cid not in other_short:
            other_short[cid] = rng.randrange(0, 31) * 100_000 if rng.random() < 0.6 else 0
    fin_rng_state = rng.getstate()
    fin = build_financials(rng, fin_seed, borrowers, bank_loans, other_short)
    other_short["B010"] = calibrate_b010_other_short(fin)
    rng.setstate(fin_rng_state)  # 用同一段亂數重算一次（只有 B010 的短期借款與利息變了）
    fin = build_financials(rng, fin_seed, borrowers, bank_loans, other_short)
    other_short["B010"] = calibrate_b010_other_short(fin)  # 利息變了，安全現金跟著小幅變動，再校一次
    rng.setstate(fin_rng_state)
    fin = build_financials(rng, fin_seed, borrowers, bank_loans, other_short)

    vat = build_vat(rng, fin)
    monthly = build_monthly(rng, fin, load_seed("accounts"), load_seed("transactions"))
    jcic = build_jcic(rng, other_short)
    external = build_external(rng)
    collateral = build_collateral(customers)
    short_debt = {cid: bank_wc.get(cid, 0) + sum(o["balance"] for o in j["other_bank_loans"] if o["short_term"])
                  for j in jcic for cid in [j["customer_id"]]}
    cases = build_cases(rng, borrowers, fin, collateral, short_debt)

    def wrap(items):
        return {"note": NOTE, "as_of": AS_OF, "items": items}

    return {
        "cases": wrap(cases), "borrowers": wrap(borrower_list), "financials_3y": wrap(fin), "vat_401": wrap(vat),
        "account_monthly": wrap(monthly), "jcic_mock": wrap(jcic), "external_mock": wrap(external),
        "collateral": wrap(collateral), "policy_credit": build_policy(),
    }


def write(data: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, obj in data.items():
        text = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        (out / f"{name}.json").write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=REPO / "data" / "credit")
    args = parser.parse_args()
    write(generate(args.seed), args.out)
    print(f"已產生授信假資料到 {args.out}（seed={args.seed}）")


if __name__ == "__main__":
    main()
