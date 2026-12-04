"""流程 E：資產觀點表（F-167）。6 類資產的 加碼／中立／減碼、理由、證據 ID；跟上月比較。
證據 ID 不存在 → 整批拒絕（T-HN-111，research.rules.validate_house_view）；變更但證據 < 2 → 寫入並提醒（R-RS06 會擋）。
不帶 views：只回目前的觀點表（含上月）。"""
from __future__ import annotations

from . import research_workbench as rw
from .registry import Tool, ToolContext


def handler(args: dict, ctx: ToolContext) -> dict:
    r = rw.report_of(ctx)
    rw.require_editable(r)
    if not args.get("views"):
        return rw.with_events(r, "propose_house_view", {"status": "read_only", "house_view": r.house_view.public()})
    res = rw.apply_house_view(r, args["views"], "agent")
    if res["warnings"]:
        res["next"] = "有觀點變更證據不足（R-RS06）：補證據（get_news／get_macro 的 ID）或改回上月觀點。"
    return rw.with_events(r, "propose_house_view", res, [rw.house_view_event(r), rw.section_event(r, ["s5"])])


def summarize(res: dict) -> str:
    if res.get("status") == "read_only":
        return "讀取觀點表（上月 vs 本月）"
    ch = [i for i in res["house_view"]["items"] if i["changed"]]
    s = "、".join(f"{i['label']} {i['prev_view_label']}→{i['view_label']}" for i in ch) or "全部沿用上月"
    return s + (f"；{len(res['warnings'])} 項證據不足" if res.get("warnings") else "")


TOOL = Tool(
    name="propose_house_view",
    description="【流程 E 投研】提出資產觀點表：asset_class＝tw_equity 台股、us_equity 美股、em_equity 新興股、ig_bond 投資等級債、hy_bond 非投資等級債、usd 美元；"
                "view＝overweight 加碼／neutral 中立／underweight 減碼；reason 理由；evidence 證據 ID（只能用 N-、MC-、D-、MV-、CH- 等工具給的 ID）。"
                "跟上月不同的一定要有理由與至少 2 個證據（R-RS06）。沒給的資產類別維持原樣。不帶 views 可以先看上月觀點表。",
    input_schema={"type": "object", "properties": {"views": {"type": "array", "items": {"type": "object", "properties": {
        "asset_class": {"type": "string"}, "view": {"type": "string"}, "reason": {"type": "string"},
        "evidence": {"type": "array", "items": {"type": "string"}}}, "required": ["asset_class", "view"]}}}},
    requires_confirmation=False, handler=handler, summarize=summarize,
)
