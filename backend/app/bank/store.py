"""假銀行資料的讀寫：啟動時從 data/seed/*.json 載入記憶體。

執行中的變動（例如轉帳）只改記憶體，不寫回檔案：重啟服務或呼叫 reload()（畫面上的「重置」）就回到種子資料。
"""
from __future__ import annotations

import copy
import json
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SEED_FILES = ("metadata", "customers", "accounts", "transactions", "loans", "financials")


class BankError(ValueError):
    """業務規則錯誤（找不到帳戶、餘額不足…），訊息會回給 Agent。"""


class BankStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.lock = threading.RLock()
        self.reload()

    # ---- 載入 ----
    def reload(self) -> None:
        with self.lock:
            raw = {}
            for name in SEED_FILES:
                path = self.data_dir / f"{name}.json"
                raw[name] = json.loads(path.read_text(encoding="utf-8"))
            self.metadata: dict[str, Any] = raw["metadata"]
            self.customers: list[dict] = copy.deepcopy(raw["customers"])
            self.accounts: list[dict] = copy.deepcopy(raw["accounts"])
            self.transactions: list[dict] = copy.deepcopy(raw["transactions"])
            self.loans: list[dict] = copy.deepcopy(raw["loans"])
            self.financials: list[dict] = copy.deepcopy(raw["financials"])
            self._txn_seq = 0

    @property
    def as_of(self) -> date:
        return date.fromisoformat(self.metadata["as_of"])

    # ---- 查詢 ----
    def list_customers(self) -> list[dict]:
        return self.customers

    def get_customer(self, customer_id: str) -> dict:
        for c in self.customers:
            if c["customer_id"] == customer_id:
                return c
        raise BankError(f"找不到客戶 {customer_id}")

    def accounts_for(self, customer_id: str) -> list[dict]:
        return [a for a in self.accounts if a["customer_id"] == customer_id]

    def get_account(self, customer_id: str, account_id: str | None) -> dict:
        accounts = self.accounts_for(customer_id)
        if not accounts:
            raise BankError("這位客戶沒有帳戶")
        if not account_id:
            return accounts[0]
        for a in accounts:
            if account_id in (a["account_id"], a["account_number"]):
                return a
        raise BankError(f"找不到帳戶 {account_id}（只能查本人的帳戶）")

    def transactions_for(self, customer_id: str, account_id: str | None = None, days: int | None = None,
                         category: str | None = None) -> list[dict]:
        if account_id:
            ids = {self.get_account(customer_id, account_id)["account_id"]}
        else:
            ids = {a["account_id"] for a in self.accounts_for(customer_id)}
        since = (self.as_of - timedelta(days=days - 1)).isoformat() if days else None
        rows = [t for t in self.transactions if t["account_id"] in ids]
        if since:
            rows = [t for t in rows if t["date"] >= since]
        if category:
            rows = [t for t in rows if t["category"] == category]
        return sorted(rows, key=lambda t: (t["date"], t["txn_id"]), reverse=True)

    def loans_for(self, customer_id: str) -> list[dict]:
        return [l for l in self.loans if l["customer_id"] == customer_id]

    def financials_for(self, customer_id: str) -> list[dict]:
        return [f for f in self.financials if f["customer_id"] == customer_id]

    def find_payee(self, customer_id: str, payee: str) -> dict:
        payees = self.get_customer(customer_id).get("payees", [])
        for p in payees:
            if payee in (p["payee_id"], p["name"], p["account_number"]):
                return p
        for p in payees:  # 部分名稱也接受，例如「房東」對到「房東 陳先生（虛構）」
            if payee and payee in p["name"]:
                return p
        names = "、".join(p["name"] for p in payees) or "（沒有）"
        raise BankError(f"找不到約定收款人「{payee}」，目前的約定收款人：{names}")

    # ---- 會動到錢的操作（只能由確認後的工具呼叫） ----
    def check_transfer(self, customer_id: str, from_account_id: str | None, payee: str, amount: int) -> tuple[dict, dict]:
        if not isinstance(amount, int) or amount <= 0:
            raise BankError("轉帳金額必須是正整數（新台幣元）")
        account = self.get_account(customer_id, from_account_id)
        target = self.find_payee(customer_id, payee)
        if amount > account["balance"]:
            raise BankError(f"餘額不足：{account['account_number']} 只有 NT${account['balance']:,}")
        return account, target

    def transfer(self, customer_id: str, from_account_id: str | None, payee: str, amount: int, memo: str = "") -> dict:
        with self.lock:
            account, target = self.check_transfer(customer_id, from_account_id, payee, amount)
            account["balance"] -= amount
            self._txn_seq += 1
            txn = {
                "txn_id": f"LIVE-{self._txn_seq:04d}",
                "account_id": account["account_id"],
                "date": self.as_of.isoformat(),
                "amount": -amount,
                "category": "轉帳",
                "description": memo or f"轉帳給 {target['name']}",
                "counterparty": target["name"],
                "balance_after": account["balance"],
            }
            self.transactions.append(txn)
            # 收款帳戶如果也是示範客戶的帳戶，就入帳
            for a in self.accounts:
                if a["account_number"] == target["account_number"]:
                    a["balance"] += amount
            return {"transaction": txn, "from_account": account, "payee": target}
