"""薪資轉帳：狀態（state["m"]["payroll"]）、問句、各步動作。對客戶一無所知，名單只來自客戶上傳。"""
from __future__ import annotations

import re

from ... import progress, state
from ...config import DEMO_DATE
from ...state import ActionError, NeedConfirm
from . import engine

ID = "payroll"
OWNER, AI = "客戶", "AI 夥伴"
OPENING = "您好，我是華南銀行 AI 金融夥伴，將協助貴公司完成薪資轉帳開辦準備。約定書經本行人員確認後生效。"
ACCOUNT = [("has_account", "撥薪帳戶", "choice", ["已在本行開戶", "尚未開戶"]), ("account_no", "撥薪帳號", "text", None), ("tax_id", "統一編號", "text", None),
           ("pay_day", "撥薪日（每月）", "number", None), ("holiday", "遇例假日", "choice", ["提前", "順延"]), ("headcount", "預估人數", "number", None),
           ("total", "每月薪資總額", "number", None), ("fee", "跨行入帳手續費", "choice", ["公司負擔", "員工負擔"]), ("memo", "摘要（存摺附言）", "text", None)]
ONBOARD = [("onboard", "員工開戶方式", "choice", ["預約行員到公司辦理團體開戶", "員工自行線上開戶"])]
CONTRACT = [("maker", "經辦人員", "text", None), ("approver", "放行主管", "text", None), ("channel", "媒體傳送方式", "choice", ["企業網路銀行上傳"])]
FIELDS = {k: (lb, kind, opts) for k, lb, kind, opts in ACCOUNT + ONBOARD + CONTRACT}
UNIT = {"pay_day": ("日", 1), "headcount": ("人", 1), "total": ("萬元", 10000)}
STEP_FIELDS = {"account": [k for k, *_ in ACCOUNT], "onboard": ["onboard"], "contract": [k for k, *_ in CONTRACT]}
QUESTION = {
    "has_account": "請問貴公司是否已在本行開立存款帳戶，作為撥付薪資的扣款帳戶？", "account_no": "請提供撥薪帳戶之本行帳號。",
    "tax_id": "請提供貴公司的統一編號。",
    "pay_day": "請問貴公司每月的撥薪日為何？遇例假日時提前或順延？", "holiday": "請問貴公司每月的撥薪日為何？遇例假日時提前或順延？",
    "headcount": "請問本次預計辦理薪資轉帳的員工人數與每月薪資總額大約是多少？", "total": "請問本次預計辦理薪資轉帳的員工人數與每月薪資總額大約是多少？",
    "fee": "請問跨行入帳（薪資轉入他行帳戶）之手續費由何方負擔？", "memo": "請問員工存摺附言之摘要為何（7 字以內）？",
    "rows": "請上傳員工名單，或下載空白範本填寫後上傳。",
    "onboard": "請問需開立本行帳戶之員工，採行員到公司辦理團體開戶或員工自行線上開戶？",
    "maker": "請問負責建立撥薪資料的經辦人員與負責放行的主管分別為何？", "approver": "請問負責建立撥薪資料的經辦人員與負責放行的主管分別為何？",
    "channel": "請確認媒體傳送方式。",
}


def m() -> dict:
    return state.get().setdefault("m", {}).setdefault(ID, {"f": {"memo": "薪資", "channel": "企業網路銀行上傳"}, "src": {"memo": "ai", "channel": "ai"},
                                                           "rows": [], "contract_ok": False})


def say(text: str, step: str = "", options: list[str] | None = None) -> None:
    from ...evidence import used
    from .flow import facts as build
    ids = used(text)
    state.say(text, facts=build().public(ids) if ids else {}, step=step, options=options)


def begin() -> None:
    s = state.get()
    s["module"], s["at"] = ID, "account"
    m()
    state.audit(AI, "開啟薪資轉帳", "第一句話")
    state.say(OPENING)


def first_question() -> str:
    return QUESTION["has_account"]


def missing(step: str) -> list[str]:
    st = m()
    if step in ("roster", "check"):
        return [] if st["rows"] else ["rows"]
    if step == "onboard" and check()["other"] == 0:
        return []
    keys = STEP_FIELDS.get(step, [])
    if step == "account" and st["f"].get("has_account") == "尚未開戶":
        keys = ["has_account"]
    return [k for k in keys if st["f"].get(k) in (None, "")]


def next_question() -> tuple[str, list[str]]:
    at = state.get()["at"]
    if at == "account" and m()["f"].get("has_account") == "尚未開戶":
        return "撥薪帳戶須為本行存款帳戶，請先辦理企業開戶。", []
    miss = missing(at)
    if not miss:
        return "", []
    k = miss[0]
    return QUESTION[k], (FIELDS[k][2] or []) if k in FIELDS else []


def save(values: dict, src: str = "user") -> dict:
    if state.get()["stage"] == "submitted":
        raise ActionError("已送出開辦申請，如需修改請預約行員回電")
    st, got = m(), {}
    for k, v in values.items():
        if k not in FIELDS or v in (None, ""):
            continue
        lb, kind, opts = FIELDS[k]
        if kind == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
                raise ActionError(f"{lb}須為正數")
            v = int(v)
            if k == "pay_day" and not 1 <= v <= 31:
                raise ActionError("撥薪日須為 1 至 31 日")
        elif kind == "choice":
            if v not in opts:
                raise ActionError(f"請選擇{lb}")
        else:
            v = re.sub(r"\s+", " ", str(v)).strip()[:40]
            if k == "tax_id" and not re.fullmatch(r"\d{8}", v):
                raise ActionError("統一編號須為 8 位數字")
            if k == "account_no" and not re.fullmatch(r"\d{10,14}", v):
                raise ActionError("撥薪帳號須為 10 至 14 碼數字")
            if k == "memo" and len(v) > engine.policy()["memo_max"]:
                raise ActionError("摘要須為 7 字以內")
        got[k] = v
    st["f"] |= got
    st["src"] |= dict.fromkeys(got, src)
    for k, v in got.items():
        state.audit(OWNER if src == "user" else AI, f"填寫{FIELDS[k][0]}", engine.mask_account(str(v)) if k == "account_no" else str(v))
    return got


# ---------- 名單 ----------
def upload_roster() -> None:
    if state.get()["stage"] == "submitted":
        raise ActionError("已送出開辦申請")
    m()["rows"] = engine.sample_roster()
    state.audit(OWNER, "上傳員工名單", f"{len(m()['rows'])} 筆")


def fix_row(no: int, key: str, value) -> None:
    rows = m()["rows"]
    if state.get()["stage"] == "submitted" or not 1 <= no <= len(rows) or key not in ("id_no", "bank", "branch", "account", "amount"):
        raise ActionError("無法修改此欄位")
    if key == "amount":
        try:
            value = int(round(float(value)))
        except (TypeError, ValueError):
            raise ActionError("實發金額須為數字") from None
    else:
        value = re.sub(r"\s", "", str(value)).upper()
    rows[no - 1][key] = value
    state.audit(OWNER, f"修正員工名單第 {no} 列", key)


def check() -> dict:
    return engine.check_roster(m()["rows"])


# ---------- 約定書與送出 ----------
def roc(d: str) -> str:
    return f"{int(d[:4]) - 1911:03d}{d[5:7]}{d[8:10]}"


def first_pay_date() -> str:
    from datetime import date
    day = int(m()["f"].get("pay_day") or 5)
    d = date.fromisoformat(DEMO_DATE)
    y, mo = (d.year, d.month + 1) if d.month < 12 else (d.year + 1, 1)
    return date(y, mo, min(day, 28)).isoformat()


def md(d: str) -> str:
    return f"{int(d[5:7])} 月 {int(d[8:10])} 日"


def media() -> list[bytes]:
    f = m()["f"]
    return engine.media_file(f.get("tax_id", ""), f.get("account_no", ""), roc(first_pay_date()), f.get("memo", ""), m()["rows"])


def finish(confirm: bool) -> None:
    from . import flow
    s = state.get()
    if s["stage"] == "submitted":
        raise ActionError("已送出開辦申請")
    if flow.frontier() != "file":
        raise ActionError(f"「{flow.TITLE[flow.frontier()]}」需重新確認")
    c = check()
    if not confirm:
        raise NeedConfirm({"action": "finish", "title": "送出開辦申請", "lines": [f"員工 {c['count']} 人", f"每月實發總額 {c['total'] / 10000:,.1f} 萬元"], "params": {}})
    s["stage"] = "submitted"
    state.audit(OWNER, "送出薪資轉帳開辦申請", f"{c['count']} 筆")
    s["progress"] = nodes()
    progress.start(s["progress"])
    from ....intake.hook import submitted as intake_submitted  # 後台收件掛勾（app/intake）
    intake_submitted(ID)
    s["panels"] = []
    say("薪資轉帳開辦申請已送出。辦理進度顯示於工作頁。")


def nodes() -> list[dict]:
    sec, c = engine.policy()["progress_seconds"], check()

    def node(stage, label, kind, agents, eta=None):
        return {"stage": stage, "label": label, "kind": kind, "agents": [{"name": a, "activities": acts} for a, acts in agents], "seconds": sec[stage],
                "status": progress.TODO, "started": None, "done_at": None, "blocker": None, "eta": eta}
    return [node("accept", "約定書受理", "auto", [("約定書受理 Agent", ["登記約定書內容"])]),
            node("build", "名單建檔", "auto", [("名單檢核 Agent", [f"建檔員工名單（{i}／{c['count']} 列）" for i in range(1, c["count"] + 1)]),
                                             ("本行帳戶比對 Agent", [f"比對本行帳戶（{c['own']}／{c['count']} 已有帳戶）"])]),
            node("onboard", "員工開戶", "bank", [("銀行", [f"{c['own']}／{c['count']} 已有帳戶"])], f"{c['own']}／{c['count']} 已有帳戶"),
            node("perm", "企業網銀權限設定", "bank", [("銀行", ["設定經辦與放行權限"])], "預計 1 個工作天"),
            node("first", "首次撥薪", "bank", [("銀行", ["依撥薪日撥付"])], md(first_pay_date()))]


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
    s = state.get()
    c = check() if m()["rows"] else None
    out = [f"員工名單：{c['count']} 人"] if c else []
    out.append("進度：已送出開辦申請" if s["stage"] == "submitted" else f"進度：{flow.TITLE.get(s['at'], '尚未開始')}")
    return out


def book_callback(slot: str, slots_: list[str]) -> None:
    if slot not in slots_:
        raise ActionError("請選擇時段")
    state.get()["callback"] = {"slot": slot, "summary": situation()}
    state.audit(OWNER, "預約行員回電", slot)
    say(f"已預約{slot}由行員回電，目前薪資轉帳準備進度將一併提供予行員。")
