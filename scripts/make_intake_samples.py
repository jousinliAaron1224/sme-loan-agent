"""產生企業端收件的示範案件與文件（UI／UX 第五份 4.6 節，F-337、F-338）：data/intake_demo/。

全部虛構：公司沿用共用示範資料的企業戶（data/seed/customers.json 的 B001～B010），財報數字取自 data/credit/financials_3y.json、
401 取自 data/credit/vat_401.json；身分證字號、帳號一律 FAKE- 開頭或遮罩。文件畫面上不加「範例」「虛構」頁尾（第 4.2 節），
虛構的說明寫在 cases.json 的 note 與 README。

產物 commit 進 repo，**執行時不需要本腳本的套件**（同 F-101）：
- data/intake_demo/cases.json：8 件案件的樣板，欄位跟 backend/app/intake/store.submit() 建的案件一樣（module、customer、payload、internal、nodes），
  另加 days_ago／minutes_ago（送件時間＝載入當下往前推）、done（已完成幾個銀行端節點）、done_by、referral、files（文件清單）。
- data/intake_demo/files/*.pdf（A4，有文字層）、*.png（手機拍照風格 2 份）。

PDF 用 fpdf2 嵌入中文字型子集；PNG 用 Pillow 畫。字型同 make_compliance_samples.py（STHeiti，找不到用 Noto Sans CJK）。
固定建立日期與亂數種子，重跑產物不變（T-HN-228）。
執行：python scripts/make_intake_samples.py（需要 fpdf2、Pillow、fontTools，在 backend/requirements-dev.txt）
"""
from __future__ import annotations

import datetime as dt
import json
import random
import tempfile
from pathlib import Path

from fontTools.ttLib import TTCollection
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "intake_demo"
FILES = OUT / "files"
FONTS = ["/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/STHeiti Light.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"]
CREATION = dt.datetime.fromisoformat("2026-12-01T09:00:00+08:00")
SEED = 20261204
RM = "陳經理"

CUST = {c["customer_id"]: c for c in json.loads((ROOT / "data/seed/customers.json").read_text(encoding="utf-8"))["customers"]} \
    if isinstance(json.loads((ROOT / "data/seed/customers.json").read_text(encoding="utf-8")), dict) else \
    {c["customer_id"]: c for c in json.loads((ROOT / "data/seed/customers.json").read_text(encoding="utf-8"))}
FIN = json.loads((ROOT / "data/credit/financials_3y.json").read_text(encoding="utf-8"))["items"]
VAT = json.loads((ROOT / "data/credit/vat_401.json").read_text(encoding="utf-8"))["items"]
PRODUCTS = {p["code"]: p for p in json.loads((ROOT / "data/partner/products/products.json").read_text(encoding="utf-8"))["items"]}


def clean(name: str) -> str:
    """文件上的名稱不帶「（虛構）」（第 4.2 節：看起來像真的文件；資料檔照樣標虛構）。"""
    return name.replace("（虛構）", "").replace("(虛構)", "")


def name(cid: str) -> str:
    return CUST[cid]["name"]


def fin(cid: str, year: int) -> dict:
    return next(x for x in FIN if x["customer_id"] == cid and x["year"] == year)


def vat6(cid: str) -> list[dict]:
    return [x for x in VAT if x["customer_id"] == cid][-6:]


def wan(n: float) -> str:
    return f"{n / 10000:,.0f} 萬元"


def yuan(n: float) -> str:
    return f"{n:,.0f}"


# ---------------------------------------------------------------- 字型
def font_file() -> str:
    for f in FONTS:
        p = Path(f)
        if not p.exists():
            continue
        if p.suffix.lower() != ".ttc":
            return str(p)
        out = Path(tempfile.gettempdir()) / f"intake-samples-{p.stem.replace(' ', '_')}-0.ttf"
        if not out.exists():
            TTCollection(str(p)).fonts[0].save(str(out))
        return str(out)
    raise SystemExit("找不到可嵌入的中文字型（STHeiti 或 Noto Sans CJK）")


FONT = font_file()


# ---------------------------------------------------------------- PDF
class Doc(FPDF):
    def __init__(self, title: str):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.add_font("cjk", fname=FONT)
        self.set_auto_page_break(False)
        self.set_creation_date(CREATION)
        self.set_title(title)
        self.set_producer("office")
        self.set_creator("office")
        self.y_ = 20.0

    def page_(self, title: str, sub: str = "") -> None:
        self.add_page()
        self.set_draw_color(60, 60, 60)
        self.set_font("cjk", size=18)
        self.set_xy(18, 18)
        self.cell(174, 10, title, align="C")
        self.y_ = 30
        if sub:
            self.set_font("cjk", size=10)
            self.set_text_color(90, 90, 90)
            self.set_xy(18, self.y_)
            self.cell(174, 6, sub, align="C")
            self.set_text_color(0, 0, 0)
            self.y_ += 8
        self.line(18, self.y_ + 1, 192, self.y_ + 1)
        self.y_ += 5

    def text(self, s: str, size: float = 11, gap: float = 1.5, bold_color: tuple | None = None) -> None:
        self.set_font("cjk", size=size)
        if bold_color:
            self.set_text_color(*bold_color)
        h = size * 0.3528 * 1.6
        self.set_xy(18, self.y_)
        self.multi_cell(174, h, s)
        self.y_ = self.get_y() + gap
        self.set_text_color(0, 0, 0)

    def table(self, head: list[str], rows: list[list[str]], widths: list[float], size: float = 10, aligns: str | None = None) -> None:
        self.set_font("cjk", size=size)
        h = 7.5
        aligns = aligns or "L" * len(head)
        self.set_fill_color(235, 239, 244)
        self.set_xy(18, self.y_)
        for w, t in zip(widths, head):
            self.cell(w, h, t, border=1, align="C", fill=True)
        self.y_ += h
        for r in rows:
            self.set_xy(18, self.y_)
            for w, t, a in zip(widths, r, aligns):
                self.cell(w, h, " " + t + " " if a == "L" else t + " ", border=1, align=a)
            self.y_ += h
        self.y_ += 4

    def kv(self, rows: list[tuple[str, str]], kw: float = 42, size: float = 11) -> None:
        self.table(["項目", "內容"], [[k, v] for k, v in rows], [kw, 174 - kw], size=size)

    def sign(self, left: str, right: str = "") -> None:
        self.y_ = max(self.y_ + 10, 240)
        self.set_font("cjk", size=11)
        self.set_xy(18, self.y_)
        self.cell(87, 8, left)
        if right:
            self.cell(87, 8, right)
        self.y_ += 18
        self.set_draw_color(180, 40, 40)
        self.set_text_color(180, 40, 40)
        self.rect(60, self.y_ - 14, 22, 22)
        self.set_font("cjk", size=9)
        self.set_xy(60, self.y_ - 7)
        self.cell(22, 6, "印鑑", align="C")
        self.set_text_color(0, 0, 0)
        self.set_draw_color(60, 60, 60)


def save(pdf: Doc, fname: str) -> str:
    (FILES / fname).write_bytes(bytes(pdf.output()))
    return fname


def roc(d: str) -> str:
    y, m, dd = d.split("-")
    return f"民國 {int(y) - 1911} 年 {int(m)} 月 {int(dd)} 日"


def registration(cid: str, slot: str, capital: int, addr: str, reg_no: str) -> str:
    c = CUST[cid]
    org = "有限公司" if "有限公司" in c["name"] else ("股份有限公司" if "股份" in c["name"] else "商號")
    pdf = Doc("設立登記表")
    pdf.page_(f"{org.replace('商號', '商業')}變更登記表", "經濟部商業發展署　核准")
    pdf.kv([("名稱", clean(c["name"])), ("統一編號", c["tax_id"]), ("登記機關文號", reg_no), ("組織種類", org),
            ("代表人", clean(c["owner_name"])), ("資本額", f"新臺幣 {capital:,} 元"), ("所在地", addr),
            ("核准設立日期", roc(f"{c['founded_year']}-03-15")), ("最近變更日期", roc("2026-09-22")),
            ("所營事業", c["industry"])])
    pdf.text("本表所載事項與本機關登記資料相符。", size=10)
    pdf.sign("登記機關（章）")
    return save(pdf, f"{slot}_設立登記表.pdf")


def financials(cid: str, slot: str, years: tuple[int, int] = (2024, 2025)) -> str:
    c = CUST[cid]
    a, b = fin(cid, years[0]), fin(cid, years[1])
    pdf = Doc("財務報表")
    pdf.page_(f"{clean(c['name'])}　資產負債表", f"{years[0]} 年及 {years[1]} 年 12 月 31 日　單位：新臺幣元")
    ca = lambda x: x["cash"] + x["receivables"] + x["inventory"] + x["other_current_assets"]  # noqa: E731
    cl = lambda x: x["payables"] + x["short_term_debt"] + x["other_current_liabilities"]  # noqa: E731
    rows = [("現金及約當現金", "cash"), ("應收帳款", "receivables"), ("存貨", "inventory"), ("其他流動資產", "other_current_assets")]
    body = [[lb, yuan(b[k]), yuan(a[k])] for lb, k in rows]
    body += [["流動資產合計", yuan(ca(b)), yuan(ca(a))], ["不動產、廠房及設備", yuan(b["fixed_assets"]), yuan(a["fixed_assets"])],
             ["資產總計", yuan(b["total_assets"]), yuan(a["total_assets"])],
             ["應付帳款", yuan(b["payables"]), yuan(a["payables"])], ["短期借款", yuan(b["short_term_debt"]), yuan(a["short_term_debt"])],
             ["其他流動負債", yuan(b["other_current_liabilities"]), yuan(a["other_current_liabilities"])],
             ["流動負債合計", yuan(cl(b)), yuan(cl(a))], ["長期借款", yuan(b["long_term_debt"]), yuan(a["long_term_debt"])],
             ["權益總計", yuan(b["equity"]), yuan(a["equity"])]]
    pdf.table(["會計項目", f"{years[1]} 年", f"{years[0]} 年"], body, [74, 50, 50], aligns="LRR")
    pdf.page_(f"{clean(c['name'])}　綜合損益表", f"{years[0]} 年及 {years[1]} 年 1 月 1 日至 12 月 31 日　單位：新臺幣元")
    gp = lambda x: x["revenue"] - x["cogs"]  # noqa: E731
    op = lambda x: gp(x) - x["opex"] - x["depreciation"]  # noqa: E731
    body = [["營業收入", yuan(b["revenue"]), yuan(a["revenue"])], ["營業成本", yuan(b["cogs"]), yuan(a["cogs"])],
            ["營業毛利", yuan(gp(b)), yuan(gp(a))], ["營業費用", yuan(b["opex"]), yuan(a["opex"])],
            ["折舊費用", yuan(b["depreciation"]), yuan(a["depreciation"])], ["營業利益", yuan(op(b)), yuan(op(a))],
            ["利息費用", yuan(b["interest_expense"]), yuan(a["interest_expense"])], ["本期淨利", yuan(b["net_income"]), yuan(a["net_income"])]]
    pdf.table(["會計項目", f"{years[1]} 年", f"{years[0]} 年"], body, [74, 50, 50], aligns="LRR")
    pdf.text("會計主管：　　　　　　　負責人：　　　　　　　記帳士：", size=10)
    return save(pdf, f"{slot}_財務報表.pdf")


def vat401(cid: str, slot: str, scale: float = 1.0) -> tuple[str, int]:
    c = CUST[cid]
    rows = vat6(cid)
    pdf = Doc("營業人銷售額與稅額申報書（401）")
    total = 0
    body = []
    for r in rows:
        s = round(r["sales"] * scale)
        total += s
        body.append([r["period"], yuan(s), yuan(round(s * 0.05)), yuan(r["purchases"]), yuan(round(r["purchases"] * 0.05))])
    pdf.page_("營業人銷售額與稅額申報書（401）", "近 6 期彙總　單位：新臺幣元")
    pdf.kv([("營業人名稱", clean(c["name"])), ("統一編號", c["tax_id"]), ("負責人", clean(c["owner_name"])), ("申報方式", "按期申報")])
    pdf.table(["所屬期間", "銷售額", "銷項稅額", "進項金額", "進項稅額"], body, [30, 38, 34, 38, 34], aligns="LRRRR")
    pdf.text(f"近 6 期銷售額合計：新臺幣 {total:,} 元", size=11)
    pdf.text("以上申報內容經國稅局收件，收件編號另詳回執聯。", size=10)
    return save(pdf, f"{slot}_401申報書_近6期.pdf"), total


def contract(slot: str, title: str, fname: str, parties: list[tuple[str, str]], items: list[list[str]], terms: list[str], total: int) -> str:
    pdf = Doc(title)
    pdf.page_(title)
    pdf.kv(parties)
    pdf.table(["品項", "規格", "數量", "單價（元）", "金額（元）"], items, [42, 50, 22, 30, 30], aligns="LLRRR")
    pdf.text(f"合計：新臺幣 {total:,} 元（含稅）", size=12)
    for i, t in enumerate(terms, 1):
        pdf.text(f"第 {i} 條　{t}", size=10.5)
    pdf.sign("甲方（簽章）", "乙方（簽章）")
    return save(pdf, fname)


# ---------------------------------------------------------------- PNG（手機拍照風格）
def photo(fname: str, title: str, lines: list[str], seed: int) -> str:
    rnd = random.Random(seed)
    W, H = 760, 1010
    paper = Image.new("RGB", (620, 860), "#fbfaf6")
    d = ImageDraw.Draw(paper)
    ft = ImageFont.truetype(FONT, 30)
    fb = ImageFont.truetype(FONT, 19)
    d.text((310, 50), title, font=ft, fill="#222222", anchor="mm")
    d.line([(40, 85), (580, 85)], fill="#555555", width=2)
    y = 110
    for ln in lines:
        if ln == "---":
            d.line([(40, y + 8), (580, y + 8)], fill="#999999", width=1)
            y += 22
            continue
        d.text((44, y), ln, font=fb, fill="#262626")
        y += 34
    d.rectangle([440, 720, 540, 820], outline="#b52a2a", width=3)
    d.text((490, 770), "印", font=ft, fill="#b52a2a", anchor="mm")
    paper = paper.rotate(rnd.uniform(-3.5, -1.5), expand=True, fillcolor="#7d7468", resample=Image.BICUBIC)
    bg = Image.new("RGB", (W, H), "#7d7468")
    shadow = Image.new("RGB", paper.size, "#4a443c")
    bg.paste(shadow, (62, 78))
    bg = bg.filter(ImageFilter.GaussianBlur(6))
    bg.paste(paper, (50, 64))
    # 光線不均（左上亮、右下暗）
    shade = Image.linear_gradient("L").resize((W, H)).rotate(35, expand=False)
    bg = Image.composite(bg, Image.new("RGB", (W, H), "#3d3a35"), shade.point(lambda v: 255 - v // 5))
    bg = bg.quantize(colors=64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    bg.save(FILES / fname, optimize=True)
    return fname


# ---------------------------------------------------------------- 案件
SME_NODES = [("first_review", "行員初審"), ("in_review", "授信審查"), ("guarantee", "信保送件"), ("signing", "核貸對保"), ("disbursed", "撥款")]


def sme_nodes(product: str) -> list[dict]:
    need = PRODUCTS[product]["sme_guarantee"]["required"]
    return [{"id": i, "label": lb} for i, lb in SME_NODES if i != "guarantee" or need]


def sme_payload(cid: str, case_no: str, product: str, amount: int, tenor: int, purpose: str, docs: dict, flows: tuple[int, int, int], year: int) -> dict:
    fr, vat, acc = flows
    diffs = [abs(vat - fr) / fr, abs(acc - fr) / fr]
    mx = max(diffs)
    return {"case_id": case_no, "customer_id": cid, "product_code": product, "requested_amount": amount, "tenor_months": tenor, "purpose": purpose,
            "documents": docs, "consent_jcic": True,
            "health": {"year": year, "flow_light": "yellow" if mx >= 0.1 else "green", "flow_max": f"最大差異 {round(fr * mx / 10000):,} 萬元（{mx:.0%}）",
                       "flows": [{"label": "財報營收", "value": fr, "text": wan(fr), "code": "D04"},
                                 {"label": "401 銷售額", "value": vat, "text": wan(vat), "code": "D05"},
                                 {"label": "存摺入帳金額", "value": acc, "text": wan(acc), "code": None}]},
            "supplements": {}, "answers": [], "callback": None}


def doc(file: str, date: str = "2026-12-01") -> dict:
    return {"file": file, "date": date}


def files(*pairs: tuple[str, str]) -> list[dict]:
    return [{"name": n, "file": f} for n, f in pairs]


def build() -> dict:
    FILES.mkdir(parents=True, exist_ok=True)
    for p in FILES.iterdir():
        p.unlink()
    cases = []

    # 1. 匠心木作家具行（B010）企業貸款・週轉金（購料）500 萬，今天，剛送件
    cid, s = "B010", "01"
    reg = registration(cid, s, 5_000_000, "新北市三重區重新路五段 618 號", "經授商字第 1150918001 號")
    fs = financials(cid, s)
    v, vt = vat401(cid, s)
    ct = contract(s, "木料採購合約", f"{s}_木料採購合約.pdf",
                  [("甲方（買方）", clean(name(cid))), ("乙方（賣方）", "森禾原木貿易有限公司"), ("簽約日期", roc("2026-11-25")), ("交貨地點", "甲方新北市三重區工廠")],
                  [["北美白橡木板材", "4/4 FAS 級", "18 立方米", "68,000", "1,224,000"], ["緬甸柚木原木", "直徑 40 公分以上", "12 立方米", "142,000", "1,704,000"],
                   ["胡桃木集成材", "25mm×1220×2440", "600 片", "2,650", "1,590,000"], ["樺木合板", "18mm×1220×2440", "900 片", "980", "882,000"]],
                  ["乙方應於簽約後 45 日內分兩批交貨，每批交貨時附出廠檢驗證明。", "甲方於每批驗收合格後 30 日內以電匯付款。",
                   "木料含水率應在 8% 至 12% 之間，不符者甲方得退貨。", "本合約如有爭議，以臺灣新北地方法院為第一審管轄法院。"], 5_400_000)
    cases.append({"module": "sme-loan", "customer": name(cid), "days_ago": 0, "minutes_ago": 25,
                  "payload": sme_payload(cid, "SL-20261204-01", "SME-01", 5_000_000, 12, "購置原木與板材備料，因應年底與農曆年前訂單旺季",
                                         {"D02": doc(reg), "D04": doc(fs), "D05": doc(v)}, (fin(cid, 2025)["revenue"], fin(cid, 2025)["revenue"] - 1_204_000, fin(cid, 2025)["revenue"] + 862_000), 2025),
                  "internal": {}, "nodes": sme_nodes("SME-01"), "done": 0, "referral": None,
                  "files": files(("公司登記資料", reg), ("財務報表（2024～2025 年）", fs), ("401 營業稅申報書（近 6 期）", v), ("木料採購合約", ct))})

    # 2. 晨光烘焙（B001，食品業）企業貸款・設備（冷凍設備）300 萬，今天
    cid, s = "B001", "02"
    reg = registration(cid, s, 10_000_000, "臺中市西屯區工業區二十路 32 號", "經授商字第 1150702114 號")
    fs = financials(cid, s)
    qt = photo(f"{s}_設備估價單.png", "估 價 單",
               ["客戶：" + clean(name(cid)), "估價日期：2026 年 11 月 28 日", "---",
                "1. 急速冷凍庫（-35°C，4 坪）　1 座　1,380,000", "2. 冷藏庫（0～5°C，6 坪）　　1 座　　920,000",
                "3. 冷凍機組（10 馬力，含配管）1 組　　460,000", "4. 安裝、配電與試車　　　　　1 式　　240,000", "---",
                "合計（含稅）：新臺幣 3,000,000 元", "交期：訂金入帳後 30 天", "保固：主機 2 年、配管 1 年",
                "冰原冷凍設備工程有限公司", "業務：林先生　04-2358-0000"], SEED + 2)
    cases.append({"module": "sme-loan", "customer": name(cid), "days_ago": 0, "minutes_ago": 95,
                  "payload": sme_payload(cid, "SL-20261204-02", "SME-02", 3_000_000, 60, "購置冷凍與冷藏設備，擴充中央工廠產能",
                                         {"D02": doc(reg), "D04": doc(fs)}, (fin(cid, 2025)["revenue"], fin(cid, 2025)["revenue"] - 2_118_000, fin(cid, 2025)["revenue"] + 1_530_000), 2025),
                  "internal": {}, "nodes": sme_nodes("SME-02"), "done": 0, "referral": None,
                  "files": files(("公司登記資料", reg), ("財務報表（2024～2025 年）", fs), ("設備估價單", qt))})

    # 3. 永和精密五金（B003，製造業）企業貸款・週轉金 1,200 萬，1 天前；401 比財報少 15%
    cid, s = "B003", "03"
    reg = registration(cid, s, 12_000_000, "桃園市平鎮區工業五路 18 號", "經授商字第 1150411027 號")
    fs = financials(cid, s)
    rev = fin(cid, 2025)["revenue"]
    raw6 = sum(r["sales"] for r in vat6(cid))
    v, vt = vat401(cid, s, scale=rev * 0.85 / raw6)
    ar = Doc("應收帳款明細表")
    ar.page_(f"{clean(name(cid))}　應收帳款明細表", "截至 2026 年 11 月 30 日　單位：新臺幣元")
    rows = [["東禾車材零件股份有限公司", "2026-10-15", "1,862,400", "60 天"], ["新鈦精工有限公司", "2026-10-28", "1,215,000", "45 天"],
            ["宏晟機電股份有限公司", "2026-11-05", "2,048,600", "60 天"], ["聯捷五金行", "2026-11-12", "684,300", "30 天"],
            ["裕鋒金屬工業有限公司", "2026-11-20", "1,327,800", "60 天"], ["其他 14 家", "—", "1,117,794", "—"]]
    ar.table(["客戶名稱", "出貨日期", "未收金額", "收款條件"], rows, [74, 32, 38, 30], aligns="LLRL")
    ar.text("合計：新臺幣 8,255,894 元（與 2025 年底資產負債表應收帳款相符）", size=11)
    arf = save(ar, f"{s}_應收帳款明細.pdf")
    cases.append({"module": "sme-loan", "customer": name(cid), "days_ago": 1, "minutes_ago": 210,
                  "payload": sme_payload(cid, "SL-20261203-01", "SME-05", 12_000_000, 36, "支付原料鋼材貨款與加工外包費用",
                                         {"D02": doc(reg), "D04": doc(fs), "D05": doc(v)}, (rev, vt, rev - 905_000), 2025),
                  "internal": {}, "nodes": sme_nodes("SME-05"), "done": 0, "referral": None,
                  "files": files(("公司登記資料", reg), ("財務報表（2024～2025 年）", fs), ("401 營業稅申報書（近 6 期）", v), ("應收帳款明細表", arf))})

    # 4. 綠野有機農產行（B006，貿易）進口開狀 USD 85,000，1 天前
    cid, s = "B006", "04"
    pi = Doc("PROFORMA INVOICE")
    pi.page_("PROFORMA INVOICE", "No. HF-PI-2611-087　Date: Nov. 26, 2026")
    pi.kv([("Seller", "HOKUSEI ORGANIC FOODS CO., LTD., Sapporo, Japan"), ("Buyer", "LUYE ORGANIC PRODUCE CO. (Taipei, Taiwan)"),
           ("Terms", "FOB Otaru, Japan"), ("Payment", "Irrevocable L/C at sight"), ("Shipment", "Not later than Jan. 20, 2027"),
           ("Port of discharge", "Keelung, Taiwan")], kw=40)
    pi.table(["Description", "Spec.", "Q'ty", "Unit (USD)", "Amount (USD)"],
             [["Organic soybeans", "Non-GMO, 30kg bag", "1,200 bags", "38.50", "46,200.00"], ["Organic adzuki beans", "25kg bag", "600 bags", "41.00", "24,600.00"],
              ["Organic buckwheat", "25kg bag", "400 bags", "35.50", "14,200.00"]], [42, 46, 26, 30, 30], aligns="LLRRR")
    pi.text("TOTAL: USD 85,000.00 (SAY US DOLLARS EIGHTY-FIVE THOUSAND ONLY)", size=11)
    pi.text("Documents: Commercial invoice x3, Full set clean on board B/L, Packing list x3, Certificate of origin, Phytosanitary certificate.", size=10)
    pi.sign("Authorized signature")
    pif = save(pi, f"{s}_形式發票.pdf")
    ic = contract(s, "進口買賣契約", f"{s}_進口契約.pdf",
                  [("買方", clean(name(cid))), ("賣方", "HOKUSEI ORGANIC FOODS CO., LTD."), ("簽約日期", roc("2026-11-26")), ("貿易條件", "FOB 小樽港")],
                  [["有機黃豆", "非基改，30 公斤袋裝", "1,200 袋", "USD 38.5", "USD 46,200"], ["有機紅豆", "25 公斤袋裝", "600 袋", "USD 41.0", "USD 24,600"],
                   ["有機蕎麥", "25 公斤袋裝", "400 袋", "USD 35.5", "USD 14,200"]],
                  ["付款方式：買方委託銀行開發不可撤銷即期信用狀。", "最後裝運日：2027 年 1 月 20 日；不允許分批裝運與轉運。",
                   "貨品須附出口國植物檢疫證明與有機驗證文件。", "爭議以中華民國法律為準據法。"], 2_720_000)
    payload = {"交易資料": {"貨品": "有機黃豆、紅豆、蕎麥", "貿易條件": "FOB 小樽", "金額": "USD 85,000", "預計裝運": "2027-01-10"},
               "受益人與通知銀行": {"受益人": "HOKUSEI ORGANIC FOODS CO., LTD.", "通知銀行": "受益人往來銀行札幌分行"},
               "信用狀條件": {"付款期限": "即期", "有效期限": "2027-02-10", "最後裝運日": "2027-01-20", "提示期間": "裝運日後 21 日內",
                         "分批裝運": "不允許", "轉運": "不允許", "裝運港": "小樽", "卸貨港": "基隆"},
               "46A 應提示單據": ["商業發票 3 份", "全套清潔已裝船提單", "裝箱單 3 份", "原產地證明", "植物檢疫證明"],
               "額度與保證金": {"是否已有開狀額度": "否", "開狀金額（新臺幣）": 2_720_000, "保證金比例": "10%"}}
    cases.append({"module": "trade-lc", "customer": name(cid), "days_ago": 1, "minutes_ago": 330, "payload": payload,
                  "internal": {"備註": "客戶尚無開狀額度，需送授信審查（開狀額度屬授信）"},
                  "nodes": [{"id": "limit", "label": "額度與保證金確認"}, {"id": "swift", "label": "開狀電文發送"}, {"id": "advise", "label": "通知銀行通知受益人"}],
                  "done": 0, "referral": None, "files": files(("形式發票", pif), ("進口買賣契約", ic))})

    # 5. 小島文創工作室（B004，服務業）企業開戶，2 天前；缺負責人身分證明
    cid, s = "B004", "05"
    reg = registration(cid, s, 1_000_000, "臺南市中西區海安路二段 205 號", "南市經商字第 1150630552 號")
    ar_ = Doc("章程")
    ar_.page_(f"{clean(name(cid))}　章程")
    for t in ["第一條　本工作室依商業登記法規定組織之，名稱為「" + clean(name(cid)) + "」。",
              "第二條　本工作室所營事業：文創設計、平面設計、品牌顧問、文具及禮品批發零售。",
              "第三條　本工作室設於臺南市，必要時得設分支機構。", "第四條　本工作室資本額為新臺幣壹佰萬元整。",
              "第五條　本工作室置負責人一人，對外代表本工作室。", "第六條　本工作室會計年度自每年一月一日起至十二月三十一日止。",
              "第七條　年度決算如有盈餘，除依法繳納稅捐外，由負責人依營運需要決定分配。", "第八條　本章程未訂事項，悉依商業登記法及相關法令規定辦理。",
              "第九條　本章程訂立於民國一〇二年三月十五日，最近一次修正於民國一一五年九月二十二日。"]:
        ar_.text(t, size=11.5, gap=3)
    ar_.sign("負責人（簽章）")
    arf = save(ar_, f"{s}_公司章程.pdf")
    c = CUST[cid]
    payload = {"公司資料": {"公司名稱": c["name"], "統一編號": c["tax_id"], "組織型態": "獨資商號", "負責人": c["owner_name"], "營業地址": "臺南市中西區海安路二段 205 號",
                        "主要營業項目": c["industry"], "員工人數": c["employees"], "網路銀行": "申請"},
               "股東": [{"name": c["owner_name"], "ratio": "100%"}], "實質受益人": [{"name": c["owner_name"], "ratio": "100%", "basis": "直接持有"}],
               "應備文件": [{"name": "公司登記資料", "status": "received"}, {"name": "公司章程", "status": "received"},
                        {"name": "負責人身分證明", "status": "missing"}, {"name": "第二身分證明文件", "status": "received"}],
               "預約": {"branch": "臺南分行", "date": "2026-12-08", "time": "10:00", "who": "負責人本人"}}
    cases.append({"module": "biz-account", "customer": c["name"], "days_ago": 2, "minutes_ago": 150, "payload": payload,
                  "internal": {"洗錢防制風險評分": "low", "婉拒情形": []},
                  "nodes": [{"id": "sign", "label": "臨櫃面簽與身分核驗"}, {"id": "open", "label": "帳戶開立"}, {"id": "ebank", "label": "企業網路銀行啟用"}],
                  "done": 0, "referral": None, "files": files(("公司登記資料", reg), ("公司章程", arf))})

    # 6. 青田咖啡（B002，餐飲業）薪資轉帳，3 天前；已轉承辦（員工開戶完成）
    cid, s = "B002", "06"
    c = CUST[cid]
    rnd = random.Random(SEED + 6)
    surnames, given = "陳林黃張李王吳劉蔡楊許鄭謝郭洪曾", "怡君家豪雅婷志明淑芬冠宇佳穎承恩詩涵柏翰欣妤宗翰"
    rows, emp, lines = [], [], []
    for i in range(1, c["employees"] + 1):
        nm = rnd.choice(surnames) + given[rnd.randrange(0, len(given), 2):][:2]
        own = i <= c["employees"] - 4
        acct = f"{rnd.randrange(10**11, 10**12)}"
        amt = rnd.choice([32000, 34500, 36000, 38000, 41000, 45000, 52000, 60000])
        rows.append({"emp_no": f"E{i:03d}", "name": nm[0] + "○" + nm[2:], "id_no": f"FAKE-ID-*****{i:02d}", "bank": "008" if own else "812",
                     "branch": "1234" if own else "0567", "account": f"FAKE-ACCT-****{acct[-4:]}", "amount": amt})
        emp.append((f"E{i:03d}", nm[0] + "○" + nm[2:], acct, amt, own))
    total = sum(r["amount"] for r in rows)
    own_n = sum(1 for e in emp if e[4])
    enc, L = "cp950", 80

    def fld(v, n, num=False):
        if num:
            return str(v).rjust(n, "0")[:n].encode(enc)
        b = str(v).encode(enc)[:n]
        return b + b" " * (n - len(b))

    def line(parts):
        b = b"".join(parts)
        return (b + b" " * (L - len(b))).decode(enc)
    lines.append(line([b"H", fld("00000002", 8, True), fld("00812345678901", 14, True), fld("1151225", 7, True), fld("SALARY202612", 14)]))
    for i, (no, _, acct, amt, own) in enumerate(emp, 1):
        lines.append(line([b"D", fld(i, 6, True), fld("008" if own else "812", 3, True), fld("1234" if own else "0567", 4, True), fld(acct, 16, True),
                           fld(amt, 13, True), fld(f"FAKE{i:06d}", 10), fld(no, 10)]))
    lines.append(line([b"T", fld(len(emp), 6, True), fld(total, 15, True)]))
    ag = photo(f"{s}_薪資轉帳約定書.png", "薪資轉帳約定書",
               ["立約人：" + clean(c["name"]), "統一編號：" + c["tax_id"], "扣款帳號：FAKE-ACCT-****8901", "---",
                "一、立約人委託本行每月將員工薪資", "　　自上列帳戶轉入員工指定帳戶。", "二、撥薪日：每月 25 日（遇假日提前）。",
                f"三、每月預估轉帳人數 {len(emp)} 人，金額約 {total / 10000:,.0f} 萬元。", "四、媒體檔依本行批次格式於撥薪日前",
                "　　2 個營業日上傳。", "---", "立約人代表：" + clean(c["owner_name"]), "中華民國 115 年 12 月 1 日"], SEED + 7)
    ro = Doc("員工名冊")
    ro.page_(f"{clean(c['name'])}　員工薪資轉帳名冊", "個資已遮罩　單位：新臺幣元")
    ro.table(["員工編號", "姓名", "身分證字號", "銀行", "帳號", "實發金額"],
             [[r["emp_no"], r["name"], r["id_no"], r["bank"], r["account"], yuan(r["amount"])] for r in rows], [22, 22, 40, 16, 46, 28], size=9, aligns="LLLLLR")
    ro.text(f"合計 {len(rows)} 人，實發總額新臺幣 {total:,} 元", size=11)
    rof = save(ro, f"{s}_員工名冊.pdf")
    payload = {"撥薪設定": {"統一編號": c["tax_id"], "扣款帳號": "FAKE-ACCT-****8901", "撥薪日": "每月 25 日", "經辦": "王○豪", "放行主管": "王家豪"},
               "員工名單": rows, "檢核": {"人數": len(rows), "每月實發總額": total, "本行帳戶": own_n, "他行帳戶": len(rows) - own_n}, "首次撥薪日": "2026-12-25"}
    cases.append({"module": "payroll", "customer": c["name"], "days_ago": 3, "minutes_ago": 60, "payload": payload, "internal": {"媒體檔": lines},
                  "nodes": [{"id": "onboard", "label": "員工開戶"}, {"id": "perm", "label": "企業網銀權限設定"}, {"id": "first", "label": "首次撥薪"}],
                  "done": 1, "referral": None, "files": files(("薪資轉帳約定書", ag), ("員工名冊", rof))})

    # 7. 築夢室內裝修（B008，營造業）企業貸款・中長期 660 萬，5 天前；已轉授信（對應流程 A 的 CR-009）
    cid, s = "B008", "07"
    reg = registration(cid, s, 8_000_000, "高雄市前鎮區中山二路 91 號", "經授商字第 1150215066 號")
    fs = financials(cid, s)
    v, vt = vat401(cid, s)
    eq = contract(s, "設備估價單", f"{s}_設備估價單.pdf",
                  [("客戶", clean(name(cid))), ("報價廠商", "鉅程工程機具股份有限公司"), ("報價日期", roc("2026-11-20")), ("有效期限", "報價日起 30 日")],
                  [["高空作業車", "剪式 12 公尺", "1 台", "2,380,000", "2,380,000"], ["數位雷射水平儀組", "含三腳架", "4 組", "98,000", "392,000"],
                   ["木工裁切機台", "滑台式 3.2 公尺", "2 台", "735,000", "1,470,000"], ["小型貨車", "3.5 噸，含車斗", "1 台", "2,358,000", "2,358,000"]],
                  ["交貨期：訂金入帳後 45 日。", "付款：訂金 30%，交貨驗收後付清餘款。", "保固：機台 1 年，車輛依原廠保固。"], 6_600_000)
    cases.append({"module": "sme-loan", "customer": name(cid), "days_ago": 5, "minutes_ago": 280,
                  "payload": sme_payload(cid, "SL-20261129-01", "SME-02", 6_600_000, 60, "購置營業用設備（高空作業車、裁切機台、貨車）",
                                         {"D02": doc(reg, "2026-11-29"), "D04": doc(fs, "2026-11-29"), "D05": doc(v, "2026-11-29")},
                                         (fin(cid, 2025)["revenue"], fin(cid, 2025)["revenue"] - 642_000, fin(cid, 2025)["revenue"] + 418_000), 2025),
                  "internal": {}, "nodes": sme_nodes("SME-02"), "done": 1, "referral": "CR-009",
                  "files": files(("公司登記資料", reg), ("財務報表（2024～2025 年）", fs), ("401 營業稅申報書（近 6 期）", v), ("設備估價單", eq))})

    # 8. 北辰物流（B005）企業貸款・週轉金 150 萬，7 天前；全部完成（撤件在現有程式沒有對應狀態，改成最接近的「已完成」）
    cid, s = "B005", "08"
    reg = registration(cid, s, 6_000_000, "新竹縣湖口鄉光復北路 66 號", "經授商字第 1150506203 號")
    fs = financials(cid, s)
    cases.append({"module": "sme-loan", "customer": name(cid), "days_ago": 7, "minutes_ago": 120,
                  "payload": sme_payload(cid, "SL-20261127-01", "SME-01", 1_500_000, 12, "支付車輛燃料與司機薪資等營運週轉",
                                         {"D02": doc(reg, "2026-11-27"), "D04": doc(fs, "2026-11-27")},
                                         (fin(cid, 2025)["revenue"], fin(cid, 2025)["revenue"] - 1_388_000, fin(cid, 2025)["revenue"] + 725_000), 2025),
                  "internal": {}, "nodes": sme_nodes("SME-01"), "done": 99, "referral": None,
                  "files": files(("公司登記資料", reg), ("財務報表（2024～2025 年）", fs))})

    for c in cases:
        c["done_by"] = RM
    out = {"note": "企業端收件示範案件（全部虛構；公司取自 data/seed 的企業戶 B001～B010，身分證字號與帳號為 FAKE- 或遮罩）。"
                   "由 scripts/make_intake_samples.py 產生；後端啟動時收件是空的就載入（backend/app/intake/seed.py）。",
           "cases": cases}
    (OUT / "cases.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    o = build()
    for p in sorted(FILES.iterdir()):
        print(f"{p.name}\t{p.stat().st_size / 1024:.0f} KB")
    print(f"共 {len(o['cases'])} 件")
