"""進口開狀：狀態（state["m"]["trade-lc"]）、問句、各步動作。對客戶一無所知，資料只來自本次回答。"""
from __future__ import annotations

import re
from datetime import date

from ... import progress, state
from ...config import DEMO_DATE
from ...state import ActionError, NeedConfirm
from . import engine

ID = "trade-lc"
OWNER, AI = "客戶", "AI 夥伴"
OPENING = "您好，我是華南銀行 AI 金融夥伴，將協助貴公司完成開發信用狀申請準備。信用狀開立由本行外匯人員審核後辦理。"
INCOTERMS = ["FOB", "CFR", "CIF", "FCA", "CPT", "CIP"]
# 幣別（下拉式選單）：代碼＋中文名稱，順序即選單順序
CURRENCY_LABEL = {"USD": "美元", "EUR": "歐元", "JPY": "日圓", "CNY": "人民幣", "HKD": "港幣", "GBP": "英鎊", "AUD": "澳幣", "CAD": "加拿大幣", "SGD": "新加坡幣", "CHF": "瑞士法郎", "NZD": "紐西蘭幣", "THB": "泰銖", "ZAR": "南非幣", "SEK": "瑞典克朗", "KRW": "韓元", "VND": "越南盾", "MYR": "馬來西亞令吉", "PHP": "菲律賓披索", "IDR": "印尼盾"}
DEAL = [("beneficiary_name", "受益人英文名稱", "text"), ("beneficiary_country", "受益人國家", "text"), ("applicant_name", "申請人英文名稱", "text"),
        ("applicant_tax", "申請人統一編號", "text"), ("currency", "幣別", "select", list(CURRENCY_LABEL)), ("amount", "金額", "number"),
        ("tolerance", "金額容差", "choice", ["無", "約（±10%）"]), ("incoterm", "貿易條件", "choice", INCOTERMS), ("transport", "運輸方式", "choice", ["海運", "空運"]),
        ("advising_swift", "通知銀行 SWIFT 代碼（選填）", "text")]
IMPORT = [("goods", "貨品名稱", "text"), ("hs", "貨品分類號列", "text")]
TERMS = [("tenor", "付款期限", "choice", ["即期", "遠期"]), ("tenor_days", "遠期天數", "number"), ("latest_ship", "最後裝運日", "date"),
         ("expiry", "有效期限", "date"), ("expiry_place", "有效地點", "choice", ["臺灣", "受益人所在地"]), ("presentation", "提示期間（天）", "number"),
         ("partial", "分批裝運", "choice", ["准許", "不准許"]), ("transship", "轉運", "choice", ["准許", "不准許"]), ("from_port", "裝運港", "text"),
         ("to_port", "卸貨港", "text")]
LIMIT = [("has_limit", "開狀額度", "choice", ["已核有", "尚未核有"]), ("debit_account", "扣款帳號", "text"),
         ("charges", "費用負擔（71B）", "choice", ["申請人負擔", "受益人負擔", "國外費用由受益人負擔"]), ("confirm", "保兌（49）", "choice", ["不需要", "需要"])]
FIELDS = {r[0]: (r[1], r[2], r[3] if len(r) > 3 else None) for r in DEAL + IMPORT + TERMS + LIMIT}
OPTIONAL = {"advising_swift", "tenor_days", "from_port", "debit_account"}
STEP_FIELDS = {"deal": [r[0] for r in DEAL], "import": [r[0] for r in IMPORT], "terms": [r[0] for r in TERMS], "limit": [r[0] for r in LIMIT]}
DEFAULTS = {"tolerance": "無", "expiry_place": "臺灣", "presentation": 21, "partial": "准許", "transship": "准許", "charges": "國外費用由受益人負擔", "confirm": "不需要"}
QUESTION = {
    "beneficiary_name": "請問本次進口的貨品名稱與賣方（受益人）的英文名稱、所在國家為何？", "beneficiary_country": "請問本次進口的貨品名稱與賣方（受益人）的英文名稱、所在國家為何？",
    "applicant_name": "請提供貴公司的英文名稱與統一編號。", "applicant_tax": "請提供貴公司的英文名稱與統一編號。",
    "currency": "請問本次信用狀的幣別與金額為何？", "amount": "請問本次信用狀的幣別與金額為何？",
    "incoterm": "請問貴公司與賣方約定的貿易條件（Incoterms，買賣雙方的費用與風險分擔方式）為何，例如 FOB、CIF？",
    "transport": "請問本次的運輸方式為海運或空運？",
    "goods": "請問本次進口的貨品名稱為何？", "hs": "請確認貨品分類號列。",
    "tenor": "請問本次為即期付款，或遠期付款（約定天數後付款）？",
    "latest_ship": "請問賣方預計的最後裝運日期為何？", "expiry": "請問信用狀的有效期限為何？",
    "to_port": "請問本次貨物的卸貨港為何？",
    "has_limit": "請問貴公司目前是否已在本行核有開狀額度（本行可為貴公司開立信用狀的授信額度）？",
}


def m() -> dict:
    return state.get().setdefault("m", {}).setdefault(ID, {"f": dict(DEFAULTS), "src": dict.fromkeys(DEFAULTS, "ai"), "docs": None})


def say(text: str, step: str = "", options: list[str] | None = None) -> None:
    from ...evidence import used
    from .flow import facts as build
    ids = used(text)
    state.say(text, facts=build().public(ids) if ids else {}, step=step, options=options)


def begin() -> None:
    s = state.get()
    s["module"], s["at"] = ID, "deal"
    m()
    state.audit(AI, "開啟進口開狀", "第一句話")
    state.say(OPENING)


def first_question() -> str:
    return QUESTION["beneficiary_name"]


def missing(step: str) -> list[str]:
    f = m()["f"]
    keys = [k for k in STEP_FIELDS.get(step, []) if k not in OPTIONAL]
    if step == "terms" and f.get("tenor") == "遠期":
        keys.insert(1, "tenor_days")
    return [k for k in keys if f.get(k) in (None, "")]


def next_question() -> tuple[str, list[str]]:
    miss = missing(state.get()["at"])
    if not miss:
        return "", []
    k = miss[0]
    return QUESTION.get(k, f"請填寫{FIELDS[k][0]}。"), (FIELDS[k][2] or []) if FIELDS[k][1] == "choice" else []  # 下拉式選單不出對話選項


def parse_date(v: str) -> str:
    v = str(v).strip()
    m_ = re.search(r"(\d{4})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})", v)
    if m_:
        return date(int(m_.group(1)), int(m_.group(2)), int(m_.group(3))).isoformat()
    m_ = re.search(r"(\d{1,2})\s*[月/]\s*(\d{1,2})\s*日?", v)
    if m_:
        today = date.fromisoformat(DEMO_DATE)
        d = date(today.year, int(m_.group(1)), int(m_.group(2)))
        return (d if d > today else date(today.year + 1, d.month, d.day)).isoformat()
    raise ActionError("日期格式請用 2027-01-31")


def save(values: dict, src: str = "user") -> dict:
    if state.get()["stage"] == "submitted":
        raise ActionError("已送出申請，如需修改請預約行員回電")
    st, got = m(), {}
    for k, v in values.items():
        if k not in FIELDS or v in (None, ""):
            continue
        lb, kind, opts = FIELDS[k]
        if kind == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                raise ActionError(f"{lb}須為正數")
            v = float(v) if k == "amount" else int(v)
        elif k == "tolerance" and v not in opts:  # 金額容差可自行輸入「+x%／-y%」
            pc = engine.custom_tolerance(v)
            if not pc:
                raise ActionError("金額容差請以「+x%／-y%」輸入")
            if max(pc) > engine.TOL_MAX:
                raise ActionError(f"金額容差上限為 {engine.TOL_MAX}%，超過請預約外匯人員確認")
            v = "無" if pc == (0, 0) else f"+{pc[0]:g}%／-{pc[1]:g}%"
        elif kind in ("choice", "select"):
            if v not in opts:
                raise ActionError(f"請選擇{lb}")
        elif kind == "date":
            v = parse_date(v)
        else:
            v = re.sub(r"\s+", " ", str(v)).strip()[:60]
            if k in ("beneficiary_name", "applicant_name", "advising_swift"):
                v = v.upper()  # 英文欄位一律大寫
            if k == "applicant_tax" and not re.fullmatch(r"\d{8}", v):
                raise ActionError("統一編號須為 8 位數字")
        got[k] = v
    if "goods" in got and "hs" not in got:
        h = engine.lookup_goods(got["goods"])
        if h:
            got["hs"] = h["hs"]
    st["f"] |= got
    st["src"] |= dict.fromkeys(got, src)
    if "hs" in got and src != "user" and "goods" in got:
        st["src"]["hs"] = "ai"
    for k, v in got.items():
        state.audit(OWNER if src == "user" else AI, f"填寫{FIELDS[k][0]}", str(v))
    return got


def docs() -> list[str]:
    st, f = m(), m()["f"]
    if st["docs"] is not None:
        return st["docs"]
    return engine.recommended_docs(f.get("incoterm", ""), f.get("transport", "海運")) if f.get("incoterm") else []


def toggle_doc(key: str) -> None:
    if state.get()["stage"] == "submitted":
        raise ActionError("已送出申請")
    if key not in engine.policy()["doc_templates"]:
        raise ActionError("查無此單據")
    cur = list(docs())
    m()["docs"] = [k for k in cur if k != key] if key in cur else cur + [key]
    state.audit(OWNER, "調整應提示單據", key)


def checks() -> list[dict]:
    f = m()["f"]
    return engine.check_terms({**f, "docs": docs()})


def goods_result() -> dict | None:
    f = m()["f"]
    h = next((x for x in engine.hs_table() if x["hs"] == f.get("hs")), None) or engine.lookup_goods(f.get("goods", ""))
    return h


def md(d: str) -> str:
    return f"{int(d[:4])} 年 {int(d[5:7])} 月 {int(d[8:10])} 日"


def money(currency: str, amount: float) -> str:
    return f"{currency} {amount:,.0f}" if float(amount).is_integer() else f"{currency} {amount:,.2f}"


def submit(confirm: bool) -> None:
    from . import flow
    s, f = state.get(), m()["f"]
    if s["stage"] == "submitted":
        raise ActionError("已送出申請")
    if flow.frontier() != "submit":
        raise ActionError(f"「{flow.TITLE[flow.frontier()]}」需重新確認")
    if not confirm:
        raise NeedConfirm({"action": "lc_submit", "title": "確認送出開發信用狀申請", "lines": [f"受益人：{f.get('beneficiary_name')}", f"金額：{money(f['currency'], f['amount'])}",
                                                                                     f"有效期限：{md(f['expiry'])}"], "params": {}})
    s["stage"] = "submitted"
    state.audit(OWNER, "送出開發信用狀申請", money(f["currency"], f["amount"]))
    s["progress"] = nodes()
    progress.start(s["progress"])
    s["panels"] = []
    say("開發信用狀申請已送出。辦理進度顯示於工作頁。")


def nodes() -> list[dict]:
    sec = engine.policy()["progress_seconds"]

    def node(stage, label, kind, agents, eta=None):
        return {"stage": stage, "label": label, "kind": kind, "agents": [{"name": a, "activities": acts} for a, acts in agents], "seconds": sec[stage],
                "status": progress.TODO, "started": None, "done_at": None, "blocker": None, "eta": eta}
    return [node("accept", "申請受理", "auto", [("申請受理 Agent", ["登記申請書內容"])]),
            node("review", "條件審核", "auto", [("條件一致性 Agent", [f"檢核 {c['title']}" for c in checks()]), ("輸入規定 Agent", ["比對貨品分類號列"])]),
            node("limit", "額度與保證金確認", "bank", [("銀行", ["確認開狀額度與保證金"])], "預計 1 個工作天"),
            node("swift", "開狀電文發送", "bank", [("銀行", ["發送開狀電文"])], "額度確認後"),
            node("advise", "通知銀行通知受益人", "bank", [("銀行", ["通知受益人"])], "電文發送後")]


def tick() -> None:
    from ... import bank
    s = state.get()
    if s["stage"] != "submitted" or not s["progress"]:
        return
    done = progress.tick(s["progress"], lambda n: None, lambda n: True, bank.passed)
    for n in done:
        for a in n["agents"]:
            state.audit(a["name"], f"完成：{n['label']}")
    if done:
        state.save()


def situation() -> list[str]:
    from . import flow
    s, f = state.get(), m()["f"]
    out = [f"信用狀：{money(f['currency'], f['amount'])}"] if f.get("amount") and f.get("currency") else []
    out.append("進度：已送出申請" if s["stage"] == "submitted" else f"進度：{flow.TITLE.get(s['at'], '尚未開始')}")
    return out


def book_callback(slot: str, slots_: list[str]) -> None:
    if slot not in slots_:
        raise ActionError("請選擇時段")
    state.get()["callback"] = {"slot": slot, "summary": situation()}
    state.audit(OWNER, "預約行員回電", slot)
    say(f"已預約{slot}由行員回電，目前開狀準備進度將一併提供予行員。")
