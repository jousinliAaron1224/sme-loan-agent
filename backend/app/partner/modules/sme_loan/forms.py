"""客戶要簽的三張銀行表單：授信申請書、信用保證申請書、同一關係人資料表。數字都用 fact 標記。"""
from __future__ import annotations

from ... import state
from ...config import DEMO_DATE
from ...engine import store
from ...engine.text import clean, roc, wan
from ...evidence import Facts
from . import facts as fx
from .const import CASE_ID, CID

BANK, BRANCH = "華南銀行（示範）", "信義分行"


def _form(title: str, blocks: list[dict], sign: list[str], office: list[str] | None = None) -> dict:
    out = {"bank": BANK, "branch": BRANCH, "title": title, "case_no": CASE_ID, "date": roc(DEMO_DATE), "blocks": blocks, "sign": sign}
    if office:
        out["office"] = office
    return clean(out)


def _f(rows, heading=""):
    return {"type": "fields", "heading": heading, "rows": [[k, v if v not in (None, "") else "—"] for k, v in rows]}


def _base(f: Facts, b: dict) -> list:
    return [("申請人", b["name"]), ("統一編號", b["tax_id"]), ("負責人", b["responsible_person"]["name"]), ("身分證字號", b["responsible_person"]["id_no"]),
            ("設立年", f.m("co.founded")), ("資本額", f.m("co.capital")), ("行業", b["industry_label"]), ("員工", f.m("co.employees"))]


FACILITY = {"working_capital": "週轉金貸款", "capex": "資本性支出貸款", "startup": "創業貸款", "green": "資本性支出貸款"}
# 申請人聲明事項：格式參考國內銀行企業戶授信申請書常見的聲明條款（示範文字）
DECLARE = [
    "本申請書及檢附文件所載內容均屬真實，如有不實，願負法律責任。",
    "同意貴行向財團法人金融聯合徵信中心查詢本公司、負責人及保證人之信用資料，並同意貴行將往來資料提供予該中心。",
    "已收受並瞭解貴行依個人資料保護法所為之告知事項，同意貴行於授信業務之特定目的範圍內蒐集、處理及利用相關個人資料。",
    "本公司負責人、主要股東與貴行無銀行法第 32 條、第 33 條所稱之利害關係；如有變更，將立即通知貴行。",
    "本申請不代表貴行同意授信；授信額度、期間、利率及擔保條件，以貴行核定並簽訂契約者為準。",
]


def application(f: Facts) -> dict:
    """授信申請書（企業戶）：申請人基本資料、申請授信內容、保證及擔保、財務概況、借款往來、聲明事項、簽章、本行填寫欄。"""
    eff, b = fx.effective(), store.borrower(CID)
    p = store.product(eff["product_code"])
    c, months = p["code"], state.get()["tenor_months"] or eff["tenor_months"]
    use = f"{eff['purpose_text']}，申請 {f.m('in.amount')}，期間 {f.m('in.months')}。"
    pay = f"以{b['industry_label']}本業收入償還。"
    if "fin.2025.revenue" in f.d:
        y = store.financials(CID)[-1]["year"]
        pay += f"{y} 年營收 {f.m(f'fin.{y}.revenue')}（401 銷售額 {f.m(f'vat.{y}')}），淨利 {f.m(f'fin.{y}.net_income')}，利息保障倍數 {f.m('r.icr')}。"
    kind = ("短期" if months <= 12 else "中期" if months <= 84 else "長期") + FACILITY.get(p["purpose"][0], "週轉金貸款")
    rate = f"機動計息，依本行核定（本方案年利率 {f.m(f'prd.{c}.rate_lo')}～{f.m(f'prd.{c}.rate_hi')}）" if f"prd.{c}.rate_lo" in f.d else "機動計息，依本行核定"
    sme = f"申請移送信保基金保證，保證成數 {f.m(f'prd.{c}.ratio')}" if eff.get("sme_guarantee_requested") and p["sme_guarantee"]["ratio"] else "無"
    cols = [x for x in store.collateral_of(CID) if x.get("collateral_id") in eff.get("collateral_ids", [])]
    gs = eff["guarantors"]
    blocks = [
        _f([("公司名稱", b["name"]), ("統一編號", b["tax_id"]), ("負責人", b["responsible_person"]["name"]), ("身分證字號", b["responsible_person"]["id_no"]),
            ("設立年", f.m("co.founded")), ("實收資本額", f.m("co.capital")), ("行業別", b["industry_label"]), ("員工人數", f.m("co.employees")),
            ("主要股東", "、".join(s["name"] for s in b.get("shareholders", [])) or "—"), ("營業概況", b.get("history", "—"))], "一、申請人基本資料"),
        _f([("授信種類", kind), ("申請方案", f"{c} {p['name']}"), ("申請金額", f.m("in.amount")), ("借款期間", f.m("in.months")),
            ("動用方式", "一次撥貸"), ("還款方式", eff.get("repayment") or "按月本息平均攤還"), ("利率", rate), ("資金用途", use), ("還款來源", pay)], "二、申請授信內容"),
        _f([("連帶保證人", "、".join(g["name"] for g in gs) or "無"), ("與申請人關係", "、".join(g["relation"] for g in gs) or "—"),
            ("擔保品", "、".join(x.get("type", "擔保品") for x in cols) or "無（信用授信）"), ("信用保證", sme)], "三、保證及擔保"),
    ]
    yrs = [x["year"] for x in store.financials(CID) if f"fin.{x['year']}.revenue" in f.d]
    if yrs:
        blocks.append({"type": "table", "heading": "四、最近三年財務概況", "head": ["年度", "營業收入", "稅後淨利", "短期借款"],
                       "rows": [[f"{y} 年", f.m(f"fin.{y}.revenue"), f.m(f"fin.{y}.net_income"), f.m(f"fin.{y}.short_term_debt")] for y in yrs]})
    blocks.append({"type": "notes", "heading": f"{'五' if yrs else '四'}、申請人聲明事項", "items": DECLARE})
    return _form("授信申請書", blocks, ["申請人（公司大小章）", "負責人", "連帶保證人", "日期"], ["收件日期", "經辦", "覆核", "主管"])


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
        checks.append((f"設立滿 {f.m(f'prd.{c}.years')}", years >= e["min_years"]))
    fee = fx.rg(f, f"est.{c}.fee_lo", f"est.{c}.fee_hi")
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
        f.src(f"rel.{i}", x["credit_balance"], wan(x["credit_balance"]), f"D07-{CID}", f"rel_{i}")
        rows.append([x["name"], x["relation"], f.m(f"rel.{i}")])
    return _form("同一關係人資料表", [_f([("申請人", b["name"]), ("負責人", b["responsible_person"]["name"])]),
                              {"type": "table", "heading": "關係人", "head": ["姓名／公司", "關係", "本行授信餘額"], "rows": rows}], ["申請人（公司章）", "負責人", "日期"])


FORMS = {"D01": application, "D07": related_form, "D09": guarantee_form}
