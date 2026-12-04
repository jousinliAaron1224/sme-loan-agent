"""流程 D：寫文案並即時預檢（F-137）。預檢＝流程 C 的 run_ad_rules（R-CP01～15）＋marketing/copy_rules（R-MK10、
R-MK11、簡訊字數）；有 BLOCK 就回 rejected 讓 Agent 改（畫面仍顯示這一版與預檢結果，看得到「抓到 → 改掉」）。"""
from __future__ import annotations

from ..bank.store import BankError
from . import marketing_workbench as mw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    camp, ex = mw.campaign_of(ctx)
    mw.require_editable(camp)
    channel, text = args.get("channel", ""), str(args.get("text", "")).strip()
    if channel not in camp.channels:
        raise BankError(f"這個活動沒有這個通路：{channel}；可用：{'、'.join(camp.channels)}")
    if not text:
        raise BankError("文案是空的")
    if (camp.compliance or {}).get("status") == "reviewing":
        raise BankError("文案已送法遵審查中，不能再改；請等法遵核決")
    copy = mw.save_copy(camp, channel, text, "ai")
    events = [mw.copy_event(camp, channel)]
    if mw.copies_ready(camp):
        events.append(mw.mark_step(camp, 6))
    blocks = [{"rule_id": r.get("rule_id"), "message": r.get("message"), "quote": r.get("quote", ""),
               "evidence": r.get("evidence", {})} for r in copy.checks if r.get("severity") == "BLOCK"]
    warns = [{"rule_id": r.get("rule_id"), "message": r.get("message")} for r in copy.checks if r.get("severity") == "WARN"]
    return {"status": "saved" if copy.passed else "rejected", "channel": channel, "version": copy.version,
            "chars": len(text), "blocks": blocks, "warns": warns, "_events": events}


def summarize(r: dict) -> str:
    label = mw.CHANNEL_LABEL.get(r["channel"], r["channel"])
    if r["status"] == "rejected":
        return f"{label} 第 {r['version']} 版預檢沒過：" + "；".join(f"{b['rule_id']} {b['message']}" for b in r["blocks"][:2])
    return f"{label} 第 {r['version']} 版預檢通過" + (f"（WARN {len(r['warns'])}）" if r["warns"] else "")


TOOL = Tool(
    name="draft_copy",
    description="寫一個通路的文案並立刻預檢：channel＝advisor（理專話術，可介紹商品，要附必要警語）、line、sms（70 字內）、edm。大眾通路（line、sms、edm）只能邀約面談或介紹主題，不能點名特定基金附報酬數字，一定要有拒絕行銷方式（例如簡訊結尾「拒收請回覆N」）與本行名稱「示範銀行」。不得有保本、保證獲利、誇大用語（例如「穩穩領息」）。預檢有 BLOCK 會退回，請依原因改寫後再呼叫。你不會、也不能發送任何訊息。",
    input_schema={"type": "object", "properties": {
        "channel": {"type": "string", "enum": list(mw.CHANNELS)},
        "text": {"type": "string"},
    }, "required": ["channel", "text"]},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
