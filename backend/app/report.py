"""銀行正式表單：徵信報告初稿、補件通知書、授信申請書、信保送保申請書、同一關係人資料表。
共同格式：{title, case_no, date, blocks:[...], sign:[...]}；block 種類 fields／table／text／checks／blank。"""
from __future__ import annotations

from . import narrate, service, state
from .config import DEMO_DATE
from .engine import health, store
from .engine.text import clean, ntd, pct, roc, wan
from .kb import search as kb

BANK = "華南銀行（示範）"
FIN_SRC = {"audited": "會計師查核", "tax_return": "營所稅申報", "self_prepared": "自編"}
LIGHT = {"red": "紅燈", "yellow": "黃燈", "green": "綠燈"}


def src(*items) -> list[dict]:
    return [{"kind": k, "ref": r, "label": lb} for k, r, lb in items]


def doc_src(code: str) -> tuple:
    return "doc", code, f"{store.documents_plain()[code]['name']} {code}"


def kb_src(ref: str) -> tuple:
    d = kb.docs().get(ref)
    return "kb", ref, d["title"] if d else ref


def form(case_id: str, title: str, blocks: list[dict], sign: list[str], ai: bool = False) -> dict:
    return clean({"bank": BANK, "branch": state.get()["branch"], "title": title, "case_no": case_id, "date": roc(DEMO_DATE),
                  "blocks": blocks, "sign": sign, "ai": ai})


def F(rows, heading="", prefilled=True, sources=None):
    return {"type": "fields", "heading": heading, "rows": [[k, v if v not in (None, "") else "—"] for k, v in rows],
            "prefilled": prefilled, "sources": sources or []}


def T(heading, head, rows, sources=None):
    return {"type": "table", "heading": heading, "head": head, "rows": rows, "sources": sources or []}


def X(heading, text, sources=None):
    return {"type": "text", "heading": heading, "text": text, "sources": sources or []}


def repayment(case: dict) -> str:
    return "按月付息、到期還本" if case["facility_type"] == "working_capital" and int(case["tenor_months"]) <= 12 and not case.get(
        "product_code") else case["repayment"] if case["facility_type"] != "working_capital" else "按月本息平均攤還"


def purpose_text(case: dict, b: dict, r: dict) -> tuple[str, str]:
    """F-08：資金用途與還款來源草稿（數字全部來自引擎）。"""
    last = r["financials"][-1]
    use = f"{case['purpose_text']}，申請 {wan(case['requested_amount'])}，期間 {case['tenor_months']} 個月。"
    pay = (f"以{b['industry_label']}本業收入償還。{last['year']} 年營收 {wan(last['revenue'])}（{crossval_basis(r)}），淨利 {wan(last['net_income'])}，"
           f"利息保障倍數 {last['interest_coverage']:.1f} 倍。")
    return use, pay


def crossval_basis(r: dict) -> str:
    v = r["crossval"]["flows"]["vat"]
    return f"401 銷售額 {wan(v)}" if v else "財報"


def base_texts(case_id: str) -> dict[str, str]:
    """徵信報告的文字段落（程式版）。模型只能改寫這些，不能加數字。"""
    s, eff, b = service._case(case_id)
    r = service.health(case_id)
    last, cv, nd, cov, jc = r["financials"][-1], r["crossval"], r["need"], r["coverage"], r["jcic"]
    ind = kb.docs().get(b.get("industry_doc") or "")
    outlook = ""
    if ind:
        outlook = "產業展望" + ind["body"].split("展望：", 1)[-1].strip() if "展望：" in ind["body"] else ""
    others = sum(o["balance"] for o in jc["other_bank_loans"])
    findings = "；".join(f"{c['title']}：{c['a']['label']} {health.num(c['a']['value'], c['unit'])}、{c['b']['label']} "
                        f"{health.num(c['b']['value'], c['unit'])}（{health.diff_text(c)}），原因待 RM 確認" for c in cv["findings"])
    use, pay = purpose_text(eff, b, r)
    p = store.product(eff["product_code"])
    t = {
        "summary": f"{b['name']}申請{p['name'] if p else '授信'} {wan(eff['requested_amount'])}、{eff['tenor_months']} 個月。"
                   f"5P 為{'、'.join(LIGHT[v['light']] + ' ' + v['label'].split()[0] for v in r['fivep']['parts'].values())}；"
                   f"交叉比對 {len(cv['findings'])} 項有差異，待確認問題 {len(r['issues'])} 項。",
        "borrower": f"{b['history']}。資本額 {wan(b['capital'])}，員工 {b['employees']} 人。",
        "industry": f"屬{b['industry_label']}業。{outlook}",
        "finance": f"{last['year']} 年營收 {wan(last['revenue'])}，成長 {pct(last['revenue_growth'])}；毛利率 {pct(last['gross_margin'])}、"
                   f"淨利率 {pct(last['net_margin'])}、負債比 {pct(last['debt_ratio'])}、流動比率 {last['current_ratio']:.2f} 倍、"
                   f"利息保障倍數 {last['interest_coverage']:.1f} 倍。",
        "credit": f"他行借款 {len(jc['other_bank_loans'])} 筆共 {wan(others)}；企業近 12 個月逾期 {jc['overdue_12m']} 次、退票 {jc['bounced_checks_12m']} 次；"
                  f"負責人延遲繳款 {jc['responsible_person']['overdue_12m']} 次；近 3 個月聯徵查詢 {jc['inquiries_3m']} 次。",
        "crossval": findings + "。" if findings else "財報、401 與存摺入帳比對未見重大差異。",
        "use": use, "repay": pay + (f"DSCR {nd['dscr']:.2f} 倍。" if nd["dscr"] is not None else ""),
        "protection": (f"信保保證成數 {cov['guarantee_ratio'] * 10:g} 成、{wan(cov['guaranteed'])}；" if cov["guaranteed"] else "未申請信保；") +
                      (f"擔保品放款值 {wan(sum(i['loan_value'] for i in cov['items']))}；" if cov["items"] else "無擔保品；") +
                      f"合計涵蓋申請額度 {pct(cov['ratio'], 0)}。",
    }
    if nd["is_wc"]:
        ratio = f"，申請額度為試算需求的 {pct(nd['request_to_cap'], 0)}" if nd["request_to_cap"] else ""
        t["need"] = (f"以 {nd['basis']}試算，預估年營收 {wan(nd['forecast'])}、週轉 {nd['cycle_days']:g} 天，週轉金需求 {wan(nd['wc_need'])}，"
                     f"扣除短期借款 {wan(nd['short_debt'])}與超額現金 {wan(nd['excess_cash'])}後為 {wan(nd['wc_cap'])}{ratio}。")
    else:
        t["need"] = f"總借款占年營收 {pct(nd['loan_to_revenue'])}。"
    return clean(t)


def credit_report(case_id: str) -> dict:
    s, eff, b = service._case(case_id)
    r = service.health(case_id)
    t = narrate.report_texts(case_id, base_texts(case_id))
    p = store.product(eff["product_code"]) or {}
    fin, cv, fp, nd, jc = r["financials"], r["crossval"], r["fivep"], r["need"], r["jcic"]
    ind = [kb_src(b["industry_doc"])] if b.get("industry_doc") else []
    blocks = [
        X("壹、案由摘要", t["summary"], src(doc_src("D01"))),
        F([("借戶", b["name"]), ("統一編號", b["tax_id"]), ("負責人", b["responsible_person"]["name"]), ("身分證字號", b["responsible_person"]["id_no"]),
           ("成立年", f"{b['founded_year']} 年"), ("資本額", ntd(b["capital"])), ("行業", b["industry_label"]), ("員工", f"{b['employees']} 人"),
           ("股東", "、".join(f"{x['name']} {x['pct']}%" for x in b["shareholders"])),
           ("關係企業", "、".join(x["name"] for x in b["related_companies"]) or "無")], "貳、企業基本資料", sources=src(doc_src("D02"), doc_src("D03"), doc_src("D07"))),
        X("參、營運與產業", t["borrower"] + t["industry"], src(doc_src("D02"), *ind)),
        T("肆、財務分析", ["項目"] + [f"{x['year']} 年" for x in fin],
          [["資料來源"] + [FIN_SRC[x["source"]] for x in fin]] +
          [[n] + [f(x[k]) for x in fin] for n, k, f in (
              ("營收", "revenue", wan), ("淨利", "net_income", wan), ("營收成長", "revenue_growth", pct), ("毛利率", "gross_margin", pct),
              ("淨利率", "net_margin", pct), ("負債比", "debt_ratio", pct), ("流動比率", "current_ratio", lambda v: f"{v:.2f}"),
              ("利息保障倍數", "interest_coverage", lambda v: "—" if v is None else f"{v:.1f}"), ("應收帳款天數", "dso", lambda v: f"{v:g}"),
              ("存貨天數", "dio", lambda v: f"{v:g}"))], src(doc_src("D04"))),
        X("", t["finance"]),
        T("伍、往來與聯徵", ["往來銀行", "借款種類", "餘額"],
          [[o["bank"], o["type"], ntd(o["balance"])] for o in jc["other_bank_loans"]] or [["無", "—", "—"]], src(("data", "jcic", "聯徵"))),
        X("", t["credit"]),
        T("陸、交叉比對", ["項目", "甲", "乙", "差異", "結果"],
          [[c["title"], f"{c['a']['label']} {health.num(c['a']['value'], c['unit'])}", f"{c['b']['label']} {health.num(c['b']['value'], c['unit'])}",
            health.diff_text(c), "待 RM 確認" if c["triggered"] else "相符"] for c in cv["checks"]],
          src(doc_src("D04"), doc_src("D05"), ("data", "account", "本行存摺"))),
        F([("申請額度", ntd(eff["requested_amount"])), ("期間", f"{eff['tenor_months']} 個月"), ("方案", f"{p.get('code', '—')} {p.get('name', '')}"),
           ("還款方式", repayment(eff)), ("借款用途", t["use"]), ("償還計畫", t["repay"]), ("額度試算", t["need"])],
          "柒、借款用途及償還計畫", sources=src(doc_src("D01"), doc_src("D04"), kb_src("KB-CR-06"))),
        F([("信保", "申請" if eff.get("sme_guarantee_requested") else "未申請"), ("保證人", "、".join(f"{g['name']}（{g['relation']}）" for g in eff["guarantors"]) or "無"),
           ("擔保品", "、".join(f"{i['type']}：估值 {wan(i['appraised'])}、放款值 {wan(i['loan_value'])}" for i in r["coverage"]["items"]) or "無"),
           ("債權保障", t["protection"])], "捌、擔保與保證", sources=src(kb_src("KB-CR-07"))),
        T("玖、授信 5P", ["5P", "燈號", "評估"],
          [[v["label"], LIGHT[v["light"]], "；".join(f"{i['label']}：{i['reason']}" for i in v["items"])] for v in fp["parts"].values()],
          src(doc_src("D04"), doc_src("D05"), ("data", "jcic", "聯徵"), kb_src("KB-CR-01"))),
        {"type": "checks", "heading": "拾、待 RM 確認", "sources": src(kb_src("KB-CR-02")),
         "items": [{"text": f"{i['rm_question']}（{i['why']}）", "answer": _answer(s, i)} for i in r["issues"]]},
        {"type": "blank", "heading": "拾壹、授信意見", "text": s["opinion"], "sources": []},
    ]
    return form(case_id, "徵信報告", blocks, ["經辦", "覆核", "主管"], ai=True)


def _answer(s: dict, issue: dict) -> str:
    done = [x for x in s["todos"] if x["done"] and x["code"] in issue["supplements"]]
    return "；".join(x["reply"].lstrip("・").replace("\n・", "；") if x["kind"] != "doc" else f"已補 {x['rm_title']}" for x in done)


def supplement_notice(case_id: str) -> dict | None:
    s, eff, b = service._case(case_id)
    if not s["returns"]:
        return None
    last = s["returns"][-1]
    blocks = [F([("受文者", f"{b['name']}　{b['responsible_person']['name']} 負責人"), ("申請案件", f"{eff['product_code'] or ''}　{wan(eff['requested_amount'])}"),
                 ("通知日期", last["at"][:10])]),
              T("請補送下列資料", ["項次", "資料", "怎麼準備", "去哪裡拿"], [[str(i + 1), x["name"], x["plain"], x["where"]] for i, x in enumerate(last["items"])])]
    if last["note"]:
        blocks.append(X("經辦說明", last["note"]))
    return form(case_id, "補件通知書", blocks, ["經辦", "覆核"])


def application(case_id: str) -> dict:
    _, eff, b = service._case(case_id)
    r = service.health(case_id)
    use, pay = purpose_text(eff, b, r)
    p = store.product(eff["product_code"]) or {}
    return form(case_id, "授信申請書", [
        F([("申請人", b["name"]), ("統一編號", b["tax_id"]), ("負責人", b["responsible_person"]["name"]), ("身分證字號", b["responsible_person"]["id_no"]),
           ("成立年", f"{b['founded_year']} 年"), ("資本額", ntd(b["capital"])), ("行業", b["industry_label"]), ("員工", f"{b['employees']} 人")], "一、申請人"),
        F([("申請方案", f"{p.get('code', '—')} {p.get('name', '')}"), ("申請金額", ntd(eff["requested_amount"])), ("期間", f"{eff['tenor_months']} 個月"),
           ("還款方式", repayment(eff)), ("資金用途", use), ("還款來源", pay)], "二、申請內容"),
        F([("保證人", "、".join(g["name"] for g in eff["guarantors"]) or "無"), ("信用保證", "申請送保" if eff.get("sme_guarantee_requested") else "無")], "三、保證"),
    ], ["申請人（公司章）", "負責人", "日期"])


def guarantee_form(case_id: str) -> dict:
    """F-24：信保送保欄位預填與預檢。"""
    _, eff, b = service._case(case_id)
    p = store.product(eff["product_code"]) or store.product("SME-01")
    est = service.estimate(p["code"], min(int(eff["requested_amount"]), p["amount_max"]), min(int(eff["tenor_months"]), p["tenor_months_max"]))
    last = store.financials(eff["customer_id"])[-1]
    f = est["fee_range"]
    years = int(DEMO_DATE[:4]) - b["founded_year"]
    rule = store.policy()["sme_criteria"][b["sme_category"]]
    sme_ok = (b["capital"] <= rule["capital_max"] if "capital_max" in rule else last["revenue"] <= rule["revenue_max"]) or b["employees"] < rule["employees_max"]
    checks = [("符合中小企業認定", sme_ok), (f"申請金額在上限 {wan(p['amount_max'])}以內", eff["requested_amount"] <= p["amount_max"]),
              (f"期間在上限 {p['tenor_months_max']} 個月以內", eff["tenor_months"] <= p["tenor_months_max"])]
    e = p["eligibility"]
    if e.get("min_years"):
        checks.append((f"成立滿 {e['min_years']} 年", years >= e["min_years"]))
    return form(case_id, "信用保證申請書", [
        F([("企業名稱", b["name"]), ("統一編號", b["tax_id"]), ("負責人", b["responsible_person"]["name"]), ("行業", b["industry_label"]),
           ("實收資本額", ntd(b["capital"])), ("員工人數", f"{b['employees']} 人"), (f"{last['year']} 年營業額", ntd(last["revenue"]))], "一、企業資料"),
        F([("授信方案", f"{p['code']} {p['name']}"), ("授信金額", ntd(est["amount"])), ("授信期間", f"{est['months']} 個月"),
           ("保證成數", f"{est['guarantee_ratio'] * 10:g} 成"), ("保證金額", ntd(est["guaranteed_amount"])),
           ("保證手續費", f"{ntd(f[0])}～{ntd(f[1])}"), ("資金用途", eff["purpose_text"])], "二、保證內容"),
        T("三、送保預檢", ["項目", "結果"], [[k, "符合" if ok else "待確認"] for k, ok in checks]),
    ], ["申請企業", "負責人", "授信單位"])


def related_form(case_id: str) -> dict:
    _, eff, b = service._case(case_id)
    rows = [[x["name"], x["relation"], ntd(x["credit_balance"])] for x in b["same_related_parties"] + b["related_companies"]]
    return form(case_id, "同一關係人資料表", [
        F([("申請人", b["name"]), ("負責人", b["responsible_person"]["name"])]),
        T("關係人", ["姓名／公司", "關係", "本行授信餘額"], rows or [["無", "—", "—"]])], ["申請人（公司章）", "負責人", "日期"])


FORMS = {"D01": application, "D07": related_form, "D09": guarantee_form}
