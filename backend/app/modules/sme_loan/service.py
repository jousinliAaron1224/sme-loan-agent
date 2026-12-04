"""企業貸款模組：所有會改變狀態的動作。送出、改金額（由 Agent 發起時）、預約回電要確認。"""
from __future__ import annotations

import re

from ... import bank, panels, progress, state
from ...engine import assess, documents, guarantee, products, store
from ...engine.text import clean_text, wan
from ...evidence import Facts, used
from ...state import ActionError, NeedConfirm
from . import facts as fx
from . import present
from .const import CASE_ID, CID

OWNER, AI = "企業主", "AI 夥伴"
FIELDS = ["purpose", "amount", "industry", "years", "collateral"]
FIELD_LABEL = {"purpose": "資金用途", "amount": "金額（萬）", "industry": "產業", "years": "成立年數", "collateral": "擔保品"}
QUESTION = {"purpose": "這筆錢主要要用在哪裡？", "amount": "大概需要多少錢？", "industry": "你的公司是做什麼的？", "years": "公司成立多久了？",
            "collateral": "有沒有房子、土地或定存可以當擔保？"}
PREFILL = {"D01": "授信申請書", "D07": "同一關係人資料表", "D09": "信保送保申請書"}
SLOTS = ["今天 14:00–16:00", "今天 16:00–17:30", "明天 10:00–12:00", "明天 14:00–16:00"]


def say(text: str, f: Facts | None = None) -> None:
    ids = used(text)
    state.say(text, facts=(f or fx.build()).public(ids) if ids else {})


def greet() -> None:
    surname = clean_text(store.borrower(CID)["responsible_person"]["name"])[0]
    state.say(f"{surname}老闆你好，我是華南的 AI 金融夥伴，最後決定由行員做。想辦什麼？")


# ---------- 開始 ----------
def begin() -> None:
    """第一句話進到企業貸款：先長出工作頁，已知的公司資料先填好。"""
    s, b = state.get(), store.borrower(CID)
    s["module"] = "sme-loan"
    years = int(state.DEMO_DATE[:4]) - b["founded_year"]
    s["answers"] |= {"industry": b["industry_label"], "years": years}
    s["answer_src"] |= {"industry": "ai", "years": "ai"}
    state.audit(AI, "開啟企業貸款", "第一句話")
    from . import flow
    flow.show("basic")


def _validate(key: str, value):
    if key == "purpose":
        if value not in store.purpose_labels():
            raise ActionError("請選一個資金用途")
        return value
    if key in ("amount", "years"):
        lo, hi = (10_000, 100_000_000) if key == "amount" else (0, 150)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
            raise ActionError("金額請填 1 萬到 1 億之間" if key == "amount" else "成立年數請填 0 以上的數字")
        return int(value)
    if key == "collateral":
        if not isinstance(value, bool):
            raise ActionError("請選有或沒有")
        return value
    return clean_text(str(value))[:30]


def editable() -> bool:
    s = state.get()
    if s["stage"] in ("consult", "prepare"):
        return True
    n = next((x for x in s["progress"] if x["stage"] == "calc"), None)
    return bool(n) and n["status"] != progress.DONE  # 送出後到試算完成前還能補件、改金額


def save_answers(answers: dict, src: str = "user") -> dict:
    s = state.get()
    if s["product_code"]:
        raise ActionError("已經選好方案，要調整金額請用滑桿")
    got = {k: _validate(k, v) for k, v in answers.items() if k in FIELDS and v is not None}
    s["answers"] |= got
    s["answer_src"] |= dict.fromkeys(got, src)
    if "amount" in got:
        s["requested_amount"] = got["amount"]
    if "purpose" in got:
        capex = got["purpose"] in ("capex", "green")
        base = store.case(CASE_ID)
        s["facility_type"] = "capex" if capex else "working_capital"
        same = base["facility_type"] == s["facility_type"]
        s["purpose_code"] = None if same else "equipment"
        s["purpose_text"] = None if same else store.purpose_labels()[got["purpose"]]
    for k in got:
        state.audit(OWNER if src == "user" else AI, f"填寫{FIELD_LABEL[k]}", str(got[k]))
    return got


def missing_fields() -> list[str]:
    return [k for k in FIELDS if k not in state.get()["answers"]]


def next_prompt() -> str:
    m = missing_fields()
    if m:
        return QUESTION[m[0]]
    return "" if state.get()["confirmed"] else "都填好了，看一下右邊，沒問題按「確認」。"


def profile() -> dict:
    s, b = state.get(), store.borrower(CID)
    a = s["answers"]
    return {"purpose": a["purpose"], "amount": s["requested_amount"], "years": a["years"], "has_collateral": a["collateral"],
            "employees": b["employees"], "is_sme": b["is_sme"], "tenor_months": s["tenor_months"] or store.case(CASE_ID)["tenor_months"]}


def recommend() -> list[dict]:
    return [] if missing_fields() else products.match(store.products(), profile())


def confirm_form() -> None:
    s = state.get()
    m = missing_fields()
    if m:
        raise ActionError(f"還沒填：{FIELD_LABEL[m[0]]}")
    s["confirmed"] = True
    s["answer_src"] = dict.fromkeys(FIELDS, "user")
    rec = recommend()
    state.audit(OWNER, "確認申貸基本資料")
    state.audit(AI, f"比對方案，推薦 {len(rec)} 個", "方案說明")
    from . import flow
    if not rec:
        say("目前的條件沒有比對到方案，可以預約行員回電。")
        return
    flow.show("plans")
    say(f"有 {len(rec)} 個方案適合你，右邊選一個。")


# ---------- 方案與試算 ----------
def select_product(code: str) -> None:
    s = state.get()
    if s["stage"] not in ("consult", "prepare"):
        raise ActionError("案件已經送出，不能換方案")
    if not s["confirmed"]:
        raise ActionError("先確認基本資料")
    p = next((x for x in recommend() if x["code"] == code), None)
    if p is None:
        raise ActionError("這個方案不符合目前的條件")
    s["product_code"], s["stage"] = code, "prepare"
    s["tenor_months"] = p["estimate"]["months"]
    _refill()
    state.audit(OWNER, f"選擇方案 {code} {p['name']}", "方案說明")
    from . import flow
    flow.show("terms")
    f = fx.build()
    say(f"{p['name']}，每月約還 {f.m(f'est.{code}.pay_lo')}～{f.m(f'est.{code}.pay_hi')}。金額和期數可以直接拉。", f)


def estimate_data(code: str, amount: int, months: int) -> tuple[dict, Facts]:
    p = store.product(code)
    if p is None:
        raise ActionError("查不到這個方案，可以預約行員回電")
    f = Facts()
    g = p["sme_guarantee"]
    d = f"PRD-{code}"
    f.src(f"prd.{code}.rate_lo", p["rate_range"][0], f"{p['rate_range'][0]}%", d, "rate_lo")
    f.src(f"prd.{code}.rate_hi", p["rate_range"][1], f"{p['rate_range'][1]}%", d, "rate_hi")
    f.src(f"prd.{code}.ratio", g["ratio"], fx.x10(g["ratio"]), d, "ratio")
    f.src(f"prd.{code}.fee", g["fee_rate_range"], f"{g['fee_rate_range'][0] * 100:g}%–{g['fee_rate_range'][1] * 100:g}%", d, "fee")
    try:
        e = fx.add_estimate(f, p, int(amount), int(months))
    except ValueError as exc:
        raise ActionError(str(exc)) from exc
    return calc_card(f, code, e), f


def calc_card(f: Facts, code: str, e: dict, k: str = "est") -> dict:
    def rg(a):
        lo, hi = f"{k}.{code}.{a}_lo", f"{k}.{code}.{a}_hi"
        return f.m(lo) if f[lo] == f[hi] else f"{f.m(lo)}～{f.m(hi)}"
    rows = [["月付金", rg("pay")], ["總成本", rg("cost")]]
    if e["guarantee_ratio"]:
        rows += [["保證成數", f.m(f"prd.{code}.ratio")], ["保證手續費", rg("fee")]]
    return {"rows": rows, "rate": f"{f.m(f'prd.{code}.rate_lo')}～{f.m(f'prd.{code}.rate_hi')}"}


def set_terms(amount: int | None = None, months: int | None = None, confirm: bool = True) -> None:
    s = state.get()
    if not s["product_code"]:
        raise ActionError("請先選方案")
    if not editable():
        raise ActionError("案件已經在處理，要修改請預約行員回電")
    p = store.product(s["product_code"])
    a, m = int(amount or s["requested_amount"]), int(months or s["tenor_months"])
    try:
        guarantee.estimate(p, a, m)
    except ValueError as exc:
        raise ActionError(str(exc)) from exc
    if (a, m) == (s["requested_amount"], s["tenor_months"]):
        return
    if not confirm:
        raise NeedConfirm({"action": "terms", "title": "調整申請內容", "lines": [f"{wan(a)}・{m} 個月"], "params": {"amount": a, "months": m}})
    before, before_m = s["requested_amount"], s["tenor_months"]
    was = _ratio()
    s["requested_amount"], s["tenor_months"], s["answers"]["amount"] = a, m, a
    _refill()
    state.audit(OWNER, f"調整為 {wan(a)}、{m} 個月")
    f, c = fx.build(), s["product_code"]
    pay = f"每月約還 {f.m(f'est.{c}.pay_lo')}～{f.m(f'est.{c}.pay_hi')}"
    r = _ratio()
    # 規則判斷值不值得回話，不呼叫模型
    if r is not None and s["consent"] and a != before:
        if r > f["pol.block"]:
            say(f"{f.m('in.amount')}是試算需求的 {f.m('n.ratio')}，超過上限 {f.m('pol.block')}，建議 {f.m('n.limit')}以內。", f)
        elif r > f["pol.warn"]:
            say(f"{f.m('in.amount')}是試算需求的 {f.m('n.ratio')}，{f.m('n.limit')}以內會比較順。", f)
        elif was and was > f["pol.warn"]:
            say(f"調到 {f.m('in.amount')}，{pay}，也在建議範圍內了。", f)
    elif m != before_m:
        say(f"改 {f.m('in.months')}，{pay}，總成本 {f.m(f'est.{c}.cost_lo')}～{f.m(f'est.{c}.cost_hi')}。", f)
    elif abs(a - before) / before >= .2:
        say(f"調到 {f.m('in.amount')}，{pay}。", f)


def _ratio() -> float | None:
    if not state.get()["requested_amount"]:
        return None
    nd = assess.run(fx.effective())["need"]
    return nd["request_to_cap"] if nd["is_wc"] else None


def _refill() -> None:
    """申請內容變了：已確認過的銀行表格用新內容重新帶入。"""
    s = state.get()
    items = {i["code"] for i in checklist()["items"]} if s["product_code"] else set()
    for c in list(s["docs"]):
        if c not in items and c not in ("D04", "D05"):
            s["docs"].pop(c)


# ---------- 文件 ----------
def checklist() -> dict:
    return assess.doc_list(fx.effective(), state.get()["docs"])


def load_documents(code: str | None = None) -> None:
    s = state.get()
    if not s["product_code"]:
        raise ActionError("請先選方案")
    if not editable():
        raise ActionError("案件已經在處理，要補件請預約行員回電")
    up = store.load("demo/uploads.json")
    items = {i["code"]: i for i in checklist()["items"]}
    if code is None:
        loaded = [c for c in up["bulk"] if c in items and items[c]["status"] == "missing"]
        for c in loaded:
            s["docs"][c] = dict(up["bulk"][c])
    else:
        if code not in items:
            raise ActionError("這件不需要這份文件")
        if code in PREFILL:
            s["docs"][code] = {"file": f"{PREFILL[code]}.pdf", "date": state.DEMO_DATE, "prefilled": True}
        else:
            src = up["next"].get(code) or up["bulk"].get(code) or {"file": f"{items[code]['name']}.pdf"}
            s["docs"][code] = {**src, **({"periods": documents.latest_vat_periods(state.DEMO_DATE, 2)} if code == "D05" else {})}
        loaded = [code]
    if not loaded:
        return
    state.audit(OWNER, ("確認：" if code in PREFILL else "載入：") + "、".join(items[c]["plain_name"] for c in loaded), "、".join(s["docs"][c]["file"] for c in loaded))
    now = checklist()
    if code is None:
        left = [i for i in now["items"] if i["status"] != "received" and not i["prefill"]]
        say(f"收到 {len(loaded)} 份。" + ("還差：\n" + "\n".join(f"・{i['todo']}" for i in left) if left else ""))
    if not now["missing"] and s["stage"] == "prepare" and not any(p["panel_id"] == "health" for p in s["panels"]):
        from . import flow
        flow.show("health")
        say("文件都有了，送出前先做體檢。" if now["complete"] else "還有一份過期，拿到再補也可以，先做體檢。")


# ---------- 體檢 ----------
def give_consent() -> None:
    s = state.get()
    items = {i["code"]: i for i in checklist()["items"]} if s["product_code"] else {}
    if not items or any(items[c]["status"] == "missing" for c in ("D04", "D05")):
        raise ActionError("先載入財報與 401 報表，才能體檢")
    if s["consent"]:
        return
    s["consent"] = True
    state.audit(OWNER, "同意查詢聯徵，開始體檢", "聯徵、財報、401、存摺")
    f = fx.build()
    iss = present.issues(f)
    state.audit(AI, f"送件前體檢，{len(iss)} 項建議先準備", "財報、401、存摺、聯徵")
    say(f"體檢完成，有 {len(iss)} 個地方行員可能會問，先準備好會比較順。" if iss else "體檢完成，沒有需要先準備的事。", f)
    if any(i["key"] == "cap" for i in iss):
        say(f"其中申請金額是試算需求的 {f.m('n.ratio')}，建議調到 {f.m('n.limit')}以內。", f)


# ---------- 送出與進度 ----------
def submit(confirm: bool = False) -> None:
    s = state.get()
    if s["stage"] != "prepare":
        raise ActionError("已經送出了" if s["stage"] == "submitted" else "請先選方案")
    cl = checklist()
    if cl["missing"]:
        raise ActionError("還缺：" + "、".join(i["plain_name"] for i in cl["items"] if i["status"] == "missing"))
    if not s["consent"]:
        raise ActionError("送出前先做體檢")
    p = store.product(s["product_code"])
    if not confirm:
        raise NeedConfirm({"action": "submit", "title": "送出申請", "lines": [p["name"], f"{wan(s['requested_amount'])}・{s['tenor_months']} 個月", f"文件 {cl['total']} 份"], "params": {}})
    s["stage"] = "submitted"
    state.audit(OWNER, "送出申請", f"文件 {cl['total']} 份")
    s["progress"] = build_progress(p, cl)
    progress.start(s["progress"])
    from . import flow
    flow.collapse()
    say("送出了，上面看得到現在做到哪裡。")


def build_progress(p: dict, cl: dict) -> list[dict]:
    sec = store.load("demo/progress.json")["seconds"]
    y = store.financials(CID)[-1]["year"]

    def node(stage, label, kind, agents, eta=None):
        return {"stage": stage, "label": label, "kind": kind, "agents": [{"name": a, "activities": acts} for a, acts in agents], "seconds": sec[stage],
                "status": progress.TODO, "started": None, "done_at": None, "blocker": None, "eta": eta}
    nodes = [
        node("review", "資料初步審查", "auto", [("文件審查 Agent", [f"核對{i['plain_name']}" for i in cl["items"]])]),
        node("calc", "財務勾稽與額度試算", "auto", [
            ("財務勾稽 Agent", [f"比對 {y} 年 401 與存摺進帳，第 {i}／6 期" for i in range(1, 7)]),
            ("額度試算 Agent", ["算營運週轉天數", "扣除現有短期借款", "對照申請金額"])]),
        node("first_review", "等待行員初審", "bank", [("銀行", ["行員看案件"])], "行員通常 1 個工作天內"),
        node("brief", "照會準備", "wait_user", [("照會準備 Agent", ["整理 3 個常見問題"])], "等你回答"),
        node("in_review", "送審中", "bank", [("銀行", ["審查單位看案件"])], "通常 3 個工作天內")]
    if p["sme_guarantee"]["required"]:
        nodes.append(node("guarantee", "送信保", "bank", [("銀行", ["送信保基金"])], "通常 5 個工作天內"))
    return nodes + [node("signing", "核貸對保", "bank", [("銀行", ["約時間簽約"])], "跟你約時間"), node("disbursed", "撥款", "bank", [("銀行", ["撥到本行帳戶"])], "簽約後當天")]


def questions() -> list[dict]:
    """照會準備的 3 題：送出時定下來，之後不因改金額而換題。"""
    s = state.get()
    if "qa_keys" not in s:
        return []
    f = fx.build()
    pool = {i["key"]: i for i in present.issues(f)}
    return [{"key": k, "question": pool[k]["question"], "choices": pool[k]["choices"], "answer": s["qa"].get(k, "")} for k in s["qa_keys"] if k in pool]


def qa_locked() -> bool:
    n = next((x for x in state.get()["progress"] if x["stage"] == "brief"), None)
    return bool(n) and n["status"] == progress.DONE


def answer_question(key: str, text: str) -> None:
    s = state.get()
    if key not in s.get("qa_keys", []):
        raise ActionError("找不到這一題")
    if qa_locked():
        raise ActionError("已經跟案件一起送出了")
    text = text.strip()[:300]
    if not text:
        raise ActionError("請選或填一個回答")
    s["qa"][key] = text
    state.audit(OWNER, "先回答照會問題", text)
    if all(k in s["qa"] for k in s["qa_keys"]):
        say("3 題都答好了，會跟案件一起給行員。")


def blocker(n: dict) -> dict | None:
    if n["stage"] == "review":
        bad = next((i for i in checklist()["items"] if i["status"] != "received"), None)
        if bad:
            return {"text": bad["todo"], "label": "上傳", "panel": "docs", "component": "docs", "field": bad["code"]}
    if n["stage"] == "calc":
        r = _ratio()
        if r and r > store.policy()["wc_block_ratio"]:
            return {"text": "申請金額超過試算需求上限", "label": "調整金額", "panel": "terms", "component": "amount", "field": "amount"}
    return None


def tick() -> None:
    s = state.get()
    if s["stage"] != "submitted" or not s["progress"]:
        return
    was_blocked = {n["stage"] for n in s["progress"] if n["status"] == progress.BLOCKED}
    done = progress.tick(s["progress"], blocker, lambda n: bool(s.get("qa_keys")) and all(k in s["qa"] for k in s["qa_keys"]), bank.passed)
    from . import flow
    for n in s["progress"]:
        if n["status"] == progress.BLOCKED and n["stage"] not in was_blocked:
            state.audit(n["agents"][0]["name"], "卡住", n["blocker"]["text"])
            if n["stage"] == "calc":
                f = fx.build()
                say(f"額度試算卡住了：申請金額是試算需求的 {f.m('n.ratio')}，上限 {f.m('pol.block')}，調到 {f.m('n.limit')}以內就能繼續。", f)
            else:
                say(f"卡住了：{n['blocker']['text']}。")
            flow.show(n["blocker"]["panel"])
    for n in done:
        for a in n["agents"]:
            state.audit(a["name"], f"完成：{n['label']}")
        if n["stage"] == "calc":
            s["qa_keys"] = [i["key"] for i in present.issues(fx.build())[:3]]
            flow.show("qa")
            say(f"對完了。行員可能會問 {len(s['qa_keys'])} 題，等的時候可以先答。")
        if n["stage"] == "disbursed":
            say("撥款完成，錢在你的本行帳戶。")
    if done or was_blocked or any(n["status"] == progress.BLOCKED for n in s["progress"]):
        state.save()


# ---------- 真人 ----------
def situation() -> list[str]:
    """Agent 幫企業主整理的現況，回電時直接帶給行員。"""
    s = state.get()
    out = []
    if s["requested_amount"]:
        out.append(f"需求：{wan(s['requested_amount'])}，{clean_text(fx.effective()['purpose_text'])}")
    if s["product_code"]:
        cl = checklist()
        out += [f"方案：{s['product_code']}", f"文件：{cl['received']}／{cl['total']} 份"]
    if s["progress"]:
        cur = next((n for n in s["progress"] if n["status"] != progress.DONE), None)
        out.append(f"進度：{cur['label']}" if cur else "進度：已完成")
    return out or ["還沒開始申請"]


def book_callback(slot: str) -> None:
    if slot not in SLOTS:
        raise ActionError("請選一個時段")
    state.get()["callback"] = {"slot": slot, "summary": situation()}
    state.audit(OWNER, "預約行員回電", slot)
    say(f"約好了，行員{slot}回電，你的進度會一起帶給行員。")


# ---------- 給銀行端 ----------
def package() -> dict:
    """送件包：之後由銀行端專案取用。"""
    from ...evidence import plain_obj
    s = state.get()
    if s["stage"] != "submitted":
        raise ActionError("還沒送出")
    f = fx.build()
    eff = fx.effective()
    return plain_obj({"case_id": CASE_ID, "customer_id": CID, "product_code": s["product_code"], "requested_amount": s["requested_amount"], "tenor_months": s["tenor_months"],
                      "purpose": clean_text(eff["purpose_text"]), "documents": s["docs"], "consent_jcic": s["consent"],
                      "health": present.health(f), "answers": [{"question": q["question"], "answer": q["answer"]} for q in questions()], "callback": s["callback"]})


# ---------- 中文金額 ----------
def parse_amount(text: str) -> int | None:
    t = text.replace(",", "").replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)億", t)
    if m:
        return int(float(m.group(1)) * 1e8)
    m = re.search(r"(\d+(?:\.\d+)?)萬", t)
    if m:
        return int(float(m.group(1)) * 10000)
    m = re.search(r"([一二兩三四五六七八九十百千]+)萬", t)
    if m:
        return cn(m.group(1)) * 10000
    m = re.search(r"(?<!\d)(\d{6,9})(?!\d)", t)
    return int(m.group(1)) if m else None


def cn(s: str) -> int:
    d = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"兩": 2}
    total = cur = 0
    for ch in s:
        if ch in d:
            cur = d[ch]
        else:
            total += (cur or 1) * {"十": 10, "百": 100, "千": 1000}[ch]
            cur = 0
    return total + cur
