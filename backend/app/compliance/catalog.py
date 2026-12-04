"""R-CP01～R-CP15 的標題、預設嚴重度、預設依據，與規則結果（RuleResult）的組法（README 15.5）。

嚴重度與依據是**工程預設**；policy_compliance.json 可用 `rule_severity`、`rule_basis` 覆寫（key＝規則 ID）。
RuleResult（dict）＝ A／B 的規則格式＋page、quote，另外多三個欄位給複檢用：
    {"rule_id", "title", "severity", "message", "evidence", "basis", "page", "quote",
     "key"（同一條規則裡區分不同問題，例如 "WP-004:currency"）,
     "scope"（"span"＝問題就在 quote 那段；"document"＝整份文件缺東西，quote 只是標記位置）,
     "offset"（quote 在該頁原始文字的位置；找不到時 -1）}
純標準函式庫；不 import LLM 閘道或模型 SDK（T-HN-077）。
"""
from __future__ import annotations

BLOCK, WARN, INFO = "BLOCK", "WARN", "INFO"

# rule_id → (標題, 預設嚴重度, 預設依據 KB 文件 ID)
RULES: dict[str, tuple[str, str, list[str]]] = {
    "R-CP01": ("保本、保證獲利類用語", BLOCK, ["KB-REG-08", "KB-POL-06"]),
    "R-CP02": ("最高級、誇大用語沒有出處與資料日期", WARN, ["KB-REG-08", "KB-POL-06"]),
    "R-CP03": ("基金必要警語", BLOCK, ["KB-REG-10", "KB-POL-06"]),
    "R-CP04": ("配息來源、非投資等級債警語", BLOCK, ["KB-REG-10", "KB-POL-06"]),
    "R-CP05": ("歷史績效要有期間、來源、計算基準", WARN, ["KB-REG-08", "KB-REG-10"]),
    "R-CP06": ("報酬率、利率旁要有風險揭露", WARN, ["KB-REG-08"]),
    "R-CP07": ("利率寫年利率；配息率不代表報酬率", WARN, ["KB-REG-08", "KB-POL-06"]),
    "R-CP08": ("商品事實與貨架資料一致", BLOCK, ["KB-REG-08"]),
    "R-CP09": ("宣傳的商品要在貨架上", BLOCK, ["KB-REG-08"]),
    "R-CP10": ("附註字級", WARN, ["KB-REG-08", "KB-POL-06"]),
    "R-CP11": ("本行名義與申訴管道", WARN, ["KB-REG-08", "KB-POL-06"]),
    "R-CP12": ("信用卡警語與循環信用年利率", BLOCK, ["KB-POL-06"]),
    "R-CP13": ("外幣商品匯率風險", WARN, ["KB-POL-06"]),
    "R-CP14": ("金融教育不得推介個別商品", WARN, ["KB-REG-09"]),
    "R-CP15": ("疑似真實個資", WARN, ["KB-POL-06"]),
}


def make_result(rule_id: str, policy: dict | None, *, message: str, page: int, quote: str, offset: int = -1,
                key: str = "", scope: str = "span", evidence: dict | None = None,
                severity: str | None = None) -> dict:
    title, default_sev, default_basis = RULES[rule_id]
    policy = policy or {}
    sev = severity or (policy.get("rule_severity") or {}).get(rule_id) or default_sev
    basis = (policy.get("rule_basis") or {}).get(rule_id) or default_basis
    return {"rule_id": rule_id, "title": title, "severity": sev, "message": message,
            "evidence": evidence or {}, "basis": list(basis), "page": int(page), "quote": quote,
            "key": key or rule_id, "scope": scope, "offset": int(offset)}


SEVERITY_ORDER = {BLOCK: 0, WARN: 1, INFO: 2}


def sort_results(results: list[dict]) -> list[dict]:
    return sorted(results, key=lambda r: (SEVERITY_ORDER.get(r["severity"], 9), r["page"], r["offset"], r["rule_id"]))
