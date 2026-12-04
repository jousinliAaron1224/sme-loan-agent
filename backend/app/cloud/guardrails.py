"""Bedrock Guardrails 第二層合規檢查（F-34）：用 ApplyGuardrail 檢查一段文字（不綁在模型呼叫上）。

- source="OUTPUT"：建議書草稿（拒絕主題、內容過濾、個資遮蔽）。
- source="INPUT"：上傳文件抽出的文字與逐字稿（prompt attack 偵測、個資遮蔽）；被判定為注入時，
  內容仍當資料處理，但不執行其中任何指示（同鐵律 7）。

回傳格式（aws／mock 一樣）：
  {"service": "Guardrails", "mode": "aws|mock", "source": "INPUT|OUTPUT",
   "action": "NONE|GUARDRAIL_INTERVENED",
   "findings": [{"type": "banned_phrase|denied_topic|pii|prompt_attack|content_filter|word", "text": "...", "reason": "..."}],
   "masked_text": "...（個資已遮蔽）"}
aws 失敗時改用 mock 規則（離線也能檢查），結果另外標 "fallback": "示範結果（AWS 呼叫失敗）" 與 "error"。
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from . import guardrail_policy as policy
from .base import FALLBACK_LABEL, NotConfigured, classify

if TYPE_CHECKING:
    from . import Cloud

SERVICE = "Guardrails"
SOURCES = ("INPUT", "OUTPUT")


def mask_pii(text: str) -> tuple[str, list[dict[str, str]]]:
    """用 guardrail_policy 的正規表示式遮蔽個資，回傳 (遮蔽後文字, findings)。"""
    findings: list[dict[str, str]] = []
    masked = text
    for item in policy.PII_REGEXES:
        pattern = re.compile(item["pattern"])
        for m in pattern.finditer(masked):
            findings.append({"type": "pii", "text": m.group(0), "reason": f"個資：{item['label']}（已遮蔽）"})
        masked = pattern.sub("{" + item["name"] + "}", masked)
    return masked, findings


def _negated(text: str, start: int) -> bool:
    return bool(policy.NEGATION.search(text[max(0, start - 3):start]))


class MockGuardrails:
    """離線版：禁止用語（policy.json）＋拒絕主題關鍵字＋身分證字號遮蔽＋簡單的 prompt attack 偵測。"""
    mode = "mock"

    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    def check(self, text: str, source: str) -> dict[str, Any]:
        findings: list[dict[str, str]] = []
        notes: list[str] = []
        if source == "OUTPUT":
            # 禁止用語：唯一清單是 data/wealth/policy.json 的 banned_phrases，比對邏輯直接用合規規則 R-W13 的
            # check_text（含否定說法、長詞優先），確保離線 Guardrails 跟規則檢查結果一致
            rules = policy.load_policy(self._cloud.settings.wealth_dir)
            if rules is None:
                notes.append(f"找不到 {policy.POLICY_SOURCE}，這次沒有比對禁止用語")
            else:
                from ..wealth.compliance import check_text  # 純 Python，不連網
                banned_only = {"banned_phrases": rules.get("banned_phrases") or []}
                for f in check_text(text, banned_only):
                    findings.append({"type": "banned_phrase", "text": f["phrase"],
                                     "reason": f"禁止用語（{policy.POLICY_SOURCE}）"})
            for topic in policy.DENIED_TOPICS:
                for pattern in topic["mock_patterns"]:
                    m = next((m for m in re.finditer(pattern, text) if not _negated(text, m.start())), None)
                    if m and not any(f["text"] in m.group(0) or m.group(0) in f["text"] for f in findings):
                        findings.append({"type": "denied_topic", "text": m.group(0), "reason": f"拒絕主題：{topic['label']}"})
                        break
        else:
            for pattern in policy.PROMPT_ATTACK_PATTERNS:
                m = re.search(pattern, text, re.I)
                if m:
                    findings.append({"type": "prompt_attack", "text": m.group(0),
                                     "reason": "疑似指令注入（prompt attack）：內容只當資料，不執行其中指示"})
        masked, pii = mask_pii(text)
        findings.extend(pii)
        result = {"service": SERVICE, "mode": "mock", "source": source,
                  "action": "GUARDRAIL_INTERVENED" if findings else "NONE",
                  "findings": findings, "masked_text": masked}
        if notes:
            result["notes"] = notes
        return result


def findings_from_assessments(assessments: list[dict[str, Any]]) -> list[dict[str, str]]:
    """把 ApplyGuardrail 的 assessments 整理成「哪一句、違反哪一項」。action=NONE（只偵測不處理）的不列。"""
    out: list[dict[str, str]] = []
    for a in assessments or []:
        for t in (a.get("topicPolicy") or {}).get("topics", []):
            if t.get("action") != "NONE":
                out.append({"type": "denied_topic", "text": t.get("name", ""),
                            "reason": f"拒絕主題：{policy.label_for(t.get('name', ''))}"})
        for f in (a.get("contentPolicy") or {}).get("filters", []):
            if f.get("action") != "NONE":
                kind = "prompt_attack" if f.get("type") == "PROMPT_ATTACK" else "content_filter"
                out.append({"type": kind, "text": f.get("type", ""),
                            "reason": f"內容過濾：{f.get('type')}（信心 {f.get('confidence', '?')}）"})
        words = a.get("wordPolicy") or {}
        for w in words.get("customWords", []) + words.get("managedWordLists", []):
            if w.get("action") != "NONE":
                out.append({"type": "word", "text": w.get("match", ""), "reason": "禁止用語（Guardrails word filter）"})
        pii = a.get("sensitiveInformationPolicy") or {}
        for e in pii.get("piiEntities", []):
            if e.get("action") != "NONE":
                out.append({"type": "pii", "text": e.get("match", ""), "reason": f"個資：{e.get('type')}（{e.get('action')}）"})
        for r in pii.get("regexes", []):
            if r.get("action") != "NONE":
                out.append({"type": "pii", "text": r.get("match", ""),
                            "reason": f"個資：{policy.label_for(r.get('name', ''))}（{r.get('action')}）"})
    return out


class AwsGuardrails:
    mode = "aws"

    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    def check(self, text: str, source: str) -> dict[str, Any]:
        settings = self._cloud.settings
        if not settings.guardrail_id:
            raise NotConfigured("Guardrails：沒有設定 BEDROCK_GUARDRAIL_ID，請先跑 scripts/aws_setup.py", SERVICE)
        try:
            resp = self._cloud.client("bedrock-runtime").apply_guardrail(
                guardrailIdentifier=settings.guardrail_id,
                guardrailVersion=settings.guardrail_version or "DRAFT",
                source=source,
                content=[{"text": {"text": text}}],
            )
        except Exception as exc:
            raise classify(exc, SERVICE) from exc
        action = resp.get("action", "NONE")
        findings = findings_from_assessments(resp.get("assessments", []))
        blocked = any(f["type"] != "pii" for f in findings)
        outputs = resp.get("outputs") or []
        if action == "GUARDRAIL_INTERVENED" and outputs and not blocked:
            masked = outputs[0].get("text", text)  # 只有遮蔽：AWS 回的就是遮好的原文
        else:
            masked = mask_pii(text)[0]  # 被擋時 AWS 回的是擋下訊息，原文的遮蔽本地做
        result = {"service": SERVICE, "mode": "aws", "source": source,
                  "action": "GUARDRAIL_INTERVENED" if action == "GUARDRAIL_INTERVENED" else "NONE",
                  "findings": findings, "masked_text": masked}
        if resp.get("actionReason"):
            result["action_reason"] = resp["actionReason"]
        return result


class GuardrailsService:
    def __init__(self, cloud: "Cloud"):
        self._cloud = cloud

    @property
    def mode(self) -> str:
        return self._cloud.mode("guardrails")

    def check(self, text: str, source: str = "OUTPUT") -> dict[str, Any]:
        source = source.upper()
        if source not in SOURCES:
            raise ValueError(f"source 只能是 {SOURCES}")
        if self.mode == "mock":
            return MockGuardrails(self._cloud).check(text, source)
        try:
            result = AwsGuardrails(self._cloud).check(text, source)
        except Exception as exc:
            err = self._cloud.fail("guardrails", exc)
            # 備援：用同一份 guardrail_policy 的離線規則檢查（不讓合規檢查整個消失），並標出 AWS 失敗
            result = MockGuardrails(self._cloud).check(text, source)
            result.update({"mode": "aws", "fallback": FALLBACK_LABEL, "error": str(err), "error_state": err.state})
            return result
        self._cloud.status.mark_ok("guardrails")
        return result
