"""企業貸款模組的數字與出處：每個畫面上的數字都在這裡建成 fact。"""
from __future__ import annotations

from ... import state
from ...engine import assess, guarantee, store
from ...engine.text import pct, wan, wan1
from ...evidence import Facts
from .const import CASE_ID, CID


def rg(f: Facts, lo: str, hi: str) -> str:
    """區間：單位只寫一次（101.1～101.8 萬元）。"""
    if f.d[lo]["text"] == f.d[hi]["text"]:
        return f.m(lo)
    return f"{f.m(lo, f.d[lo]['text'].split(' ')[0])}～{f.m(hi)}"


def x10(r: float) -> str:
    return f"{r * 10:g} 成"


def effective() -> dict:
    return assess.effective_case(CASE_ID, state.get())


def build(with_credit: bool | None = None) -> Facts:
    """with_credit：是否含聯徵（預設看客戶有沒有同意）。"""
    s, f = state.get(), Facts()
    eff = effective()
    b = store.borrower(CID)
    with_credit = s["consent"] if with_credit is None else with_credit
    # 公司
    f.src("co.capital", b["capital"], wan(b["capital"]), f"D02-{CID}", "capital")
    f.src("co.founded", b["founded_year"], f"{b['founded_year']} 年", f"D02-{CID}", "founded_year")
    years = int(state.DEMO_DATE[:4]) - b["founded_year"]
    f.calc("co.years", years, f"{years} 年", "營運年資", ["co.founded"], f"{state.DEMO_DATE[:4]} − {f.m('co.founded')}")
    f.src("co.employees", b["employees"], f"{b['employees']} 人", f"D04-{CID}-2025", "employees")
    # 使用者輸入
    amt = s["requested_amount"]
    if amt:
        f.said("in.amount", amt, wan(amt), "申請金額")
    if s["tenor_months"]:
        f.said("in.months", s["tenor_months"], f"{s['tenor_months']} 個月", "借款期間")
    if "years" in s["answers"]:
        f.said("in.years", s["answers"]["years"], f"{s['answers']['years']} 年", "營運年資")
    # 方案
    for p in store.products():
        c, d, g = p["code"], f"PRD-{p['code']}", p["sme_guarantee"]
        f.src(f"prd.{c}.amount", p["amount_max"], wan(p["amount_max"]), d, "amount_max")
        f.src(f"prd.{c}.tenor", p["tenor_months_max"], f"{p['tenor_months_max']} 個月", d, "tenor_max")
        f.src(f"prd.{c}.rate_lo", p["rate_range"][0], f"{p['rate_range'][0]}%", d, "rate_lo")
        f.src(f"prd.{c}.rate_hi", p["rate_range"][1], f"{p['rate_range'][1]}%", d, "rate_hi")
        f.src(f"prd.{c}.ratio", g["ratio"], x10(g["ratio"]), d, "ratio")
        f.src(f"prd.{c}.fee", g["fee_rate_range"], f"{g['fee_rate_range'][0] * 100:g}%–{g['fee_rate_range'][1] * 100:g}%", d, "fee")
        y = p["eligibility"].get("min_years") or p["eligibility"].get("max_years")
        if y:
            f.src(f"prd.{c}.years", y, f"{y} 年", d, "years")
    for p in store.products():
        a = amt or s["answers"].get("amount")
        m = min(s["tenor_months"] or store.case(CASE_ID)["tenor_months"], p["tenor_months_max"])
        if a and a <= p["amount_max"]:
            add_estimate(f, p, a, m)
    if "D04" in s["docs"] or s["consent"]:
        add_financials(f, eff, with_credit)
    return f


def add_estimate(f: Facts, p: dict, amount: int, months: int, k: str = "est") -> dict:
    """某方案某金額期數的試算 fact：{k}.{code}.*"""
    e, c = guarantee.estimate(p, amount, months), p["code"]
    ia, im = f"{k}.{c}.amount", f"{k}.{c}.months"
    f.said(ia, amount, wan(amount), "申請金額")
    f.said(im, months, f"{months} 個月", "借款期間")
    for i, (side, rate) in enumerate((("lo", "rate_lo"), ("hi", "rate_hi"))):
        r = f"prd.{c}.{rate}"
        f.calc(f"{k}.{c}.pay_{side}", e["monthly_range"][i], wan1(e["monthly_range"][i]), "月付金", [ia, im, r],
               f"{f.m(ia)}，{f.m(im)}，年利率 {f.m(r)}，本息平均攤還")
        f.calc(f"{k}.{c}.int_{side}", e["interest_range"][i], wan1(e["interest_range"][i]), "利息", [f"{k}.{c}.pay_{side}", im, ia],
               f"{f.m(f'{k}.{c}.pay_{side}')} × {f.m(im)} − {f.m(ia)}")
        f.calc(f"{k}.{c}.fee_{side}", e["fee_range"][i], wan1(e["fee_range"][i]), "保證手續費", [ia, f"prd.{c}.ratio", f"prd.{c}.fee", im],
               f"{f.m(ia)} × {f.m(f'prd.{c}.ratio')} × 年率 {f.m(f'prd.{c}.fee')} × {f.m(im)}")
        f.calc(f"{k}.{c}.cost_{side}", e["total_cost_range"][i], wan1(e["total_cost_range"][i]), "總成本",
               [f"{k}.{c}.int_{side}", f"{k}.{c}.fee_{side}"] if e["guarantee_ratio"] else [f"{k}.{c}.int_{side}"],
               f"利息 {f.m(f'{k}.{c}.int_{side}')}" + (f" ＋ 保證手續費 {f.m(f'{k}.{c}.fee_{side}')}" if e["guarantee_ratio"] else ""))
    f.calc(f"{k}.{c}.guaranteed", e["guaranteed_amount"], wan(e["guaranteed_amount"]), "保證金額", [ia, f"prd.{c}.ratio"], f"{f.m(ia)} × {f.m(f'prd.{c}.ratio')}")
    return e


def add_financials(f: Facts, eff: dict, with_credit: bool) -> None:
    r = assess.run(eff)
    fin, cv, nd = store.financials(CID), r["crossval"], r["need"]
    y, py = cv["year"], cv["year"] - 1
    for fy in fin:
        for k in ("revenue", "cogs", "opex", "interest_expense", "depreciation", "net_income", "cash", "receivables", "inventory", "payables", "short_term_debt", "total_assets"):
            f.src(f"fin.{fy['year']}.{k}", fy[k], wan(fy[k]), f"D04-{CID}-{fy['year']}", k)
    for v in store.vat(CID):
        f.src(f"vat.{v['period']}", v["sales"], wan(v["sales"]), f"D05-{CID}-{v['period'].replace('/', '-')}", "sales")
    for yy in (py, y):
        ps = [v["period"] for v in store.vat(CID) if v["year"] == yy]
        t = sum(v["sales"] for v in store.vat(CID) if v["year"] == yy)
        f.calc(f"vat.{yy}", t, wan(t), f"{yy} 年 401 銷售額", [f"vat.{p}" for p in ps], " ＋ ".join(f.m(f"vat.{p}") for p in ps))
        inflow = sum(m["inflow"] for m in store.monthly(CID) if m["month"].startswith(str(yy)))
        f.src(f"acc.{yy}", inflow, wan(inflow), f"ACC-{CID}-{yy}", "inflow")

    def growth(fid, label, a, b_):
        g = f[a] / f[b_] - 1
        f.calc(fid, round(g, 4), pct(g), label, [a, b_], f"{f.m(a)} ÷ {f.m(b_)} − 1")
        return g
    growth("g.rev", f"{y} 年營收成長", f"fin.{y}.revenue", f"fin.{py}.revenue")
    growth("g.in", f"{y} 年存摺入帳成長", f"acc.{y}", f"acc.{py}")
    growth("g.rec", f"{y} 年應收帳款成長", f"fin.{y}.receivables", f"fin.{py}.receivables")
    growth("g.vat", f"{y} 年 401 成長", f"vat.{y}", f"vat.{py}")
    def gap(fid, label, a, b_):
        """差異金額與百分比（以前者為分母）。"""
        f.calc(f"{fid}", abs(f[a] - f[b_]), wan(abs(f[a] - f[b_])), label, [a, b_], f"{f.m(a)} − {f.m(b_)}" if f[a] >= f[b_] else f"{f.m(b_)} − {f.m(a)}")
        f.calc(f"{fid}p", round(abs(f[a] - f[b_]) / f[a], 4), pct(abs(f[a] - f[b_]) / f[a]), label, [fid, a], f"{f.m(fid)} ÷ {f.m(a)}")

    def points(fid, label, a, b_):
        v = round(abs(f[a] - f[b_]), 4)
        hi, lo = (a, b_) if f[a] >= f[b_] else (b_, a)
        f.calc(fid, v, f"{v * 100:.1f} 個百分點", label, [a, b_], f"{f.m(hi)} − {f.m(lo)}")
    fr, va, ac = f"fin.{y}.revenue", f"vat.{y}", f"acc.{y}"
    gap("d.x01", "財報與 401 差異", fr, va)
    gap("d.x03", "401 與存摺入帳差異", va, ac)
    three = sorted((fr, va, ac), key=lambda k: -f[k])
    gap("d.max", "最大差異", three[0], three[2])
    points("d.x02", "營收成長與存摺入帳成長差異", "g.rev", "g.in")
    points("d.x04", "應收帳款成長與營收成長差異", "g.rec", "g.rev")
    growth("g.x01", "財報與 401 的差異", f"fin.{y}.revenue", f"vat.{y}")
    growth("g.x03", "存摺入帳與 401 的差異", f"acc.{y}", f"vat.{y}")
    last = r["financials"][-1]
    f.calc("r.icr", last["interest_coverage"], f"{last['interest_coverage']:.1f} 倍", "利息保障倍數", [f"fin.{y}.{k}" for k in ("revenue", "cogs", "opex", "depreciation", "interest_expense")],
           f"（{f.m(f'fin.{y}.revenue')} − {f.m(f'fin.{y}.cogs')} − {f.m(f'fin.{y}.opex')} − {f.m(f'fin.{y}.depreciation')}）÷ {f.m(f'fin.{y}.interest_expense')}")
    f.calc("r.margin", last["net_margin"], pct(last["net_margin"]), "淨利率", [f"fin.{y}.net_income", f"fin.{y}.revenue"], f"{f.m(f'fin.{y}.net_income')} ÷ {f.m(f'fin.{y}.revenue')}")
    worst = min((x for x in r["financials"] if x["revenue_growth"] is not None), key=lambda x: x["revenue_growth"])
    wy = worst["year"]
    f.calc("r.worst", worst["revenue_growth"], pct(worst["revenue_growth"]), f"{wy} 年營收成長", [f"fin.{wy}.revenue", f"fin.{wy - 1}.revenue"], f"{f.m(f'fin.{wy}.revenue')} ÷ {f.m(f'fin.{wy - 1}.revenue')} − 1")
    # 試算需求
    base = f"vat.{y}" if nd["basis"].startswith("401") else f"fin.{y}.revenue"
    gid = "g.vat" if nd["basis"].startswith("401") else "g.rev"
    for k, v, fld in (("growth_cap", "15%", "growth_cap"), ("warn", None, "wc_warn"), ("block", None, "wc_block")):
        val = store.policy()[{"growth_cap": "growth_cap", "warn": "wc_warn_ratio", "block": "wc_block_ratio"}[k]]
        f.src(f"pol.{k}", val, f"{val:.0%}", "POL-WC", fld)
    f.calc("n.forecast", nd["forecast"], wan(nd["forecast"]), "預估年營收", [base, gid], f"{f.m(base)} ×（1 ＋ {f.m(gid)}）")
    f.calc("n.cycle", nd["cycle_days"], f"{nd['cycle_days']:g} 天", "營運週轉天數", [f"fin.{y}.{k}" for k in ("receivables", "revenue", "inventory", "payables", "cogs")], "應收帳款天數 ＋ 存貨天數 − 應付帳款天數")
    f.calc("n.need", nd["wc_need"], wan(nd["wc_need"]), "週轉金需求", ["n.forecast", "n.cycle"], f"{f.m('n.forecast')} ÷ 365 × {f.m('n.cycle')}")
    f.calc("n.excess", nd["excess_cash"], wan(nd["excess_cash"]), "超額現金", [f"fin.{y}.cash", f"fin.{y}.cogs", f"fin.{y}.opex"], f"{f.m(f'fin.{y}.cash')} −（{f.m(f'fin.{y}.cogs')} ＋ {f.m(f'fin.{y}.opex')}）÷ 12")
    f.calc("n.cap", nd["wc_cap"], wan(nd["wc_cap"]), "試算需求", ["n.need", f"fin.{y}.short_term_debt", "n.excess"], f"{f.m('n.need')} − {f.m(f'fin.{y}.short_term_debt')} − {f.m('n.excess')}")
    if nd["request_to_cap"] and state.get()["requested_amount"]:
        f.calc("n.ratio", nd["request_to_cap"], f"{nd['request_to_cap']:.0%}", "申請金額占試算需求", ["in.amount", "n.cap"], f"{f.m('in.amount')} ÷ {f.m('n.cap')}")
    if state.get()["requested_amount"] and nd["wc_cap"] > 0:
        d = abs(f["in.amount"] - nd["wc_cap"])
        f.calc("d.cap", d, wan(d), "申請金額與試算需求差異", ["in.amount", "n.cap"], f"{f.m('in.amount')} − {f.m('n.cap')}")
        f.calc("d.capp", round(d / nd["wc_cap"], 4), pct(d / nd["wc_cap"]), "申請金額與試算需求差異", ["d.cap", "n.cap"], f"{f.m('d.cap')} ÷ {f.m('n.cap')}")
    lim = int(nd["wc_cap"] * store.policy()["wc_warn_ratio"] // 10000) * 10000
    f.calc("n.limit", lim, wan(lim), "參考額度", ["n.cap", "pol.warn"], f"{f.m('n.cap')} × {f.m('pol.warn')}")
    f.src("ind.outlook", "中性", "中性", "IND-furniture", "outlook")
    if not with_credit:
        return
    j = r["jcic"]
    rp = j["responsible_person"]
    for k, v in (("co_overdue", j["overdue_12m"]), ("co_bounced", j["bounced_checks_12m"]), ("rp_overdue", rp["overdue_12m"]), ("rp_bounced", rp["bounced_checks_12m"]), ("inquiries", j["inquiries_3m"])):
        f.src(f"jcic.{k}", v, f"{v} 次", f"JCIC-{CID}", k)
    n_ext = len([x for x in r["external"]["lawsuits"] if x["status"] not in ("已和解", "已結案")]) + len(r["external"]["penalties"])
    f.src("ext.cases", n_ext, f"{n_ext} 件", f"EXT-{CID}", "cases")
    cov = r["coverage"]
    if eff.get("product_code") and cov["guaranteed"]:
        c = eff["product_code"]
        f.calc("cov.ratio", cov["ratio"], pct(cov["ratio"], 0), "保障涵蓋", [f"prd.{c}.ratio"], f"信保 {f.m(f'prd.{c}.ratio')}")
    g = len(eff["guarantors"])
    f.src("cov.guarantor", g, f"{g} 位", f"D10-{CID}", "guarantor")


