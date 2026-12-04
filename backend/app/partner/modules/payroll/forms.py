"""薪資轉帳約定書（簡表）：內容全部來自前面各步；帳號遮罩。"""
from __future__ import annotations

from ...config import DEMO_DATE
from ...engine.text import roc
from ...evidence import Facts
from . import engine, service


def contract(f: Facts) -> dict:
    st = service.m()
    v = st["f"]
    c = service.check() if st["rows"] else {"count": 0, "own": 0, "other": 0}
    mk = lambda k: f.m(f"pr.{k}") if f"pr.{k}" in f.d else "—"
    rows = [("委託單位統一編號", v.get("tax_id")), ("撥薪帳號", engine.mask_account(v.get("account_no", "")) if v.get("account_no") else "—"),
            ("撥薪日", f"每月 {mk('pay_day')}，遇例假日{v.get('holiday', '—')}"), ("扣款時點", engine.policy()["deduct_time"]),
            ("摘要（存摺附言）", v.get("memo")), ("跨行入帳手續費", v.get("fee")), ("媒體傳送方式", v.get("channel")),
            ("員工人數", f"{c['count']} 人（本行 {c['own']} 人、他行 {c['other']} 人）" if c["count"] else "—"),
            ("每月實發總額", mk("total") if "pr.total" not in f.d else f.m("pr.total")), ("經辦人員", v.get("maker")), ("放行主管", v.get("approver"))]
    return {"bank": "華南銀行（示範）", "branch": "", "title": "薪資轉帳約定書", "case_no": "PR-" + DEMO_DATE.replace("-", ""), "date": roc(DEMO_DATE),
            "blocks": [{"type": "fields", "heading": "一、約定內容", "rows": [[k, x if x not in (None, "") else "—"] for k, x in rows]}],
            "sign": ["委託單位（公司章）", "負責人", "日期"]}


FORMS = {"PR-CON": contract}
