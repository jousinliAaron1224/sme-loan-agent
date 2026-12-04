"""所有會改變案件狀態的動作。寫入動作（送出、退回、送審、轉真人、補件回覆）要 confirm=True，並寫稽核日誌。"""
from __future__ import annotations

import re

from . import state
from .engine import assess, crossval, documents, guarantee, products, store
from .engine.text import clean_text, wan
from .state import EDITABLE, QUESTIONS, STAGES, ActionError

OWNER, RM, AI = "企業主", "行員", "AI 助理"
QUESTION_TEXT = {
    "purpose": "這筆錢主要要用在哪裡？", "amount": "大概需要多少錢？", "industry": "你的公司是做什麼的？",
    "years": "公司成立多久了？", "collateral": "有沒有房子、土地或定存可以當擔保？",
}
PREFILLABLE = {"D01": "授信申請書", "D07": "同一關係人資料表", "D09": "信保送保申請書"}


class NeedConfirm(Exception):
    def __init__(self, payload: dict):
        self.payload = payload


def _confirm(confirm: bool, title: str, lines: list[str], action: str, params: dict | None = None) -> None:
    if not confirm:
        raise NeedConfirm({"action": action, "title": title, "lines": lines, "params": params or {}})


def _case(case_id: str) -> tuple[dict, dict, dict]:
    s = state.case(case_id)
    eff = assess.effective_case(case_id, s)
    return s, eff, store.borrower(eff["customer_id"])


def _editable(s: dict) -> None:
    if s["stage"] not in EDITABLE:
        raise ActionError("案件已經送給行員，要修改請找真人行員")


# ---------- 問答 ----------
def options(case_id: str, key: str) -> list[dict]:
    b = store.borrower(store.case(case_id)["customer_id"])
    years = int(state.DEMO_DATE[:4]) - b["founded_year"]
    if key == "purpose":
        return [{"label": v, "value": k} for k, v in store.purpose_labels().items()]
    if key == "amount":
        return [{"label": wan(a), "value": a} for a in (1_000_000, 3_000_000, 5_000_000, 10_000_000)]
    if key == "industry":
        labels = [b["industry_label"]] + [v["label"] for v in store.policy()["industries"].values()
                                          if v["label"] != b["industry_label"]]
        return [{"label": x, "value": x} for x in labels[:5]]
    if key == "years":
        return [{"label": f"{years} 年（{b['founded_year']} 年成立）", "value": years}] + [
            {"label": t, "value": v} for t, v in (("未滿 1 年", 0), ("1–5 年", 3), ("5 年以上", 8)) if v != years][:3]
    return [{"label": "沒有", "value": False}, {"label": "有", "value": True}]


def next_question(case_id: str) -> str | None:
    a = state.case(case_id)["answers"]
    return next((q for q in QUESTIONS if q not in a), None)


def greet(case_id: str) -> None:
    b = store.borrower(store.case(case_id)["customer_id"])
    surname = clean_text(b["responsible_person"]["name"])[0]
    state.say(case_id, f"{surname}老闆你好，我是華南的 AI 申貸助理，最後是否核貸由行員決定。")
    state.say(case_id, QUESTION_TEXT["purpose"])


def answer_label(case_id: str, key: str, value) -> str:
    if key == "amount":
        return wan(value)
    return next((o["label"] for o in options(case_id, key) if o["value"] == value), str(value))


def _validate(key: str, value):
    if key == "purpose" and value not in store.purpose_labels():
        raise ActionError("請選一個資金用途")
    if key == "amount":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 10_000 <= value <= 100_000_000:
            raise ActionError("金額請填 1 萬到 1 億之間")
        return int(value)
    if key == "years":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 150:
            raise ActionError("成立年數請填 0 以上的數字")
        return int(value)
    if key == "collateral":
        return bool(value)
    if key == "industry":
        return str(value)[:30]
    return value


def save_answers(case_id: str, answers: dict) -> dict:
    s, _, _ = _case(case_id)
    _editable(s)
    if s["stage"] != "consult":
        raise ActionError("已經選好方案，要調整金額請到「方案」")
    got = {k: _validate(k, v) for k, v in answers.items() if k in QUESTIONS and v is not None}
    s["answers"].update(got)
    if "amount" in got:
        s["requested_amount"] = got["amount"]
    if "purpose" in got:
        capex = got["purpose"] in ("capex", "green")
        s["facility_type"] = "capex" if capex else "working_capital"
        base = store.case(case_id)
        if base["facility_type"] != s["facility_type"]:
            s["purpose_code"] = "equipment" if capex else "payroll_and_operations"
            s["purpose_text"] = store.purpose_labels()[got["purpose"]]
    for k, v in got.items():
        state.audit(case_id, OWNER, f"回答：{QUESTION_TEXT[k]}{answer_label(case_id, k, v)}")
    return got


def profile(case_id: str) -> dict | None:
    s, eff, b = _case(case_id)
    if next_question(case_id):
        return None
    a = s["answers"]
    return {"purpose": a["purpose"], "amount": s["requested_amount"] or a["amount"], "years": a["years"],
            "has_collateral": a["collateral"], "employees": b["employees"], "is_sme": b["is_sme"],
            "tenor_months": s["tenor_months"] or store.case(case_id)["tenor_months"]}


def recommend(case_id: str) -> list[dict]:
    p = profile(case_id)
    return products.match(store.products(), p) if p else []


def after_answers(case_id: str) -> str:
    """問答後的下一句。問完就推薦。"""
    q = next_question(case_id)
    if q:
        return QUESTION_TEXT[q]
    n = recommend(case_id)
    state.audit(case_id, AI, f"比對方案，推薦 {len(n)} 個", "方案目錄")
    if not n:
        return "目前的條件沒有比對到方案，按「找真人行員」，由行員幫你看。"
    return f"有 {len(n)} 個方案適合你，選一個開始準備。"


def answer(case_id: str, key: str, value) -> None:
    if key not in QUESTIONS:
        raise ActionError("沒有這個問題")
    got = save_answers(case_id, {key: value})
    state.say(case_id, answer_label(case_id, key, got[key]), who="owner")
    state.say(case_id, after_answers(case_id))


def restart(case_id: str) -> None:
    s = state.case(case_id)
    if s["stage"] not in ("consult", "prepare"):
        raise ActionError("案件已經送出，不能重新選方案")
    s.update(stage="consult", product_code=None, answers={}, docs={}, requested_amount=None, tenor_months=None,
             purpose_text=None, facility_type=None, purpose_code=None, consent=False)
    state.say(case_id, QUESTION_TEXT["purpose"])


# ---------- 方案與試算 ----------
def estimate(code: str, amount: int, months: int) -> dict:
    p = store.product(code)
    if p is None:
        raise ActionError("查不到這個方案，請找真人行員")
    try:
        return guarantee.estimate(p, int(amount), int(months))
    except ValueError as exc:
        raise ActionError(str(exc)) from exc


def select_product(case_id: str, code: str) -> None:
    s, _, _ = _case(case_id)
    if s["stage"] not in ("consult", "prepare"):
        raise ActionError("案件已經送出，不能換方案")
    p = next((x for x in recommend(case_id) if x["code"] == code), None)
    if p is None:
        raise ActionError("這個方案不符合目前的條件")
    s["product_code"], s["stage"] = code, "prepare"
    s["requested_amount"] = s["requested_amount"] or s["answers"]["amount"]
    s["tenor_months"] = p["estimate"]["months"]
    state.audit(case_id, OWNER, f"選擇方案 {code} {p['name']}", "方案目錄")
    n = checklist(case_id)
    state.say(case_id, f"好，準備 {n['total']} 份文件，銀行表格我可以幫你填。", view="docs")


def set_terms(case_id: str, amount: int | None = None, months: int | None = None) -> None:
    s, eff, _ = _case(case_id)
    _editable(s)
    if not s["product_code"]:
        raise ActionError("請先選方案")
    est = estimate(s["product_code"], amount or eff["requested_amount"], months or eff["tenor_months"])
    s["requested_amount"], s["tenor_months"] = est["amount"], est["months"]
    s["answers"]["amount"] = est["amount"]
    if "D01" in s["docs"]:
        s["docs"].pop("D01")  # 申請表的金額變了，要重新確認
    if "D09" in s["docs"] and s["docs"]["D09"].get("prefilled"):
        s["docs"].pop("D09")
    state.audit(case_id, OWNER, f"調整為 {wan(est['amount'])}、{est['months']} 個月")


# ---------- 文件 ----------
def checklist(case_id: str) -> dict:
    s, eff, _ = _case(case_id)
    return assess.doc_list(eff, s["docs"])


def load_documents(case_id: str, code: str | None = None) -> None:
    """載入模擬檔。code 沒給＝載入企業主手邊的整包；給了＝補這一份。"""
    s, _, _ = _case(case_id)
    _editable(s)
    if not s["product_code"]:
        raise ActionError("請先選方案")
    up = store.load("demo/uploads.json")
    items = {i["code"]: i for i in checklist(case_id)["items"]}
    if code is None:
        loaded = [c for c in up["bulk"] if c in items and items[c]["status"] == "missing"]
        for c in loaded:
            s["docs"][c] = dict(up["bulk"][c])
    else:
        if code not in items:
            raise ActionError("這件不需要這份文件")
        if code in PREFILLABLE:
            s["docs"][code] = {"file": f"{PREFILLABLE[code]}.pdf", "date": state.DEMO_DATE, "prefilled": True}
        else:
            src = up["next"].get(code) or up["bulk"].get(code) or {"file": f"{items[code]['name']}.pdf"}
            s["docs"][code] = {**src, **({"periods": documents.latest_vat_periods(state.DEMO_DATE, 2)} if code == "D05" else {})}
        loaded = [code]
    names = "、".join(items[c]["plain_name"] for c in loaded)
    if not loaded:
        return
    state.audit(case_id, OWNER, f"{'確認' if code in PREFILLABLE else '載入'}：{names}", "、".join(s["docs"][c]["file"] for c in loaded))
    now = checklist(case_id)
    if code is None:
        left = [i for i in now["items"] if i["status"] != "received" and not i["prefill"]]
        msg = f"收到 {len(loaded)} 份。" + ("還差：\n" + "\n".join(f"・{i['todo']}" for i in left) if left else "")
        state.say(case_id, msg)
    elif now["complete"] and s["stage"] == "prepare":
        state.say(case_id, "文件齊了，可以做送件前體檢。", view="check")


# ---------- 體檢 ----------
def give_consent(case_id: str) -> None:
    s, _, _ = _case(case_id)
    items = {i["code"]: i for i in checklist(case_id)["items"]}
    if any(items[c]["status"] == "missing" for c in ("D04", "D05") if c in items):
        raise ActionError("先載入財報與 401 報表，才能體檢")
    if not s["consent"]:
        s["consent"] = True
        state.audit(case_id, OWNER, "同意查詢聯徵，開始體檢", "聯徵、財報、401、存摺")
        iss = [i for i in health(case_id)["issues"] if not i["rm_only"]]
        state.audit(case_id, AI, f"送件前體檢，{len(iss)} 項建議先準備", "財報、401、存摺、聯徵")
        state.say(case_id, f"體檢完成，有 {len(iss)} 件事行員可能會問，先準備好會比較順。" if iss else "體檢完成，沒有需要先準備的事。")


def health(case_id: str) -> dict:
    _, eff, _ = _case(case_id)
    return assess.run(eff)


# ---------- 送出／退回／送審 ----------
def submit(case_id: str, confirm: bool = False) -> None:
    s, eff, _ = _case(case_id)
    if s["stage"] not in ("prepare", "supplement"):
        raise ActionError("目前的階段不能送出" if s["product_code"] else "請先選方案")
    cl = checklist(case_id)
    if s["stage"] == "supplement":
        left = [t for t in s["todos"] if not t["done"]]
        if left:
            raise ActionError("還有待辦：" + "、".join(t["title"] for t in left))
    if not cl["complete"]:
        raise ActionError("還缺：" + "、".join(i["plain_name"] for i in cl["items"] if i["status"] != "received"))
    if not s["consent"]:
        raise ActionError("送出前先做體檢")
    p = store.product(s["product_code"])
    _confirm(confirm, "送出給行員", [f"{p['name']}", f"{wan(eff['requested_amount'])}・{eff['tenor_months']} 個月",
                                 f"文件 {cl['received']} 份"], "submit")
    again = s["stage"] == "supplement"
    s["stage"], s["updated"] = "rm_review", state.DEMO_DATE
    state.audit(case_id, OWNER, "補件送回行員" if again else "送出給行員", f"文件 {cl['received']} 份")
    state.say(case_id, f"已經送給{state.get()['rm_name']}，有進度我會在這裡告訴你。", view="progress")
    if again:
        _thread(case_id, "agent", "企業主已完成補件：\n" + "\n".join(
            f"・{t['rm_title']}：{t['reply'] or t['file']}" for t in s["todos"] if t["done"]))
    else:
        from . import narrate
        narrate.prepare_async(case_id)


def _todo(case_id: str, code: str) -> dict:
    plain, sup = store.documents_plain(), store.supplements()
    if code in plain:
        d = plain[code]
        item = next((i for i in checklist(case_id)["items"] if i["code"] == code), None)
        periods = "、".join(documents.plain_period(x) for x in sorted(documents.latest_vat_periods(state.DEMO_DATE, 2)[:1]))
        period = (item or {}).get("lack") or periods
        return {"code": code, "kind": "doc", "title": d["ask"].format(period=period), "where": d["where"],
                "rm_title": f"{d['name']}" + (f"（{period}）" if code == "D05" else ""), "choices": []}
    if code in sup:
        x = sup[code]
        title = x["ask"]
        if x["kind"] == "amount":
            lim = amount_limit(case_id)
            if lim is None:
                raise ActionError("這件不需要調整金額")
            title = title.format(limit=wan(lim))
        choices = [c for k in x["for"] if k in crossval.CAUSES for c in crossval.CAUSES[k]] if x["kind"] == "answer" else []
        return {"code": code, "kind": x["kind"], "title": title, "where": x["where"], "rm_title": x["name"], "choices": choices}
    raise ActionError("沒有這個補件項目")


def amount_limit(case_id: str) -> int | None:
    """週轉金申請額度高於試算需求 120% 時，建議調整到的金額（取整到萬）；不適用回 None。"""
    nd = health(case_id)["need"]
    warn = store.policy()["wc_warn_ratio"]
    if not nd["is_wc"] or not nd["request_to_cap"] or nd["request_to_cap"] <= warn:
        return None
    return int(nd["wc_cap"] * warn // 10000) * 10000


def add_todos(case_id: str, codes: list[str], note: str, at: str | None = None) -> list[dict]:
    s = state.case(case_id)
    todos = [{"id": state.next_id(), "done": False, "reply": "", "file": "", **_todo(case_id, c)} for c in dict.fromkeys(codes)]
    for t in todos:
        if t["kind"] == "doc" and t["code"] in s["docs"]:
            s["docs"].pop(t["code"])
    s["todos"] = todos
    s["returns"].append({"no": len(s["returns"]) + 1, "at": at or state.now(), "note": note,
                         "items": [{"code": t["code"], "name": t["rm_title"], "plain": t["title"], "where": t["where"]} for t in todos]})
    rm = state.get()["rm_name"]
    state.say(case_id, f"{rm}看過了，請你補 {len(todos)} 樣：\n" + "\n".join(f"・{t['title']}" for t in todos), view="progress")
    if note:
        state.say(case_id, note, who="rm")
    return todos


def return_items(case_id: str) -> list[dict]:
    """退回補件可勾的項目：AI 依體檢建議的排前面並預先勾選。"""
    s, _, _ = _case(case_id)
    iss = health(case_id)["issues"]
    sug: dict[str, list[str]] = {}
    for i in iss:
        for c in i["supplements"]:
            sug.setdefault(c, []).append(i["rm_question"])
    red = {c for i in iss if i["light"] == "red" for c in i["supplements"]}
    replied = {t["code"] for t in s["todos"] if t["done"]}
    out = []
    for i in checklist(case_id)["items"]:
        out.append({"code": i["code"], "name": i["name"], "group": "應備文件", "checked": i["status"] != "received",
                    "status": i["status"], "why": ""})
    for c, x in store.supplements().items():
        if x["kind"] == "amount" and amount_limit(case_id) is None:
            continue
        out.append({"code": c, "name": x["name"], "group": "AI 建議" if c in sug else "其他資料",
                    "checked": c in red and c not in replied, "status": "", "why": "；".join(sug.get(c, []))})
    out.sort(key=lambda r: ["AI 建議", "應備文件", "其他資料"].index(r["group"]))
    return out


def return_case(case_id: str, codes: list[str], note: str = "", confirm: bool = False) -> None:
    s, _, _ = _case(case_id)
    if s["stage"] != "rm_review":
        raise ActionError("案件不在待 RM 覆核")
    if not codes:
        raise ActionError("請勾選要補的項目")
    previews = [_todo(case_id, c) for c in dict.fromkeys(codes)]
    from .engine.text import banned_hits
    hit = banned_hits(note, store.policy()["banned_phrases"])
    if hit:
        raise ActionError("給企業主的話不能出現：" + "、".join(hit))
    _confirm(confirm, "退回補件", [t["title"] for t in previews] + ([note] if note else []), "return",
             {"codes": codes, "note": note})
    s["stage"], s["updated"] = "supplement", state.DEMO_DATE
    add_todos(case_id, codes, note.strip()[:200])
    state.audit(case_id, RM, "退回補件", "、".join(t["rm_title"] for t in previews))
    state.audit(case_id, AI, f"把 {len(previews)} 項補件轉成企業主待辦", "補件通知書")


def complete_todo(case_id: str, todo_id: int, reply: str = "") -> None:
    s, _, _ = _case(case_id)
    if s["stage"] != "supplement":
        raise ActionError("目前沒有待補的項目")
    t = next((x for x in s["todos"] if x["id"] == todo_id), None)
    if t is None:
        raise ActionError("找不到這個待辦")
    if t["kind"] == "amount":
        try:
            amount = round(float(reply) * 10000)
        except ValueError:
            raise ActionError("請填金額（萬）") from None
        lim = amount_limit(case_id)
        if lim is not None and amount > lim:
            raise ActionError(f"請填 {wan(lim)}以下")
        filled = [c for c in ("D01", "D09") if s["docs"].get(c, {}).get("prefilled")]
        set_terms(case_id, amount=amount)
        for c in filled:  # 銀行表格用新金額重新帶入
            load_documents(case_id, c)
        t["reply"] = f"申請金額改為 {wan(amount)}"
    elif t["kind"] == "answer":
        if not reply.strip():
            raise ActionError("請填寫回覆")
        from . import narrate
        t["reply"] = narrate.organize(case_id, t["title"], reply.strip()[:500])
        t["raw"] = reply.strip()[:500]
    elif t["code"].startswith("D"):
        items = {i["code"] for i in checklist(case_id)["items"]}
        if t["code"] in items:
            load_documents(case_id, t["code"])
            t["file"] = s["docs"][t["code"]]["file"]
        else:
            t["file"] = f"{t['rm_title']}.pdf"
    else:
        t["file"] = f"{t['rm_title']}.pdf"
    t["done"] = True
    state.audit(case_id, OWNER, f"完成補件：{t['rm_title']}", t["file"] or t["reply"].replace("・", ""))


def send_to_review(case_id: str, confirm: bool = False) -> None:
    s, eff, b = _case(case_id)
    if s["stage"] != "rm_review":
        raise ActionError("案件不在待 RM 覆核")
    cl = checklist(case_id)
    if not cl["complete"]:
        raise ActionError("文件未齊：" + "、".join(i["name"] for i in cl["items"] if i["status"] != "received"))
    ratio, limit = health(case_id)["need"]["request_to_cap"], store.policy()["wc_block_ratio"]
    if health(case_id)["need"]["is_wc"] and ratio and ratio > limit:
        raise ActionError(f"申請額度為試算需求的 {ratio:.0%}，內規上限 {limit:.0%}，請先退回調整金額")
    _confirm(confirm, "核准送審", [clean_text(b["name"]), f"{eff['product_code']}・{wan(eff['requested_amount'])}", f"文件 {cl['received']} 份齊備"],
             "review")
    s["stage"], s["updated"] = "in_review", state.DEMO_DATE
    state.audit(case_id, RM, "核准送審", f"文件 {cl['received']} 份、徵信報告初稿")
    state.say(case_id, f"{state.get()['rm_name']}已經把案件送進審查，接下來等審查單位的結果。", view="progress")


# ---------- 真人與訊息 ----------
def _thread(case_id: str, who: str, text: str) -> None:
    state.case(case_id)["thread"].append({"id": state.next_id(), "who": who, "text": text, "at": state.now()})


def situation(case_id: str) -> str:
    """Agent 幫企業主整理的現況（雙方都不用另寫備註）。"""
    s, eff, _ = _case(case_id)
    lines = [f"・階段：{STAGES[s['stage']]}"]
    if s["requested_amount"] or s["stage"] != "consult":
        lines.append(f"・需求：{wan(eff['requested_amount'])}，{eff['purpose_text']}")
    if s["product_code"]:
        cl = checklist(case_id)
        lines += [f"・方案：{s['product_code']}", f"・文件：{cl['received']}／{cl['total']} 份"]
        left = [i["name"] for i in cl["items"] if i["status"] != "received"]
        if left:
            lines.append("・還缺：" + "、".join(left))
    return "\n".join(lines)


def handoff(case_id: str, confirm: bool = False) -> None:
    s, _, _ = _case(case_id)
    rm = state.get()["rm_name"]
    _confirm(confirm, "找真人行員", [f"{rm}會收到你目前的進度", "也可以直接到分行臨櫃辦理"], "handoff")
    s["handoff"] = True
    _thread(case_id, "agent", "企業主想找真人行員。\n" + situation(case_id))
    state.audit(case_id, OWNER, "找真人行員", "案件現況整理")
    state.say(case_id, f"已經通知{rm}，你可以直接在這裡留言給行員。")


def owner_message(case_id: str, text: str) -> None:
    text = text.strip()[:500]
    if not text:
        raise ActionError("請輸入訊息")
    state.say(case_id, text, who="owner", to="rm")
    from . import narrate
    s = state.case(case_id)
    s["thread"].append({"id": state.next_id(), "who": "owner", "text": narrate.organize(case_id, "", text), "raw": text,
                        "at": state.now()})
    state.audit(case_id, OWNER, "傳訊息給行員")


def rm_message(case_id: str, text: str) -> None:
    text = text.strip()[:500]
    if not text:
        raise ActionError("請輸入訊息")
    from .engine.text import banned_hits
    hit = banned_hits(text, store.policy()["banned_phrases"])
    if hit:
        raise ActionError("給企業主的話不能出現：" + "、".join(hit))
    _thread(case_id, "rm", text)
    s = state.case(case_id)
    s["handoff"] = True
    state.say(case_id, text, who="rm")
    state.audit(case_id, RM, "傳訊息給企業主")


def save_opinion(case_id: str, text: str) -> None:
    s = state.case(case_id)
    if s["stage"] != "rm_review":
        raise ActionError("案件不在待 RM 覆核")
    s["opinion"] = text[:2000]
    state.audit(case_id, RM, "更新授信意見")


def parse_amount(text: str) -> int | None:
    """「500萬」「五百萬」「5,000,000」→ 元。"""
    t = text.replace(",", "").replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)億", t)
    if m:
        return int(float(m.group(1)) * 1e8)
    m = re.search(r"(\d+(?:\.\d+)?)萬", t)
    if m:
        return int(float(m.group(1)) * 10000)
    m = re.search(r"([一二兩三四五六七八九十百千]+)萬", t)
    if m:
        return _cn(m.group(1)) * 10000
    m = re.search(r"(?<!\d)(\d{6,9})(?!\d)", t)
    return int(m.group(1)) if m else None


def _cn(s: str) -> int:
    d = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"兩": 2}
    total = cur = 0
    for ch in s:
        if ch in d:
            cur = d[ch]
        else:
            total += (cur or 1) * {"十": 10, "百": 100, "千": 1000}[ch]
            cur = 0
    return total + cur
