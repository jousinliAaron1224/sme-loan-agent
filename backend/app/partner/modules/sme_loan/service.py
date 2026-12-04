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

OWNER, AI = "客戶", "AI 夥伴"
FIELDS = ["purpose", "amount", "industry", "years", "collateral"]
FIELD_LABEL = {"purpose": "資金用途", "amount": "申請金額", "industry": "產業別", "years": "營運年資", "collateral": "擔保品"}
QUESTION = {"purpose": "請問本次申請資金的主要用途為何？", "amount": "請問您本次預計規劃的融資額度需求大約是多少？", "industry": "請簡述貴公司的核心營業項目、主要產品/服務內容。",
            "years": "請問貴公司設立登記至今的營運年資為何？", "collateral": "請問貴公司或負責人是否有可提供擔保之不動產或定期存款？"}
OTHER = "其他："  # 選項結尾是全形冒號＝點了由客戶自行輸入，送出「其他：（客戶輸入）」
OPTIONS = {"purpose": ["購料、薪資、備貨", "購置設備", "創業開辦", "節能減碳", OTHER], "collateral": []}  # 擔保品不給選項按鈕（使用者要求），由客戶直接回答
FORM_FIELDS = [k for k in FIELDS if k != "purpose"]  # 資金用途只在對話詢問，工作頁不重複
# 「其他」的用途：只用來比對方案，對不到就以營運週轉評估（實際用途由授信人員確認）
KIND = [("green", "太陽能|節能|減碳|綠能"), ("startup", "創業|開店|開辦"), ("capex", "設備|機器|機台|廠房|裝修")]
PREFILL = {"D01": "授信申請書", "D07": "同一關係人資料表", "D09": "信用保證申請書"}
SLOTS = ["今天 14:00–16:00", "今天 16:00–17:30", "明天 10:00–12:00", "明天 14:00–16:00"]


def say(text: str, f: Facts | None = None, step: str = "") -> None:
    ids = used(text)
    state.say(text, facts=(f or fx.build()).public(ids) if ids else {}, step=step)


def greet() -> None:
    state.say("您好，我是華南銀行 AI 金融夥伴，將協助您完成貸款申請準備。核貸結果由本行授信人員審核決定。")
    state.say(QUESTION["purpose"], options=OPTIONS["purpose"])


# ---------- 開始 ----------
def begin() -> None:
    """第一句話進到企業貸款：右側出現工作頁，已知的公司資料先填好。"""
    s, b = state.get(), store.borrower(CID)
    s["module"] = "sme-loan"
    years = int(state.DEMO_DATE[:4]) - b["founded_year"]
    s["answers"] |= {"industry": b["industry_label"], "years": years}
    s["answer_src"] |= {"industry": "ai", "years": "ai"}
    state.audit(AI, "開啟企業貸款", "第一句話")
    s["at"] = "basic"


def _validate(key: str, value):
    if key == "purpose":
        if value != "other" and value not in store.purpose_labels():
            raise ActionError("請選擇資金用途")
        return value
    if key in ("amount", "years"):
        lo, hi = (10_000, 100_000_000) if key == "amount" else (0, 150)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
            raise ActionError("申請金額須介於 1 至 10,000 萬元" if key == "amount" else "營運年資須為 0 以上之數字")
        return int(value)
    if key == "collateral":
        if not isinstance(value, bool):
            raise ActionError("請選擇有或無")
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
    if s["stage"] == "submitted":
        raise ActionError("申請已送出，如需修改請預約行員回電")
    got = {k: _validate(k, v) for k, v in answers.items() if k in FIELDS and v is not None}
    if got.get("purpose") == "other":
        note = clean_text(str(answers.get("purpose_note") or "")).strip()[:30]
        if not note:
            raise ActionError("請簡述本次資金的具體用途")
        s["answers"]["purpose_note"] = note
    elif "purpose" in got:
        s["answers"].pop("purpose_note", None)
    s["answers"] |= got
    s["answer_src"] |= dict.fromkeys(got, src)
    if "amount" in got:
        s["requested_amount"] = got["amount"]
    if "purpose" in got:
        capex = purpose_kind() in ("capex", "green")
        base = store.case(CASE_ID)
        s["facility_type"] = "capex" if capex else "working_capital"
        same = base["facility_type"] == s["facility_type"]
        s["purpose_code"] = None if same else "equipment"
        s["purpose_text"] = s["answers"]["purpose_note"] if got["purpose"] == "other" else None if same else store.purpose_labels()[got["purpose"]]
    if s["product_code"] and s["requested_amount"] and s["requested_amount"] > store.product(s["product_code"])["amount_max"]:
        s["product_code"] = None  # 金額超過原方案上限，回到方案步驟重選
    for k in got:
        state.audit(OWNER if src == "user" else AI, f"填寫{FIELD_LABEL[k]}", s["answers"]["purpose_note"] if got[k] == "other" else str(got[k]))
    return got


def missing_fields() -> list[str]:
    return [k for k in FIELDS if k not in state.get()["answers"]]


def next_prompt() -> str:
    m = missing_fields()
    if m:
        return QUESTION[m[0]]
    return "申貸基本資料已填妥，請於工作頁確認後按「下一步」。" if state.get()["at"] == "basic" else "申貸基本資料已更新。"


def short_purpose() -> str:
    a = state.get()["answers"]
    return a.get("purpose_note", "") if a["purpose"] == "other" else store.purpose_labels()[a["purpose"]].split("（")[0]


def purpose_kind() -> str:
    """比對方案用的用途類別；「其他」依客戶輸入的文字歸類，對不到就視為營運週轉。"""
    a = state.get()["answers"]
    if a.get("purpose") != "other":
        return a.get("purpose")
    return next((k for k, pat in KIND if re.search(pat, a.get("purpose_note", ""))), "working_capital")


def profile() -> dict:
    s, b = state.get(), store.borrower(CID)
    a = s["answers"]
    return {"purpose": purpose_kind(), "amount": s["requested_amount"], "years": a["years"], "has_collateral": a["collateral"],
            "employees": b["employees"], "is_sme": b["is_sme"], "tenor_months": s["tenor_months"] or store.case(CASE_ID)["tenor_months"]}


def recommend() -> list[dict]:
    return [] if missing_fields() else products.match(store.products(), profile())


def recap(step: str, to: str) -> str:
    """按「下一步」後的一則總結，帶出下一步。"""
    s, f = state.get(), fx.build()
    c = s["product_code"]
    lead = {"plans": "請選擇欲申請之方案。", "terms": "請確認申請金額與借款期間。", "docs": "請確認應備文件。", "health": "請進行初步徵信評估。", "submit": "請確認授信申請書後送出申請。", "basic": ""}[to]
    if step == "basic":
        return "依您提供的資料，以下方案符合申請條件，請選擇欲申請之方案。" if to == "plans" else f"申貸基本資料已確認。{lead}"
    if step == "plans":
        return f"已選擇{store.product(c)['name']}（{c}）。{lead}"
    if step == "terms":
        return f"已確認申請金額 {f.m('in.amount')}、借款期間 {f.m('in.months')}，月付金約 {fx.rg(f, f'est.{c}.pay_lo', f'est.{c}.pay_hi')}。{lead}"
    if step == "docs":
        old = [i for i in checklist()["items"] if i["status"] == "expired"]
        return f"應備文件 {checklist()['received']}／{checklist()['total']} 份已備妥" + (f"，{'、'.join(i['plain_name'] for i in old)}需更新（{'、'.join(i['lack'] for i in old)}）" if old else "") + f"。{lead}"
    h = present.health(f)["issues"]
    n = sum(i["light"] == "yellow" for i in h)
    t = f"初步徵信評估完成，待確認 {n} 項、正常 {len(h) - n} 項。"
    if any(i["key"] == "cap" for i in h):
        t += f"申請金額 {f.m('in.amount')}，試算需求 {f.m('n.cap')}，差異 {f.m('d.cap')}（{f.m('d.capp')}），參考額度為 {f.m('n.limit')}。"
    return t + lead


def new_conversation(confirm: bool) -> None:
    s = state.get()
    if not confirm:
        sent = s["stage"] == "submitted"
        raise NeedConfirm({"action": "new_chat", "title": "開啟新對話", "lines": ["確定開啟新對話？已送出的申請不受影響。" if sent else "確定開啟新對話？目前填寫的資料將不保留。"], "params": {}})
    state.audit(OWNER, "開啟新對話")
    state.new_conversation()
    greet()


# ---------- 方案與試算 ----------
def select_product(code: str) -> None:
    s = state.get()
    if s["stage"] == "submitted":
        raise ActionError("申請已送出，無法變更方案")
    from . import flow
    if flow.status("basic") != "done":
        raise ActionError("請先確認申貸基本資料")
    p = next((x for x in recommend() if x["code"] == code), None)
    if p is None:
        raise ActionError("此方案不符合目前條件")
    if s["product_code"] == code:
        return
    s["product_code"], s["stage"] = code, "prepare"
    s["tenor_months"] = p["estimate"]["months"]
    _refill()
    state.audit(OWNER, f"選擇方案 {code} {p['name']}", "方案說明")


def estimate_data(code: str, amount: int, months: int) -> tuple[dict, Facts]:
    p = store.product(code)
    if p is None:
        raise ActionError("查無此方案，請預約行員回電。")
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
        return fx.rg(f, f"{k}.{code}.{a}_lo", f"{k}.{code}.{a}_hi")
    rows = [["月付金", rg("pay")], ["總成本", rg("cost")]]
    if e["guarantee_ratio"]:
        rows += [["保證成數", f.m(f"prd.{code}.ratio")], ["保證手續費", rg("fee")]]
    return {"rows": rows, "rate": f"{f.m(f'prd.{code}.rate_lo')}～{f.m(f'prd.{code}.rate_hi')}"}


def set_terms(amount: int | None = None, months: int | None = None, confirm: bool = True) -> None:
    s = state.get()
    if not s["product_code"]:
        raise ActionError("請先選擇方案")
    if not editable():
        raise ActionError("案件處理中，如需修改請預約行員回電")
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
    from . import flow
    keep = [k for k in ("basic", "plans") if flow.status(k) == "done"]
    s["requested_amount"], s["tenor_months"], s["answers"]["amount"] = a, m, a
    for k in keep:  # 在「金額與期間」改金額，不必回頭重選方案
        flow.sign(k)
    _refill()
    state.audit(OWNER, f"調整為 {wan(a)}、{m} 個月")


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
def _terms_sig() -> list:
    s = state.get()
    return [s["product_code"], s["requested_amount"], s["tenor_months"]]


def checklist() -> dict:
    """送出前，申請內容改變後授信申請書與信用保證申請書要重新確認。"""
    s = state.get()
    docs = {c: d for c, d in s["docs"].items() if s["stage"] == "submitted" or "sig" not in d or d["sig"] == _terms_sig()}
    return assess.doc_list(fx.effective(), docs)


def load_documents(code: str) -> None:
    """上傳一份文件（示範：帶入 uploads.json 的檔案）。已有檔案就是重新上傳，帶入下一個版本。"""
    s = state.get()
    if not s["product_code"]:
        raise ActionError("請先選擇方案")
    if not editable():
        raise ActionError("案件處理中，如需補件請預約行員回電")
    up = store.load("demo/uploads.json")
    item = next((i for i in checklist()["items"] if i["code"] == code), None)
    if item is None:
        raise ActionError("本案無須此文件")
    again = code in s["docs"]
    if code in PREFILL:
        s["docs"][code] = {"file": f"{PREFILL[code]}.pdf", "date": state.DEMO_DATE, "prefilled": True} | ({"sig": _terms_sig()} if code != "D07" else {})
        verb = "確認文件"
    else:
        order = ("next", "first") if again else ("first", "next")
        src = next((up[k][code] for k in order if code in up[k]), {"file": f"{item['name']}.pdf"})
        s["docs"][code] = dict(src)
        verb = "重新上傳文件" if again else "上傳文件"
    state.audit(OWNER, f"{verb}：{item['plain_name']}", s["docs"][code]["file"])
    now = next(i for i in checklist()["items"] if i["code"] == code)
    if now["status"] == "expired" and now["got"]:  # demo：第一次上傳的 401 是舊期別，Agent 要明確指出
        state.say(f"經檢核，您上傳的「{now['plain_name']}」為 {now['got']}，非最近兩期（應為 {now['need']}），請重新上傳。")
    elif again and item["status"] == "expired" and now["status"] == "received":
        state.say(f"已收到「{now['plain_name']}」（{now['got'] or _span_of(code)}），期別正確。")


def _span_of(code: str) -> str:
    from ...engine.documents import span
    return span(state.get()["docs"].get(code, {}).get("periods") or [])


def pending_issues() -> list[str]:
    """還沒處理（待補文件還沒上傳）的待確認項目 key；全部處理完才能進入送出申請。"""
    s = state.get()
    if not s["consent"]:
        return []
    return [i["key"] for i in present.issues(fx.build()) if i["key"] not in s["extra_docs"]]


def load_extra(key: str) -> None:
    """初步徵信評估的待補文件。"""
    s = state.get()
    if not editable():
        raise ActionError("案件處理中，如需補件請預約行員回電")
    item = next((i for i in present.issues(fx.build()) if i["key"] == key), None) if s["consent"] else None
    if item is None:
        raise ActionError("本案無須此文件")
    again = key in s["extra_docs"]
    s["extra_docs"][key] = store.load("demo/uploads.json")["extra"].get(key, f"{item['need']}.pdf")
    state.audit(OWNER, f"{'重新' if again else ''}上傳文件：{item['need']}", s["extra_docs"][key])


# ---------- 初步徵信評估（step id 仍為 health） ----------
def give_consent() -> None:
    s = state.get()
    items = {i["code"]: i for i in checklist()["items"]} if s["product_code"] else {}
    if not items or any(items[c]["status"] == "missing" for c in ("D04", "D05")):
        raise ActionError("請先上傳財務報表與 401 營業稅申報書")
    if s["consent"]:
        return
    s["consent"] = True
    state.audit(OWNER, "同意查詢聯徵，開始初步徵信評估", "聯徵、財報、401、存摺")
    f = fx.build()
    iss = present.issues(f)
    state.audit(AI, f"初步徵信評估，待確認 {len(iss)} 項", "財報、401、存摺、聯徵")


# ---------- 送出與進度 ----------
def submit(confirm: bool = False) -> None:
    s = state.get()
    if s["stage"] != "prepare":
        raise ActionError("申請已送出" if s["stage"] == "submitted" else "請先選擇方案")
    cl = checklist()
    if cl["missing"]:
        raise ActionError("待補文件：" + "、".join(i["plain_name"] for i in cl["items"] if i["status"] == "missing"))
    if not s["consent"]:
        raise ActionError("請先完成初步徵信評估")
    from . import flow
    if flow.frontier() != "submit":
        raise ActionError(f"「{flow.TITLE[flow.frontier()]}」需重新確認")
    p = store.product(s["product_code"])
    if not confirm:
        raise NeedConfirm({"action": "submit", "title": "送出申請", "lines": [p["name"], f"{wan(s['requested_amount'])}・{s['tenor_months']} 個月", f"文件 {cl['total']} 份"], "params": {}})
    s["stage"] = "submitted"
    state.audit(OWNER, "送出申請", f"文件 {cl['total']} 份")
    s["progress"] = build_progress(p, cl)
    progress.start(s["progress"])
    from ....intake.hook import submitted as intake_submitted  # 後台收件掛勾（app/intake）
    intake_submitted("sme-loan")
    flow.collapse()
    say("申請已送出。辦理進度顯示於工作頁。")


def build_progress(p: dict, cl: dict) -> list[dict]:
    sec = store.load("demo/progress.json")["seconds"]
    y = store.financials(CID)[-1]["year"]

    def node(stage, label, kind, agents, eta=None):
        return {"stage": stage, "label": label, "kind": kind, "agents": [{"name": a, "activities": acts} for a, acts in agents], "seconds": sec[stage],
                "status": progress.TODO, "started": None, "done_at": None, "blocker": None, "eta": eta}
    nodes = [
        node("review", "資料初步審查", "auto", [("文件審查 Agent", [f"核對{i['plain_name']}" for i in cl["items"]])]),
        node("calc", "財務勾稽與額度試算", "auto", [
            ("財務勾稽 Agent", [f"比對 {y} 年 401 與存摺入帳（{i}／6 期）" for i in range(1, 7)]),
            ("額度試算 Agent", ["計算營運週轉天數", "扣除現有短期借款", "比對申請金額"])]),
        node("first_review", "行員初審", "bank", [("銀行", ["行員審閱案件"])], "預計 1 個工作天"),
        node("brief", "照會準備", "wait_user", [("照會準備 Agent", ["整理 3 個常見問題"])], "待回覆"),
        node("in_review", "授信審查", "bank", [("銀行", ["授信單位審閱案件"])], "預計 3 個工作天")]
    if p["sme_guarantee"]["required"]:
        nodes.append(node("guarantee", "信保送件", "bank", [("銀行", ["送件至信保基金"])], "預計 5 個工作天"))
    return nodes + [node("signing", "核貸對保", "bank", [("銀行", ["安排對保時間"])], "另行通知"), node("disbursed", "撥款", "bank", [("銀行", ["撥入本行帳戶"])], "對保後當日")]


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
        raise ActionError("查無此問題")
    if qa_locked():
        raise ActionError("回覆已併入案件，無法修改")
    text = text.strip()[:300]
    if not text:
        raise ActionError("請選擇或填寫回覆")
    s["qa"][key] = text
    state.audit(OWNER, "回覆照會問題", text)


def blocker(n: dict) -> dict | None:
    if n["stage"] == "review":
        bad = next((i for i in checklist()["items"] if i["status"] != "received"), None)
        if bad:
            return {"text": bad["todo"], "label": "上傳文件", "panel": "docs", "component": "docs", "field": bad["code"]}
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
            state.audit(n["agents"][0]["name"], "待確認", n["blocker"]["text"])
            if n["stage"] == "calc":
                f = fx.build()
                say(f"額度試算待確認：申請金額 {f.m('in.amount')}，試算需求 {f.m('n.cap')}，差異 {f.m('d.cap')}（{f.m('d.capp')}）。申請金額上限為試算需求之 {f.m('pol.block')}，請調整申請金額，參考額度為 {f.m('n.limit')}。", f)
            else:
                say(f"資料初步審查待確認。{n['blocker']['text']}。")
            flow.show(n["blocker"]["panel"])
    for n in done:
        for a in n["agents"]:
            state.audit(a["name"], f"完成：{n['label']}")
        if n["stage"] == "calc":
            s["qa_keys"] = [i["key"] for i in present.issues(fx.build())[:3]]
            flow.show("qa")
            say(f"財務勾稽與額度試算已完成。照會準備共 {len(s['qa_keys'])} 題，請於工作頁回覆。")
        if n["stage"] == "disbursed":
            say("撥款已完成，款項已撥入貴公司本行帳戶。")
    if done or was_blocked or any(n["status"] == progress.BLOCKED for n in s["progress"]):
        state.save()


# ---------- 真人 ----------
def situation() -> list[str]:
    """Agent 整理的現況，回電時一併提供行員。"""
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
    return out or ["尚未開始申請"]


def book_callback(slot: str) -> None:
    if slot not in SLOTS:
        raise ActionError("請選擇時段")
    state.get()["callback"] = {"slot": slot, "summary": situation()}
    state.audit(OWNER, "預約行員回電", slot)
    say(f"已預約{slot}由行員回電，目前申請進度將一併提供予行員。")


# ---------- 給銀行端 ----------
def package() -> dict:
    """送件包：之後由銀行端專案取用。"""
    from ...evidence import plain_obj
    s = state.get()
    if s["stage"] != "submitted":
        raise ActionError("尚未送出申請")
    f = fx.build()
    eff = fx.effective()
    return plain_obj({"case_id": CASE_ID, "customer_id": CID, "product_code": s["product_code"], "requested_amount": s["requested_amount"], "tenor_months": s["tenor_months"],
                      "purpose": clean_text(eff["purpose_text"]), "documents": s["docs"], "consent_jcic": s["consent"],
                      "health": present.health(f), "supplements": s["extra_docs"], "answers": [{"question": q["question"], "answer": q["answer"]} for q in questions()], "callback": s["callback"]})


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
