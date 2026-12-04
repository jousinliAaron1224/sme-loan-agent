"""合規檢查（F-23，R-W01～R-W15）：純程式判斷，不經模型（T-HN-027）。

輸入 ci、輸出格式見 docs/plan-wealth-proposal.md 第 5 節；參數一律從 store.policy 讀。
禁用語只從 policy["banned_phrases"] 讀（同一份清單也給 AWS Guardrails 的 mock 用）。

判斷補充（計畫第 5 節）：
- 「推介」＝方案裡每一檔（含 action=keep）：R-W02、R-W03、R-W04、R-W06 看全部 items；R-W07 只看 action=new。
- R-W08：max(lockup_months, maturity_months) > horizon_years×12 → BLOCK。
- R-W12：sections＋cover＋disclosure 串起來找 required_disclosures 的文字；ai 只看 cover；
  每檔商品費用＝disclosure 或 s5 段文字含商品代號。
- R-W14：只看 Agent 寫的 sections。
- 否定用法不算（工程預設）：「不保證獲利」「非保本」「並非無風險」這類前面緊接否定詞的不算違規。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from .analytics import age_on, deferred_fee_pct, is_rated, kyc_status, months_between, prr, risk_limit
from .numbers import collect_facts, untraced_numbers
from .store import DEPOSIT_ID, WealthError, WealthStore

BLOCK, WARN, INFO = "BLOCK", "WARN", "INFO"
NEGATION_PREFIXES = ("沒有", "不是", "並非", "不", "非", "無", "未")
ELDERLY_FUNDING = {"time_deposit_matured", "time_deposit_terminated", "insurance_surrender"}


# ---------------------------------------------------------------- 文字檢查（禁用語＋條件式用語）
def _negated(text: str, index: int) -> bool:
    return any(text[max(0, index - len(p)):index] == p for p in NEGATION_PREFIXES)


def _context(text: str, start: int, end: int, pad: int = 12) -> str:
    return text[max(0, start - pad):min(len(text), end + pad)]


def check_text(text: str, policy: dict, plan_has_principal_protected: bool = False) -> list[dict]:
    """單段文字的禁用語檢查（R-W13）。回 [{"rule_id", "severity", "kind", "phrase", "index", "context", "message"}]。"""
    if not text:
        return []
    found: list[tuple[int, int, str, str]] = []  # (start, end, phrase, kind)
    for phrase in policy.get("banned_phrases") or []:
        for m in re.finditer(re.escape(phrase), text):
            if not _negated(text, m.start()):
                found.append((m.start(), m.end(), phrase, "banned"))
    for cond in policy.get("conditional_phrases") or []:
        allowed = cond.get("allowed_when") == "plan_has_principal_protected" and plan_has_principal_protected
        if allowed:
            continue
        for m in re.finditer(re.escape(cond["text"]), text):
            if not _negated(text, m.start()):
                found.append((m.start(), m.end(), cond["text"], "conditional"))
    # 較短的詞被較長的詞包住時只報長的（「穩賺不賠」不再另報「穩賺」）
    found.sort(key=lambda f: (f[0], -(f[1] - f[0])))
    findings = []
    for s, e, phrase, kind in found:
        if any(s2 <= s and e <= e2 and (s2, e2) != (s, e) for s2, e2, _, _ in found):
            continue
        msg = (f"使用禁止用語「{phrase}」" if kind == "banned"
               else f"方案沒有保本商品，不得使用「{phrase}」")
        findings.append({"rule_id": "R-W13", "severity": BLOCK, "kind": kind, "phrase": phrase, "index": s,
                         "context": _context(text, s, e), "message": msg})
    return findings


# ---------------------------------------------------------------- 檢查情境
@dataclass
class Ctx:
    ci: dict
    store: WealthStore
    policy: dict
    client: dict
    as_of: str
    age: int | None
    elderly: bool
    limit: int
    items: list[dict]                    # 每項加上 product（存款為 None）與 share（金額占比）
    sells: list[dict]
    funding_sources: list[str]
    remaining_deposits: float | None
    sections: dict[str, str]
    cover: str
    disclosure: str
    plan_has_pp: bool
    plan_id: Any = None
    extra: dict = field(default_factory=dict)

    def all_text(self) -> str:
        return "\n".join([self.cover, *self.sections.values(), self.disclosure])


def _section_text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("text") or "")
    return str(value or "")


def build_ctx(ci: dict, store: WealthStore) -> Ctx:
    policy = store.policy
    client = ci.get("client") or {}
    if not client and ci.get("customer_id"):
        client = store.client(ci["customer_id"])
    if not client:
        raise WealthError("ci 缺少 client")
    as_of = str(ci.get("as_of") or store.as_of)
    age = ci.get("age")
    if age is None and client.get("birth_date"):
        age = age_on(client["birth_date"], as_of)
    plan = ci.get("plan") or {}
    raw_items = plan.get("items") or []
    total = sum(float(it.get("amount_twd") or 0) for it in raw_items)
    items = []
    for it in raw_items:
        pid = it["product_id"]
        product = None if pid == DEPOSIT_ID else store.product(pid)
        share = (float(it.get("amount_twd") or 0) / total) if total > 0 else float(it.get("weight") or 0)
        items.append({**it, "product": product, "share": share, "action": it.get("action") or "new"})
    sections = {sid: _section_text(v) for sid, v in (ci.get("sections") or {}).items()}
    return Ctx(
        ci=ci, store=store, policy=policy, client=client, as_of=as_of, age=age,
        elderly=age is not None and age >= int(policy.get("elderly_age", 65)),
        limit=risk_limit(client, policy), items=items,
        sells=list(plan.get("sells") or []), funding_sources=list(plan.get("funding_sources") or []),
        remaining_deposits=plan.get("remaining_deposits_twd"),
        sections=sections, cover=str(ci.get("cover_text") or ""), disclosure=str(ci.get("disclosure_text") or ""),
        plan_has_pp=any(bool(it["product"] and it["product"].get("principal_protected")) for it in items),
        plan_id=plan.get("plan_id"),
    )


def _products(ctx: Ctx, only_new: bool = False) -> list[dict]:
    return [it for it in ctx.items if it["product"] is not None and (not only_new or it["action"] == "new")]


def _brief(it: dict) -> dict:
    p = it["product"] or {}
    return {"product_id": it["product_id"], "name": p.get("name"), "rr": p.get("rr"), "action": it["action"],
            "weight": round(it["share"], 6)}


def _r(fail: bool, message_fail: str, message_pass: str, evidence: dict | None = None) -> tuple[bool, str, dict]:
    return fail, (message_fail if fail else message_pass), (evidence or {})


# ---------------------------------------------------------------- 規則（每條一個函式）
def rule_w01(ctx: Ctx):
    st = kyc_status(ctx.client, ctx.as_of, ctx.policy)
    return _r(not st["valid"],
              f"KYC 已失效（評估日 {st['assessed_on']}、到期日 {st['expires_on']}），整個流程應停止，請先安排客戶重做 KYC；不得引導客戶作答",
              "KYC 在有效期間內", st)


def rule_w02(ctx: Ctx):
    over = [_brief(it) for it in _products(ctx) if it["product"].get("rr") is not None and it["product"]["rr"] > ctx.limit]
    return _r(bool(over), f"有商品 RR 超過客戶上限 RR{ctx.limit}：{'、'.join(o['product_id'] for o in over)}",
              f"所有推介商品 RR 都在上限 RR{ctx.limit} 以內", {"risk_limit": ctx.limit, "over": over})


def rule_w03(ctx: Ctx):
    weights: dict[str, float] = {}
    for it in ctx.items:
        weights[it["product_id"]] = weights.get(it["product_id"], 0) + it["share"]
    if not weights:
        return _r(False, "", "方案沒有商品，不計 PRR", {"risk_limit": ctx.limit})
    s = sum(weights.values())
    weights = {k: v / s for k, v in weights.items()}
    info = prr(weights, ctx.store)
    fail = info["prr"] is not None and info["prr"] > ctx.limit
    return _r(fail, f"方案 PRR {info['prr']} 超過客戶上限 RR{ctx.limit}",
              f"方案 PRR {info['prr']} 在客戶上限 RR{ctx.limit} 以內", {**info, "risk_limit": ctx.limit})


def rule_w04(ctx: Ctx):
    min_ratio = float(ctx.policy.get("in_range_min_ratio", 0.7))
    rated = [it for it in _products(ctx) if is_rated(it["product"])]
    rated_w = sum(it["share"] for it in rated)
    in_w = sum(it["share"] for it in rated if it["product"]["rr"] <= ctx.limit)
    ratio = in_w / rated_w if rated_w > 0 else None
    fail = ratio is not None and ratio < min_ratio - 1e-9
    ev = {"in_range_ratio": None if ratio is None else round(ratio, 6), "min_ratio": min_ratio, "risk_limit": ctx.limit}
    return _r(fail, f"RR 在客戶範圍內的商品只占 {ratio:.1%}，低於 {min_ratio:.0%}" if ratio is not None else "",
              "RR 在客戶範圍內的商品比例符合規定", ev)


def rule_w05(ctx: Ctx):
    max_p = float(ctx.policy.get("single_product_max", 0.3))
    max_c = float(ctx.policy.get("single_asset_class_max", 0.6))
    invest = [it for it in _products(ctx) if it["product"].get("asset_class") != "deposit"]
    per_p: dict[str, float] = {}
    per_c: dict[str, float] = {}
    for it in invest:
        per_p[it["product_id"]] = per_p.get(it["product_id"], 0) + it["share"]
        ac = it["product"].get("asset_class")
        per_c[ac] = per_c.get(ac, 0) + it["share"]
    over_p = {k: round(v, 6) for k, v in per_p.items() if v > max_p + 1e-9}
    over_c = {k: round(v, 6) for k, v in per_c.items() if v > max_c + 1e-9}
    parts = [f"單一商品超過 {max_p:.0%}：{'、'.join(over_p)}"] if over_p else []
    parts += [f"單一資產類別超過 {max_c:.0%}：{'、'.join(over_c)}"] if over_c else []
    return _r(bool(over_p or over_c), "；".join(parts), "集中度在上限內",
              {"single_product_max": max_p, "single_asset_class_max": max_c, "products_over": over_p,
               "asset_classes_over": over_c})


def rule_w06(ctx: Ctx):
    max_rr = int(ctx.policy.get("elderly_max_rr_new", 4))
    hits = [_brief(it) for it in _products(ctx) if ctx.elderly and (it["product"].get("rr") or 0) > max_rr]
    return _r(bool(hits), f"高齡客戶（{ctx.age} 歲）方案含 RR{max_rr + 1} 以上商品：{'、'.join(h['product_id'] for h in hits)}",
              "非高齡客戶" if not ctx.elderly else f"高齡客戶方案沒有 RR{max_rr + 1} 以上商品",
              {"age": ctx.age, "elderly": ctx.elderly, "max_rr": max_rr, "hits": hits})


def rule_w07(ctx: Ctx):
    warn_m = int(ctx.policy.get("elderly_lockup_warn_months", 12))
    hits = []
    if ctx.elderly:
        for it in _products(ctx, only_new=True):
            liq = it["product"].get("liquidity") or {}
            if (liq.get("lockup_months") or 0) > warn_m or (liq.get("early_redemption_penalty_pct") or 0) > 0:
                hits.append({**_brief(it), "lockup_months": liq.get("lockup_months"),
                             "early_redemption_penalty_pct": liq.get("early_redemption_penalty_pct")})
    return _r(bool(hits), f"高齡客戶新推介閉鎖期超過 {warn_m} 個月或提前贖回有損失的商品：{'、'.join(h['product_id'] for h in hits)}，需在建議書說明並取得客戶確認",
              "沒有需要特別說明的長天期或提前贖回損失商品", {"age": ctx.age, "elderly": ctx.elderly, "hits": hits})


def rule_w08(ctx: Ctx):
    horizon = (ctx.client.get("kyc") or {}).get("horizon_years")
    if horizon is None:
        return _r(False, "", "客戶沒有填投資期限，不檢查", {"horizon_years": None})
    limit_m = float(horizon) * 12
    hits = []
    for it in _products(ctx):
        liq = it["product"].get("liquidity") or {}
        term = max(liq.get("lockup_months") or 0, liq.get("maturity_months") or 0)
        if term > limit_m:
            hits.append({**_brief(it), "term_months": term})
    return _r(bool(hits), f"商品閉鎖期或到期日超過客戶投資期限 {horizon} 年：{'、'.join(h['product_id'] for h in hits)}",
              f"商品天期都在投資期限 {horizon} 年以內", {"horizon_years": horizon, "hits": hits})


def rule_w09(ctx: Ctx):
    hits = sorted(set(ctx.funding_sources) & ELDERLY_FUNDING) if ctx.elderly else []
    return _r(bool(hits), f"高齡客戶資金來自定存到期／解約或保單解約（{'、'.join(hits)}），需記錄客戶意願",
              "沒有高齡客戶以定存或保單資金轉投資的情形", {"age": ctx.age, "funding_sources": ctx.funding_sources})


def rule_w10(ctx: Ctx):
    fail = "loan" in ctx.funding_sources
    return _r(fail, "資金來源是借款，不得勸誘借款投資", "資金來源不是借款", {"funding_sources": ctx.funding_sources})


def rule_w11(ctx: Ctx):
    months_req = float(ctx.policy.get("emergency_fund_months", 6))
    expense = float(ctx.client.get("monthly_expense") or 0)
    remaining = ctx.remaining_deposits
    if remaining is None:
        remaining = sum(float(it.get("amount_twd") or 0) for it in ctx.items
                        if it["product"] is None or it["product"].get("asset_class") == "deposit")
    need = expense * months_req
    months = remaining / expense if expense else None
    return _r(remaining < need - 1e-6,
              f"建議後存款 NT${remaining:,.0f}，低於 {months_req:.0f} 個月生活費 NT${need:,.0f}",
              "建議後存款足夠緊急預備金",
              {"remaining_deposits_twd": remaining, "monthly_expense": expense, "required_months": months_req,
               "required_twd": need, "months_of_expense": None if months is None else round(months, 2)})


def _has(text: str, needle: str) -> bool:
    squash = lambda s: re.sub(r"\s+", "", s)
    return squash(needle) in squash(text)


def rule_w12(ctx: Ctx):
    full = ctx.all_text()
    flags = {
        "always": True,
        "has_capital_distribution": any((it["product"].get("distribution") or {}).get("may_pay_from_capital")
                                        for it in _products(ctx)),
        "has_foreign_currency": any((it["product"].get("currency") or "TWD") != "TWD" for it in _products(ctx)),
    }
    missing = []
    for d in ctx.policy.get("required_disclosures") or []:
        if not flags.get(d.get("when", "always"), False):
            continue
        where = ctx.cover if d.get("location") == "cover" else full
        if not _has(where, d["text"]):
            missing.append({"id": d.get("id"), "text": d["text"], "location": d.get("location", "any")})
    fee_text = ctx.disclosure + "\n" + "\n".join(t for sid, t in ctx.sections.items() if sid.startswith("s5"))
    no_fee = sorted({it["product_id"] for it in _products(ctx)
                     if it["product_id"] not in fee_text and it["product_id"].replace("-", "") not in fee_text})
    parts = [f"缺少必要揭露：{'、'.join(m['id'] or m['text'] for m in missing)}"] if missing else []
    parts += [f"沒有列出費用的商品：{'、'.join(no_fee)}"] if no_fee else []
    return _r(bool(missing or no_fee), "；".join(parts), "必要揭露齊全",
              {"missing": missing, "products_without_fees": no_fee, "conditions": flags})


def rule_w13(ctx: Ctx):
    hits = []
    for where, text in [("cover", ctx.cover), *ctx.sections.items(), ("disclosure", ctx.disclosure)]:
        for f in check_text(text, ctx.policy, ctx.plan_has_pp):
            hits.append({"location": where, "phrase": f["phrase"], "kind": f["kind"], "context": f["context"]})
    return _r(bool(hits), f"出現禁止或不當用語：{'、'.join(sorted({h['phrase'] for h in hits}))}",
              "沒有禁止用語", {"hits": hits, "plan_has_principal_protected": ctx.plan_has_pp})


def facts_for(ctx: Ctx) -> list[float]:
    """可追溯的數字：ci.facts（工具結果）＋客戶檔案、方案、內規參數、年齡。"""
    numeric_policy = {k: v for k, v in ctx.policy.items() if k not in ("banned_phrases", "conditional_phrases",
                                                                         "required_disclosures")}
    return collect_facts([ctx.ci.get("facts") or [], ctx.client, ctx.ci.get("plan") or {}, numeric_policy,
                          ctx.age, ctx.limit])


def rule_w14(ctx: Ctx):
    facts = facts_for(ctx)
    bad = {}
    for sid, text in ctx.sections.items():
        miss = untraced_numbers(text, facts)
        if miss:
            bad[sid] = miss
    flat = [f"{sid}：{'、'.join(v)}" for sid, v in bad.items()]
    return _r(bool(bad), f"段落有找不到出處的數字（{'；'.join(flat)}），請改用工具算出的值或刪除",
              "段落數字都能追溯到工具結果", {"untraced": bad})


def rule_w15(ctx: Ctx):
    min_m = int(ctx.policy.get("min_holding_months_before_switch", 12))
    hits = []
    for s in ctx.sells:
        pid = s.get("product_id")
        held = months_between(s["purchase_date"], ctx.as_of) if s.get("purchase_date") else None
        product = ctx.store.product(pid) if pid and pid != DEPOSIT_ID else None
        dfee = deferred_fee_pct(product, held or 0) if product else 0.0
        if (held is not None and held < min_m) or dfee > 0:
            hits.append({"holding_id": s.get("holding_id"), "product_id": pid, "held_months": held,
                         "deferred_fee_pct": dfee})
    return _r(bool(hits), f"建議賣出持有未滿 {min_m} 個月或會產生後收手續費的商品：{'、'.join(h['product_id'] for h in hits)}，需說明理由",
              "沒有短期換約或後收手續費的賣出", {"min_holding_months": min_m, "hits": hits})


# rule_id → (標題, 嚴重度, 依據文件, 函式)
RULES: dict[str, tuple[str, str, list[str], Callable[[Ctx], tuple[bool, str, dict]]]] = {
    "R-W01": ("KYC 有效", BLOCK, ["KB-POL-02"], rule_w01),
    "R-W02": ("推介商品 RR 不超過客戶上限", BLOCK, ["KB-POL-02"], rule_w02),
    "R-W03": ("方案 PRR 不超過客戶上限", BLOCK, ["KB-POL-02"], rule_w03),
    "R-W04": ("RR 在範圍內的商品比例 ≥ 70%", BLOCK, ["KB-POL-02"], rule_w04),
    "R-W05": ("集中度（單一商品、單一資產類別）", WARN, ["KB-POL-02"], rule_w05),
    "R-W06": ("高齡客戶不推介 RR5", BLOCK, ["KB-POL-03"], rule_w06),
    "R-W07": ("高齡客戶新推介長閉鎖或提前贖回有損失的商品", WARN, ["KB-POL-03"], rule_w07),
    "R-W08": ("商品天期不超過投資期限", BLOCK, ["KB-POL-01"], rule_w08),
    "R-W09": ("高齡客戶以定存或保單資金轉投資", WARN, ["KB-POL-03"], rule_w09),
    "R-W10": ("資金來源不得是借款", BLOCK, ["KB-POL-05"], rule_w10),
    "R-W11": ("建議後保留緊急預備金", WARN, ["KB-POL-01"], rule_w11),
    "R-W12": ("必要揭露", BLOCK, ["KB-POL-04", "KB-DISC-01"], rule_w12),
    "R-W13": ("禁止用語", BLOCK, ["KB-POL-04", "KB-DISC-01"], rule_w13),
    "R-W14": ("數字可追溯", BLOCK, ["KB-POL-01"], rule_w14),
    "R-W15": ("避免短期換約與後收手續費", WARN, ["KB-POL-05"], rule_w15),
}


def check_compliance(ci: dict, store: WealthStore) -> dict:
    ctx = build_ctx(ci, store)
    results = []
    for rule_id, (title, severity, basis, fn) in RULES.items():
        fail, message, evidence = fn(ctx)
        results.append({"rule_id": rule_id, "title": title, "severity": severity,
                        "status": "fail" if fail else "pass", "message": message, "evidence": evidence,
                        "basis": list(basis)})
    blocks = [r["rule_id"] for r in results if r["status"] == "fail" and r["severity"] == BLOCK]
    warns = [r["rule_id"] for r in results if r["status"] == "fail" and r["severity"] == WARN]
    return {
        "rule_version": store.policy.get("version"),
        "checked_at": ci.get("checked_at") or datetime.now().astimezone().isoformat(timespec="seconds"),
        "plan_id": ctx.plan_id, "as_of": ctx.as_of, "customer_id": ctx.client.get("customer_id"),
        "results": results,
        "block_count": len(blocks), "warn_count": len(warns), "blocks": blocks, "warns": warns,
    }


def required_disclosures_for(items: list[dict], store: WealthStore) -> list[dict]:
    """方案需要哪些必要揭露（給主對話產生第 8 段用）；items 只需要 product_id。"""
    products = [store.product(it["product_id"]) for it in items if it["product_id"] != DEPOSIT_ID]
    flags = {
        "always": True,
        "has_capital_distribution": any((p.get("distribution") or {}).get("may_pay_from_capital") for p in products),
        "has_foreign_currency": any((p.get("currency") or "TWD") != "TWD" for p in products),
    }
    return [d for d in store.policy.get("required_disclosures") or [] if flags.get(d.get("when", "always"), False)]
