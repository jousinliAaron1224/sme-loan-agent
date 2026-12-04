"""交接 #4：薪轉媒體檔解析（示範格式，定義在 data/partner/payroll/media_format.json）。"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from ..partner.config import DATA_DIR

NUMERIC = {"tax_id", "account", "date", "seq", "bank", "branch", "amount", "count", "total"}


@lru_cache(maxsize=1)
def spec() -> dict:
    return json.loads((DATA_DIR / "payroll" / "media_format.json").read_text(encoding="utf-8"))


def _split(b: bytes, fields: list, enc: str) -> dict:
    out, i = {}, 0
    for name, n in fields:
        out[name] = b[i:i + n].decode(enc, "replace").strip()
        i += n
    return out


def parse(lines: list[str]) -> dict:
    """回 {count, total, error_count, errors:[{line, text}], trailer_ok, header}。金額單位：元。"""
    f = spec()
    enc, L = f["encoding"], f["length"]
    errors, details, header, trailer = [], [], None, None
    for no, text in enumerate(lines, 1):
        b = text.encode(enc, "replace")
        kind = text[:1]
        if len(b) != L:
            errors.append({"line": no, "text": f"長度 {len(b)} 位元組，應為 {L}"})
            if kind == "D":
                details.append(None)
            continue
        if kind == "H":
            header = _split(b, f["header"], enc)
        elif kind == "T":
            trailer = _split(b, f["trailer"], enc)
        elif kind == "D":
            d = _split(b, f["detail"], enc)
            bad = [k for k in d if k in NUMERIC and not re.fullmatch(r"\d+", d[k])]
            if bad or (not bad and int(d["amount"]) <= 0):
                errors.append({"line": no, "text": "欄位格式不符：" + "、".join(bad) if bad else "金額為 0"})
                details.append(None)
            else:
                details.append(d)
        else:
            errors.append({"line": no, "text": f"無法辨識的記錄別「{kind}」"})
    good = [d for d in details if d]
    total = sum(int(d["amount"]) for d in good)
    trailer_ok = bool(trailer) and trailer["count"].isdigit() and trailer["total"].isdigit() \
        and int(trailer["count"]) == len(details) and int(trailer["total"]) == total
    if trailer is None:
        errors.append({"line": len(lines), "text": "缺少尾錄"})
    elif not trailer_ok:
        errors.append({"line": len(lines), "text": "尾錄筆數或總金額與明細不符"})
    return {"count": len(details), "total": total, "error_count": sum(1 for d in details if d is None), "errors": errors,
            "trailer_ok": trailer_ok, "header": header}
