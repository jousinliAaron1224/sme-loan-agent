"""給客戶看的文字（依指引 7.1）。數字都用 fact 標記；燈號在這一層合併成兩種：green＝正常、yellow＝待確認。"""
from __future__ import annotations

from ...engine import assess, crossval, fivep, store
from ...engine.text import clean_text, wan
from ...evidence import Facts
from . import facts as fx
from .const import CID

INQUIRY_HIGH = 2


def light(raw: str) -> str:
    return "green" if raw == "green" else "yellow"


def reasons(f: Facts, r: dict, eff: dict) -> dict[str, str]:
    """5P 每個項目的判斷依據。"""
    y = r["crossval"]["year"]
    out = {
        "years": f"營運年資 {f.m('co.years')}",
        "owner_credit": f"負責人近 12 個月退票 {f.m('jcic.rp_bounced')}、延遲繳款 {f.m('jcic.rp_overdue')}",
        "company_credit": f"公司近 12 個月逾期 {f.m('jcic.co_overdue')}、退票 {f.m('jcic.co_bounced')}",
        "external": f"進行中訴訟與裁罰 {f.m('ext.cases')}",
        "purpose": clean_text(eff["purpose_text"]),
        "icr": f"利息保障倍數（營業利益對利息費用的倍數）{f.m('r.icr')}",
        "margin": f"{y} 年淨利率 {f.m('r.margin')}",
        "stable": f"近三年營收成長最低 {f.m('r.worst')}",
        "crossval": f"財報、401、存摺入帳差異共 {len(r['crossval']['findings'])} 項",
        "guarantor": f"保證人 {f.m('cov.guarantor')}",
        "industry": f"{store.borrower(CID)['industry_label']}景氣 {f.m('ind.outlook')}",
        "trend": f"{y} 年營收成長 {f.m('g.rev')}",
    }
    if "n.ratio" in f.d:
        out["cap"] = f"申請金額 {f.m('in.amount')}，試算需求 {f.m('n.cap')}，差異 {f.m('d.cap')}（{f.m('d.capp')}）"
    if "cov.ratio" in f.d:
        out["cover"] = f"信保涵蓋 {f.m('cov.ratio')}"
    return out


def health(f: Facts) -> dict:
    from ... import state
    eff = fx.effective()
    r = assess.run(eff)
    y = r["crossval"]["year"]
    rs = reasons(f, r, eff)
    fl = [light(c["light"]) for c in r["crossval"]["checks"] if c["id"] in ("X-01", "X-02", "X-03")]
    up = state.get()["extra_docs"]
    return {
        "year": y, "flow_light": "yellow" if "yellow" in fl else "green", "flow_max": f"最大差異 {f.m('d.max')}（{f.m('d.maxp')}）",
        "flows": [{"label": lb, "value": f[k], "text": f.m(k), "code": code} for lb, k, code in (
            ("財報營收", f"fin.{y}.revenue", "D04"), ("401 銷售額", f"vat.{y}", "D05"), ("存摺入帳金額", f"acc.{y}", None))],
        "lights": [{"key": k, "label": v["plain"], "note": fivep.NOTE[k], "light": light(v["light"]), "reasons": [rs[i["key"]] for i in v["items"] if i["key"] in rs]}
                   for k, v in r["fivep"]["parts"].items()],
        "issues": [{k: i[k] for k in ("key", "light", "title", "data", "need")} | {"done": i["key"] in up} for i in issues(f, r) + normals(f)]}


# 交叉比對其他項目（主角沒有觸發；觸發時照同一格式）
OTHER = {"X-05": ("毛利率年度差異", "成本變動說明"), "X-06": ("存貨天數年度差異", "存貨明細表"), "X-07": ("近 3 個月存款餘額差異", "資金流向說明")}


def issues(f: Facts, r: dict | None = None) -> list[dict]:
    """待確認項目：title（名詞片語）、data（數據）、need（待補文件）、question（照會問題）、choices。"""
    r = r or assess.run(fx.effective())
    cv, y = r["crossval"], r["crossval"]["year"]
    out = []

    def add(key, title, data, need, question, choices):
        out.append({"key": key, "light": "yellow", "title": title, "data": data, "need": need, "question": question, "choices": choices})
    hit = {c["id"]: c for c in cv["findings"]}
    fr, va, ac = f.m(f"fin.{y}.revenue"), f.m(f"vat.{y}"), f.m(f"acc.{y}")
    if "X-01" in hit:
        add("X-01", "財報與 401 營收差異", f"財報營收 {fr}；401 銷售額 {va}；差異 {f.m('d.x01')}（{f.m('d.x01p')}）。", "記帳士差異說明",
            f"財報營收 {fr}、401 銷售額 {va}，差異 {f.m('d.x01')}（{f.m('d.x01p')}），請問差異原因為何？", crossval.CAUSES["X-01"])
    if "X-02" in hit:
        add("X-02", "營收成長與存摺入帳差異", f"財報營收年增 {f.m('g.rev')}；存摺入帳年增 {f.m('g.in')}；差異 {f.m('d.x02')}。", "其他往來銀行存摺明細（近 12 個月）",
            f"財報營收年增 {f.m('g.rev')}、存摺入帳年增 {f.m('g.in')}，差異 {f.m('d.x02')}，請問貨款主要收款方式為何？", crossval.CAUSES["X-02"])
    if "n.ratio" in f.d and f["n.ratio"] > f["pol.warn"]:
        d = f"申請金額 {f.m('in.amount')}；試算需求 {f.m('n.cap')}；差異 {f.m('d.cap')}（{f.m('d.capp')}）。"
        add("cap", "申請金額與試算需求差異", d, "訂單合約", f"申請金額 {f.m('in.amount')}、試算需求 {f.m('n.cap')}，差異 {f.m('d.cap')}（{f.m('d.capp')}），請問資金需求依據為何？",
            ["已簽訂訂單", "預付料款", "預留週轉金"])
    if "X-03" in hit:
        add("X-03", "401 與存摺入帳差異", f"401 銷售額 {va}；存摺入帳 {ac}；差異 {f.m('d.x03')}（{f.m('d.x03p')}）。", "其他往來銀行存摺明細（近 12 個月）",
            f"401 銷售額 {va}、存摺入帳 {ac}，差異 {f.m('d.x03')}（{f.m('d.x03p')}），請問差異原因為何？", crossval.CAUSES["X-03"])
    if "X-04" in hit:
        add("X-04", "應收帳款成長與營收成長差異", f"應收帳款年增 {f.m('g.rec')}；財報營收年增 {f.m('g.rev')}；差異 {f.m('d.x04')}。", "應收帳款明細表",
            f"應收帳款年增 {f.m('g.rec')}、財報營收年增 {f.m('g.rev')}，差異 {f.m('d.x04')}，請問主要未收款對象為何？", ["大客戶付款延遲", "放寬付款期限", "年底出貨尚未收款"])
    for c in cv["findings"]:
        if c["id"] in OTHER:
            t, need = OTHER[c["id"]]
            add(c["id"], t, "", need, f"{t}，請問原因為何？", c["causes"])
    if f.d.get("jcic.rp_overdue", {}).get("value"):
        add("owner_credit", "負責人信用紀錄", f"近 12 個月延遲繳款 {f.m('jcic.rp_overdue')}、退票 {f.m('jcic.rp_bounced')}。", "繳清證明",
            f"負責人近 12 個月延遲繳款 {f.m('jcic.rp_overdue')}，請問原因為何？", ["繳款日遺漏", "已全數繳清", "帳單地址變更"])
    if f.d.get("jcic.inquiries", {}).get("value", 0) >= INQUIRY_HIGH:
        add("inquiry", "聯徵查詢次數", f"近 3 個月查詢 {f.m('jcic.inquiries')}。", "他行申貸說明", f"近 3 個月聯徵查詢 {f.m('jcic.inquiries')}，請問是否同時向其他銀行申請？", ["否", "是，已婉拒"])
    return out


def normals(f: Facts) -> list[dict]:
    out = []

    def add(key, title, data):
        out.append({"key": key, "light": "green", "title": title, "data": data, "need": ""})
    if not f["jcic.rp_overdue"] and not f["jcic.rp_bounced"]:
        add("owner_credit", "負責人信用紀錄", f"近 12 個月延遲繳款 {f.m('jcic.rp_overdue')}、退票 {f.m('jcic.rp_bounced')}。")
    if not f["jcic.co_overdue"] and not f["jcic.co_bounced"]:
        add("company_credit", "公司信用紀錄", f"近 12 個月逾期 {f.m('jcic.co_overdue')}、退票 {f.m('jcic.co_bounced')}。")
    if not f["ext.cases"]:
        add("external", "訴訟與裁罰", f"進行中訴訟與裁罰 {f.m('ext.cases')}。")
    return out


def summary(f: Facts, p: dict) -> str:
    """方案摘要；裡面的數字（成數、年數）也連到方案說明。"""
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
    use = f"資金用途為{s.get('purpose_note', '')}，由授信人員確認是否符合方案用途" if s["purpose"] == "other" else f"資金用途為{store.purpose_labels()[s['purpose']].split('（')[0]}，符合方案用途"
    out = [use,
           f"申請金額 {wan(s['amount']) if 'in.amount' not in f.d else f.m('in.amount')}，符合 {f.m(f'prd.{c}.amount')}以內之條件"]
    if e.get("is_sme") and b["is_sme"]:
        out.append("符合中小企業認定")
    if e.get("max_years"):
        out.append(f"設立年資 {f.m('in.years')}，符合 {f.m(f'prd.{c}.years')}以內之條件")
    elif e.get("min_years"):
        out.append(f"設立年資 {f.m('in.years')}，符合 {f.m(f'prd.{c}.years')}以上之條件")
    if e.get("has_collateral"):
        out.append("可提供擔保品" + ("" if p["sme_guarantee"]["required"] else "，免保證手續費"))
    elif p["sme_guarantee"]["required"] and not s["collateral"]:
        out.append(f"無擔保品，由信保保證 {f.m(f'prd.{c}.ratio')}")
    return out


def state_answers() -> dict:
    from ... import state
    return state.get()["answers"]
