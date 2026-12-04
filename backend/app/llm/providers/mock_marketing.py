"""流程 D 的離線 mock 劇本（F-143，變更文件第 13 節）：mock provider 看到工具清單有 draft_copy 時改用這裡。

判斷順序（這一輪使用者的話）：
  1. 「派發」：dispatch_leads（確認卡，行銷主管確認）→ 回報各理專任務數。
  2. 「主管」「核准」：submit_plan_for_approval（確認卡，行銷主管確認）。
  3. 「法遵」：submit_copy_to_compliance（確認卡）→ 回報案號與結論（mock：修改後同意＋一處修訂）。
  4. 「企劃」「產生」「活動」「MK-」：完整劇本 MK-001
     get_campaign → search_bank_docs（商品說明書、宣傳資料內規）→ build_segment（活動的建議條件）→ screen_audience
     → estimate_campaign → write_plan_section × 4 → draft_copy（理專話術 → LINE 第一版「穩穩領息」R-CP01 BLOCK → 改寫
     → 簡訊第一版漏拒收說明 R-MK10 BLOCK → 補上 → EDM）→ 停在「文案」步驟。
  5. 其他規定類問題：search_bank_docs 摘錄（同流程 B）。
段落文字是模板，數字一律從工具結果取，所以會通過數字追溯。文案被退回時依退回原因改寫（每個通路最多 3 版）。
"""
from __future__ import annotations

import re

from ..types import LLMResponse
from .mock_credit import CreditScript

DISPATCH_WORDS = ("派發",)
APPROVE_WORDS = ("主管核准", "送主管", "核准")
COMPLIANCE_WORDS = ("法遵",)
PLAN_WORDS = ("企劃", "產生", "活動", "MK-")
PLAN_ORDER = ("background", "audience", "schedule", "risks")
COPY_ORDER = ("advisor", "line", "sms", "edm")
MAX_COPY_TRIES = 3
# MK-001 的客群（變更文件 13 節：35～64 歲、未來 60 天內定存到期、現金比例 > 40%）；活動已有條件就用活動的
DEFAULT_CONDITIONS = [{"field": "age", "op": "between", "value": [35, 64]},
                      {"field": "td_maturity_days", "op": "between", "value": [1, 60]},
                      {"field": "cash_ratio", "op": "gt", "value": 0.4}]
OPT_OUT = {"sms": "拒收請回覆N", "line": "不想再收到行銷訊息，請於選單點選「拒收行銷訊息」。",
           "edm": "如不願再收到本行行銷郵件，請點選信末「取消訂閱」。"}
# 預檢退回時的改寫（長的先換）
REWRITES = {"穩穩領息的": "依您需求調整的", "穩穩領息": "依需求調整配置", "穩穩領": "依需求調整", "不會虧": "", "零風險": "",
            "保證": "", "穩賺": ""}

FIRST_DRAFT = {  # 第五份 F-345：開頭不加銀行名稱標籤；內文寫「本行」；客服寫「本行客服專線」（號碼照舊虛構）
    "advisor": ("您好，我是本行的理專。您在本行的定存將於近期到期，想邀請您撥空面談，一起檢視資金規劃。"
                       "若您考慮債券型配置，可以參考{name}（{pid}，本基金之配息來源可能為本金），風險等級 RR{rr}、{currency}計價，"
                       "外幣計價商品有匯率風險。投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書；以往之經理績效不保證最低投資收益。"
                       "若您不希望再接到本行行銷聯繫，請直接告訴我，我們會停止聯繫。本行客服專線 0800-000-000；如有爭議可向金融消費評議中心申訴。"),
    "line": ("年底定存到期了嗎？穩穩領息的資產配置，歡迎預約理專聊聊您的資金規劃。"
             "不想再收到行銷訊息，請於選單點選「拒收行銷訊息」。本行客服專線 0800-000-000"),
    "sms": "本行通知：您的定存將於年初到期，歡迎預約理專資產健診，聊聊多元配置。",
    "edm": ("年底理財健診邀請\n親愛的客戶您好：您的定存即將於明年初到期，本行邀請您預約理專面談，"
            "依您的風險屬性與資金需求，一起檢視多元配置。投資一定有風險，過去績效不代表未來表現。"
            "本行客服專線 0800-000-000；如有爭議可向金融消費評議中心申訴。如不願再收到本行行銷郵件，請點選信末「取消訂閱」。"),
}

THOUGHTS = {
    "get_campaign": "計畫：讀目標與商品 → 查商品說明書與宣傳內規 → 建客群 → 程式篩名單 → 預估成效 → 寫企劃書 → 寫四個通路的文案並預檢。先讀活動。",
    "build_segment": "用結構化條件描述客群（我不能直接挑人），人數由程式算。",
    "screen_audience": "程式依 R-MK 規則逐層剔除：拒絕行銷、不適合、KYC 過期、行銷太頻繁；被剔除的人我不能加回。",
    "estimate_campaign": "依歷史回應率與轉換率預估成效（程式算）。",
    "write_plan_section": "寫企劃書段落（數字只用工具結果）。",
    "draft_copy": "寫文案，寫入時程式會跑法遵規則預檢。",
    "submit_copy_to_compliance": "文案都通過預檢：送法遵檢核前會跳確認卡。",
    "submit_plan_for_approval": "送行銷主管核准企劃，確認卡只有行銷主管能按確認。",
    "dispatch_leads": "主管已核准、法遵已核決：派發名單給理專前會跳確認卡（系統不會發送任何訊息）。",
}


def _fix(channel: str, text: str, blocks: list[dict]) -> str:
    """依預檢退回原因改寫（劇本用；真的模型會自己改）。"""
    for b in blocks:
        rid, ev = b.get("rule_id") or "", b.get("evidence") or {}
        if rid == "R-CP01":
            phrase = str(ev.get("phrase") or "")
            for k in sorted(REWRITES, key=len, reverse=True):
                if phrase and phrase in k and k in text:
                    text = text.replace(k, REWRITES[k])
                    break
            else:
                text = text.replace(phrase, "")
        elif rid == "R-MK10":
            missing = ev.get("missing") or []
            if ev.get("has_opt_out") is False or any("拒絕" in m for m in missing):
                text = text.rstrip("。 ") + ("，" if channel == "sms" else "。") + (ev.get("opt_out_text") or OPT_OUT.get(channel, "拒收請回覆N"))
            if ev.get("has_bank_name") is False or any("本行名稱" in m for m in missing):
                text = "本行通知：" + text
        elif rid in ("R-CP03", "R-CP04", "R-CP12", "R-CP13"):
            text = text.rstrip() + "".join(f"{m}。" for m in ev.get("missing") or [])
        elif rid == "R-MK11":
            text = re.sub(r"\d+(?:\.\d+)?\s*%", "", text)
        elif rid == "SMS_LENGTH":
            text = text.replace("，聊聊多元配置", "")
    return text


class MarketingScript(CreditScript):
    def thought(self, name: str) -> str:
        return THOUGHTS.get(name, "")

    def call(self, name: str, args: dict, thought: str | None = None) -> LLMResponse:
        return super().call(name, args, thought if thought is not None else THOUGHTS.get(name, ""))

    def next(self) -> LLMResponse:
        q = self.question
        failed, tool, err = self.last_failed()
        if failed:
            return self.reply(f"這一步沒有成功：{err}")
        if any(w in q for w in DISPATCH_WORDS):
            return self.action("dispatch_leads", self.after_dispatch)
        if any(w in q for w in APPROVE_WORDS):
            return self.action("submit_plan_for_approval", self.after_approve)
        if any(w in q for w in COMPLIANCE_WORDS) and "?" not in q and "？" not in q:
            return self.action("submit_copy_to_compliance", self.after_compliance)
        if any(w in q for w in PLAN_WORDS):
            return self.full()
        if "search_bank_docs" in {t.name for t in self.tools_list}:
            from .mock_wealth import WealthScript
            return WealthScript(self.system, self.messages, self.tools_list).knowledge()
        return self.reply("我可以幫行銷企劃：建客群、篩名單（漏斗）、預估成效、寫企劃書與四個通路的文案並預檢、"
                          "送法遵、送主管核准、派發名單。試試看按「AI 產生企劃」。")

    # ---- 確認卡類動作 ----
    def action(self, name: str, after) -> LLMResponse:
        if not any(c["name"] == name for c in self.calls):
            return self.call(name, {})
        call = next(c for c in self.calls if c["name"] == name)
        block = self.results.get(call["id"], {})
        from .mock_provider import _load
        data = _load(block) if block else {}
        if block.get("is_error"):
            return self.reply(f"還不能執行：{data.get('error', '')}")
        if data.get("status") == "cancelled_by_user":
            return self.reply("好的，先不執行。")
        return self.reply(after(data))

    @staticmethod
    def after_compliance(d: dict) -> str:
        text = f"已送法遵檢核：案號 {d.get('case_id')}，目前結論：{d.get('compliance')}。"
        for r in d.get("revisions") or []:
            text += f"\n法遵修訂（{r.get('note', '')}）：文案已換成修訂稿。"
        return text + "\n下一步：按「送主管核准」。"

    @staticmethod
    def after_approve(d: dict) -> str:
        return f"行銷主管 {d.get('approved_by', '')} 已核准企劃（法遵：{d.get('compliance', '')}）。下一步：按「派發名單」。"

    @staticmethod
    def after_dispatch(d: dict) -> str:
        per = "、".join(f"{a} {n} 位" for a, n in sorted((d.get("by_advisor") or {}).items()))
        return (f"已派發 {d.get('task_count')} 位客戶給理專（{per}）；排到下一波 {d.get('queued', 0)} 位。"
                "各理專的「行銷任務」已更新，客戶清單會出現活動標籤。系統沒有發送任何簡訊、LINE、Email。")

    # ---- 完整企劃 ----
    def full(self) -> LLMResponse:
        if not self.done("get_campaign"):
            return self.call("get_campaign", {})
        camp = self.last("get_campaign")
        product = (camp.get("products") or [{}])[0]
        searches = self.done("search_bank_docs")
        if len(searches) == 0:
            q = f"{product.get('product_id', '')} {product.get('name', '')} 說明書 配息 風險等級".strip()
            return self.call("search_bank_docs", {"query": q}, "查商品說明書（風險等級、配息來源），寫企劃書與文案要依說明書。")
        if len(searches) == 1:
            return self.call("search_bank_docs", {"query": "宣傳資料 廣告 必要警語 拒絕行銷"},
                             "查宣傳資料內規與必要警語，文案要照規定寫。")
        if not self.done("build_segment"):
            conds = camp.get("segment_conditions") or DEFAULT_CONDITIONS
            return self.call("build_segment", {"conditions": conds})
        if not self.done("screen_audience"):
            return self.call("screen_audience", {})
        if not self.done("estimate_campaign"):
            return self.call("estimate_campaign", {})
        for sid in PLAN_ORDER:
            tries = [r for c, r in self.done("write_plan_section") if c["input"].get("section_id") == sid]
            if not tries or (tries[-1].get("status") == "rejected" and len(tries) < 2):
                return self.call("write_plan_section", {"section_id": sid, "text": self.section_text(sid, camp, len(tries))})
        for ch in COPY_ORDER:
            if ch not in (camp.get("channels") or COPY_ORDER):
                continue
            tries = [(c, r) for c, r in self.done("draft_copy") if c["input"].get("channel") == ch]
            if not tries:
                return self.call("draft_copy", {"channel": ch, "text": self.first_draft(ch, product)},
                                 f"寫{ {'advisor': '理專話術', 'line': 'LINE', 'sms': '簡訊', 'edm': 'EDM'}[ch]}文案。")
            c, r = tries[-1]
            if r.get("status") == "rejected" and len(tries) < MAX_COPY_TRIES:
                reasons = "；".join(f"{b.get('rule_id') or '字數'}：{b.get('message')}" for b in r.get("blocks") or [])
                return self.call("draft_copy", {"channel": ch, "text": _fix(ch, c["input"]["text"], r.get("blocks") or [])},
                                 f"預檢擋下（{reasons}），依原因改寫後重送。")
        return self.reply(self.summary(camp))

    @staticmethod
    def first_draft(ch: str, product: dict) -> str:
        return FIRST_DRAFT[ch].format(name=product.get("name") or "本行債券基金", pid=product.get("product_id") or "",
                                      rr=product.get("rr") or "", currency="美元" if product.get("currency") == "USD" else "台幣")

    def section_text(self, sid: str, camp: dict, attempt: int) -> str:
        seg, scr, est = self.last("build_segment"), self.last("screen_audience"), self.last("estimate_campaign")
        if sid == "background":
            return (f"本活動鎖定定存即將到期、現金部位偏高的客戶，目的為{camp.get('purpose_label') or '轉配置'}。"
                    f"依客群條件符合 {seg.get('count', 0)} 位，經程式合規篩選後最終名單 {scr.get('final', 0)} 位。"
                    "活動以邀約理專面談、檢視資產配置為主，不強調收益。")
        if sid == "audience":
            labels = [c.get("label") or "" for c in seg.get("conditions") or [] if c.get("label")]
            return (f"目標客群條件：{'、'.join(labels) or '依活動建議條件'}，符合 {seg.get('count', 0)} 位。"
                    "名單由程式依條件產生，AI 只提出條件，不挑選個別客戶。")
        if sid == "schedule":
            return (f"活動期間 {camp.get('period_start', '')} 至 {camp.get('period_end', '')}。"
                    "行銷主管核准且法遵核決後派發名單，理專依名單以面談或既有往來關係聯繫，"
                    f"派發後 {(camp.get('policy') or {}).get('contact_due_days') or 14} 天內完成第一次聯繫並在系統標記結果。")
        cite = self.citation("KB-POL-06") or self.citation("KB-PROD") or self.citation()
        return ("1. 配息不代表報酬，基金配息來源可能為本金，對外說明不得暗示保本。\n"
                "2. 高齡客戶僅限理專面談，並加強說明商品風險與流動性。\n"
                "3. 系統不發送任何簡訊、LINE、Email；文案經法遵核決後才能派發，理專聯繫時客戶表示拒絕行銷要立即標記。"
                + (f" [{cite}]" if cite else ""))

    def summary(self, camp: dict) -> str:
        scr, est = self.last("screen_audience"), self.last("estimate_campaign")
        layers = "、".join(f"{f.get('label')} −{f.get('removed')}" for f in scr.get("steps") or [] if f.get("rule_id") and f.get("removed"))
        copies = self.done("draft_copy")
        blocked = sum(1 for _, r in copies if r.get("status") == "rejected")
        ok = {c["input"]["channel"] for c, r in copies if r.get("status") == "saved"}
        return (f"{camp.get('campaign_id')} 企劃草稿完成。\n"
                f"- 名單：符合條件 {scr.get('matched')} 位，程式依規則篩選（{layers}），最終名單 {scr.get('final')} 位。\n"
                f"- 預估：觸及 {est.get('reach')} 位、回應 {est.get('responses')} 位、轉換 {est.get('conversions')} 位（預估，參考用）。\n"
                f"- 文案：{len(ok)} 個通路預檢通過；過程中預檢擋下 {blocked} 次並已改寫。\n"
                "請檢查「文案」步驟，沒問題就按「送法遵檢核」。")


def complete(system, messages, tools) -> LLMResponse:
    return MarketingScript(system, messages, tools).next()
