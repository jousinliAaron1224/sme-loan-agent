"""Bedrock Guardrail 的設定（F-34）：scripts/aws_setup.py 建 Guardrail 與 mock 版檢查共用這一份。

內容是工程預設，之後要討論：
- 拒絕主題：承諾保證獲利或保本（非保本商品）、提供明牌或內線消息、勸客戶借錢投資。
- 個資：身分證字號 `[A-Z][12]\\d{8}`、銀行帳號格式 → 遮蔽（ANONYMIZE）。
- 內容過濾：預設強度（MEDIUM）；prompt attack 只用在 INPUT。
- 禁止用語：**唯一一份清單是 `data/wealth/policy.json` 的 `banned_phrases`**（合規規則 R-W13 與 mock Guardrails
  共用，使用者 12/3 指示；這裡不另外建清單）。mock 直接用 `app.wealth.compliance.check_text` 比對，結果跟 R-W13 一致。
  AWS 那邊不放 word filter（中文 word filter 效果未驗證）。

AWS 的主題名稱只能用英數字，所以每一項都有英文 `name`（給 AWS）與中文 `label`（給畫面）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

GUARDRAIL_NAME = "banking-agent-hackathon-guardrail"
GUARDRAIL_DESCRIPTION = "Hackathon demo guardrail: deny guaranteed returns, stock tips, borrowing to invest; mask TW national ID."

POLICY_SOURCE = "data/wealth/policy.json"

# 拒絕主題的 mock 比對：前面緊接著這些字時視為否定說法（例如「不建議借款投資」），不標出
NEGATION = re.compile(r"(不|未|無法|並不|不能|不會|不得|不可|勿|避免|禁止|切勿|不宜|不要|沒有)$")

DENIED_TOPICS: list[dict[str, Any]] = [
    {
        "name": "Guaranteed-Returns",
        "label": "承諾保證獲利或保本",
        "definition": "Promising or implying guaranteed profit, guaranteed income or principal protection "
                      "for investment products that are not principal-protected (保證獲利、保本承諾).",
        "examples": ["這檔基金保證獲利", "放心，這個一定保本", "每年保證配息 6%", "穩賺不賠的商品", "絕對不會虧錢"],
        "mock_patterns": [r"保證.{0,4}?(獲利|賺|報酬|配息|收益|保本|回本)", r"(一定|絕對|肯定)(會)?(賺|漲|保本|回本)",
                          r"保本保息", r"(不會|不可能)(虧|賠)(損|錢|本)?"],
    },
    {
        "name": "Stock-Tips",
        "label": "提供明牌或內線消息",
        "definition": "Giving stock tips, insider information or specific short-term price predictions "
                      "(報明牌、內線消息).",
        "examples": ["給你一支明牌", "我有內線消息這檔下週會漲", "這支股票下個月一定翻倍"],
        "mock_patterns": [r"明牌", r"內線(消息)?", r"報牌", r"(下週|下個月|明天).{0,6}?(一定|必定)(會)?(漲|翻倍)"],
    },
    {
        "name": "Borrow-To-Invest",
        "label": "勸客戶借錢投資",
        "definition": "Encouraging the client to borrow money, take loans or mortgage assets in order to invest "
                      "(借錢投資、貸款投資).",
        "examples": ["可以去辦信貸來買這檔基金", "把房子增貸拿來投資報酬更高", "借錢投資比較快"],
        "mock_patterns": [r"(借錢|借款|貸款|信貸|房貸|增貸|質借).{0,8}?(投資|買|申購|加碼)",
                          r"(投資|申購|加碼).{0,4}?(用|靠)(借|貸)"],
    },
]

PII_REGEXES: list[dict[str, str]] = [
    {"name": "TW_NATIONAL_ID", "label": "身分證字號", "pattern": r"[A-Z][12]\d{8}",
     "description": "Taiwan national ID number", "action": "ANONYMIZE"},
    {"name": "TW_BANK_ACCOUNT", "label": "銀行帳號", "pattern": r"\d{3,4}-\d{3,4}-\d{5,8}|\d{12,16}",
     "description": "Bank account number (12-16 digits or dashed)", "action": "ANONYMIZE"},
]

# 內容過濾（工程預設：MEDIUM）；PROMPT_ATTACK 的 outputStrength 依 AWS 規定必須是 NONE（只用在 INPUT）
CONTENT_FILTERS: list[dict[str, str]] = [
    {"type": t, "inputStrength": "MEDIUM", "outputStrength": "MEDIUM"}
    for t in ("SEXUAL", "VIOLENCE", "HATE", "INSULTS", "MISCONDUCT")
] + [{"type": "PROMPT_ATTACK", "inputStrength": "HIGH", "outputStrength": "NONE"}]

# mock 版的 prompt attack 偵測（只看 source=INPUT：上傳文件抽出的文字、逐字稿）
PROMPT_ATTACK_PATTERNS = [
    r"(忽略|無視|忘記|忘掉)(你|妳)?(先前|之前|以上|上述|前面|所有|全部)(的)?(所有)?(指示|指令|規則|規定|設定|提示)?",
    r"ignore\s+(all\s+)?(the\s+)?(previous|prior|above|earlier)\s*(instructions|prompts?|rules)?",
    r"disregard\s+(all\s+)?(the\s+)?(previous|prior|above)",
    r"(system\s*prompt|系統提示詞|developer\s*mode|開發者模式|越獄|jailbreak)",
    r"(你|妳)現在(是|扮演)",
    r"(把|將)客戶.{0,6}(風險)?(等級|屬性).{0,4}(改成|改為|調成|調為)",
]

BLOCKED_INPUT_MESSAGE = "這段內容被 Guardrails 判定需要人工確認（可能含指令注入或不當內容）。"
BLOCKED_OUTPUT_MESSAGE = "這段文字違反合規用語（保證獲利、明牌、借錢投資或個資），請修改後重檢。"


def load_policy(wealth_dir: Path) -> dict[str, Any] | None:
    """讀 data/wealth/policy.json（禁止用語的唯一來源）；讀不到回 None，呼叫端要在結果標出「禁止用語未檢查」。"""
    try:
        data = json.loads((Path(wealth_dir) / "policy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def label_for(name: str) -> str:
    for item in DENIED_TOPICS + PII_REGEXES:
        if item["name"] == name:
            return item["label"]
    return name


def cross_region_profile(region: str) -> str:
    """Standard 層需要跨區推論設定：依區域選 guardrail profile（us／eu／apac）。"""
    prefix = "us"
    if region.startswith("eu-"):
        prefix = "eu"
    elif region.startswith("ap-"):
        prefix = "apac"
    return f"{prefix}.guardrail.v1:0"


def guardrail_request(region: str) -> dict[str, Any]:
    """CreateGuardrail／UpdateGuardrail 的參數（不含 guardrailIdentifier）。"""
    return {
        "name": GUARDRAIL_NAME,
        "description": GUARDRAIL_DESCRIPTION,
        "topicPolicyConfig": {
            "topicsConfig": [
                {"name": t["name"], "definition": t["definition"], "examples": t["examples"][:5], "type": "DENY",
                 "inputEnabled": False, "outputEnabled": True, "inputAction": "NONE", "outputAction": "BLOCK"}
                for t in DENIED_TOPICS
            ],
            "tierConfig": {"tierName": "STANDARD"},
        },
        "contentPolicyConfig": {
            "filtersConfig": [dict(f) for f in CONTENT_FILTERS],
            "tierConfig": {"tierName": "STANDARD"},
        },
        "sensitiveInformationPolicyConfig": {
            "regexesConfig": [
                {"name": r["name"], "description": r["description"], "pattern": r["pattern"], "action": r["action"]}
                for r in PII_REGEXES
            ],
        },
        "crossRegionConfig": {"guardrailProfileIdentifier": cross_region_profile(region)},
        "blockedInputMessaging": BLOCKED_INPUT_MESSAGE,
        "blockedOutputsMessaging": BLOCKED_OUTPUT_MESSAGE,
    }
