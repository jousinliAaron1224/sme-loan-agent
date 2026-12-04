"""企業開戶：狀態（state["m"]["biz-account"]）、問句、從回答取值、各步動作。對客戶一無所知，資料只來自本次回答與輸入。"""
from __future__ import annotations

import re
from datetime import date

from ... import progress, state
from ...config import DEMO_DATE
from ...state import ActionError, NeedConfirm
from . import engine

ID = "biz-account"
OWNER, AI = "客戶", "AI 夥伴"
OPENING = "您好，我是華南銀行 AI 金融夥伴，將協助貴公司完成開戶準備。帳戶開立由本行人員於臨櫃核驗後辦理。"

# (key, 標籤, 種類, 選項)
COMPANY = [("tax_id", "統一編號", "text", None), ("name", "公司名稱", "text", None),
           ("org", "組織型態", "choice", ["有限公司", "股份有限公司", "獨資", "合夥"]), ("rep", "代表人", "text", None),
           ("capital", "資本額", "number", None), ("founded", "設立日期", "date", None), ("address", "登記地址", "text", None),
           ("office", "主要營業處所", "text", None), ("officers", "董監事／經理人", "text", None), ("industry", "產業", "text", None)]
PURPOSE = [("purpose", "開戶目的", "choice", ["營業收付", "薪資轉帳", "貸款撥還款", "其他"]),
           ("volume", "預估每月往來金額", "choice", [o["label"] for o in engine.policy()["volume_options"]]),
           ("source", "主要資金來源", "text", None), ("offshore", "境外往來", "choice", ["無", "有"]),
           ("cash", "大額現金收付", "choice", ["無", "有"]), ("pep", "重要政治性職務人士", "choice", ["否", "是"]),
           ("us", "美國人身分", "choice", ["否", "是"]), ("tax", "稅務居住者國家", "choice", ["臺灣", "其他"])]
SETUP = [("account", "帳戶種類", "choice", ["活期存款"]), ("ebank", "企業網路銀行", "choice", ["申請", "不申請"])]
FIELDS = {k: (lb, kind, opts) for k, lb, kind, opts in COMPANY + PURPOSE + SETUP}
QUESTION = {
    "tax_id": "請提供貴公司的統一編號或公司全名。",
    "name": "請問貴公司的公司全名與組織型態（有限公司、股份有限公司、獨資或合夥）為何？",
    "org": "請問貴公司的公司全名與組織型態（有限公司、股份有限公司、獨資或合夥）為何？",
    "rep": "請問貴公司的代表人姓名為何？",
    "capital": "請問貴公司的資本額與設立登記日期為何？", "founded": "請問貴公司的資本額與設立登記日期為何？",
    "address": "請問貴公司的登記地址與主要營業處所為何？", "office": "請問貴公司的登記地址與主要營業處所為何？",
    "officers": "請問貴公司的董事、監察人或經理人姓名為何？",
    "industry": "請簡述貴公司的主要營業項目。",
    "holders": "請依序提供持股之股東姓名與持股比例。",
    "purpose": "請問貴公司本次開戶的主要用途為何？",
    "volume": "請問貴公司預估每月透過本帳戶往來的金額大約是多少？",
    "source": "請簡述貴公司主要的資金來源。",
    "offshore": "請問貴公司是否有境外往來？",
    "cash": "請問貴公司是否有大額現金收付？",
    "pep": "請問貴公司負責人或實質受益人是否擔任或曾擔任重要政治性職務（如民意代表、政府高階官員）？",
    "us": "請問貴公司負責人或實質受益人是否具美國人身分？",
    "tax": "請問貴公司的稅務居住者國家為何？",
    "account": "請問欲開立之帳戶種類為何？", "ebank": "請問是否申請企業網路銀行（貴公司於線上辦理轉帳與查詢的服務）？",
}
STEP_FIELDS = {"company": [k for k, *_ in COMPANY], "purpose": [k for k, *_ in PURPOSE], "setup": [k for k, *_ in SETUP]}


def m() -> dict:
    """本模組的狀態子樹（開啟新對話時整份清空）。"""
    return state.get().setdefault("m", {}).setdefault(ID, {"f": {}, "src": {}, "consent": False, "holders": [], "docs": {}, "booking": {}})


def say(text: str, step: str = "", options: list[str] | None = None, facts: dict | None = None) -> None:
    from ...evidence import used
    from .flow import facts as build
    ids = used(text)
    state.say(text, facts=facts if facts is not None else (build().public(ids) if ids else {}), step=step, options=options)


def begin() -> None:
    s = state.get()
    s["module"], s["at"] = ID, "company"
    m()
    state.audit(AI, "開啟企業開戶", "第一句話")
    state.say(OPENING)


def first_question() -> str:
    return QUESTION["tax_id"]


# ---------- 欄位 ----------
def missing(step: str) -> list[str]:
    st = m()
    if step == "ubo":
        return [] if st["holders"] else ["holders"]
    return [k for k in STEP_FIELDS.get(step, []) if st["f"].get(k) in (None, "")]


def next_question() -> tuple[str, list[str]]:
    """目前步驟下一個要問的（問句, 選項）；都填了回空字串。"""
    at = state.get()["at"]
    miss = missing(at)
    if not miss:
        return "", []
    k = miss[0]
    return QUESTION[k], (FIELDS[k][2] or []) if k in FIELDS else []


def _clean(v: str) -> str:
    return re.sub(r"\s+", " ", str(v)).strip()[:60]


def save(values: dict, src: str = "user") -> dict:
    s = state.get()
    if s["stage"] == "submitted":
        raise ActionError("已完成預約，如需修改請預約行員回電")
    st, got = m(), {}
    for k, v in values.items():
        if k not in FIELDS or v in (None, ""):
            continue
        lb, kind, opts = FIELDS[k]
        if kind == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v <= 10 ** 11:
                raise ActionError(f"{lb}須為正數")
            v = int(v)
        elif kind == "choice":
            if v not in opts:
                raise ActionError(f"請選擇{lb}")
        elif kind == "date":  # 日曆選單送 ISO 日期；對話可能是「2019 年 3 月」或民國年
            v = to_date(v)
            if not v:
                raise ActionError(f"請選擇{lb}")
            if v > DEMO_DATE:
                raise ActionError(f"{lb}不得晚於今日")
        else:
            v = _clean(v)
            if k == "tax_id" and not re.fullmatch(r"\d{8}", v):
                raise ActionError("統一編號須為 8 位數字")
        got[k] = v
    st["f"] |= got
    st["src"] |= dict.fromkeys(got, src)
    for k, v in got.items():
        state.audit(OWNER if src == "user" else AI, f"填寫{FIELDS[k][0]}", str(v))
    return got


def set_holders(rows: list, src: str = "user") -> None:
    if state.get()["stage"] == "submitted":
        raise ActionError("已完成預約，如需修改請預約行員回電")
    out = []
    for r in rows:
        name = _clean(r.get("name", ""))
        try:
            pct = round(float(r.get("pct")), 1)
        except (TypeError, ValueError):
            raise ActionError("持股比例須為數字") from None
        if not name or not 0 < pct <= 100:
            raise ActionError("請填寫股東姓名與 0 至 100 之持股比例")
        out.append({"name": name, "pct": pct, "natural": bool(r.get("natural", not name.endswith("公司")))})
    if sum(x["pct"] for x in out) > 100.05:
        raise ActionError("持股比例合計不得超過 100%")
    m()["holders"] = out
    m()["holders_src"] = src
    state.audit(OWNER if src == "user" else AI, "填寫股東名冊", "、".join(f"{x['name']} {x['pct']}%" for x in out))


def consent() -> None:
    m()["consent"] = True
    state.audit(OWNER, "同意蒐集與使用個人資料", "企業開戶")


# ---------- 引擎結果 ----------
def officers() -> list[str]:
    st = m()["f"]
    names = [st.get("rep", "")] + re.split(r"[、，,\s]+", st.get("officers", ""))
    return list(dict.fromkeys(n for n in names if n))


def ubo() -> dict:
    return engine.identify_ubo(m()["holders"], officers())


def to_date(v) -> str | None:
    """「2019-03-15」「2019 年 3 月（15 日）」「民國 108 年 3 月」→ ISO 日期；沒寫月日就用 1 日。"""
    t = str(v).strip()
    x = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t) or re.search(r"(?:民國\s*)?(\d{2,4})\s*年(?:\s*(\d{1,2})\s*月)?(?:\s*(\d{1,2})\s*日)?", t)
    if not x:
        return None
    y = int(x.group(1))
    y = y + 1911 if y < 1000 else y
    try:
        return date(y, int(x.group(2) or 1), int(x.group(3) or 1)).isoformat()
    except ValueError:
        return None


def months_since_founded() -> int | None:
    d = to_date(m()["f"].get("founded", "")) if m()["f"].get("founded") else None
    if not d:
        return None
    ty, tm = int(DEMO_DATE[:4]), int(DEMO_DATE[5:7])
    return (ty - int(d[:4])) * 12 + tm - int(d[5:7])


def _risk() -> str:
    """內部計分（不回傳前端，不寫進畫面）。"""
    return engine.aml_risk(m()["f"], m()["f"].get("capital"), months_since_founded())


def agent() -> bool:
    return m()["booking"].get("who") == "代理人"


def checklist() -> dict:
    st = m()
    docs = engine.documents()
    codes = engine.document_checklist(st["f"].get("org", "有限公司"), ubo(), st["f"].get("rep", ""), agent(), _risk())
    items = []
    for c in codes:
        d, file = docs[c], st["docs"].get(c)
        items.append({"code": c, "name": d["name"], "plain_name": d["name"], "desc": d["desc"], "where": d["where"], "group": d["group"],
                      "prefill": False, "status": "received" if file else "missing", "file": file, "todo": "", "form": False, "source": [], "lack": ""})
    n = sum(i["status"] == "received" for i in items)
    return {"items": items, "received": n, "total": len(items), "missing": len(items) - n, "expired": 0, "complete": n == len(items)}


def upload(code: str) -> None:
    if state.get()["stage"] == "submitted":
        raise ActionError("已完成預約，文件請於臨櫃面簽時提供")
    item = next((i for i in checklist()["items"] if i["code"] == code), None)
    if item is None:
        raise ActionError("本案無須此文件")
    again = code in m()["docs"]
    m()["docs"][code] = f"{item['name']}.pdf"
    state.audit(OWNER, f"{'重新上傳' if again else '上傳'}文件：{item['name']}", m()["docs"][code])


# ---------- 預約 ----------
def slots() -> dict:
    # 日曆可選：之後 20 個工作天（約 4 週，不含週末）
    p = engine.policy()
    return {"branches": p["branches"], "dates": engine.business_days(DEMO_DATE, 20), "times": p["times"], "who": ["負責人本人", "代理人"]}


def set_booking(key: str, value) -> None:
    if state.get()["stage"] == "submitted":
        raise ActionError("已完成預約")
    opts = slots()
    allowed = {"branch": opts["branches"], "date": opts["dates"], "time": opts["times"], "who": opts["who"]}
    if key == "date" and value not in allowed["date"]:
        raise ActionError("請選擇營業日（週一至週五，四週內）")
    if key not in allowed or value not in allowed[key]:
        raise ActionError("請選擇預約項目")
    m()["booking"][key] = value


def md(d: str) -> str:
    return f"{int(d[5:7])} 月 {int(d[8:10])} 日"


def book(confirm: bool) -> None:
    from . import flow
    s, st = state.get(), m()
    if s["stage"] == "submitted":
        raise ActionError("已完成預約")
    if flow.frontier() != "book":
        raise ActionError(f"「{flow.TITLE[flow.frontier()]}」需重新確認")
    b = st["booking"]
    if not all(b.get(k) for k in ("branch", "date", "time", "who")):
        raise ActionError("請選擇分行、日期、時段與辦理人")
    if engine.refuse_reasons(st.get("internal", {})):
        state.audit(AI, "預約暫緩", "內部檢核")
        raise ActionError("將由本行人員與您聯繫")
    if not confirm:
        raise NeedConfirm({"action": "book", "title": "確認預約", "lines": [f"{md(b['date'])} {b['time']}・{b['branch']}", f"辦理人：{b['who']}"], "params": {}})
    s["stage"] = "submitted"
    state.audit(OWNER, "確認預約臨櫃面簽", f"{b['date']} {b['time']} {b['branch']}")
    s["progress"] = nodes()
    progress.start(s["progress"])
    from ....intake.hook import submitted as intake_submitted  # 後台收件掛勾（app/intake）
    intake_submitted(ID)
    s["panels"] = []
    who = "請代理人攜帶授權書、身分證明文件正本與印鑑親臨辦理。" if agent() else "請負責人攜帶身分證明文件正本與印鑑親臨辦理。"
    say(f"已預約 {md(b['date'])} {b['time']} {b['branch']}辦理開戶。{who}")


def nodes() -> list[dict]:
    sec, b = engine.policy()["progress_seconds"], m()["booking"]

    def node(stage, label, kind, agents, eta=None):
        return {"stage": stage, "label": label, "kind": kind, "agents": [{"name": a, "activities": acts} for a, acts in agents], "seconds": sec[stage],
                "status": progress.TODO, "started": None, "done_at": None, "blocker": None, "eta": eta}
    names = [i["name"] for i in checklist()["items"]]
    out = [node("accept", "預約受理", "auto", [("預約受理 Agent", ["登記預約資料"])]),
           node("precheck", "資料預審", "auto", [("名稱與登記檢核 Agent", [f"核對公司登記資料（{i}／5 項）" for i in range(1, 6)]),
                                                ("身分文件檢核 Agent", [f"核對{n}" for n in names])]),
           node("sign", "臨櫃面簽與身分核驗", "bank", [("銀行", ["於分行核驗身分與印鑑"])], f"{md(b['date'])} {b['time']}・{b['branch']}"),
           node("open", "帳戶開立", "bank", [("銀行", ["開立活期存款帳戶"])], "面簽當日")]
    if m()["f"].get("ebank") == "申請":
        out.append(node("ebank", "企業網路銀行啟用", "bank", [("銀行", ["寄送啟用通知"])], "帳戶開立後"))
    return out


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


# ---------- 對話中途回答 ----------
def situation() -> list[str]:
    from . import flow
    st, out = m(), []
    if st["f"].get("name"):
        out.append(f"公司：{st['f']['name']}")
    s = state.get()
    out.append("進度：已預約臨櫃面簽" if s["stage"] == "submitted" else f"進度：{flow.TITLE.get(s['at'], '尚未開始')}")
    return out


def book_callback(slot: str, slots_: list[str]) -> None:
    if slot not in slots_:
        raise ActionError("請選擇時段")
    state.get()["callback"] = {"slot": slot, "summary": situation()}
    state.audit(OWNER, "預約行員回電", slot)
    say(f"已預約{slot}由行員回電，目前開戶準備進度將一併提供予行員。")
