"""個人申請狀態機：確認快照、失效判斷、草稿、文件與冪等送件。"""
from copy import deepcopy
import hashlib
import json
import re
from uuid import uuid4

from ...state import ActionError, NeedConfirm
from ..personal_finance import budget as finance_budget
from ..personal_finance import preferences as finance_preferences
from . import agent, cases, engine
from . import session as state

MODULE = "personal-loan"
STEPS = (
    ("basic", "試算資料"),
    ("plans", "還款壓力與方案"),
    ("docs", "申請草稿與文件"),
    ("submit", "確認送出"),
)
IDS = [s[0] for s in STEPS]


def get() -> dict:
    return state.get()["personal"]


def begin() -> None:
    s = state.get()
    if not s["started"]:
        s["started"] = True
        state.audit("客戶", "開始個人信貸")


QUESTIONS = {
    "purpose": "請問本次借款的用途為何？",
    "amount": "請問您預計借款的金額為何？",
    "income": "請問您每月的實領收入為何？",
    "expenses": "請問您每月的生活支出為何？請先排除貸款還款。",
    "existing": "請問您現有貸款的每月還款合計為何？若無，可填 0。",
    "buffer": "請問您每月希望至少保留多少生活緩衝？",
    "applicant": "請填寫本次申請使用的虛構姓名。",
    "contact": "請填寫模擬聯絡方式。",
}

FIELD_HELP = {
    "amount": (r"預計借款|借款金額", "請填寫本次用途原先需要的總金額。可延後的部分另填於「可延後支出」。"),
    "income": (r"實領|收入", "請填寫扣除稅費後每月實際領取的金額。"),
    "expenses": (r"支出|生活費", "請填房租、伙食等每月生活支出，現有貸款另外計入。"),
    "existing": (r"既有貸款|既有月付|貸款月付", "請合計您目前各筆貸款的每月還款金額。沒有貸款可填 0。"),
    "buffer": (r"緩衝|預備金", "生活緩衝是扣除生活支出和所有貸款月付後，您希望每個月至少留下的金額。"),
    "deferred": (r"延後", "請填寫本次用途可暫緩的支出，試算會比較減少這筆本金後的月付與結餘。"),
    "months": (r"期數|還款期間", "期數是借款的還款月數。比較時也可查看改變期數會如何影響總利息。"),
}


def missing() -> str | None:
    p = get()
    keys = engine.BASIC if not p["draft"] else ["applicant", "contact"]
    return next((k for k in keys if p["values"].get(k) is None or p["values"].get(k) == ""), None)


def ask() -> None:
    key = missing()
    if key:
        options = {"purpose": state.PURPOSE_OPTIONS, "existing": ["沒有既有貸款"]}.get(key)
        state.say(QUESTIONS[key], options=options)
    elif status("plans") == "done":
        if not docs_ready():
            state.say("請在文件清單載入本次申請的模擬收入證明。")
        else:
            state.say("請按「下一步」確認申請資料及附件。")
    else:
        state.say("試算資料已齊備。請按「下一步」比較方案。")


def inputs(step: str):
    p = get()
    basic = {k: p["values"].get(k) for k in engine.BASIC + ["deferred", "months"]}
    if step == "basic":
        return basic
    plan = {"basic": basic, "income_drop": p["values"].get("income_drop"), "selected": p["selected"], "policy": engine.policy()}
    if p.get("budget"):
        plan["budget"] = p["budget"]
    if step == "plans":
        return plan
    return plan | {"applicant": p["values"].get("applicant"), "contact": p["values"].get("contact"), "docs": p["docs"]}


def status(step: str) -> str:
    signed = state.get()["signed"]
    return "todo" if step not in signed else "done" if signed[step] == inputs(step) else "stale"


def frontier() -> str:
    return next((key for key in IDS if status(key) != "done"), "submit")


def changed() -> None:
    get()["pending"] = None
    # 已確認草稿保留供比對，不讓變更悄悄覆蓋已確認內容。
    if IDS.index(state.get()["at"]) > IDS.index(frontier()):
        state.get()["at"] = frontier()


def update(values: dict, source: str = "user") -> None:
    p = get()
    values = engine.validate(values, p["values"])
    if not p["draft"] and any(k in values for k in ("applicant", "contact")):
        raise ActionError("請選定方案後再提供申請資料")
    if all(p["values"].get(k) == v for k, v in values.items()):
        return
    p["values"].update(values)
    p["sources"].update({k: source for k in values})
    changed()
    state.audit("客戶" if source == "user" else "客戶確認 AI 帶入", "更新個人申請資料", "、".join(engine.LABELS[k] for k in values))


def plans() -> list[dict]:
    return engine.compare(get()["values"])


def cashflow(loan: dict) -> dict | None:
    p = get()
    context = p.get("budget")
    if not context:
        return None
    values = p["values"]
    savings = min(context["savings"], values["expenses"])
    as_of = context["scope"]["end"]
    goal = context["goal"]
    current_net = values["income"] - values["expenses"] - values["existing"]
    return {
        "savings": savings,
        "scenarios": [
            {"label": "目前實際收支", "before": current_net, "after": loan["baseline"],
             "goal_before": finance_budget.goal_result(goal, current_net, as_of),
             "goal_after": finance_budget.goal_result(goal, current_net, as_of, loan)},
            {"label": "節省方案生效後", "before": engine.money(current_net + savings),
             "after": engine.pressure(loan, values | {"expenses": values["expenses"] - savings}),
             "goal_before": finance_budget.goal_result(goal, current_net + savings, as_of),
             "goal_after": finance_budget.goal_result(goal, current_net + savings, as_of, loan)},
        ],
    }


def import_budget(value: dict, confirm: bool) -> None:
    p = get()
    if state.get()["at"] != "basic":
        raise ActionError("請回到試算資料再帶入收支")
    if not confirm:
        snapshot = finance_preferences.for_loan(value.get("scope"))
        actual = snapshot["actual"]
        period = actual["scope"]
        token = uuid4().hex
        p["pending"] = {"action": "import_budget", "token": token, "budget": snapshot}
        state.save()
        raise NeedConfirm({"action": "import_budget", "title": "確認帶入收支資料", "lines": [
            f"{actual['source']}｜{actual['account']}",
            f"同一帳戶範圍最近一個完整月（{period['start']} 至 {period['end']}）",
            f"每月實領 {engine.wan(actual['income'])}、生活支出 {engine.wan(actual['living'])}、既有月付 {engine.wan(actual['debt'])}。",
            "可在表單校正數值。節省方案另列為預估情境。",
        ], "params": {"token": token}})

    pending = p["pending"]
    if not pending or pending["action"] != "import_budget" or pending["token"] != value.get("token"):
        raise ActionError("收支帶入確認已失效，請重新檢視來源")
    snapshot = pending["budget"]
    actual = snapshot["actual"]
    begin()
    p["budget"] = snapshot
    update({"income": actual["income"], "expenses": actual["living"], "existing": actual["debt"]})
    changed()
    state.audit("客戶", "確認帶入帳本收支", actual["scope"]["end"])
    ask()


def selected() -> dict | None:
    return next((p for p in plans() if p["code"] == get()["selected"]), None)


def explanation() -> str:
    rows = plans()
    if not rows:
        return "請先補齊試算資料。"
    parts = [f"每月收入減少 {engine.wan(rows[0]['stress']['income_drop'])}後，各方案月付維持原值。"]
    for p in rows:
        t = p["stress"]
        parts.append(f"{engine.wan(p['amount'])}方案月付 {engine.wan(p['monthly_payment'])}，月底結餘 {engine.wan(t['remaining'])}，{t['verdict']}（設定 {engine.wan(t['buffer'])}）。")
    return "\n".join(parts)


def draft_form() -> dict:
    p, v, loan = get(), get()["values"], selected()
    if not loan:
        raise ActionError("請先選擇方案")
    return {"bank": "示範銀行", "branch": "個人信貸", "title": "個人信貸申請草稿",
            "case_no": p["case_id"] or "尚未送出", "date": state.DEMO_DATE,
            "blocks": [{"type": "fields", "heading": "申請摘要", "rows": [
                ["申請人", v.get("applicant") or "待補"], ["聯絡方式", v.get("contact") or "待補"],
                ["借款用途", v["purpose"]], ["所選方案", loan["name"]], ["申請金額", engine.wan(loan["amount"])],
                ["還款期數", f"{loan['months']} 個月"], ["模擬年利率", f"{loan['annual_rate'] * 100:g}%"],
                ["每月還款", engine.wan(loan["monthly_payment"])], ["總還款金額", engine.wan(loan["total_repayment"])]]},
                {"type": "fields", "heading": "已確認財務資料與壓力試算", "rows": [
                    *[[engine.LABELS[k], engine.wan(v[k])] for k in ("income", "expenses", "existing", "buffer")],
                    ["正常收入月底結餘", engine.wan(loan["baseline"]["remaining"])],
                    ["收入減少情境", engine.wan(loan["stress"]["income_drop"])],
                    ["情境月底結餘", engine.wan(loan["stress"]["remaining"])], ["緩衝判定", loan["stress"]["verdict"]]]}],
            "sign": ["客戶確認", "行員審閱"]}


def attachment_form() -> dict:
    p = get()
    if "PL-INCOME" not in p["docs"]:
        raise ActionError("請先載入模擬收入文件")
    doc = p["docs"]["PL-INCOME"]
    return {"bank": "示範銀行", "branch": "模擬附件", "title": "收入證明（模擬）", "case_no": p["case_id"] or "尚未送出",
            "date": state.DEMO_DATE, "blocks": [{"type": "fields", "heading": "示範文件內容", "rows": [
                ["檔案名稱", doc["file"]], ["每月實領收入", engine.wan(doc["income"])], ["資料性質", "客戶確認的模擬收入證明，未連線查證"]]}], "sign": ["行員核對"]}


def docs_ready() -> bool:
    p = get()
    return bool(p["values"].get("applicant") and p["values"].get("contact") and p["docs"].get("PL-INCOME", {}).get("income") == p["values"]["income"])


def package() -> dict:
    return {"module": MODULE, "application": deepcopy(get()["values"]), "selected_plan": selected(), "comparison": plans(),
            "draft": draft_form(), "attachments": [deepcopy(d) for d in get()["docs"].values()],
            "attachment_forms": {"PL-INCOME": attachment_form()}, "calculation_source": engine.policy()}


def fingerprint() -> str:
    return hashlib.sha256(json.dumps(inputs("submit"), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def submit(value: dict, confirm: bool) -> None:
    p = get()
    token = str(value.get("token") or "")
    if p["case_id"] and not confirm:
        return
    existing = cases.by_token(token) if confirm and token else None
    if existing:
        if p["case_id"] == existing["case_id"] or (p["pending"] and p["pending"].get("token") == token):
            p["case_id"] = existing["case_id"]
            p["draft"] = existing["draft"]
            state.get()["stage"] = "submitted"
            return
        raise ActionError("此確認不屬於目前申請")
    if p["case_id"]:
        raise ActionError("申請已送出")
    if any(status(k) != "done" for k in IDS[:-1]) or not docs_ready():
        raise ActionError("請先完成資料、方案與文件的重新確認")
    if not confirm:
        digest = fingerprint()
        pending = p["pending"]
        if not pending or pending.get("fingerprint") != digest:
            pending = p["pending"] = {"action": "submit", "token": uuid4().hex, "fingerprint": digest}
            state.save()
        loan = selected()
        raise NeedConfirm({"action": "submit", "title": "確認送出模擬申請", "lines": [
            f"用途：{p['values']['purpose']}；金額：{engine.wan(loan['amount'])}；{loan['months']} 個月。",
            f"月付 {engine.wan(loan['monthly_payment'])}，總還款 {engine.wan(loan['total_repayment'])}。",
            "送出後建立模擬案件，狀態為「待銀行審查」。"], "params": {"token": pending["token"]}})
    pending = p["pending"]
    if not pending or pending.get("action") != "submit" or pending["token"] != token or pending["fingerprint"] != fingerprint():
        raise ActionError("申請資料或確認已變更，請重新檢視送件確認卡")
    case = cases.create(token, package())
    p["case_id"] = case["case_id"]
    p["draft"] = case["draft"]
    state.get()["stage"] = "submitted"
    state.audit("客戶", "確認送出個人信貸模擬申請", case["case_id"])
    state.say(f"模擬申請已送出。案件編號 {case['case_id']}，目前待銀行審查。")


def event(name: str, value: dict, confirm: bool) -> None:
    p, s = get(), state.get()
    if name == "new_chat":
        state.new_conversation(confirm)
        return
    if name == "resume":
        index = value.get("index")
        if type(index) is not int:
            raise ActionError("查無此申請")
        state.resume(index)
        return
    if name == "toggle" and s["stage"] == "submitted" and value.get("panel") == "submitted":
        p["receipt_open"] = not p.get("receipt_open", True)
        return
    if name == "submit":
        submit(value, confirm)
        return
    if s["stage"] == "submitted":
        raise ActionError("申請已送出，請開啟新對話建立另一筆申請")
    if name == "field":
        if not s["started"]:
            raise ActionError("請先開始個人信貸對話")
        update({str(value.get("key")): value.get("value")})
    elif name == "demo":
        if s["at"] != "basic":
            raise ActionError("請回到試算資料再帶入示範案例")
        begin()
        sample = engine.policy()["demo"] | {"income_drop": None}
        if p.get("budget"):
            for key in ("income", "expenses", "existing"):
                sample.pop(key)
        update(sample)
        state.say("已帶入翻修示範案例。請檢視試算資料，再按下一步比較方案。")
    elif name == "import_budget":
        import_budget(value, confirm)
    elif name == "apply_fields":
        pending = p["pending"]
        if not confirm or not pending or pending.get("action") != name or pending["token"] != value.get("token"):
            raise ActionError("資料帶入確認已失效，請重新提供資料")
        update(pending["values"], "ai")
        p["pending"] = None
        if state.get()["at"] == "plans":
            state.say(explanation())
        else:
            ask()
    elif name in ("goto", "open", "back"):
        if name == "back":
            target = IDS[max(0, IDS.index(s["at"]) - 1)]
        else:
            target = str(value.get("step") if name == "goto" else value.get("panel"))
        if target not in IDS or IDS.index(target) > IDS.index(frontier()):
            raise ActionError("請依序確認前一步資料")
        s["at"] = target
    elif name == "select":
        if status("basic") != "done" or value.get("code") not in [x["code"] for x in plans()]:
            raise ActionError("請先確認試算資料，再選擇方案")
        if p["selected"] != value["code"]:
            p["selected"] = value["code"]
            changed()
            state.audit("客戶", "選擇個人信貸方案", p["selected"])
    elif name == "load":
        if status("plans") != "done" or value.get("code") != "PL-INCOME":
            raise ActionError("請先確認方案，再補齊文件")
        p["docs"]["PL-INCOME"] = {"code": "PL-INCOME", "file": "收入證明_模擬.txt", "income": p["values"]["income"],
                                     "simulation": True, "loaded_at": state.now()}
        changed()
        state.audit("客戶", "載入模擬收入文件")
    elif name == "next":
        step = s["at"]
        if step == "basic" and not engine.complete(p["values"]):
            raise ActionError("請補齊試算資料")
        if step == "plans" and (status("basic") != "done" or not selected()):
            raise ActionError("請確認試算資料並選擇方案")
        if step == "docs" and (status("plans") != "done" or not docs_ready()):
            raise ActionError("請補齊姓名、聯絡方式與有效的模擬收入文件")
        if step == "submit":
            raise ActionError("請使用送出申請按鈕")
        s["signed"][step] = deepcopy(inputs(step))
        if step in ("plans", "docs"):
            p["draft"] = draft_form()
        s["at"] = frontier()
        state.audit("客戶", f"確認個人申請步驟：{dict(STEPS)[step]}")
        state.say({"basic": explanation() + "\n請選擇方案，再按下一步產生草稿。", "plans": "已依確認方案產生申請草稿。請補齊申請人、聯絡方式及模擬收入文件。", "docs": "申請資料與文件已確認。請檢視完整草稿後送出模擬申請。"}[step], step=step)
    else:
        raise ActionError("查無此動作")


def chat(text: str) -> dict | None:
    p = get()
    if state.get()["stage"] == "submitted":
        state.say(f"案件 {p['case_id']} 目前待銀行審查。")
        return None
    begin()
    if re.search(r"是什麼|怎麼填|如何填|要填|怎麼算|是指|什麼意思", text):
        for key, (pattern, answer) in FIELD_HELP.items():
            if re.search(pattern, text):
                state.say(answer)
                if state.get()["at"] == "basic":
                    return {"focus": {"panel": "basic", "component": "basic", "field": key}}
                return None
    if p["draft"] and re.search(r"缺什麼|缺哪些|需要.*(?:文件|補件)|還要.*(?:文件|補件)", text):
        ask()
        return None
    if re.search(r"模擬利率|年利率多少|開辦費|怎麼還款", text):
        policy = engine.policy()
        state.say(f"本次以年利率 {policy['annual_rate'] * 100:g}% 試算，採本息平均攤還。模擬開辦費為 {engine.wan(policy['fee'])}。")
        return None
    if "送出" in text:
        try:
            submit({}, False)
        except NeedConfirm as exc:
            return {"confirm": exc.payload}
    values = agent.collect(text, p["values"], missing())
    if values:
        values = engine.validate(values, p["values"])
        if not p["draft"]:
            values = {k: v for k, v in values.items() if k not in ("applicant", "contact")}
        if values:
            token = uuid4().hex
            p["pending"] = {"action": "apply_fields", "token": token, "values": values}
            state.say("已整理您提供的資料，請確認後帶入可編輯摘要。")
            lines = []
            for key, value in values.items():
                shown = value if isinstance(value, str) else f"{value} 個月" if key == "months" else engine.wan(value)
                lines.append(f"{engine.LABELS[key]}：{shown}")
            return {"confirm": {"action": "apply_fields", "title": "確認帶入資料", "lines": lines, "params": {"token": token}}}
    if state.get()["at"] == "plans":
        state.say(explanation())
    else:
        ask()
    return None
