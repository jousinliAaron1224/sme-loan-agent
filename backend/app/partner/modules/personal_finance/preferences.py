"""保存客戶確認的消費類別及各帳戶／日期範圍的試算設定。"""
import json
from threading import RLock

from ... import state
from ...state import ActionError
from . import budget, ledger

LOCK = RLock()


def read() -> dict:
    with LOCK:
        path = state.RUNTIME_DIR / "personal-finance.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"categories": {}, "plans": {}}


def write(data: dict) -> None:
    path = state.RUNTIME_DIR / "personal-finance.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def key(period: dict) -> str:
    return "|".join(period[k] for k in ("account_id", "start", "end"))


def classify(txn_id: str, category: str) -> None:
    if category not in ledger.CATEGORIES:
        raise ActionError("請選擇有效的消費類別")
    row = next((t for t in ledger.transactions({}) if t["txn_id"] == txn_id), None)
    if row is None or not row["spending"] or row["kind"] == "loan":
        raise ActionError("這筆交易不屬於可分類的生活支出")
    with LOCK:
        data = read()
        before = data["categories"].get(txn_id, row["category"])
        if before == category:
            return
        data["categories"][txn_id] = category
        data.setdefault("audit", []).append({"txn_id": txn_id, "before": before, "category": category, "at": state.now()})
        write(data)


def checkup(period: dict, draft: dict | None = None) -> dict:
    with LOCK:
        data = read()
        plan = data["plans"].get(key(period), budget.EMPTY_PLAN)
        report = budget.report(period, data["categories"], plan)
        if draft is None:
            return report
        if not isinstance(draft, dict):
            raise ActionError("請提供完整的健檢設定")
        allowed = {item["id"] for item in report["options"]} | set(plan["reductions"])
        plan = budget.validate(draft, allowed)
        report = budget.report(period, data["categories"], plan)
        data["plans"][key(period)] = plan
        data["last_scope"] = period
        write(data)
        return report


def for_loan(raw: dict | None) -> dict:
    period = ledger.scope(raw or read().get("last_scope"))
    result = checkup(period)
    if result["actual"] is None:
        raise ActionError("這個期間尚無完整月份的收支，請回健檢選擇較晚的資料日期")
    return {"scope": period, "actual": result["actual"], "savings": result["savings"]["amount"], "goal": result["plan"]["goal"]}


def reset() -> None:
    with LOCK:
        write({"categories": {}, "plans": {}})
