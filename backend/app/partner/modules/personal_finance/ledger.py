"""沿用示範銀行的帳戶及明細查詢，為官網準備獨立的虛構帳本。"""
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

from ....bank.store import BankStore
from ....config import load_settings
from ....tools import calculate_spending_stats, get_account_balance
from ....tools.registry import ToolContext
from ...config import DATA_DIR
from ...state import ActionError

CUSTOMER = "PF-DEMO"
CATEGORIES = ("餐飲", "房租", "通勤", "生活必需品", "娛樂", "待分類")
DEBT = "既有貸款月付"


class DemoLedger(BankStore):
    def reload(self) -> None:
        fixture = json.loads((self.data_dir / "ledger.json").read_text(encoding="utf-8"))
        self.metadata = fixture
        self.customers = [{"customer_id": CUSTOMER, "name": fixture["name"]}]
        seed_path = load_settings().data_dir / "accounts.json"
        seed_accounts = {a["account_id"]: a for a in json.loads(seed_path.read_text(encoding="utf-8"))}
        accounts = {
            key: seed_accounts[account["seed"]] | {
                "customer_id": CUSTOMER,
                "account_number": f"DEMO-PF-{account['last_four']}",
                "balance": seed_accounts[account["seed"]]["opening_balance"],
            }
            for key, account in fixture["accounts"].items()
        }
        first = date.fromisoformat(fixture["period_start"])
        entries = list(fixture["dated_transactions"])
        month = first
        while month <= self.as_of:
            entries.extend(t | {"date": month.replace(day=t["day"]).isoformat()} for t in fixture["monthly_transactions"])
            month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)

        self.accounts = list(accounts.values())
        self.transactions = []
        for entry in sorted(entries, key=lambda t: (t["date"], t["id"])):
            if entry["date"] > fixture["as_of"]:
                continue
            account = accounts[entry.get("account", "main")]
            kind = entry.get("kind", "purchase")
            if kind != "card_purchase":
                account["balance"] += entry["amount"]
            month = entry["date"][:7]
            row = entry | {
                "txn_id": f"{month}-{entry['id']}", "account_id": account["account_id"],
                "counterparty": entry["merchant"], "kind": kind, "balance_after": account["balance"],
                "category": DEBT if kind == "loan" else entry.get("category"),
                "statement": f"{month}-{entry['statement']}" if entry.get("statement") else None,
            }
            self.transactions.append(row)


@lru_cache(maxsize=1)
def demo() -> DemoLedger:
    return DemoLedger(DATA_DIR / "personal-finance")


def scope(raw: dict | None = None) -> dict:
    book = demo()
    raw = raw if isinstance(raw, dict) else {}
    account_id = raw.get("account_id") or ""
    if not isinstance(account_id, str) or (account_id and account_id not in {a["account_id"] for a in book.accounts}):
        raise ActionError("請選擇示範帳本中的帳戶")
    end = raw.get("end") or book.as_of.isoformat()
    try:
        last = date.fromisoformat(end)
        first = date.fromisoformat(raw.get("start") or last.replace(day=1).isoformat())
    except (TypeError, ValueError) as exc:
        raise ActionError("請輸入有效的起訖日期") from exc
    if not date.fromisoformat(book.metadata["period_start"]) <= first <= last <= book.as_of:
        raise ActionError("日期須在示範帳本範圍內，起日不可晚於迄日")
    return {"account_id": account_id, "start": first.isoformat(), "end": last.isoformat()}


def accounts() -> list[dict]:
    result = get_account_balance.handler({}, ToolContext(demo(), CUSTOMER))
    return [
        {k: a[k] for k in ("account_id", "type", "currency", "balance")} | {
            "last_four": a["account_number"][-4:], "as_of": result["as_of"],
        }
        for a in result["accounts"]
    ]


def account_label(account_id: str) -> str:
    if not account_id:
        return "所有示範帳戶"
    account = demo().get_account(CUSTOMER, account_id)
    return f"{account['type']} •••• {account['account_number'][-4:]}"


def transactions(overrides: dict[str, str]) -> list[dict]:
    # 明細使用 get_recent_transactions 同一底層查詢，總額不套用最近 100 筆的顯示上限。
    rows = demo().transactions_for(CUSTOMER)
    matched: dict[str, int] = defaultdict(int)
    for t in rows:
        if t["kind"] == "card_purchase" and t["statement"]:
            matched[t["statement"]] += max(0, -t["amount"])

    result = []
    for t in reversed(rows):
        kind, amount = t["kind"], t["amount"]
        spend = max(0, -amount)
        excluded = ""
        if kind == "transfer" or t["category"] in calculate_spending_stats.EXCLUDED:
            spend, excluded = 0, "本人帳戶轉帳"
        elif kind == "card_payment" and t["statement"]:
            covered = min(spend, matched[t["statement"]])
            matched[t["statement"]] -= covered
            spend -= covered
            if covered:
                excluded = "已計入刷卡明細" if not spend else f"已扣除 {covered:,} 元重複刷卡明細"
        category = overrides.get(t["txn_id"], t["category"] or ("待分類" if spend else None))
        original = {k: t[k] for k in ("txn_id", "date", "account_id", "amount", "description", "merchant", "kind")}
        result.append(original | {
            "category": category, "spending": spend, "income": max(0, amount) if kind != "transfer" else 0,
            "excluded": excluded, "one_off": bool(t.get("one_off")), "subscription": bool(t.get("subscription")),
            "series": t["id"] if kind in ("fixed", "loan", "salary") else None,
            "group": t.get("group"),
        })
    return list(reversed(result))


def select(rows: list[dict], period: dict) -> list[dict]:
    return [
        t for t in rows if period["start"] <= t["date"] <= period["end"]
        and (not period["account_id"] or t["account_id"] == period["account_id"])
    ]


@dataclass
class StatsView:
    as_of: date
    rows: list[dict]

    def transactions_for(self, _customer_id, _account_id):
        return self.rows


def totals(rows: list[dict], period: dict) -> dict:
    comparable = [
        {"date": t["date"], "amount": t["income"] or -t["spending"], "category": t["category"]}
        for t in rows if t["income"] or t["spending"]
    ]
    start, end = (date.fromisoformat(period[k]) for k in ("start", "end"))
    months = (end.year - start.year) * 12 + end.month - start.month + 1
    result = calculate_spending_stats.handler({"months": months}, ToolContext(StatsView(end, comparable), CUSTOMER))
    spending, income = sum(result["monthly_spending"].values()), sum(result["monthly_income"].values())
    debt = sum(t["spending"] for t in rows if t["kind"] == "loan")
    return {"income": income, "spending": spending, "living": spending - debt, "debt": debt, "net": income - spending}


def categories(rows: list[dict]) -> list[dict]:
    totals_by_cat = defaultdict(int)
    for row in rows:
        totals_by_cat[row["category"]] += row["spending"]
    return [{"name": name, "amount": totals_by_cat[name]} for name in (*CATEGORIES, DEBT)]


def recurring(rows: list[dict], period: dict) -> list[dict]:
    nearby = [t for t in rows if t["date"] <= period["end"]
              and (not period["account_id"] or t["account_id"] == period["account_id"])]
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for t in nearby:
        if t["series"]:
            key = ("known", t["account_id"], t["series"])
        elif t["spending"] and not t["one_off"]:
            key = ("possible", t["account_id"], t["merchant"])
        else:
            continue
        groups[key].append(t)

    result = []
    for (certainty, account, identifier), history in groups.items():
        last = history[0]
        if certainty == "possible":
            months = {t["date"][:7] for t in history}
            if (len(months) < 2 or len(months) != len(history)
                    or len({t["amount"] for t in history}) != 1
                    or len({t["date"][8:] for t in history}) != 1):
                continue
        result.append({
            "id": f"{account}/{identifier}", "name": last["merchant"], "kind": last["kind"],
            "category": last["category"], "subscription": last["subscription"],
            "known": certainty == "known", "last_date": last["date"],
            "monthly_amount": abs(last["amount"]), "transactions": history,
        })
    return sorted(result, key=lambda s: (not s["known"], not s["subscription"], s["name"]))


def view(period: dict, overrides: dict, category: str = "") -> dict:
    if category and category not in (*CATEGORIES, DEBT):
        raise ActionError("請選擇有效的消費類別")
    rows = transactions(overrides)
    scoped = select(rows, period)
    days: dict[str, list[dict]] = defaultdict(list)
    for row in scoped:
        if not category or row["category"] == category:
            days[row["date"]].append(row)
    fixed = [s for s in recurring(rows, period) if s["kind"] != "salary"]
    return {"customer": demo().metadata["name"], "source": demo().metadata["source"],
            "as_of": demo().as_of.isoformat(), "period_start": demo().metadata["period_start"],
            "scope": period, "accounts": accounts(), "categories": categories(scoped),
            "totals": totals(scoped, period),
            "days": [{"date": d, "spending": sum(t["spending"] for t in entries), "transactions": entries}
                     for d, entries in days.items()],
            "recurring": fixed,
            "fixed_monthly": sum(s["monthly_amount"] for s in fixed if s["known"]),
            "subscription_monthly": sum(s["monthly_amount"] for s in fixed if s["subscription"])}
