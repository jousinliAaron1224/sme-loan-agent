"""產生 demo 文件（README 12.5）：F-31 示範用的他行基金對帳單圖片 data/demo/statement_wang.png。

全部虛構（示範證券、示範商品、浮水印「模擬資料」），持有部位跟王建民（虛構，W001）的設定一致：
一半壓在 RR5 示範單一國家新興股票基金。mock 模式依檔名或 sha256 對到 data/demo/fixtures/statement_wang.json。
第 2 筆的市值故意弄糊，示範「低信心欄位標黃、理專補值」。
執行：python scripts/make_demo_docs.py（需要 Pillow，在 backend/requirements-dev.txt）
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "demo" / "statement_wang.png"
FIXTURE = ROOT / "data" / "demo" / "fixtures" / "statement_wang.json"
FONTS = ["/System/Library/Fonts/Hiragino Sans GB.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]

ROWS = [("示範單一國家新興股票基金", "WP-019", "152,380.9", "4,000,000", "TWD"),
        ("示範全球投資等級債券基金", "WP-004", "98,522.2", "1,2■■,■■0", "TWD"),
        ("示範台幣貨幣市場基金", "WP-001", "45,248.9", "500,000", "TWD"),
        ("美元活期存款", "—", "—", "3,200", "USD")]
BLUR_ROW = 2  # 第幾列（表頭後第 2 列）的市值弄糊


def font(size: int) -> ImageFont.FreeTypeFont:
    for f in FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    raise SystemExit("找不到中文字型")


def main() -> None:
    img = Image.new("RGB", (1200, 760), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1200, 90], fill="#1f4e79")
    d.text((40, 22), "示範證券（虛構） 客戶月對帳單", font=font(36), fill="white")
    d.text((40, 120), "對帳日期：2026-11-30　（參考市值已換算新台幣，美元存款除外）", font=font(24), fill="#333")
    d.text((40, 156), "戶名：王＊民（虛構）　帳號：9999-****-0001（虛構）", font=font(24), fill="#333")
    heads, xs = ["商品名稱", "代碼", "單位數", "參考市值", "幣別"], [40, 520, 680, 860, 1060]
    y = 220
    d.rectangle([30, y - 8, 1170, y + 40], fill="#e8eef5")
    for x, h in zip(xs, heads):
        d.text((x, y), h, font=font(24), fill="#1f4e79")
    for row in ROWS:
        y += 64
        for x, v in zip(xs, row):
            d.text((x, y), v, font=font(24), fill="#111")
        d.line([30, y + 46, 1170, y + 46], fill="#ddd", width=1)
    # 第 2 筆市值弄糊（示範看不清楚 → null、低信心）
    box = (850, 220 + 64 * BLUR_ROW - 6, 1050, 220 + 64 * BLUR_ROW + 40)
    img.paste(img.crop(box).filter(ImageFilter.GaussianBlur(5)), box[:2])
    # 浮水印「模擬資料」
    mark = Image.new("RGBA", (900, 220), (0, 0, 0, 0))
    ImageDraw.Draw(mark).text((20, 20), "模擬資料", font=font(150), fill=(200, 0, 0, 45))
    mark = mark.rotate(18, expand=True)
    img.paste(mark, (170, 170), mark)
    d = ImageDraw.Draw(img)
    d.text((40, 640), "本對帳單為虛構示範資料（模擬資料），僅供黑客松展示，非真實文件。", font=font(20), fill="#a00")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT, optimize=True)
    sha = hashlib.sha256(OUT.read_bytes()).hexdigest()
    if FIXTURE.exists():
        fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
        fx["match"]["sha256"] = [sha]
        FIXTURE.write_text(json.dumps(fx, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(OUT, sha)


if __name__ == "__main__":
    main()
