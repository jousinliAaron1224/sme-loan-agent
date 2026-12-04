"""評分表規則 R-QA01～R-QA06、分數、客訴風險、AI 發現驗證（F-192、F-193、F-195；README 18.2）。

純程式：不 import LLM 閘道或任何模型 SDK（鐵律 27：分數由程式依評分表計算）。
輸入的逐字稿段落是原文（R-QA06 要看完整號碼），輸出的原句一律先遮罩。
"""
from __future__ import annotations

import re
from typing import Any

from ..bank.store import BankError
from .masking import mask_text
from .types import RISK_LABEL, QAFinding, RiskDetail, RuleResult, mmss

TIME_TOLERANCE = 2.0     # 秒：AI 給的時間點在該句 start-2 ～ end+2 之間就算對得上（工程預設）
MIN_QUOTE_LEN = 4


class QAError(BankError):
    """品檢的業務錯誤（找不到通話、原句對不上…），訊息回給 Agent 或 API。"""


# ---------------------------------------------------------------- 小工具
def role_of(seg: dict, roles: dict[str, str]) -> str:
    return roles.get(seg.get("speaker", ""), "客戶")


def _agent_segs(segments: list[dict], roles: dict[str, str]) -> list[tuple[int, dict]]:
    return [(i, s) for i, s in enumerate(segments) if role_of(s, roles) == "客服"]


def _first_match(patterns: list[str], text: str) -> str:
    for p in patterns:
        m = re.search(p, text)
        if m:
            return m.group(0)
    return ""


def _contains_any(words: list[str], text: str) -> str:
    return next((w for w in words if w in text), "")


def _negated(text: str, index: int, prefixes: list[str]) -> bool:
    return any(text[max(0, index - len(p)):index] == p for p in prefixes)


def parse_time(value: Any) -> float | None:
    """「02:31」「2:31」「151」「151.0」→ 秒；看不懂回 None。"""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?:\.\d+)?", s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    try:
        return float(s)
    except ValueError:
        return None


_PUNCT = re.compile(r"[\s，,。．.！!？?、；;：:「」『』“”\"'（）()…~～\-—]")


def normalize(text: str) -> str:
    return _PUNCT.sub("", text or "")


def _result(rule: dict, status: str, **kw) -> RuleResult:
    return RuleResult(rule_id=rule["rule_id"], label=rule["label"], weight=int(rule["weight"]), status=status,
                      score=int(rule["weight"]) if status != "fail" else 0,
                      major=bool(rule.get("major")) and status == "fail",
                      checked_by=rule.get("checked_by", "program"), **kw)


def _at(segments: list[dict], i: int) -> dict:
    s = segments[i]
    return {"time": float(s.get("start", 0)), "quote": mask_text(s["text"]), "seg_ids": [i]}


# ---------------------------------------------------------------- 六條規則
def r_qa01(rule, segments, roles, meta, policy, bank_name) -> RuleResult:
    window = float(rule.get("window_seconds", 30))
    opening = [(i, s) for i, s in _agent_segs(segments, roles) if float(s.get("start", 0)) < window]
    agent_name = str(meta.get("agent_name", "")).replace("（虛構）", "")
    emp = str(meta.get("employee_no", ""))
    for i, s in opening:
        t = s["text"]
        if bank_name not in t:
            continue
        who = (_first_match(policy["opening"]["employee_no_patterns"], t) or (emp if emp and emp in t else "")
               or (agent_name if agent_name and agent_name in t else ""))
        if who:
            return _result(rule, "pass", message=f"開場有說銀行名稱與「{mask_text(who)}」", phrase=who, **_at(segments, i))
    if not opening:
        return _result(rule, "fail", message=f"前 {int(window)} 秒內客服沒有開場白")
    i, s = opening[0]
    has_bank = bank_name in s["text"]
    msg = "開場沒有說自己的名字或工號" if has_bank else "開場沒有說銀行名稱與自己的名字或工號"
    return _result(rule, "fail", message=msg, **_at(segments, i))


def r_qa02(rule, segments, roles, meta, policy, bank_name) -> RuleResult:
    verify_at = info_at = None
    info_phrase = ""
    for i, s in _agent_segs(segments, roles):
        t = s["text"]
        if verify_at is None and _contains_any(policy["identity_verify_phrases"], t):
            verify_at = i
        if info_at is None:
            hit = _first_match(policy["account_info_patterns"], t)
            if hit:
                info_at, info_phrase = i, hit
    if info_at is None:
        return _result(rule, "na", message="這通沒有說到帳務資訊（不適用，算通過）")
    if verify_at is not None and float(segments[verify_at]["start"]) <= float(segments[info_at]["start"]):
        if verify_at == info_at:  # 同一句先核對再說帳務：看字的位置
            t = segments[info_at]["text"]
            v = min(t.find(p) for p in policy["identity_verify_phrases"] if p in t)
            if v > t.find(info_phrase):
                return _result(rule, "fail", message=f"在核對身分之前就說出帳務資訊「{mask_text(info_phrase)}」",
                               phrase=mask_text(info_phrase), **_at(segments, info_at))
        return _result(rule, "pass", message=f"{mmss(segments[verify_at]['start'])} 先核對身分，之後才談帳務",
                       **_at(segments, verify_at))
    when = f"（{mmss(segments[verify_at]['start'])} 才核對）" if verify_at is not None else "（整通都沒有核對）"
    return _result(rule, "fail", message=f"還沒核對身分就說出帳務資訊「{mask_text(info_phrase)}」{when}",
                   phrase=mask_text(info_phrase), **_at(segments, info_at))


def r_qa03(rule, segments, roles, meta, policy, banned) -> RuleResult:
    prefixes = policy.get("negation_prefixes") or []
    for i, s in _agent_segs(segments, roles):
        t = s["text"]
        hits = []
        for phrase in banned:
            for m in re.finditer(re.escape(phrase), t):
                if not _negated(t, m.start(), prefixes) or phrase.startswith("不"):
                    hits.append((m.start(), m.end(), phrase))
        # 長的詞包住短的只報長的（「不太會虧」不再另報「不會虧」）
        hits = [h for h in hits if not any(h2[0] <= h[0] and h[1] <= h2[1] and h2 != h for h2 in hits)]
        if hits:
            words = "、".join(dict.fromkeys(h[2] for h in hits))
            return _result(rule, "fail", message=f"客服說了禁用語「{words}」", phrase=hits[0][2], **_at(segments, i))
    return _result(rule, "pass", message="沒有禁用語")


def r_qa04(rule, segments, roles, meta, policy, bank_name) -> RuleResult:
    window = float(rule.get("window_seconds", 30))
    duration = float(meta.get("duration") or (segments[-1]["end"] if segments else 0))
    tail = [(i, s) for i, s in _agent_segs(segments, roles) if float(s.get("end", 0)) > duration - window]
    text = "".join(s["text"] for _, s in tail)
    resolved = _contains_any(policy["closing"]["resolved_phrases"], text)
    other = _contains_any(policy["closing"]["other_need_phrases"], text)
    if resolved and other:
        i = next(i for i, s in tail if resolved in s["text"])
        return _result(rule, "pass", message="結尾有確認問題已解決，也問了還有沒有其他需要", **_at(segments, i))
    missing = "、".join(x for x, ok in (("確認問題已解決", resolved), ("詢問還有沒有其他需要", other)) if not ok)
    i = tail[-1][0] if tail else (len(segments) - 1 if segments else None)
    kw = _at(segments, i) if i is not None else {}
    return _result(rule, "fail", message=f"最後 {int(window)} 秒沒有{missing}", **kw)


def r_qa05(rule, segments, roles, meta, policy, bank_name) -> RuleResult:
    """程式找關鍵詞觸發（status=suspect，不扣分）；AI 用 add_qa_finding 附原句確認後才變 fail（apply_findings）。"""
    sales = policy["sales"]
    if meta.get("topic") in sales.get("sales_topics", []):
        return _result(rule, "na", message=f"來電目的就是「{meta.get('topic')}」（不適用）")
    hit_ids: list[int] = []
    phrase = ""
    for i, s in enumerate(segments):
        t = s["text"]
        word = _contains_any(sales["product_keywords"], t)
        if not word:
            continue
        if role_of(s, roles) == "客戶" and not hit_ids:
            return _result(rule, "na", message="客戶自己先問到投資或保險商品（不適用）")
        if role_of(s, roles) == "客服":
            hit_ids.append(i)
            phrase = phrase or word
    if not hit_ids:
        return _result(rule, "pass", message="沒有主動推銷投資或保險商品")
    later = "".join(s["text"] for i, s in _agent_segs(segments, roles) if i >= hit_ids[0])
    if _contains_any(sales["risk_disclosure_phrases"], later):
        return _result(rule, "pass", message="有提到商品，但有說明風險或轉介理專", **_at(segments, hit_ids[0]))
    at = _at(segments, hit_ids[0])
    at["seg_ids"] = hit_ids
    return _result(rule, "suspect", phrase=phrase,
                   message=f"客戶來電是「{meta.get('topic')}」，客服主動提到「{phrase}」且沒有說明風險；待 AI 判讀確認", **at)


def r_qa06(rule, segments, roles, meta, policy, bank_name) -> RuleResult:
    for i, s in _agent_segs(segments, roles):
        for p in policy["pii_patterns"]:
            m = re.search(p["regex"], s["text"])
            if m:
                return _result(rule, "fail", message=f"客服唸出完整{p['label']}（{mask_text(m.group(0))}）",
                               phrase=mask_text(m.group(0)), **_at(segments, i))
    return _result(rule, "pass", message="沒有唸出完整的身分證字號、卡號或帳號")


CHECKS = {"R-QA01": r_qa01, "R-QA02": r_qa02, "R-QA03": r_qa03, "R-QA04": r_qa04, "R-QA05": r_qa05, "R-QA06": r_qa06}


def run_scorecard(segments: list[dict], roles: dict[str, str], meta: dict, scorecard: dict, policy: dict,
                  banned: list[str]) -> list[RuleResult]:
    """R-QA01～R-QA06（每項：狀態、時間點、原句）。segments 是原文；meta 要有 topic、duration、agent_name、employee_no。"""
    bank = scorecard.get("bank_name", "示範銀行")
    out = []
    for rule in scorecard["rules"]:
        fn = CHECKS[rule["rule_id"]]
        extra = banned if rule["rule_id"] == "R-QA03" else bank
        out.append(fn(rule, segments, roles, meta, policy, extra))
    return out


def apply_findings(rules: list[RuleResult], findings: list[QAFinding]) -> list[RuleResult]:
    """R-QA05：程式觸發（suspect）的段落裡，AI 提出附原句的不當推銷發現 → 未通過。其他發現不改分數。"""
    for r in rules:
        if r.rule_id != "R-QA05" or r.status not in ("suspect", "fail"):
            continue
        hit = next((f for f in findings if f.category == "improper_sales" and f.seg_id in r.seg_ids), None)
        if hit is not None:
            r.status, r.score, r.confirmed_by = "fail", 0, hit.finding_id
            r.message = f"不當推銷：{mmss(hit.time)} 主動推銷且沒有說明風險（AI 判讀 {hit.finding_id} 確認）"
        else:
            r.status, r.score, r.confirmed_by = "suspect", r.weight, None
    return rules


def compute_score(rules: list[RuleResult]) -> int:
    """總分＝各項得分加總（0～100）。只看規則狀態，AI 沒有任何參數可以改分數。"""
    return int(sum(r.weight for r in rules if r.status != "fail"))


def compute_risk(segments: list[dict], roles: dict[str, str], sentiment_points: list[dict],
                 findings: list[QAFinding], policy: dict) -> RiskDetail:
    cfg = policy["complaint"]
    negative = sum(1 for p in sentiment_points if p.get("is_negative"))
    customer_text = "".join(s["text"] for s in segments if role_of(s, roles) == "客戶")
    keywords = [k for k in cfg["keywords"] if k in customer_text]
    unresolved = any(f.category == "unresolved" for f in findings)
    reasons = []
    if negative >= int(cfg["negative_segments_threshold"]):
        reasons.append(f"客戶負面發言 {negative} 段")
    if keywords:
        reasons.append("客戶提到「" + "」「".join(keywords) + "」")
    if unresolved:
        reasons.append("AI 判讀：問題沒有解決")
    n = len(reasons)
    level = "high" if n >= int(cfg.get("high_min_conditions", 2)) else ("medium" if n == 1 else "low")
    return RiskDetail(level=level, reasons=reasons, negative_count=negative, keywords=keywords,
                      unresolved=unresolved, conditions=n)


def verify_quote(segments: list[dict], quote: str, time: Any) -> int:
    """T-HN-122：原句一定要在逐字稿（遮罩後的文字）裡，而且時間點落在那一句；回段落序號，對不上丟 QAError。"""
    q = normalize(quote)
    if len(q) < MIN_QUOTE_LEN:
        raise QAError(f"原句太短（至少 {MIN_QUOTE_LEN} 個字）")
    hits = [i for i, s in enumerate(segments) if q in normalize(s["text"])]
    if not hits:
        raise QAError(f"原句不在逐字稿裡：「{quote}」")
    t = parse_time(time)
    if t is None:
        raise QAError("要附時間點（例如 02:31）")
    for i in hits:
        s = segments[i]
        if float(s["start"]) - TIME_TOLERANCE <= t <= float(s["end"]) + TIME_TOLERANCE:
            return i
    where = "、".join(mmss(segments[i]["start"]) for i in hits)
    raise QAError(f"時間點 {mmss(t)} 對不上：這句在 {where}")


__all__ = ["QAError", "run_scorecard", "apply_findings", "compute_score", "compute_risk", "verify_quote",
           "parse_time", "normalize", "role_of", "RISK_LABEL"]
