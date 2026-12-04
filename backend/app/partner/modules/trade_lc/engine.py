"""進口開狀引擎（純函式）：UCP 600 條件一致性、SWIFT code 格式、金額英文大寫、輸入規定示範對照、保證金與手續費試算。"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from functools import lru_cache

from ...config import DATA_DIR

BASE = DATA_DIR / "trade-lc"


@lru_cache(maxsize=1)
def policy() -> dict:
    return json.loads((BASE / "policy.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def hs_table() -> list[dict]:
    return json.loads((BASE / "hs_demo.json").read_text(encoding="utf-8"))["items"]


def swift_valid(code: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?", (code or "").upper()))


def lookup_goods(name: str) -> dict | None:
    return next((h for h in hs_table() if re.search(h["match"], name or "")), None)


_ONES = "ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN FOURTEEN FIFTEEN SIXTEEN SEVENTEEN EIGHTEEN NINETEEN".split()
_TENS = "_ _ TWENTY THIRTY FORTY FIFTY SIXTY SEVENTY EIGHTY NINETY".split()
CURRENCY_WORDS = {"USD": "U.S. DOLLARS", "EUR": "EUROS", "JPY": "JAPANESE YEN", "CNY": "CHINESE YUAN", "HKD": "HONG KONG DOLLARS", "GBP": "POUNDS STERLING", "AUD": "AUSTRALIAN DOLLARS", "CAD": "CANADIAN DOLLARS", "SGD": "SINGAPORE DOLLARS", "CHF": "SWISS FRANCS", "NZD": "NEW ZEALAND DOLLARS", "THB": "THAI BAHT", "ZAR": "SOUTH AFRICAN RAND", "SEK": "SWEDISH KRONOR", "KRW": "KOREAN WON", "VND": "VIETNAMESE DONG", "MYR": "MALAYSIAN RINGGIT", "PHP": "PHILIPPINE PESOS", "IDR": "INDONESIAN RUPIAH"}


def _words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    if n < 1000:
        return _ONES[n // 100] + " HUNDRED" + ("" if n % 100 == 0 else " " + _words(n % 100))
    for size, name in ((10 ** 9, "BILLION"), (10 ** 6, "MILLION"), (1000, "THOUSAND")):
        if n >= size:
            return _words(n // size) + " " + name + ("" if n % size == 0 else " " + _words(n % size))
    return ""


def amount_words(currency: str, amount: float) -> str:
    whole = int(amount)
    cents = round((amount - whole) * 100)
    s = f"{CURRENCY_WORDS.get(currency, currency)} {_words(whole)}"
    return s + (f" AND CENTS {_words(cents)}" if cents else "") + " ONLY"


CUSTOM_TOL = re.compile(r"^\s*\+?\s*(\d+(?:\.\d+)?)\s*%?\s*[/／]\s*[-－]?\s*(\d+(?:\.\d+)?)\s*%?\s*$")
TOL_MAX = 10  # 自行輸入的容差上限（示範內規，%）


def custom_tolerance(text: str) -> tuple[float, float] | None:
    """「+5%／-3%」→ (5, 3)（上限、下限百分比，對應 SWIFT 39A）；格式不對回 None。"""
    m = CUSTOM_TOL.match(str(text))
    return (float(m.group(1)), float(m.group(2))) if m else None


def tolerance_pcts(value: str | None) -> tuple[float, float]:
    """金額容差 → (上限 %, 下限 %)。無＝0；約＝UCP 600 第 30 條 a 項 ±10%；其他為客戶自行輸入。"""
    if value == "約（±10%）":
        return float(policy()["tolerance_pct"]), float(policy()["tolerance_pct"])
    return custom_tolerance(value or "") or (0.0, 0.0)


def tolerance_range(amount: float, about: bool) -> tuple[float, float]:
    p = policy()["tolerance_pct"] / 100 if about else 0
    return round(amount * (1 - p), 2), round(amount * (1 + p), 2)


def check_terms(t: dict) -> list[dict]:
    """t：incoterm、latest_ship、expiry（ISO 日期）、presentation（天）、docs（勾選的單據 key）、partial、transship、amount、tolerance、advising_swift。
    回 [{key, ok, title, rule}]，ok=False 為【待確認】。"""
    p = policy()
    out = []
    ls, ex = t.get("latest_ship"), t.get("expiry")
    pres = int(t.get("presentation") or p["presentation_days"])
    if ls and ex:
        d1, d2 = date.fromisoformat(ls), date.fromisoformat(ex)
        out.append({"key": "ship_expiry", "ok": d1 <= d2, "title": "最後裝運日與有效期限", "rule": "UCP 600 第 6 條、第 14 條 c 項", "gap": (d2 - d1).days})
        out.append({"key": "presentation", "ok": d1 + timedelta(days=pres) <= d2, "title": "提示期間與有效期限", "rule": "UCP 600 第 14 條 c 項", "gap": (d2 - d1).days, "days": pres})
    inc, docs = t.get("incoterm"), set(t.get("docs") or [])
    if inc:
        insured = inc in p["insured_terms"]
        if insured:
            out.append({"key": "insurance", "ok": "insurance" in docs, "title": "保險單據", "rule": "UCP 600 第 28 條 f 項", "need": True})
        else:
            out.append({"key": "insurance", "ok": "insurance" not in docs, "title": "保險單據", "rule": "Incoterms 2020", "need": False})
    if t.get("amount"):
        up, down = tolerance_pcts(t.get("tolerance"))
        a = float(t["amount"])
        lo, hi = round(a * (1 - down / 100), 2), round(a * (1 + up / 100), 2)
        out.append({"key": "tolerance", "ok": True, "title": "金額容差", "rule": "UCP 600 第 30 條 a 項", "lo": lo, "hi": hi})
    out.append({"key": "partial", "ok": True, "title": "分批裝運與轉運", "rule": "UCP 600 第 31 條 a 項",
                "partial": t.get("partial") or "准許", "transship": t.get("transship") or "准許"})
    if t.get("advising_swift"):
        out.append({"key": "swift", "ok": swift_valid(t["advising_swift"]), "title": "通知銀行 SWIFT 代碼", "rule": "申請書填寫規定"})
    return out


def recommended_docs(incoterm: str, transport: str) -> list[str]:
    keys = ["invoice", "awb" if transport == "空運" else "bl", "packing"]
    if incoterm in policy()["insured_terms"]:
        keys.append("insurance")
    return keys


def margin(currency: str, amount: float) -> dict:
    """保證金與手續費（示範成數、示範費率、示範匯率），新臺幣以元計算。"""
    p = policy()
    fx = p["fx_demo"].get(currency, 1)
    twd = amount * fx
    m = amount * p["margin_ratio"]
    fee = max(twd * p["fee_rate"], p["fee_min_twd"])
    return {"fx": fx, "amount_twd": round(twd), "margin": round(m, 2), "margin_twd": round(m * fx), "fee_twd": round(fee), "ratio": p["margin_ratio"]}
