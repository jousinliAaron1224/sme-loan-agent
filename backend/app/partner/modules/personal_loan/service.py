"""個人申請狀態機：確認快照、失效判斷、草稿、文件與冪等送件。"""
from copy import deepcopy
import hashlib
import json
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
    "applicant": "請填寫申請人姓名。",
    "contact": "請填寫聯絡方式。",
}

FIELD_HELP = {
    "purpose": "借款用途是這筆資金的主要用途，例如居家翻修或進修。",
    "amount": "預計借款金額是您為這次用途打算借的本金。可暫緩的費用可以填在「可延後支出」。",
    "income": "每月實領收入是扣除稅費後，您每月實際領取的收入。",
    "expenses": "生活支出包括房租、餐費等每月開銷。既有貸款月付另填。",
    "existing": "既有貸款月付是您目前各筆貸款每月還款的合計。沒有貸款可填 0。",
    "buffer": "生活緩衝是扣除生活支出、既有貸款及這筆新貸款的月付後，您希望每個月至少留下的金額。",
    "deferred": "可延後支出是這次可以暫緩的費用。試算會比較先借較少本金時的月付與結餘。",
    "months": "還款期數是預計把貸款分幾個月還清。期數會影響月付與總利息。",
    "income_drop": "每月減少收入用來試算收入下滑後剩下多少。已選方案的月付維持原值。",
    "applicant": "選定方案後，請填寫申請人姓名。",
    "contact": "選定方案後，請填寫銀行可聯絡您的電話或電子郵件。",
}

PLAN_HELP = {
    "monthly_payment": ("monthly_payment", "月付是這筆新貸款每月需繳的本金與利息。"),
    "interest": ("total_interest", "總利息是整段還款期間預計支付的利息合計，開辦費另列。"),
    "total_repayment": ("total_repayment", "總還款是整段期間繳付的本金與利息合計，開辦費另列。"),
    "remaining": ("remaining", "月底結餘是實領收入扣除生活支出、既有貸款月付及這筆新貸款的月付後剩下的金額。"),
}


def yuan(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".") + " 元"


def answer_question(topic: str) -> str:
    s, p = state.get(), get()
    values = p["values"]
    if topic == "status":
        if p["case_id"]:
            return f"案件 {p['case_id']} 目前待銀行審查。"
        if not s["started"]:
            return "目前尚未開始申請。可先告訴我借款用途與預計金額。"
        step = frontier()
        action = {"basic": "請填妥試算資料，再比較方案。", "plans": "請選擇方案並確認試算。",
                  "docs": "請補齊申請資料和收入證明。", "submit": "請查看確認卡，再確認送出。"}[step]
        return f"目前進度為「{dict(STEPS)[step]}」。{action}"
    if topic == "documents":
        if not p["draft"]:
            return "選定方案後，請填寫申請人姓名、聯絡方式並備妥收入證明。試算階段可以先比較還款。"
        missing_items = [engine.LABELS[key] for key in ("applicant", "contact") if not values.get(key)]
        if p["docs"].get("PL-INCOME", {}).get("income") != values.get("income"):
            missing_items.append("與目前收入相符的收入證明")
        return f"這筆申請還需要{'、'.join(missing_items)}。" if missing_items else "申請資料與收入證明已備齊。"
    if topic in ("rate", "fee"):
        policy = engine.policy()
        return f"本次採本息平均攤還，試算年利率 {policy['annual_rate'] * 100:g}%，開辦費 {yuan(policy['fee'])}。"
    if topic == "amortization":
        return ("本息平均攤還把本金與利息合併成每月大致相同的還款金額。剛開始未還本金較多，月付中的利息也較多。"
                "本金逐月減少後，利息會下降，月付中用於還本金的金額會增加。最後一期按剩餘本金及利息結清。")
    if topic == "comparison":
        scenarios = plans()
        if len(scenarios) < 2:
            return "請先補齊試算資料，我就能比較方案的借款金額、月付、總利息及還款後能保留的生活緩衝。"
        drop = scenarios[0]["stress"]["income_drop"]
        income = f"這次以每月收入減少 {yuan(drop)} 試算。" if drop else "這次以目前收入試算。"
        lines = [f"{income}您希望每月至少保留 {yuan(scenarios[0]['baseline']['buffer'])}。"]
        for row in scenarios:
            active = row["stress"] if drop else row["baseline"]
            lines.append(f"{row['name']}借款 {yuan(row['amount'])}，分 {row['months']} 個月，"
                         f"月付 {yuan(row['monthly_payment'])}，總利息 {yuan(row['total_interest'])}。{row['reason']}"
                         f"月底結餘 {yuan(active['remaining'])}，{active['verdict']}。")
        return "\n".join(lines)
    if topic == "other":
        return "可以再說明您想了解的欄位或試算結果嗎？我可以解釋生活緩衝、月付、總利息，也能查看目前進度。"

    value = values.get(topic)
    if topic in FIELD_HELP and topic not in ("buffer", "months"):
        if value is None or (topic == "income_drop" and value == 0):
            return FIELD_HELP[topic]
        amount = value if isinstance(value, str) else yuan(value)
        return f"{FIELD_HELP[topic]}目前資料為 {amount}。"

    rows = plans()
    matching = [row for row in rows if row["code"] == p["selected"]]
    rows = matching or rows
    if topic == "buffer":
        reply = FIELD_HELP[topic]
        if value is not None:
            reply += f"目前希望保留 {yuan(value)}。"
        for row in rows:
            stress = row["stress"] if row["stress"]["income_drop"] else row["baseline"]
            scenario = "收入減少後" if stress["income_drop"] else "依目前收入"
            reply += f"{scenario}，{row['name']}的月底結餘為 {yuan(stress['remaining'])}，{stress['verdict']}。"
        return reply
    if topic == "months":
        terms = [f"{row['name']}為 {row['months']} 個月" for row in rows]
        if not terms and value is not None:
            terms = [f"目前期數為 {value} 個月"]
        return FIELD_HELP[topic] + ("、".join(terms) + "。" if terms else "")
    key, definition = PLAN_HELP[topic]
    if not rows:
        return definition + "補齊試算資料後，就能查看各方案的金額。"
    if key == "remaining":
        amounts = [f"{row['name']}為 {yuan(row['baseline'][key])}" for row in rows]
        return definition + "依目前收入，" + "、".join(amounts) + "。"
    amounts = [f"{row['name']}為 {yuan(row[key])}" for row in rows]
    return definition + "、".join(amounts) + "。"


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
            state.say("請在文件清單載入收入證明。")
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
            f"收支期間 {period['start']} 至 {period['end']}",
            f"每月實領 {engine.wan(actual['income'])}、生活支出 {engine.wan(actual['living'])}、既有月付 {engine.wan(actual['debt'])}。",
            "可在試算資料中調整。",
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
    drop = rows[0]["stress"]["income_drop"]
    parts = [f"每月收入減少 {engine.wan(drop)}後，各方案月付維持原值。"] if drop else []
    for p in rows:
        t = p["stress"] if drop else p["baseline"]
        parts.append(f"{engine.wan(p['amount'])}方案月付 {engine.wan(p['monthly_payment'])}，月底結餘 {engine.wan(t['remaining'])}，{t['verdict']}（設定 {engine.wan(t['buffer'])}）。")
    return "\n".join(parts)


def draft_form() -> dict:
    p, v, loan = get(), get()["values"], selected()
    if not loan:
        raise ActionError("請先選擇方案")
    stress = loan["stress"]
    scenario = [["收入減少情境", engine.wan(stress["income_drop"])], ["情境月底結餘", engine.wan(stress["remaining"])]] if stress["income_drop"] else []
    return {"bank": "AI 金融夥伴", "branch": "個人信貸", "title": "個人信貸申請草稿",
            "case_no": p["case_id"] or "尚未送出", "date": state.DEMO_DATE,
            "blocks": [{"type": "fields", "heading": "申請摘要", "rows": [
                ["申請人", v.get("applicant") or "待補"], ["聯絡方式", v.get("contact") or "待補"],
                ["借款用途", v["purpose"]], ["所選方案", loan["name"]], ["申請金額", engine.wan(loan["amount"])],
                ["還款期數", f"{loan['months']} 個月"], ["試算年利率", f"{loan['annual_rate'] * 100:g}%"],
                ["每月還款", engine.wan(loan["monthly_payment"])], ["總還款金額", engine.wan(loan["total_repayment"])]]},
                {"type": "fields", "heading": "已確認財務資料與壓力試算", "rows": [
                    *[[engine.LABELS[k], engine.wan(v[k])] for k in ("income", "expenses", "existing", "buffer")],
                    ["正常收入月底結餘", engine.wan(loan["baseline"]["remaining"])],
                    *scenario, ["緩衝判定", stress["verdict"]]]}],
            "sign": ["客戶確認", "行員審閱"]}


def attachment_form() -> dict:
    p = get()
    if "PL-INCOME" not in p["docs"]:
        raise ActionError("請先載入收入證明")
    doc = p["docs"]["PL-INCOME"]
    return {"bank": "AI 金融夥伴", "branch": "個人信貸", "title": "收入證明範例", "case_no": p["case_id"] or "尚未送出",
            "date": state.DEMO_DATE, "blocks": [{"type": "fields", "heading": "文件內容", "rows": [
                ["檔案名稱", doc["file"]], ["每月實領收入", engine.wan(doc["income"])]]}], "sign": ["行員核對"]}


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
        ], "params": {"token": pending["token"]}})
    pending = p["pending"]
    if not pending or pending.get("action") != "submit" or pending["token"] != token or pending["fingerprint"] != fingerprint():
        raise ActionError("申請資料或確認已變更，請重新檢視送件確認卡")
    case = cases.create(token, package())
    p["case_id"] = case["case_id"]
    p["draft"] = case["draft"]
    state.get()["stage"] = "submitted"
    state.audit("客戶", "確認送出個人信貸模擬申請", case["case_id"])
    state.say(f"申請已送出。案件編號 {case['case_id']}，目前待銀行審查。")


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
        p["docs"]["PL-INCOME"] = {"code": "PL-INCOME", "file": "收入證明範例.txt", "income": p["values"]["income"],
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
            raise ActionError("請補齊姓名、聯絡方式與有效的收入證明")
        if step == "submit":
            raise ActionError("請使用送出申請按鈕")
        s["signed"][step] = deepcopy(inputs(step))
        if step in ("plans", "docs"):
            p["draft"] = draft_form()
        s["at"] = frontier()
        state.audit("客戶", f"確認個人申請步驟：{dict(STEPS)[step]}")
        state.say({"basic": explanation() + "\n請選擇方案，再按下一步產生草稿。", "plans": "請補齊申請人姓名、聯絡方式及收入證明。", "docs": "請檢視申請草稿後送出。"}[step], step=step)
    else:
        raise ActionError("查無此動作")


def chat(text: str) -> dict | None:
    p = get()
    intent = agent.interpret(text, p["values"], missing())
    if topic := intent.get("question"):
        state.say(answer_question(topic))
        s = state.get()
        if s["started"] and s["stage"] != "submitted" and s["at"] == "basic" and topic in engine.BASIC + ["deferred", "months"]:
            return {"focus": {"panel": "basic", "component": "basic", "field": topic}}
        return None
    if state.get()["stage"] == "submitted":
        state.say(f"案件 {p['case_id']} 目前待銀行審查。")
        return None
    begin()
    if "送出" in text:
        try:
            submit({}, False)
        except NeedConfirm as exc:
            return {"confirm": exc.payload}
    values = intent["fields"]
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
