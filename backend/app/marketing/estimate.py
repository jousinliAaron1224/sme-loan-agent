"""成效預估（F-135，estimate_campaign，README 16 第 4 節技術選擇）：純程式，歷史比率 × 人數，不做機器學習（工程預設）。

算法（每個數字都寫進 Estimate.explain）：
1. 觸及 reach＝最終名單（本波）人數。
2. 每位客戶的「主要通路」＝活動通路順序中第一個他可用的通路（名單一定有理專通路）。
3. 依（客群, 主要通路）分組；比率＝campaign_history 裡同客群同通路的 Σ回應／Σ觸及、Σ轉換／Σ觸及。
   該組歷史觸及 < min_history_samples → 改用同通路所有客群的比率，並標「樣本少，參考用」；
   同通路也沒有歷史 → 用全部歷史的比率（一樣標樣本少）。
4. 回應＝round(Σ 組人數 × 回應率)；轉換＝round(Σ 組人數 × 轉換率)；比率＝人數 ÷ 觸及（4 位小數）。
5. 新增資產＝round(Σ 組人數 × 轉換率 × 每筆轉換平均新增資產, 取到萬)；平均新增資產用歷史同商品類型，沒有就用全部歷史。
6. 成本＝Σ 活動通路（單位成本 × 該通路可觸及人數＋固定成本），四捨五入到元。
7. 手續費收入＝新增資產 × 商品申購手續費率（多檔取平均；沒有商品＝0）；投報＝(手續費收入 − 成本) ÷ 成本。
"""
from __future__ import annotations

from .types import Estimate, Funnel

TYPE_FALLBACK = "all"


def _pool(rows: list[dict]) -> tuple[int, int, int]:
    return (sum(r["reached"] for r in rows), sum(r["responded"] for r in rows), sum(r["converted"] for r in rows))


def history_rows(store) -> list[dict]:
    """攤平成 {history_id, product_type, channel, segment, reached, responded, converted, new_assets}。"""
    out = []
    for h in store.history():
        for r in h["results"]:
            out.append({"history_id": h["history_id"], "product_type": h["product_type"], "channel": h["channel"],
                        **r})
    return out


def rates_for(store, segment: str, channel: str) -> dict:
    """回 {response_rate, conversion_rate, samples, low_sample, source}。"""
    rows = history_rows(store)
    min_n = int(store.policy.get("min_history_samples", 100))
    seg_rows = [r for r in rows if r["segment"] == segment and r["channel"] == channel]
    n, resp, conv = _pool(seg_rows)
    if n >= min_n:
        return {"response_rate": resp / n, "conversion_rate": conv / n, "samples": n, "low_sample": False,
                "source": f"{segment}×{channel}"}
    ch_rows = [r for r in rows if r["channel"] == channel]
    cn, cresp, cconv = _pool(ch_rows)
    if cn > 0:
        return {"response_rate": cresp / cn, "conversion_rate": cconv / cn, "samples": n, "low_sample": True,
                "source": f"{channel}（全部客群）"}
    an, aresp, aconv = _pool(rows)
    return {"response_rate": aresp / an if an else 0.0, "conversion_rate": aconv / an if an else 0.0,
            "samples": n, "low_sample": True, "source": "全部歷史"}


def avg_new_assets(store, product_type: str | None) -> tuple[float, str]:
    rows = [h for h in store.history() if h["converted"] > 0 and h["new_assets"] > 0]
    typed = [h for h in rows if product_type and h["product_type"] == product_type]
    use = typed or rows
    conv = sum(h["converted"] for h in use)
    return (sum(h["new_assets"] for h in use) / conv if conv else 0.0,
            product_type if typed else TYPE_FALLBACK)


def primary_channel(lead_channels: list[str], camp_channels: list[str]) -> str:
    for ch in camp_channels:
        if ch in lead_channels:
            return ch
    return "advisor"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def estimate_campaign(store, funnel: Funnel, product_ids: list[str] | None = None,
                      channels: list[str] | None = None, budget: int = 0) -> Estimate:
    product_ids = list(product_ids or [])
    camp_channels = list(channels or ["advisor"])
    products = [store.product(p) for p in product_ids]
    leads = funnel.leads
    reach = len(leads)

    groups: dict[tuple[str, str], int] = {}
    for l in leads:
        key = (l.segment, primary_channel(l.channels, camp_channels))
        groups[key] = groups.get(key, 0) + 1

    ptype = products[0].get("type") if products else None
    avg_assets, assets_basis = avg_new_assets(store, ptype)
    by_group, low_segments = [], []
    resp_f = conv_f = 0.0
    for (seg, ch), n in sorted(groups.items()):
        r = rates_for(store, seg, ch)
        resp_f += n * r["response_rate"]
        conv_f += n * r["conversion_rate"]
        if r["low_sample"] and seg not in low_segments:
            low_segments.append(seg)
        by_group.append({"segment": seg, "channel": ch, "leads": n,
                         "response_rate": round(r["response_rate"], 4), "conversion_rate": round(r["conversion_rate"], 4),
                         "samples": r["samples"], "low_sample": r["low_sample"], "source": r["source"],
                         "note": "樣本少，參考用" if r["low_sample"] else ""})
    responses = round(resp_f)
    conversions = round(conv_f)
    new_assets = int(round(conv_f * avg_assets, -4))

    chan = store.channels()
    by_channel, cost_f = [], 0.0
    for ch in camp_channels:
        info = chan.get(ch) or {"unit_cost": 0, "fixed_cost": 0}
        n = sum(1 for l in leads if ch in l.channels)
        c = info["unit_cost"] * n + (info["fixed_cost"] if n else 0)
        cost_f += c
        prim = sum(v for (s, pc), v in groups.items() if pc == ch)
        by_channel.append({"channel": ch, "leads": n, "primary": prim, "unit_cost": info["unit_cost"],
                           "fixed_cost": info["fixed_cost"] if n else 0, "cost": round(c)})
    cost = int(round(cost_f))
    fee_pct = (sum(float((p.get("fees") or {}).get("subscription_pct") or 0) for p in products) / len(products)
               if products else 0.0)
    fee_revenue = int(round(new_assets * fee_pct / 100))
    roi = round((fee_revenue - cost) / cost, 4) if cost else None

    explain = {
        "reach": f"最終名單 {reach} 人（R-MK09 排到下一波的 {len(funnel.queued)} 人不算）",
        "responses": (f"Σ 各組人數 × 歷史回應率＝{resp_f:.1f}，四捨五入 {responses} 人；"
                      f"回應率 {responses}÷{reach}＝{_pct(responses / reach) if reach else '0.0%'}"),
        "conversions": (f"Σ 各組人數 × 歷史轉換率（佔觸及）＝{conv_f:.1f}，四捨五入 {conversions} 人；"
                        f"轉換率 {conversions}÷{reach}＝{_pct(conversions / reach) if reach else '0.0%'}"),
        "new_assets": (f"預估轉換 {conv_f:.1f} 人 × 每筆平均新增資產 {avg_assets:,.0f} 元"
                       f"（歷史{'同類型 ' + assets_basis if assets_basis != TYPE_FALLBACK else '全部活動'}），取到萬"),
        "cost": "Σ 各通路（單位成本 × 可觸及人數＋固定成本）：" + "、".join(
            f"{b['channel']} {b['unit_cost']}×{b['leads']}+{b['fixed_cost']}={b['cost']:,}" for b in by_channel),
        "fee_revenue": f"新增資產 {new_assets:,} × 申購手續費率 {fee_pct:g}%",
        "roi": (f"(手續費收入 {fee_revenue:,} − 成本 {cost:,}) ÷ 成本" if cost else "成本為 0，不計算"),
        "groups": "主要通路＝活動通路順序中客戶第一個可用的通路；客群×通路歷史觸及不足 "
                  f"{store.policy.get('min_history_samples', 100)} 人時改用同通路全部客群的比率（標「樣本少，參考用」）",
    }
    return Estimate(
        reach=reach, responses=responses, response_rate=round(responses / reach, 4) if reach else 0.0,
        conversions=conversions, conversion_rate=round(conversions / reach, 4) if reach else 0.0,
        new_assets=new_assets, cost=cost, fee_revenue=fee_revenue, roi=roi, budget=int(budget or 0),
        within_budget=(cost <= budget) if budget else True,
        by_channel=by_channel, by_group=by_group, low_sample=bool(low_segments), low_sample_segments=low_segments,
        explain=explain,
        assumptions={"avg_new_assets_per_conversion": round(avg_assets), "avg_new_assets_basis": assets_basis,
                     "subscription_fee_pct": fee_pct, "min_history_samples": store.policy.get("min_history_samples", 100),
                     "channel_order": camp_channels, "is_estimate": True},
    )
