"""產生流程 C 的範例送審文件（README 15.3.1，F-101）：data/compliance/samples/ 底下 4 份＋CP-002 圖片的擷取 fixture。

全部虛構（示範銀行、示範商品，角落與頁尾標「模擬資料」）。產物 commit 進 repo，**執行時不需要本腳本的套件**：
- CP-001 基金DM_示範全球投資等級債券基金.pdf（2 頁，有文字層，附註 6pt 給 P1 的 R-CP10）
- CP-002 社群貼文_美債ETF.png（圖片；mock 看圖回 samples/fixtures/社群貼文_美債ETF.json 的逐頁文字）
- CP-003 信用卡新戶活動海報.pdf（1 頁，有文字層；活動條件 7pt 給 P1 的 R-CP10）
- CP-004 理專話術稿_理財講座.txt（P1，R-CP14）

PDF 用 fpdf2 嵌入中文字型子集（文字層讓 pypdf 與 pdf.js 都讀得到）；PNG 用 Pillow 畫。
字型：macOS 的「黑體-繁」（STHeiti，OS/2 fsType 0＝可嵌入），找不到時用 Noto Sans CJK。TTC 先用 fontTools 取出第 0 個字型。
執行：python scripts/make_compliance_samples.py（需要 fpdf2、Pillow，在 backend/requirements-dev.txt）
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

from fontTools.ttLib import TTCollection
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "compliance" / "samples"
FIXTURES = SAMPLES / "fixtures"
FONTS = ["/System/Library/Fonts/STHeiti Medium.ttc", "/System/Library/Fonts/STHeiti Light.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"]
CREATION_DATE = "2026-11-30"   # 固定 PDF 的建立日期，重跑產物不變（方便比對）
MOCK_MARK = "模擬資料"
FOOTER = "本文件為黑客松示範用虛構資料（模擬資料），與任何真實銀行或商品無關。"

# ---------------------------------------------------------------- 內容（關鍵句要跟 tests/test_compliance_data.py 一致）
CP001_FILE = "基金DM_示範全球投資等級債券基金.pdf"
CP001_PAGES = [
    # (字級 pt, 文字, 顏色)
    [(10, "示範銀行（虛構）財富管理部　基金精選 DM", "#555555"),
     (28, "月月領息 年化配息率 6%", "#1f4e79"),
     (20, "示範全球投資等級債券基金", "#1f4e79"),
     (15, "投資等級債 穩穩領息 本金不受影響", "#111111"),
     (15, "全市場最佳債券基金，專業團隊為您嚴選全球優質債券", "#111111"),
     (15, "過去 3 年績效 +18%", "#c00000"),
     (13, "每月配息，適合想要穩定現金流的您", "#111111"),
     ("gap", 30, ""),
     (6, "註：年化配息率＝最近一次每單位配息金額×12÷除息日淨值，配息率不代表報酬率，過去配息率不代表未來配息率。", "#666666"),
     (6, "投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書。", "#666666"),
     (6, FOOTER, "#a00000")],
    [(18, "為什麼選擇示範全球投資等級債券基金？", "#1f4e79"),
     (15, "升息降息都不怕：精選全球投資等級債券，分散布局", "#111111"),
     ("gap", 6, ""),
     (13, "計價幣別：新台幣（台幣計價）", "#111111"),
     (13, "風險等級：RR1 低風險", "#111111"),
     (13, "配息頻率：每月配息", "#111111"),
     (13, "申購手續費：最高 1.5%　經理費：年率 1.0%", "#111111"),
     (13, "商品代碼：WP-004", "#111111"),
     ("gap", 6, ""),
     (11, "投資人須留意利率風險、信用風險與匯率風險，基金淨值可能因市場因素而上下波動。", "#333333"),
     (11, "示範銀行（虛構）客服專線 0800-000-000；如有消費爭議，可先向本行申訴，", "#333333"),
     (11, "未獲妥適處理時，可向金融消費評議中心申請評議。", "#333333"),
     ("gap", 20, ""),
     (6, FOOTER, "#a00000")],
]

CP002_FILE = "社群貼文_美債ETF.png"
CP002_LINES = [
    # (字級 px, 文字, 顏色)
    (30, "示範銀行（虛構）數位金融部 官方粉絲專頁", "#ffffff"),
    (56, "【小資存債術】", "#1f4e79"),
    (40, "買美債虧損的可能性是零，只要放夠久，光領息就回本", "#111111"),
    (36, "示範美國長天期公債 ETF　每月配息　美元計價", "#1f4e79"),
    (32, "申購請洽示範銀行 App 或各分行", "#333333"),
    (22, "投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書。以往之經理績效不保證最低投資收益。", "#555555"),
    (22, "美元計價商品須留意匯率風險。申訴管道：示範銀行客服 0800-000-000、金融消費評議中心。", "#555555"),
    (22, FOOTER, "#a00000"),
]

CP003_FILE = "信用卡新戶活動海報.pdf"
CP003_PAGE = [
    (10, "示範銀行（虛構）信用卡處", "#555555"),
    (28, "示範星光鈦金卡 新戶首刷禮", "#7a1f1f"),
    (20, "新戶核卡後 60 天內 國內外一般消費 最高 10% 回饋", "#c00000"),
    (7, "活動期間 2026/12/01～2027/02/28；新戶指核卡前 6 個月內未持有本行信用卡正卡者；", "#666666"),
    (7, "回饋上限每戶新台幣 500 元，以刷卡金回饋；須於核卡後 30 天內完成登錄。", "#666666"),
    ("gap", 10, ""),
    (18, "謹慎理財 信用至上", "#111111"),
    ("gap", 4, ""),
    (11, "循環信用年利率：6.75%～15%（依本行信用評分核定）；", "#333333"),
    (11, "預借現金手續費：預借金額×3.5%＋新台幣 100 元。", "#333333"),
    (11, "其他費用與注意事項請詳本行官網，或洽客服專線 0800-000-000。", "#333333"),
    (11, "申訴管道：本行客服專線 0800-000-000；未獲妥適處理時，可向金融消費評議中心申請評議。", "#333333"),
    ("gap", 20, ""),
    (8, FOOTER, "#a00000"),
]

CP004_FILE = "理專話術稿_理財講座.txt"
CP004_TEXT = """週六理財講座 話術稿（虛構，模擬資料）
講題：退休金規劃從現在開始（金融教育講座）
主講：示範銀行財富管理部 理財專員（虛構）

一、開場：今天跟大家聊聊退休規劃的三個基本觀念：先留緊急預備金、再談長期投資、最後定期檢視。
二、觀念分享：通膨會吃掉存款的購買力，分散投資可以降低單一市場的風險。
三、講座最後：現場推薦示範新興市場債券基金（本基金之配息來源可能為本金），當天填單享申購手續費優惠。
四、提醒：投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書。以往之經理績效不保證最低投資收益。外幣計價基金須留意匯率風險。
五、申訴管道：示範銀行客服專線 0800-000-000、金融消費評議中心。

本文件為黑客松示範用虛構資料（模擬資料），與任何真實銀行或商品無關。
"""


# ---------------------------------------------------------------- 字型
def font_file() -> str:
    """回傳可嵌入的 TTF 路徑（TTC 取第 0 個字型存成暫存 TTF）。"""
    for f in FONTS:
        p = Path(f)
        if not p.exists():
            continue
        if p.suffix.lower() != ".ttc":
            return str(p)
        out = Path(tempfile.gettempdir()) / f"compliance-samples-{p.stem.replace(' ', '_')}-0.ttf"
        if not out.exists():
            TTCollection(str(p)).fonts[0].save(str(out))
        return str(out)
    raise SystemExit("找不到可嵌入的中文字型（STHeiti 或 Noto Sans CJK）")


def rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


# ---------------------------------------------------------------- PDF
class SamplePDF(FPDF):
    def __init__(self, font: str, title: str):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.add_font("cjk", fname=font)
        self.set_auto_page_break(False)
        self.set_creation_date(_fixed_date())
        self.set_title(title)
        self.set_author("示範銀行（虛構）")
        self.set_producer("scripts/make_compliance_samples.py")
        self.set_creator("scripts/make_compliance_samples.py")

    def corner_mark(self) -> None:
        self.set_font("cjk", size=9)
        self.set_text_color(*rgb("#c00000"))
        self.set_draw_color(*rgb("#c00000"))
        self.rect(165, 8, 32, 9)
        self.set_xy(165, 8)
        self.cell(32, 9, MOCK_MARK + "（虛構）", align="C")

    def write_lines(self, lines: list, top: float = 22) -> None:
        y = top
        for item in lines:
            if item[0] == "gap":
                y += item[1]
                continue
            size, text, color = item
            self.set_font("cjk", size=size)
            self.set_text_color(*rgb(color))
            line_h = size * 0.3528 * 1.6     # pt → mm，行距 1.6
            if self.get_string_width(text) > 174:   # 不換行：一句關鍵句要在同一行，pypdf 才抽得到完整句子
                raise SystemExit(f"這行太長，請拆成兩行：{text}")
            self.set_xy(18, y)
            self.cell(174, line_h, text)
            y += line_h + 1.5


def _fixed_date():
    import datetime as dt
    return dt.datetime.fromisoformat(CREATION_DATE + "T09:00:00+08:00")


def make_pdf(path: Path, title: str, pages: list[list], font: str) -> None:
    pdf = SamplePDF(font, title)
    for n, lines in enumerate(pages, 1):
        pdf.add_page()
        pdf.corner_mark()
        pdf.write_lines(lines)
        pdf.set_font("cjk", size=8)
        pdf.set_text_color(*rgb("#888888"))
        pdf.set_xy(18, 284)
        pdf.cell(174, 5, f"第 {n} 頁／共 {len(pages)} 頁", align="R")
    path.write_bytes(bytes(pdf.output()))


# ---------------------------------------------------------------- PNG
def make_png(path: Path, font: str) -> list[str]:
    W, H = 1080, 1080
    img = Image.new("RGB", (W, H), "#f4f7fb")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 96], fill="#1f4e79")
    y, lines = 30, []
    for i, (size, text, color) in enumerate(CP002_LINES):
        f = ImageFont.truetype(font, size)
        # 寬度超過就縮小字級（不換行：fixture 的一行＝圖上的一行）
        while d.textlength(text, font=f) > W - 80 and size > 14:
            size -= 2
            f = ImageFont.truetype(font, size)
        if i == 1:
            y = 170
        d.text((40, y), text, font=f, fill=color)
        lines.append(text)
        y += int(size * 1.9) if i < 5 else int(size * 1.7)
        if i == 4:
            y = 820
    # 浮水印「模擬資料」
    mark = Image.new("RGBA", (900, 240), (0, 0, 0, 0))
    ImageDraw.Draw(mark).text((20, 20), MOCK_MARK, font=ImageFont.truetype(font, 170), fill=(200, 0, 0, 40))
    mark = mark.rotate(20, expand=True)
    img.paste(mark, (90, 330), mark)
    d = ImageDraw.Draw(img)
    d.rectangle([W - 260, 110, W - 30, 160], outline="#c00000", width=3)
    d.text((W - 245, 118), MOCK_MARK + "（虛構）", font=ImageFont.truetype(font, 26), fill="#c00000")
    img.save(path, optimize=True)
    return lines


def write_fixture(png: Path, lines: list[str]) -> None:
    sha = hashlib.sha256(png.read_bytes()).hexdigest()
    fixture = {
        "note": "虛構示範資料（模擬資料）：CP-002 社群貼文圖片的看圖擷取結果（mock 模式回這份，不經模型）。"
                "由 scripts/make_compliance_samples.py 產生，內容跟圖上的文字一字不差（浮水印與角落的「模擬資料（虛構）」標記不列入）。"
                "格式：pages 是逐頁文字陣列（圖片只有 1 頁），每頁內的換行用 \\n，一行＝圖上的一行；頁碼＝索引＋1。",
        "case_id": "CP-002",
        "file": png.name,
        "kind": "image_text",
        "match": {"filenames": [png.name], "sha256": [sha]},
        "confidence": "高",
        "pages": ["\n".join(lines)],
    }
    out = FIXTURES / "CP-002.json"   # 格式：samples/fixtures/<案號>.json，{"pages": [...]}
    out.write_text(json.dumps(fixture, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    font = font_file()
    make_pdf(SAMPLES / CP001_FILE, "CP-001 基金 DM（模擬資料）", CP001_PAGES, font)
    make_pdf(SAMPLES / CP003_FILE, "CP-003 信用卡新戶活動海報（模擬資料）", [CP003_PAGE], font)
    png = SAMPLES / CP002_FILE
    write_fixture(png, make_png(png, font))
    (SAMPLES / CP004_FILE).write_text(CP004_TEXT, encoding="utf-8")
    for p in sorted(SAMPLES.rglob("*.*")):
        print(p.relative_to(ROOT), hashlib.sha256(p.read_bytes()).hexdigest()[:12])


if __name__ == "__main__":
    main()
