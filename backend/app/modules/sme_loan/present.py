"""給客戶看的白話文字。數字都用 fact 標記。"""
from __future__ import annotations

from ...engine import assess, crossval, store
from ...engine.text import clean_text, wan
from ...evidence import Facts
from . import facts as fx
from .const import CID

INQUIRY_HIGH = 2
RANK = ["red", "yellow", "green"]


def reasons(f: Facts, r: dict, eff: dict) -> dict[str, str]:
    """5P 每個項目的理由。"""
    y = r["crossval"]["year"]
    out = {
        "years": f"成立 {f.m('co.years')}",
        "owner_credit": f"負責人近 12 個月退票 {f.m('jcic.rp_bounced')}、延遲繳款 {f.m('jcic.rp_overdue')}",
        "company_credit": f"公司近 12 個月逾期 {f.m('jcic.co_overdue')}、退票 {f.m('jcic.co_bounced')}",
        "external": f"進行中訴訟與裁罰 {f.m('ext.cases')}",
        "purpose": clean_text(eff["purpose_text"]),
        "icr": f"賺的錢是利息的 {f.m('r.icr')}",
        "margin": f"{y} 年淨利率 {f.m('r.margin')}",
        "stable": f"近三年營收成長最低 {f.m('r.worst')}",
        "crossval": f"財報、401、存摺有 {len(r['crossval']['findings'])} 處對不起來",
        "guarantor": f"保證人 {f.m('cov.guarantor')}",
        "industry": f"{store.borrower(CID)['industry_label']}景氣 {f.m('ind.outlook')}",
        "trend": f"{y} 年營收成長 {f.m('g.rev')}",
    }
    if "n.ratio" in f.d:
        out["cap"] = f"申請 {f.m('in.amount')}，試算需求 {f.m('n.cap')}（{f.m('n.ratio')}）"
    if "cov.ratio" in f.d:
        out["cover"] = f"信保涵蓋 {f.m('cov.ratio')}"
    return out


def health(f: Facts) -> dict:
    eff = fx.effective()
    r = assess.run(eff)
    cv, y = r["crossval"], r["crossval"]["year"]
    rs = reasons(f, r, eff)
    iss = issues(f, r)
    fl = [c["light"] for c in cv["checks"] if c["id"] in ("X-01", "X-02", "X-03")]
    return {
        "year": y, "flow_light": min(fl, key=RANK.index),
        "flows": [{"label": lb, "value": f[k], "text": f.m(k), "code": code} for lb, k, code in (
            ("財報營收", f"fin.{y}.revenue", "D04"), ("401 銷售額", f"vat.{y}", "D05"), ("存摺進帳", f"acc.{y}", None))],
        "lights": [{"key": k, "label": v["plain"], "light": v["light"], "reasons": [rs[i["key"]] for i in v["items"] if i["key"] in rs]}
                   for k, v in r["fivep"]["parts"].items()],
        "issues": iss}


def issues(f: Facts, r: dict | None = None) -> list[dict]:
    """每項：title、advice、why、question（照會時可能被問）、choices。"""
    r = r or assess.run(fx.effective())
    cv, y = r["crossval"], r["crossval"]["year"]
    out = []

    def add(key, light, title, advice, why, question, choices):
        out.append({"key": key, "light": light, "title": title, "advice": advice, "why": why, "question": question, "choices": choices})
    hit = {c["id"]: c for c in cv["findings"]}
    if "X-01" in hit:
        a, b = f.m(f"fin.{y}.revenue"), f.m(f"vat.{y}")
        add("X-01", "red", "財報和 401 報表的金額對不起來", f"行員可能會問為什麼財報寫 {a}、401 報了 {b}，建議先請記帳士一起確認原因。",
            f"{y} 年財報營收 {a}，401 銷售額 {b}，差 {f.m('g.x01')}", f"財報營收 {a}、401 銷售額 {b}，差在哪裡？", crossval.CAUSES["X-01"])
    if "X-02" in hit:
        add("X-02", "red", "生意變好，但存摺進帳沒有跟著增加", "行員可能會問貨款收到哪裡去了，建議先準備其他銀行的存摺明細。",
            f"{y} 年營收成長 {f.m('g.rev')}，存摺進帳 {f.m('g.in')}", f"營收成長 {f.m('g.rev')}，存摺進帳卻是 {f.m('g.in')}，貨款收到哪裡？", crossval.CAUSES["X-02"])
    if "n.ratio" in f.d and f["n.ratio"] > f["pol.warn"]:
        add("cap", "red" if f["n.ratio"] > f["pol.block"] else "yellow", "申請金額比試算的需求高",
            f"行員可能會問為什麼需要這個金額，建議調到 {f.m('n.limit')}以內，或先準備訂單。",
            f"申請 {f.m('in.amount')}，試算需求 {f.m('n.cap')}（{f.m('n.ratio')}）", f"為什麼需要 {f.m('in.amount')}？", ["已經接到訂單", "要先付料款", "預留週轉"])
    if "X-04" in hit:
        add("X-04", "yellow", "客戶欠款增加得比生意快", "行員可能會問哪些客戶還沒付款，建議先準備客戶還沒付款的清單。",
            f"{y} 年應收帳款成長 {f.m('g.rec')}，營收成長 {f.m('g.rev')}", f"應收帳款多了 {f.m('g.rec')}，哪些客戶還沒付款？", ["大客戶付款延遲", "放寬付款時間", "年底出貨還沒收"])
    for c in cv["findings"]:
        if c["id"] in ("X-03", "X-05", "X-06", "X-07"):
            t = {"X-03": "存摺進帳比 401 報的少很多", "X-05": "毛利率和前一年差比較多", "X-06": "庫存放得比前一年久", "X-07": "最近存款變少"}[c["id"]]
            add(c["id"], c["light"], t, "行員可能會問原因，建議先準備說明。", t, t + "，原因是？", c["causes"])
    if f.d.get("jcic.rp_overdue", {}).get("value"):
        add("owner_credit", "yellow", "負責人有延遲繳款紀錄", "行員可能會問當時的情況，建議先準備說明與已繳清的證明。",
            f"近 12 個月延遲繳款 {f.m('jcic.rp_overdue')}", f"延遲繳款 {f.m('jcic.rp_overdue')}，當時是什麼情況？", ["忘記繳", "已經繳清", "帳單寄錯地址"])
    if f.d.get("jcic.inquiries", {}).get("value", 0) >= INQUIRY_HIGH:
        add("inquiry", "yellow", "近 3 個月有多家銀行查過信用", "行員可能會問是否同時向多家申請，建議先在一家完成預審。",
            f"近 3 個月聯徵查詢 {f.m('jcic.inquiries')}", "最近有同時向其他銀行申請嗎？", ["沒有", "有，已婉拒"])
    out.sort(key=lambda x: RANK.index(x["light"]))
    return out


def summary(f: Facts, p: dict) -> str:
    """方案一句話；裡面的數字（成數、年數）也連到方案說明。"""
    c, t, g = p["code"], p["plain_summary"], p["sme_guarantee"]
    if g["ratio"]:
        t = t.replace(f"{g['ratio'] * 10:g} 成", f.m(f"prd.{c}.ratio"))
    if f"prd.{c}.years" in f.d:
        t = t.replace(f.d[f"prd.{c}.years"]["text"], f.m(f"prd.{c}.years"))
    y = f"{p['tenor_months_max'] / 12:g} 年"
    return t if f"⟦{y}" in t else t.replace(y, f.m(f"prd.{c}.tenor", y))


def why_fit(f: Facts, p: dict) -> list[str]:
    s, b, c = state_answers(), store.borrower(CID), p["code"]
    e = p["eligibility"]
    out = ["資金用途符合", f"要借的 {wan(s['amount']) if 'in.amount' not in f.d else f.m('in.amount')}在上限 {f.m(f'prd.{c}.amount')}以內"]
    if e.get("is_sme") and b["is_sme"]:
        out.append("你的公司符合中小企業認定")
    if e.get("max_years"):
        out.append(f"成立 {f.m('in.years')}，在 {f.m(f'prd.{c}.years')}內")
    elif e.get("min_years"):
        out.append(f"成立 {f.m('in.years')}，滿 {f.m(f'prd.{c}.years')}")
    if e.get("has_collateral"):
        out.append("你有擔保品" + ("" if p["sme_guarantee"]["required"] else "，不用付信保手續費"))
    elif p["sme_guarantee"]["required"] and not s["collateral"]:
        out.append(f"沒有擔保品也能申請，信保保 {f.m(f'prd.{c}.ratio')}")
    return out


def state_answers() -> dict:
    from ... import state
    return state.get()["answers"]
