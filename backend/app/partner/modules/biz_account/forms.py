"""開戶申請書（預填簡表）：內容全部來自前面各步，數字帶出處標記。"""
from __future__ import annotations

from ...config import DEMO_DATE
from ...engine.text import roc
from ...evidence import Facts
from . import service


def _f(rows, heading=""):
    return {"type": "fields", "heading": heading, "rows": [[k, v if v not in (None, "") else "—"] for k, v in rows]}


def application(f: Facts) -> dict:
    st = service.m()
    v, b = st["f"], st["booking"]
    mk = lambda k: f.m(f"ba.{k}") if f"ba.{k}" in f.d else "—"
    u = service.ubo()
    owners = [[o["name"], next((f.m(f"ba.h.{i}") for i, h in enumerate(st["holders"]) if h["name"] == o["name"]), "—") if o["pct"] is not None else "高階管理人員"] for o in u["owners"]]
    return {"bank": "華南銀行（示範）", "branch": b.get("branch") or "—", "title": "開戶申請書", "case_no": "BA-" + DEMO_DATE.replace("-", ""), "date": roc(DEMO_DATE), "blocks": [
        _f([("公司名稱", v.get("name")), ("統一編號", v.get("tax_id")), ("組織型態", v.get("org")), ("代表人", mk("rep")), ("資本額", mk("capital")), ("設立日期", roc(service.to_date(v["founded"])) if v.get("founded") and service.to_date(v["founded"]) else v.get("founded")),
            ("登記地址", v.get("address")), ("主要營業處所", v.get("office")), ("董監事／經理人", v.get("officers")), ("產業", v.get("industry"))], "一、公司資料"),
        {"type": "table", "heading": "二、實質受益人", "head": ["姓名", "持股比例"], "rows": owners or [["—", "—"]]},
        _f([(service.FIELDS[k][0], v.get(k)) for k in service.STEP_FIELDS["purpose"]], "三、開戶目的與往來"),
        _f([(service.FIELDS[k][0], v.get(k)) for k in service.STEP_FIELDS["setup"]] + [("印鑑", "公司章及負責人章")], "四、帳戶與服務"),
        _f([("分行", b.get("branch")), ("日期", service.md(b["date"]) if b.get("date") else None), ("時段", b.get("time")), ("辦理人", b.get("who"))], "五、臨櫃面簽預約"),
    ], "sign": ["公司章", "負責人章", "日期"]}


FORMS = {"BA-APP": application}
