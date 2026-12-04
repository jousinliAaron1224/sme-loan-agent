#!/usr/bin/env python3
"""產生假銀行資料（F-04）。固定亂數種子，重跑結果完全一樣。

用法：python scripts/generate_data.py [--seed 20261203] [--out data/seed]
輸出：metadata / customers / accounts / transactions / loans / financials 六個 JSON 檔。
所有姓名、身分證字號、帳號、電話、email 都是明顯的假資料（含「虛構」、FAKE、DEMO、example.invalid）。
數量（工程預設）：個人 20 位、企業 10 家、每個帳戶 6 個月交易。
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

DEFAULT_SEED = 20261203
START = date(2026, 6, 1)
AS_OF = date(2026, 11, 30)
N_PERSON = 20
N_BUSINESS = 10

SURNAMES = ["陳", "林", "黃", "張", "李", "王", "吳", "劉", "蔡", "楊", "許", "鄭", "謝", "郭", "洪"]
GIVEN = ["怡君", "志明", "淑芬", "家豪", "雅婷", "俊傑", "美玲", "建宏", "佳穎", "宗翰",
         "欣怡", "冠宇", "雅琪", "承恩", "詩涵", "柏翰", "宜蓁", "彥廷", "郁婷", "子軒"]
CITIES = ["台北市", "新北市", "桃園市", "台中市", "台南市", "高雄市", "新竹市"]
JOBS = ["軟體工程師", "護理師", "國小老師", "業務專員", "會計", "設計師", "公務員", "餐廳店長", "研究生", "行政助理"]
BIZ = [
    ("晨光烘焙有限公司", "食品製造／烘焙"),
    ("青田咖啡股份有限公司", "餐飲"),
    ("永和精密五金有限公司", "金屬製品製造"),
    ("小島文創工作室", "文創設計"),
    ("北辰物流有限公司", "物流運輸"),
    ("綠野有機農產行", "農產品批發"),
    ("光點牙醫診所", "醫療服務"),
    ("築夢室內裝修有限公司", "室內裝修"),
    ("雲端旅宿股份有限公司", "旅宿業"),
    ("匠心木作家具行", "家具製造零售"),
]
SPEND = [  # (類別, 說明, 每月次數範圍, 單筆金額範圍)
    ("餐飲", ["超商", "早餐店", "便當店", "火鍋店", "咖啡店", "外送平台"], (10, 18), (60, 900)),
    ("交通", ["捷運儲值", "高鐵", "加油站", "計程車"], (2, 6), (100, 1500)),
    ("購物", ["網購平台", "百貨公司", "藥妝店", "量販店"], (2, 6), (200, 4500)),
    ("娛樂", ["電影院", "串流訂閱", "KTV"], (1, 3), (150, 1200)),
    ("醫療", ["診所掛號", "藥局"], (0, 2), (150, 800)),
]


def fake_name(rng: random.Random, used: set[str]) -> str:
    while True:
        name = rng.choice(SURNAMES) + rng.choice(GIVEN)
        if name not in used:
            used.add(name)
            return name


def month_starts() -> list[date]:
    months, d = [], START
    while d <= AS_OF:
        months.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return months


def rand_day(rng: random.Random, month: date) -> date:
    nxt = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    return month + timedelta(days=rng.randrange((nxt - month).days))


def build(seed: int) -> dict[str, object]:
    rng = random.Random(seed)
    used_names: set[str] = set()
    customers, accounts, txns, loans, financials = [], [], [], [], []
    months = month_starts()

    def add_account(cid: str, idx: int, kind: str, opening: int, opened: str) -> dict:
        acc = {
            "account_id": f"ACC-{cid}-{idx:02d}",
            "customer_id": cid,
            "account_number": f"DEMO-{cid}-{idx:02d}",
            "type": kind,
            "currency": "TWD",
            "opened_date": opened,
            "opening_balance": opening,
            "balance": opening,
        }
        accounts.append(acc)
        return acc

    def post(acc: dict, raw: list[tuple[date, int, str, str, str]]) -> None:
        """依日期排序後入帳；會讓餘額變負的支出直接跳過。"""
        for day, amount, category, desc, counterparty in sorted(raw, key=lambda r: (r[0], -r[1])):
            if acc["balance"] + amount < 0:
                continue
            acc["balance"] += amount
            txns.append({
                "txn_id": "",
                "account_id": acc["account_id"],
                "date": day.isoformat(),
                "amount": amount,
                "category": category,
                "description": desc,
                "counterparty": counterparty,
                "balance_after": acc["balance"],
            })

    # ---- 個人客戶 ----
    for i in range(1, N_PERSON + 1):
        cid = f"P{i:03d}"
        name = fake_name(rng, used_names) + "（虛構）"
        salary = rng.randrange(32, 120) * 1000
        rent = rng.choice([0, 0, 8000, 12000, 15000, 18000, 22000])
        customers.append({
            "customer_id": cid,
            "type": "individual",
            "name": name,
            "national_id": f"FAKE-ID-{cid}",
            "birth_year": rng.randrange(1965, 2003),
            "city": rng.choice(CITIES),
            "occupation": rng.choice(JOBS),
            "monthly_salary": salary,
            "phone": f"0900-000-{i:03d}",
            "email": f"{cid.lower()}@example.invalid",
            "payees": [
                {"payee_id": f"PY-{cid}-1", "name": "房東 陳先生（虛構）", "bank": "示範銀行", "account_number": f"DEMO-EXT-{cid}-1"},
                {"payee_id": f"PY-{cid}-2", "name": "媽媽（虛構）", "bank": "示範銀行", "account_number": f"DEMO-EXT-{cid}-2"},
                {"payee_id": f"PY-{cid}-3", "name": "室友 小林（虛構）", "bank": "示範銀行", "account_number": f"DEMO-EXT-{cid}-3"},
            ],
        })
        main = add_account(cid, 1, "活期存款", rng.randrange(20, 300) * 1000, f"{rng.randrange(2010, 2024)}-0{rng.randrange(1, 10)}-15")
        raw = []
        for m in months:
            raw.append((m.replace(day=5), salary, "薪資", "薪資入帳", "（虛構）任職公司"))
            if rent:
                raw.append((m.replace(day=1), -rent, "房租", "房租轉帳", "房東 陳先生（虛構）"))
            raw.append((m.replace(day=rng.randrange(10, 20)), -rng.randrange(600, 2500), "水電瓦斯", "水電瓦斯費", "公用事業（虛構）"))
            raw.append((m.replace(day=20), -rng.randrange(499, 1399), "電信", "手機月租", "電信公司（虛構）"))
            for category, places, (lo, hi), (amin, amax) in SPEND:
                for _ in range(rng.randrange(lo, hi + 1)):
                    raw.append((rand_day(rng, m), -rng.randrange(amin, amax), category, rng.choice(places), rng.choice(places) + "（虛構）"))
        post(main, raw)
        if rng.random() < 0.5:  # 一半的人有數位儲蓄帳戶
            sav = add_account(cid, 2, "數位儲蓄帳戶", rng.randrange(10, 500) * 1000, "2022-03-01")
            post(sav, [(m.replace(day=25), rng.randrange(1, 10) * 1000, "自動轉存", "每月自動轉存", "本人活期帳戶") for m in months])
        if rng.random() < 0.35:
            principal = rng.randrange(20, 80) * 10000
            loans.append({
                "loan_id": f"LN-{cid}-1", "customer_id": cid, "type": "個人信用貸款",
                "principal": principal, "outstanding": int(principal * rng.uniform(0.3, 0.9)),
                "annual_rate": round(rng.uniform(2.5, 8.0), 2), "term_months": 84,
                "monthly_payment": int(principal / 84 * 1.15), "start_date": "2024-04-01", "status": "正常繳款",
            })

    # ---- 中小企業客戶 ----
    for i, (biz_name, industry) in enumerate(BIZ[:N_BUSINESS], start=1):
        cid = f"B{i:03d}"
        monthly_rev = rng.randrange(40, 600) * 10000
        employees = rng.randrange(3, 45)
        owner = fake_name(rng, used_names)
        customers.append({
            "customer_id": cid,
            "type": "business",
            "name": biz_name + "（虛構）",
            "tax_id": f"FAKE-TAX-{cid}",
            "owner_name": owner + "（虛構）",
            "industry": industry,
            "founded_year": rng.randrange(2008, 2023),
            "employees": employees,
            "city": rng.choice(CITIES),
            "phone": f"02-0000-0{i:03d}",
            "email": f"{cid.lower()}@example.invalid",
            "payees": [
                {"payee_id": f"PY-{cid}-1", "name": "主要供應商 大地原料行（虛構）", "bank": "示範銀行", "account_number": f"DEMO-EXT-{cid}-1"},
                {"payee_id": f"PY-{cid}-2", "name": "辦公室房東 富源建設（虛構）", "bank": "示範銀行", "account_number": f"DEMO-EXT-{cid}-2"},
                {"payee_id": f"PY-{cid}-3", "name": "記帳士 周會計（虛構）", "bank": "示範銀行", "account_number": f"DEMO-EXT-{cid}-3"},
            ],
        })
        acc = add_account(cid, 1, "公司活期存款", rng.randrange(50, 800) * 10000, f"{rng.randrange(2010, 2023)}-07-01")
        raw = []
        for m in months:
            season = rng.uniform(0.75, 1.25)
            n_sales = rng.randrange(12, 25)
            for _ in range(n_sales):
                raw.append((rand_day(rng, m), int(monthly_rev * season / n_sales * rng.uniform(0.5, 1.5)), "營業收入", "客戶貨款／營業收入", "客戶（虛構）"))
            for _ in range(rng.randrange(3, 8)):
                raw.append((rand_day(rng, m), -int(monthly_rev * rng.uniform(0.05, 0.12)), "進貨", "進貨付款", "主要供應商 大地原料行（虛構）"))
            raw.append((m.replace(day=10), -employees * rng.randrange(36, 52) * 1000, "薪資", "員工薪資", "員工（虛構）"))
            raw.append((m.replace(day=5), -rng.randrange(3, 20) * 10000, "租金", "辦公室／廠房租金", "辦公室房東 富源建設（虛構）"))
            raw.append((m.replace(day=rng.randrange(12, 22)), -rng.randrange(5, 40) * 1000, "水電瓦斯", "水電瓦斯費", "公用事業（虛構）"))
            raw.append((m.replace(day=15), -employees * rng.randrange(4, 7) * 1000, "勞健保", "勞健保費", "勞保局／健保署（虛構）"))
            if m.month % 2 == 1:
                raw.append((m.replace(day=15), -int(monthly_rev * 2 * 0.05 * rng.uniform(0.6, 1.0)), "稅款", "營業稅", "國稅局（虛構）"))
        post(acc, raw)
        if rng.random() < 0.6:
            principal = rng.randrange(100, 1000) * 10000
            loans.append({
                "loan_id": f"LN-{cid}-1", "customer_id": cid, "type": "企業週轉金貸款",
                "principal": principal, "outstanding": int(principal * rng.uniform(0.2, 0.9)),
                "annual_rate": round(rng.uniform(2.2, 4.5), 2), "term_months": 60,
                "monthly_payment": int(principal / 60 * 1.08), "start_date": "2024-09-01", "status": "正常繳款",
            })
        for year in (2024, 2025):
            revenue = int(monthly_rev * 12 * rng.uniform(0.85, 1.1) * (0.92 if year == 2024 else 1.0))
            cogs = int(revenue * rng.uniform(0.35, 0.6))
            opex = int(revenue * rng.uniform(0.2, 0.4))
            assets = int(revenue * rng.uniform(0.6, 1.4))
            financials.append({
                "customer_id": cid, "year": year, "revenue": revenue, "cost_of_goods": cogs,
                "operating_expenses": opex, "net_income": revenue - cogs - opex,
                "total_assets": assets, "total_liabilities": int(assets * rng.uniform(0.2, 0.7)),
                "cash": int(assets * rng.uniform(0.05, 0.25)),
            })

    txns.sort(key=lambda t: (t["account_id"], t["date"]))
    for n, t in enumerate(txns, start=1):
        t["txn_id"] = f"T{n:06d}"

    metadata = {
        "seed": seed,
        "as_of": AS_OF.isoformat(),
        "period_start": START.isoformat(),
        "generator": "scripts/generate_data.py",
        "note": "全部是虛構資料，與任何真實個人、公司、帳戶無關。",
        "counts": {"customers": len(customers), "accounts": len(accounts), "transactions": len(txns),
                   "loans": len(loans), "financials": len(financials)},
    }
    return {"metadata": metadata, "customers": customers, "accounts": accounts,
            "transactions": txns, "loans": loans, "financials": financials}


def write(data: dict[str, object], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in data.items():
        text = json.dumps(rows, ensure_ascii=False, indent=1) + "\n"
        (out / f"{name}.json").write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "seed")
    args = parser.parse_args()
    data = build(args.seed)
    write(data, args.out)
    print(f"已寫入 {args.out}：{data['metadata']['counts']}")  # type: ignore[index]


if __name__ == "__main__":
    main()
