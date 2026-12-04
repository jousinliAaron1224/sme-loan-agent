"""F-40：把 data/ 的模擬資料印成像掃描檔的憑證圖，並輸出每個欄位的 bbox（0–1 相對座標）。
執行：cd backend && .venv/bin/python ../scripts/make_source_docs.py（需要 Pillow；改了資料就重跑）"""
from __future__ import annotations

import json
import random
import re
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data/partner", ROOT / "data/partner/demo/sources"  # 12/4 合併進主 repo 後，企業端資料在 data/partner/
CID = "B010"
W, H = 1240, 1754
FONTS = ["/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
FP = next(f for f in FONTS if Path(f).exists())
INK, LINE = (45, 45, 52), (120, 120, 126)
_f: dict[int, ImageFont.FreeTypeFont] = {}


def font(s):
    return _f.setdefault(s, ImageFont.truetype(FP, s))


def load(p):
    return json.loads((DATA / p).read_text(encoding="utf-8"))


def rows(name):
    return [r for r in load(f"credit/{name}.json")["items"] if r["customer_id"] == CID]


def clean(s):
    s = re.sub(r"[（(](虛構|模擬)[）)]", "", str(s))
    s = re.sub(r"FAKE-ID-([A-Z])(\d+)(\d{2})", lambda m: m[1] + "*" * len(m[2]) + m[3], s)
    return re.sub(r"FAKE-TAX-\w*?(\w{2})\b", r"******\1", s)


def n(v):
    return f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)


class Page:
    def __init__(self, key, title, code=None, org=""):
        self.key, self.title, self.code = key, title, code
        self.img = Image.new("RGB", (W, H), (247, 246, 243))
        self.d = ImageDraw.Draw(self.img)
        self.fields, self.y = [], 90
        rnd = random.Random(key)
        for _ in range(900):  # 掃描雜點
            x, y = rnd.randrange(W), rnd.randrange(H)
            g = rnd.randrange(205, 235)
            self.d.point((x, y), (g, g, g))
        mark = Image.new("RGBA", (760, 300), (0, 0, 0, 0))
        ImageDraw.Draw(mark).text((20, 20), "示範", font=font(260), fill=(120, 120, 120, 26))
        mark = mark.rotate(24, expand=True)
        self.img.paste(mark, (270, 660), mark)
        if org:
            self.text(org, 26, center=True)
        self.text(title, 42, center=True, gap=26)

    def text(self, s, size=26, x=90, center=False, gap=12):
        s = clean(s)
        if center:
            x = (W - self.d.textlength(s, font=font(size))) / 2
        self.d.text((x, self.y), s, font=font(size), fill=INK)
        self.y += size + gap

    def field(self, name, label, value, box):
        x, y, w, h = box
        self.fields.append({"field": name, "label": label, "value": value,
                            "bbox": [round(x / W, 4), round(y / H, 4), round(w / W, 4), round(h / H, 4)]})

    def table(self, widths, body, head=None, rh=46, size=24, right=()):
        """body 的格子：字串，或 (字串, 欄位名, 標籤, 值) 代表可引用欄位。"""
        x0 = (W - sum(widths)) // 2
        for r, row in enumerate(([head] if head else []) + body):
            x = x0
            for c, (cw, cell) in enumerate(zip(widths, row)):
                f = None
                if isinstance(cell, tuple):
                    cell, *f = cell
                if head and r == 0:
                    self.d.rectangle([x, self.y, x + cw, self.y + rh], fill=(232, 231, 227))
                self.d.rectangle([x, self.y, x + cw, self.y + rh], outline=LINE, width=2)
                s = clean(cell)
                tw = self.d.textlength(s, font=font(size))
                tx = x + cw - tw - 14 if (c in right and not (head and r == 0)) else x + 14
                self.d.text((tx, self.y + (rh - size) / 2 - 2), s, font=font(size), fill=INK)
                if f:
                    self.field(f[0], f[1], f[2], (x + 2, self.y + 2, cw - 4, rh - 4))
                x += cw
            self.y += rh
        self.y += 24

    def para(self, s, name=None, label="", value=None, size=26):
        s, y0 = clean(s), self.y
        line = ""
        for ch in s + "\n":
            if ch == "\n" or self.d.textlength(line + ch, font=font(size)) > W - 200:
                self.d.text((100, self.y), line, font=font(size), fill=INK)
                self.y += size + 14
                line = "" if ch == "\n" else ch
            else:
                line += ch
        if name:
            self.field(name, label, value, (90, y0 - 8, W - 180, self.y - y0 + 8))
        self.y += 16

    def stamp(self, s):
        self.d.rounded_rectangle([880, H - 250, 1130, H - 160], 12, outline=(190, 70, 70), width=4)
        self.d.text((905, H - 228), s, font=font(34), fill=(190, 70, 70))


PAGES: list[Page] = []


def add(p: Page):
    PAGES.append(p)
    return p


def vat(b):
    for v in rows("vat_401"):
        y, m = v["year"], v["period"][5:]
        p = add(Page(f"D05-{CID}-{v['period'].replace('/', '-')}", f"營業人銷售額與稅額申報書（401）", "D05", "財政部國稅局"))
        p.title = f"401 申報書 {y} 年 {int(m[:2])}–{int(m[3:])} 月"
        p.table([200, 400, 200, 260], [["統一編號", b["tax_id"], "所屬年月", f"{y - 1911} 年 {int(m[:2])}–{int(m[3:])} 月"],
                                      ["營業人名稱", b["name"], "負責人", b["responsible_person"]["name"]]])
        s, q = v["sales"], v["purchases"]
        a = round(s * .86)
        p.text("銷項", 28)
        p.table([420, 340, 300], [["三聯式發票、電子計算機發票", n(a), n(round(a * .05))], ["二聯式發票、收銀機發票", n(s - a), n(round((s - a) * .05))],
                                  ["零稅率銷售額", "0", "—"],
                                  ["銷售額合計", (n(s), "sales", "銷售額合計", s), n(round(s * .05))]], ["項目", "銷售額", "稅額"], right=(1, 2))
        p.text("進項", 28)
        p.table([420, 340, 300], [["進貨及費用", n(round(q * .94)), n(round(q * .94 * .05))], ["固定資產", n(q - round(q * .94)), n(round((q - round(q * .94)) * .05))],
                                  ["進項合計", (n(q), "purchases", "進項合計", q), n(round(q * .05))]], ["項目", "金額", "稅額"], right=(1, 2))
        t = round(s * .05) - round(q * .05)
        p.table([420, 640], [["本期應實繳稅額", n(max(0, t))]], right=(1,))
        p.stamp("申報收執")


def fin(b):
    names = [("revenue", "營業收入淨額"), ("cogs", "營業成本"), ("opex", "營業費用"), ("depreciation", "折舊"), ("interest_expense", "利息支出"), ("net_income", "本期淨利")]
    bs = [("cash", "現金及約當現金"), ("receivables", "應收帳款"), ("inventory", "存貨"), ("other_current_assets", "其他流動資產"), ("fixed_assets", "固定資產"),
          ("total_assets", "資產總額"), ("payables", "應付帳款"), ("short_term_debt", "短期借款"), ("other_current_liabilities", "其他流動負債"),
          ("long_term_debt", "長期借款"), ("equity", "權益總額")]
    for f in rows("financials_3y"):
        y = f["year"]
        p = add(Page(f"D04-{CID}-{y}", "營利事業所得稅結算申報書", "D04", "財政部國稅局"))
        p.title = f"營所稅申報書 {y} 年度"
        p.table([200, 400, 200, 260], [["統一編號", b["tax_id"], "所得年度", f"{y - 1911} 年度"], ["營利事業名稱", b["name"], "員工人數", (f"{b['employees']} 人", "employees", "員工人數", b["employees"])]])
        for t, items in (("損益及稅額計算表", names), ("資產負債表", bs)):
            p.text(t + "　　單位：新臺幣元", 28)
            p.table([620, 440], [[lb, (n(f[k]), k, lb, f[k])] for k, lb in items], ["項目", "金額"], right=(1,), rh=44)


def acc(b):
    ms = rows("account_monthly")
    for y in sorted({m["month"][:4] for m in ms}):
        p = add(Page(f"ACC-{CID}-{y}", "存款往來明細彙總表", None, "華南銀行（示範）"))
        p.title = f"存摺往來明細 {y} 年"
        sel = [m for m in ms if m["month"].startswith(y)]
        p.table([200, 400, 200, 260], [["戶名", b["name"], "年度", f"{int(y) - 1911} 年"], ["帳號", "***-**-****10", "幣別", "新臺幣"]])
        p.table([160, 260, 260, 240, 240], [[m["month"][5:] + " 月", (n(m["inflow"]), f"inflow_{m['month'][5:]}", f"{int(m['month'][5:])} 月存入", m["inflow"]), n(m["outflow"]), n(m["end_balance"]),
                                             (n(m["avg_daily_balance"]), f"avg_{m['month'][5:]}", f"{int(m['month'][5:])} 月日均餘額", m["avg_daily_balance"])] for m in sel] +
                [["合計", (n(sum(m["inflow"] for m in sel)), "inflow", "全年存入合計", sum(m["inflow"] for m in sel)), n(sum(m["outflow"] for m in sel)), "", ""]],
                ["月份", "存入", "支出", "月底餘額", "日均餘額"], right=(1, 2, 3, 4), rh=56)


def others(b):
    p = add(Page(f"D02-{CID}", "公司變更登記表", "D02", "經濟部商工登記"))
    p.table([300, 760], [["公司名稱", (b["name"], "name", "公司名稱", clean(b["name"]))], ["統一編號", (b["tax_id"], "tax_id", "統一編號", clean(b["tax_id"]))],
                         ["負責人", (b["responsible_person"]["name"], "owner", "負責人", clean(b["responsible_person"]["name"]))],
                         ["設立年", (f"民國 {b['founded_year'] - 1911} 年（{b['founded_year']}）", "founded_year", "設立年", b["founded_year"])],
                         ["實收資本額", (n(b["capital"]) + " 元", "capital", "實收資本額", b["capital"])], ["營業項目", (b["industry_label"], "industry", "營業項目", b["industry_label"])],
                         ["變更日期", "民國 115 年 10 月 12 日"]], rh=70, size=28)
    p.text("股東名冊", 28)
    p.table([620, 440], [[s["name"], f"{s['pct']}%"] for s in b["shareholders"]], ["股東", "持股"])
    p.stamp("與正本相符")
    p = add(Page(f"D03-{CID}", "負責人身分證明", "D03"))
    p.table([300, 760], [["姓名", (b["responsible_person"]["name"], "owner", "姓名", clean(b["responsible_person"]["name"]))], ["身分證字號", (b["responsible_person"]["id_no"], "id_no", "身分證字號", clean(b["responsible_person"]["id_no"]))]], rh=80, size=30)
    c = next(x for x in load("credit/cases.json")["items"] if x["customer_id"] == CID)
    p = add(Page(f"D07-{CID}", "同一關係人資料表", "D07", "華南銀行（示範）"))
    p.table([420, 280, 360], [[x["name"], x["relation"], (n(x["credit_balance"]) + " 元", f"rel_{i}", f"{clean(x['name'])} 授信餘額", x["credit_balance"])] for i, x in enumerate(b["same_related_parties"] + b["related_companies"])],
            ["姓名／公司", "關係", "本行授信餘額"], right=(2,), rh=60)
    g = c["guarantors"][0]
    p = add(Page(f"D10-{CID}", "保證人身分證明", "D10"))
    p.table([300, 760], [["姓名", (g["name"], "guarantor", "保證人", clean(g["name"]))], ["身分證字號", g["id_no"]], ["與申請人關係", g["relation"]]], rh=80, size=30)
    j = rows("jcic_mock")[0]
    p = add(Page(f"JCIC-{CID}", "信用報告", None, "財團法人金融聯合徵信中心"))
    p.table([200, 400, 200, 260], [["戶名", b["name"], "查詢日", "115.12.04"]])
    p.text("授信餘額", 28)
    p.table([260, 420, 380], [[o["bank"], o["type"], (n(o["balance"]) + " 元", f"loan_{i}", f"{clean(o['bank'])}{o['type']}", o["balance"])] for i, o in enumerate(j["other_bank_loans"])], ["金融機構", "種類", "餘額"], right=(2,))
    p.text("信用紀錄（近 12 個月）", 28)
    r = j["responsible_person"]
    p.table([620, 440], [["企業逾期", (f"{j['overdue_12m']} 次", "co_overdue", "企業逾期", j["overdue_12m"])], ["企業退票", (f"{j['bounced_checks_12m']} 次", "co_bounced", "企業退票", j["bounced_checks_12m"])],
                         ["負責人延遲繳款", (f"{r['overdue_12m']} 次", "rp_overdue", "負責人延遲繳款", r["overdue_12m"])], ["負責人退票", (f"{r['bounced_checks_12m']} 次", "rp_bounced", "負責人退票", r["bounced_checks_12m"])],
                         ["近 3 個月被查詢", (f"{j['inquiries_3m']} 次", "inquiries", "近 3 個月被查詢", j["inquiries_3m"])]], right=(1,), rh=60)
    e = rows("external_mock")[0]
    k = len([s for s in e["lawsuits"] if s["status"] not in ("已和解", "已結案")]) + len(e["penalties"])
    p = add(Page(f"EXT-{CID}", "公開資訊查詢結果"))
    p.table([620, 440], [["進行中訴訟與裁罰", (f"{k} 件", "cases", "進行中訴訟與裁罰", k)]], right=(1,), rh=70, size=28)


CN = "一二三四五六七八九十"


def wrap(s, size, width):
    out, line = [], ""
    for ch in clean(s):
        if FONT_W(line + ch, size) > width:
            out.append(line)
            line = ch.strip()
        else:
            line += ch
    return out + [line]


def FONT_W(s, size):
    return font(size).getlength(s)


def sheet_rows(p: Page, x0, widths, rows, size=22, pad=12, lh=34):
    """產品說明書的條列表：左欄「一、標題」，右欄多行；右欄每一行是字串（自動換行）或片段清單（同一行，可含可引用欄位）。"""
    lw, cw = widths
    for i, (label, lines) in enumerate(rows):
        body = []
        for ln in lines:
            body += [ln] if isinstance(ln, list) else wrap(ln, size, cw - 2 * pad)
        h = max(lh * len(body) + 2 * pad, 56)
        p.d.rectangle([x0, p.y, x0 + lw, p.y + h], fill=(236, 235, 231), outline=LINE, width=2)
        p.d.rectangle([x0 + lw, p.y, x0 + lw + cw, p.y + h], outline=LINE, width=2)
        p.d.text((x0 + pad, p.y + pad + 2), f"{CN[i]}、{label}", font=font(size), fill=INK)
        y = p.y + pad + 2
        for ln in body:
            x = x0 + lw + pad
            for seg in (ln if isinstance(ln, list) else [ln]):
                s, f = (seg[0], seg[1:]) if isinstance(seg, tuple) else (seg, None)
                s = clean(s)
                w = FONT_W(s, size)
                p.d.text((x, y), s, font=font(size), fill=INK)
                if f:
                    p.field(f[0], f[1], f[2], (x - 4, y - 5, w + 8, size + 12))
                x += w
            y += lh
        p.y += h
    p.y += 22


def docs_for(x):
    """應備文件：一律要的＋依方案（信保、擔保品、方案另需）。"""
    plain = {d["code"]: d["plain_name"] for d in load("products/documents_plain.json")["items"]}
    pol = load("credit/policy_credit.json")["documents"]
    want = [d["code"] for d in pol if d["when"] == "always"]
    if x["sme_guarantee"]["ratio"]:
        want.append("D09")
    if x["eligibility"].get("has_collateral"):
        want.append("D06")
    want += [c for c in x.get("documents_extra", []) if c not in want]
    return "、".join(plain[c] for c in sorted(set(want)))


def rules(b):
    data = load("products/products.json")
    com, labels = data["sheet_common"], data["purpose_labels"]
    for x in data["items"]:
        g, e, sh = x["sme_guarantee"], x["eligibility"], x["sheet"]
        p = add(Page(f"PRD-{x['code']}", "", x["code"]))
        p.title = f"方案說明 {x['code']}"
        p.y = 70
        p.d.text((90, p.y), com["org"], font=font(26), fill=INK)
        meta = f"文件編號 PRD-{x['code']}｜{com['version']}｜生效日 {com['effective']}"
        p.d.text((W - 90 - FONT_W(meta, 19), p.y + 6), meta, font=font(19), fill=INK)
        p.y += 44
        p.d.line([90, p.y, W - 90, p.y], fill=LINE, width=3)
        p.y += 30
        p.text(com["doc_title"], 40, center=True, gap=14)
        p.text(f"{x['name']}（方案代碼 {x['code']}）", 28, center=True, gap=34)
        years = f"滿 {e['min_years']} 年" if e.get("min_years") else f"設立 {e['max_years']} 年內" if e.get("max_years") else "不限"
        other = "、".join(filter(None, ["符合中小企業認定標準" if e.get("is_sme") else "", f"負責人年齡 18 至 {e['owner_age_max']} 歲" if e.get("owner_age_max") else "",
                                        f"員工 {e['employees_max']} 人以下" if e.get("employees_max") else "", "可提供擔保品" if e.get("has_collateral") else ""])) or "無"
        amt = x["amount_max"]
        fee = f"{g['fee_rate_range'][0] * 100:g}%～{g['fee_rate_range'][1] * 100:g}%" if g["ratio"] else "不適用"
        fees = [f"開辦手續費：每案新臺幣 {n(com['setup_fee'])} 元",
                "提前清償違約金：" + sh.get("prepay", com["prepay"]),
                "遲延違約金：" + com["late_penalty"]] + ([sh["fees_extra"]] if sh.get("fees_extra") else [])
        sheet_rows(p, 90, [230, 830], [
            ("適用對象", [x["target"]]),
            ("資金用途", ["、".join(labels[u].split("（")[0] for u in x["purpose"])]),
            ("申請資格", [["成立年數：", (years, "years", "成立年數", e.get("min_years") or e.get("max_years"))], "其他條件：" + other]),
            ("貸款額度", [["最高新臺幣 ", (f"{n(amt)} 元", "amount_max", "最高額度", amt), f"（{amt // 10000:,} 萬元）"], sh["amount_note"]]),
            ("貸款期限", [["最長 ", (f"{x['tenor_months_max']} 個月", "tenor_max", "最長期限", x["tenor_months_max"]), f"（{x['tenor_months_max'] // 12} 年）；寬限期：{sh['grace']}"]]),
            ("還款方式", [sh["repay"]]),
            ("貸款利率", [["年利率 ", (f"{x['rate_range'][0]}%", "rate_lo", "年利率下限", x["rate_range"][0]), " 起，最高 ", (f"{x['rate_range'][1]}%", "rate_hi", "年利率上限", x["rate_range"][1])], com["rate_basis"]]),
            ("擔保條件", [sh["collateral"], ["信保保證成數 ", (f"{g['ratio'] * 10:g} 成" if g["ratio"] else "不適用", "ratio", "信保保證成數", g["ratio"]), "；保證手續費年率 ", (fee, "fee", "保證手續費年率", g["fee_rate_range"])]]),
            ("相關費用", fees),
            ("應備文件", [docs_for(x)]),
        ])
        p.text("注意事項", 24, gap=10)
        notes = [s for s in com["notes"] if g["ratio"] or "信用保證" not in s]  # 沒有信保的方案不印信保手續費那條
        for i, s in enumerate(notes, 1):
            for j, ln in enumerate(wrap(f"{i}. {s}", 20, W - 210)):
                p.d.text((100 if j == 0 else 124, p.y), ln, font=font(20), fill=INK)
                p.y += 30
        p.y += 24
        p.text(com["ack"], 22, gap=40)
        p.d.text((90, p.y), "借款人（公司）簽章：", font=font(22), fill=INK)
        p.d.line([310, p.y + 28, 700, p.y + 28], fill=LINE, width=2)
        p.d.text((760, p.y), "日期：", font=font(22), fill=INK)
        p.d.line([830, p.y + 28, W - 90, p.y + 28], fill=LINE, width=2)
        p.y += 60
        p.y += 30
        p.d.line([90, p.y, W - 90, p.y], fill=LINE, width=1)
        p.y += 14
        p.text(com["service"], 19, gap=8)
    pol = load("credit/policy_credit.json")
    p = add(Page("POL-WC", "週轉金試算說明", None, "華南銀行（示範）"))
    p.title = "週轉金試算說明"
    p.table([620, 440], [["營收成長率採計上限", (f"{pol['growth_cap']:.0%}", "growth_cap", "成長率採計上限", pol["growth_cap"])], ["安全現金", (f"{pol['safe_cash_months']} 個月營業支出", "safe_cash_months", "安全現金", pol["safe_cash_months"])],
                         ["申請額度／試算需求：建議以內", (f"{pol['wc_warn_ratio']:.0%}", "wc_warn", "建議以內", pol["wc_warn_ratio"])], ["申請額度／試算需求：上限", (f"{pol['wc_block_ratio']:.0%}", "wc_block", "上限", pol["wc_block_ratio"])]], right=(1,), rh=64, size=26)
    p.para("試算需求＝預估年營收 ÷ 365 × 營運週轉天數－現有短期借款－超額現金")
    p.para("營運週轉天數＝應收帳款天數＋存貨天數－應付帳款天數")
    p.para("財報營收與 401 銷售額不一致時，以 401 銷售額試算")
    md = (DATA / f"kb/{next(f.name for f in (DATA / 'kb').glob(b['industry_doc'] + '*'))}").read_text(encoding="utf-8")
    secs = re.split(r"(?m)^## ", md.split("---", 2)[2])[1:]
    p = add(Page(f"IND-{b['industry_code']}", f"產業概況：{b['industry_label']}", None, "華南銀行（示範）"))
    p.title = f"產業概況 {b['industry_label']}"
    for s in secs[1:]:
        h, _, body = s.partition("\n")
        if "比率" in h:
            continue
        p.text(h, 30)
        body = body.strip()
        p.para(re.sub(r"(?m)^- ", "・", body), *(("outlook", "展望", "中性") if "展望" in h else ()))


def main():
    b = rows("borrowers")[0]
    for old in OUT.glob("*"):
        shutil.rmtree(old) if old.is_dir() else old.unlink()
    OUT.mkdir(parents=True, exist_ok=True)
    vat(b); fin(b); acc(b); others(b); rules(b)
    man = []
    for p in PAGES:
        assert p.y < H - 40, (p.key, p.y)
        name = f"{p.key}.png"
        p.img.convert("L").quantize(24).save(OUT / name, optimize=True) if not p.code == "D05" else p.img.quantize(40).save(OUT / name, optimize=True)
        man.append({"doc_id": p.key, "doc_code": p.code, "customer_id": CID if CID in p.key else None, "title": p.title,
                    "pages": [{"page": 1, "image": name, "width": W, "height": H, "fields": p.fields}]})
    (OUT / "manifest.json").write_text(json.dumps({"note": "由 scripts/make_source_docs.py 產生", "items": man}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(man), "份", sum(f.stat().st_size for f in OUT.glob("*.png")) // 1024, "KB")


if __name__ == "__main__":
    main()
