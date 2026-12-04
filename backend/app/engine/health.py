"""送件前體檢：把交叉比對與 5P 的差異，轉成企業主的白話建議與行員的待確認問題。不做准駁預測。"""
from __future__ import annotations

from .crossval import CAUSES
from .text import pct, wan

INQUIRY_HIGH = 2
# 5P 項目：得分低於該項 60% 才列
OWNER = {
    "owner_credit": ("負責人有延遲繳款紀錄", "行員可能會問當時的情況，建議先準備說明與已繳清的證明。"),
    "company_credit": ("公司有逾期或退票紀錄", "行員可能會問處理情形，建議先準備清償證明。"),
    "external": ("有訴訟或裁罰紀錄", "行員可能會問處理到哪裡，建議先準備結案或繳清的文件。"),
    "purpose": ("資金用途要說得更清楚", "行員可能會問錢要花在哪裡，建議先準備訂單、合約或報價單。"),
    "cap": ("申請金額比試算的需求高", "行員可能會問為什麼需要這個金額，建議先準備訂單或合約，或考慮調整金額。"),
    "ltr": ("總借款占營收的比例偏高", "行員可能會問還款規劃，建議先準備設備報價單與預計帶來的收入。"),
    "icr": ("獲利要付利息會比較緊", "行員可能會問還款來源，建議先整理預計收到的貨款。"),
    "dscr": ("每年賺的錢要付本息會比較緊", "行員可能會問還款來源，建議先整理預計收到的貨款，或考慮拉長年限。"),
    "margin": ("淨利率偏低", "行員可能會問獲利狀況，建議先準備成本與售價的說明。"),
    "stable": ("營收有一年下滑較多", "行員可能會問原因，建議先準備訂單或新客戶資料。"),
    "cover": ("可提供的保障比較少", "行員可能會問能不能加擔保或保證人，建議先想好可以提供什麼。"),
    "guarantor": ("沒有保證人", "行員可能會問負責人是否願意擔任保證人，建議先確認意願。"),
    "industry": ("產業景氣比較保守", "行員可能會問訂單來源，建議先準備主要客戶與訂單資料。"),
    "trend": ("最近一年營收下滑", "行員可能會問原因，建議先準備訂單或新客戶資料。"),
    "years": ("公司成立時間較短", "行員可能會問負責人的經歷，建議先準備相關經歷資料。"),
}
RM_Q = {
    "owner_credit": "負責人近 12 個月有延遲繳款，原因與是否已結清？", "company_credit": "企業逾期或退票的原因與清償情形？",
    "external": "訴訟與裁罰的進度及對營運的影響？", "purpose": "資金用途的佐證文件？",
    "cap": "申請額度高於試算需求，額度的合理性？", "ltr": "總借款占營收偏高，還款規劃？", "icr": "利息保障倍數偏低，還款來源？",
    "dscr": "DSCR 偏低，補足還款的來源？", "margin": "淨利率偏低的原因與改善方式？", "stable": "營收波動的原因？",
    "cover": "債權保障不足，可否增提擔保或保證人？", "guarantor": "負責人是否擔任連帶保證人？",
    "industry": "主要客戶與在手訂單？", "trend": "營收下滑的原因？", "years": "負責人相關產業經歷？",
}


def num(v, unit: str) -> str:
    return {"money": wan, "pct": pct}.get(unit, lambda x: f"{x:g} 天")(v)


def diff_text(c: dict) -> str:
    if c["diff"] is None:
        return "—"
    if c["unit"] == "pct":
        return f"{c['diff'] * 100:+.1f} 個百分點"
    return f"{c['diff']:+.0f} 天" if c["unit"] == "days" else f"{c['diff'] * 100:+.1f}%"


def _owner_crossval(c: dict) -> tuple[str, str]:
    a, b = num(c["a"]["value"], c["unit"]), num(c["b"]["value"], c["unit"])
    return {
        "X-01": ("財報和 401 報表的金額對不起來", f"行員可能會問為什麼財報寫 {a}、401 報了 {b}，建議先請記帳士一起確認原因。"),
        "X-02": ("生意變好，但存摺進帳沒有跟著增加",
                 "行員可能會問貨款收到哪裡去了，建議先準備其他銀行的存摺明細。"),
        "X-03": ("存摺進帳比 401 報的少很多", "行員可能會問貨款怎麼收，建議先準備其他銀行的存摺明細。"),
        "X-04": ("客戶欠款增加得比生意快", "行員可能會問哪些客戶還沒付款，建議先準備客戶還沒付款的清單。"),
        "X-05": ("毛利率和前一年差比較多", "行員可能會問成本或售價的變化，建議先準備說明。"),
        "X-06": ("庫存放得比前一年久", "行員可能會問庫存狀況，建議先準備庫存清單。"),
        "X-07": ("最近 3 個月存款變少", "行員可能會問錢用到哪裡，建議先準備其他銀行的存摺明細。"),
    }[c["id"]]


def issues(crossval: dict, fivep: dict, jcic: dict, borrower: dict, supplements: dict) -> list[dict]:
    """每一項：light、企業主白話（title/advice/why）、行員問題（rm_question）、可要求的補充資料。"""
    sup_of: dict[str, list[str]] = {}
    for s in supplements.values():
        for k in s["for"]:
            sup_of.setdefault(k, []).append(s["code"])
    out = []
    for c in crossval["findings"]:
        title, advice = _owner_crossval(c)
        a, b = num(c["a"]["value"], c["unit"]), num(c["b"]["value"], c["unit"])
        out.append({"key": c["id"], "light": c["light"], "title": title, "advice": advice,
                    "why": f"{c['a']['label']} {a}，{c['b']['label']} {b}（{diff_text(c)}）", "sources": c["sources"],
                    "rm_question": f"{c['title']}不一致（{diff_text(c)}），原因？", "causes": CAUSES[c["id"]],
                    "supplements": sup_of.get(c["id"], []), "rm_only": False})
    for p in fivep["parts"].values():
        for i in p["items"]:
            if i["key"] == "crossval" or i["points"] / i["max"] >= .6:
                continue
            if i["key"] not in OWNER:
                continue
            t, adv = OWNER[i["key"]]
            out.append({"key": i["key"], "light": i["light"] if i["light"] != "green" else "yellow", "title": t,
                        "advice": adv, "why": i["reason"], "sources": [i["source"]], "rm_question": RM_Q[i["key"]],
                        "causes": [], "supplements": sup_of.get(i["key"], []), "rm_only": i["key"] == "industry"})
    if jcic["inquiries_3m"] >= INQUIRY_HIGH:
        out.append({"key": "inquiry", "light": "yellow", "title": "近 3 個月有多家銀行查過信用",
                    "advice": "行員可能會問是否同時向多家申請，建議先在一家完成預審。",
                    "why": f"近 3 個月聯徵查詢 {jcic['inquiries_3m']} 次", "sources": ["聯徵"],
                    "rm_question": f"近 3 個月聯徵查詢 {jcic['inquiries_3m']} 次，是否同時向他行申請？", "causes": [],
                    "supplements": [], "rm_only": False})
    if borrower.get("bank_interested_party"):
        out.append({"key": "interested", "light": "red", "title": "", "advice": "", "why": borrower["bank_interested_party"]["relation"],
                    "sources": ["授信內規"], "rm_question": "借戶為本行利害關係人，擔保條件是否符合內規？", "causes": [],
                    "supplements": [], "rm_only": True})
    out.sort(key=lambda x: ["red", "yellow", "green"].index(x["light"]))
    return out
