"""客戶要簽的三張銀行表單：授信申請書、信用保證申請書、同一關係人資料表。數字都用 fact 標記。"""
from __future__ import annotations

from ... import state
from ...config import DEMO_DATE
from ...engine import store
from ...engine.text import clean, roc
from ...evidence import Facts
from . import facts as fx
from .const import CASE_ID, CID

BANK, BRANCH = "華南銀行（示範）", "信義分行"


def _form(title: str, blocks: list[dict], sign: list[str]) -> dict:
    return clean({"bank": BANK, "branch": BRANCH, "title": title, "case_no": CASE_ID, "date": roc(DEMO_DATE), "blocks": blocks, "sign": sign})


def _f(rows, heading=""):
    return {"type": "fields", "heading": heading, "rows": [[k, v if v not in (None, "") else "—"] for k, v in rows]}


def _base(f: Facts, b: dict) -> list:
    return [("申請人", b["name"]), ("統一編號", b["tax_id"]), ("負責人", b["responsible_person"]["name"]), ("身分證字號", b["responsible_person"]["id_no"]),
            ("成立年", f.m("co.founded")), ("資本額", f.m("co.capital")), ("行業", b["industry_label"]), ("員工", f.m("co.employees"))]


def application(f: Facts) -> dict:
    eff, b = fx.effective(), store.borrower(CID)
    p = store.product(eff["product_code"])
    use = f"{eff['purpose_text']}，申請 {f.m('in.amount')}，期間 {f.m('in.months')}。"
    pay = f"以{b['industry_label']}本業收入償還。"
    if "fin.2025.revenue" in f.d:
        y = store.financials(CID)[-1]["year"]
        pay += f"{y} 年營收 {f.m(f'fin.{y}.revenue')}（401 銷售額 {f.m(f'vat.{y}')}），淨利 {f.m(f'fin.{y}.net_income')}，利息保障倍數 {f.m('r.icr')}。"
    return _form("授信申請書", [
        _f(_base(f, b), "一、申請人"),
        _f([("申請方案", f"{p['code']} {p['name']}"), ("申請金額", f.m("in.amount")), ("期間", f.m("in.months")), ("還款方式", "按月本息平均攤還"), ("資金用途", use), ("還款來源", pay)], "二、申請內容"),
        _f([("保證人", "、".join(g["name"] for g in eff["guarantors"]) or "無"), ("信用保證", "申請送保" if eff.get("sme_guarantee_requested") else "無")], "三、保證"),
    ], ["申請人（公司章）", "負責人", "日期"])


def guarantee_form(f: Facts) -> dict:
    eff, b = fx.effective(), store.borrower(CID)
    p = store.product(eff["product_code"])
    c, e = p["code"], p["eligibility"]
    rule = store.policy()["sme_criteria"][b["sme_category"]]
    ok = b["capital"] <= rule.get("capital_max", 0) or b["employees"] < rule["employees_max"]
    years = int(DEMO_DATE[:4]) - b["founded_year"]
    checks = [("符合中小企業認定", ok), (f"申請金額在 {f.m(f'prd.{c}.amount')}以內", state.get()["requested_amount"] <= p["amount_max"]),
              (f"期間在 {f.m(f'prd.{c}.tenor')}以內", state.get()["tenor_months"] <= p["tenor_months_max"])]
    if e.get("min_years"):
        checks.append((f"成立滿 {f.m(f'prd.{c}.years')}", years >= e["min_years"]))
    fee = f"{f.m(f'est.{c}.fee_lo')}～{f.m(f'est.{c}.fee_hi')}"
    return _form("信用保證申請書", [
        _f(_base(f, b), "一、企業資料"),
        _f([("授信方案", f"{c} {p['name']}"), ("授信金額", f.m("in.amount")), ("授信期間", f.m("in.months")), ("保證成數", f.m(f"prd.{c}.ratio")),
            ("保證金額", f.m(f"est.{c}.guaranteed")), ("保證手續費", fee), ("資金用途", eff["purpose_text"])], "二、保證內容"),
        {"type": "table", "heading": "三、送保條件", "head": ["項目", "結果"], "rows": [[k, "符合" if v else "待確認"] for k, v in checks]},
    ], ["申請企業", "負責人", "日期"])


def related_form(f: Facts) -> dict:
    b = store.borrower(CID)
    rows = []
    for i, x in enumerate(b["same_related_parties"] + b["related_companies"]):
        f.src(f"rel.{i}", x["credit_balance"], fx.ntd(x["credit_balance"]), f"D07-{CID}", f"rel_{i}")
        rows.append([x["name"], x["relation"], f.m(f"rel.{i}")])
    return _form("同一關係人資料表", [_f([("申請人", b["name"]), ("負責人", b["responsible_person"]["name"])]),
                              {"type": "table", "heading": "關係人", "head": ["姓名／公司", "關係", "本行授信餘額"], "rows": rows}], ["申請人（公司章）", "負責人", "日期"])


FORMS = {"D01": application, "D07": related_form, "D09": guarantee_form}
