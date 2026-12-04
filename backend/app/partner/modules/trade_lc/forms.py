"""開發信用狀申請書（簡表）：每列印 SWIFT MT700 欄位代號＋中文欄名，內容全部來自前面各步。"""
from __future__ import annotations

from ...config import DEMO_DATE
from ...engine.text import roc
from ...evidence import Facts
from . import engine, service
from .service import md, money


def application(f: Facts) -> dict:
    v = service.m()["f"]
    mk = lambda k: f.m(f"lc.{k}") if f"lc.{k}" in f.d else "—"
    tpl = engine.policy()["doc_templates"]
    docs = "；".join(f"{tpl[k]['label']} {tpl[k]['copies']} 份" for k in service.docs()) or "—"
    pay = "—" if not v.get("tenor") else "AT SIGHT（即期）" if v["tenor"] == "即期" else f"{v.get('tenor_days', '—')} DAYS AFTER SIGHT（遠期）"
    rows = [("40A 信用狀種類", "IRREVOCABLE（不可撤銷）"), ("31D 有效期限與地點", f"{mk('expiry')}・{v.get('expiry_place', '—')}"),
            ("50 申請人", f"{v.get('applicant_name', '—')}（統一編號 {v.get('applicant_tax', '—')}）"), ("59 受益人", f"{v.get('beneficiary_name', '—')}・{v.get('beneficiary_country', '—')}"),
            ("32B 幣別金額", mk("amount")), ("金額大寫", engine.amount_words(v["currency"], v["amount"]) if v.get("amount") and v.get("currency") else "—"),
            ("39A 金額容差", v.get("tolerance")), ("42C 付款期限", pay), ("43P 分批裝運", v.get("partial")), ("43T 轉運", v.get("transship")),
            ("44E 裝運港", v.get("from_port") or "—"), ("44F 卸貨港", v.get("to_port")), ("44C 最後裝運日", mk("latest_ship")),
            ("45A 貨品", f"{v.get('goods', '—')}（{v.get('hs', '—')}）・{v.get('incoterm', '')} {v.get('to_port', '')}"), ("46A 應提示單據", docs),
            ("48 提示期間", mk("presentation")), ("49 保兌", v.get("confirm")), ("71B 費用負擔", v.get("charges")),
            ("57A 通知銀行", v.get("advising_swift") or "由本行選定"), ("扣款帳號", v.get("debit_account") or "—")]
    return {"bank": "華南銀行（示範）", "branch": "國外部", "title": "開發信用狀申請書", "case_no": "LC-" + DEMO_DATE.replace("-", ""), "date": roc(DEMO_DATE),
            "blocks": [{"type": "fields", "heading": "一、信用狀條件", "rows": [[k, x if x not in (None, "") else "—"] for k, x in rows]}],
            "sign": ["申請人（公司章）", "負責人", "日期"]}


FORMS = {"LC-APP": application}
