"""文字處理：正規化、斷詞（中文二字詞＋英數詞）、代碼抽取。

代碼的做法參考 ballast backend/app/pipeline/normalize.py 與 entities.py：
NFKC（全形轉半形）、轉大寫、去掉空白與各種連字號後比對；代碼＝英數混合、正規化後長度 ≥ 4。
"""
from __future__ import annotations

import re
import unicodedata

_DROP = re.compile(r"[\s\-‐‑‒–—―−_]+")
_CODE_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]+(?:[-./][A-Za-z0-9]+)*")
_CODE_MIN_LEN = 4
_CJK_RUN = re.compile(r"[㐀-䶿一-鿿豈-﫿]+")
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")

# 問句裡常見的虛字：含這些字的二字詞多半是跨詞的雜訊（例如「貸要」「麼文」），查詢時丟掉（工程預設）
FUNCTION_CHARS = frozenset("的嗎呢吧什麼怎誰哪你我他們是要可以會能去叫多少幾了在有")

# 問句裡常見、但對找文件沒有幫助的二字詞（工程預設，可依黃金集調整）
STOP_BIGRAMS = frozenset({
    "請問", "多少", "什麼", "怎麼", "如何", "可以", "是否", "需要", "要多", "少錢",
    "我的", "我要", "你們", "們有", "有沒", "沒有", "是多", "幾年", "一下",
    "現在", "目前", "要準", "準備", "哪些", "知道", "想要", "幫我", "請幫",
    # 銀行自己的名字：每份文件都有「示範銀行」，問句提到它對找文件沒有幫助，反而讓找不到的問題
    # （例如「示範銀行有賣比特幣嗎」）覆蓋率變成 100%
    "示範", "範銀", "銀行",
})


def normalize(text: str) -> str:
    """NFKC（全形英數與標點轉半形）＋英文轉小寫。"""
    return unicodedata.normalize("NFKC", text).lower()


def normalize_code(text: str) -> str:
    return _DROP.sub("", unicodedata.normalize("NFKC", text).upper())


def tokenize(text: str, drop_stop: bool = False) -> list[str]:
    """中文連續字串切成相鄰二字詞（單字的字串保留單字）；英數切成詞。

    drop_stop=True（查詢時用）：丟掉 STOP_BIGRAMS 與含 FUNCTION_CHARS 的二字詞。建索引時不丟。
    """
    norm = normalize(text)
    tokens: list[str] = []
    for run in _CJK_RUN.findall(norm):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    tokens.extend(_WORD.findall(norm))
    if drop_stop:
        kept = [t for t in tokens if t not in STOP_BIGRAMS
                and not (len(t) == 2 and (t[0] in FUNCTION_CHARS or t[1] in FUNCTION_CHARS))]
        tokens = kept or tokens  # 全部被丟掉時保留原本的詞，避免空查詢
    return tokens


def _is_code(token: str) -> bool:
    norm = normalize_code(token)
    return len(norm) >= _CODE_MIN_LEN and any(c.isdigit() for c in norm) and any(c.isalpha() for c in norm)


def extract_codes(text: str) -> list[str]:
    """抽出表單編號、產品代碼等（正規化後、去重、依出現順序）。例：DM-LN-101 → DMLN101。"""
    seen: dict[str, None] = {}
    for m in _CODE_TOKEN.finditer(unicodedata.normalize("NFKC", text)):
        token = m.group().strip(".-/")
        if _is_code(token):
            seen.setdefault(normalize_code(token), None)
    return list(seen)
