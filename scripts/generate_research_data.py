#!/usr/bin/env python3
"""產生投研假資料（F-161，README 第 17.3 節）。固定亂數種子，重跑結果完全一樣；只用 Python 標準函式庫。

用法：python scripts/generate_research_data.py [--seed 20261204] [--out data/research]
輸出六個 JSON 檔：news / macro / house_view_prev / templates / reports / policy_research。
- 市場數據**不另存一份**：沿用 data/wealth/market_monthly.json（基準日 2026-11-30）。
- 新聞與總經是虛構內容（來源標籤也是虛構名稱）；每則新聞的 market_links 標它跟哪條指數 11 月走勢對應，
  產生時會讀 market_monthly.json 驗證方向一致（對不上就停下來，T-HN-107）。
- 亂數只用在新聞的來源標籤；內容與日期寫死，讓 mock 劇本引用的 ID 穩定。
- 上月（RS-2026-10）報告的數字從 market_monthly.json 的 2026-10 算出來。
標「工程預設」的數字之後要討論；標「示範內規」的是虛構銀行的規定。
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MARKET_FILE = REPO / "data" / "wealth" / "market_monthly.json"
DEFAULT_SEED = 20261204
AS_OF = "2026-11-30"
PERIOD = "2026-11"
PREV_AS_OF = "2026-10-31"
NOTE = "虛構示範資料，模擬資料不代表真實市場；新聞、總經數據與來源名稱都是虛構的"
SOURCES = ["示範財經社", "示範經濟日報", "示範市場快訊", "示範國際通訊社"]

# ---------------------------------------------------------------------------
# 新聞（2026-11，虛構）：(日期, 標題, 內文 80～150 字, 主題, 相關資產類別, market_links)
# market_links：[(series_id, "up"|"down")]，表示這則新聞對應該指數 11 月的漲跌方向
# ---------------------------------------------------------------------------
NEWS: list[tuple[str, str, str, list[str], list[str], list[tuple[str, str]]]] = [
    ("2026-11-03", "示範聯準會官員談話轉向寬鬆，市場升溫降息預期",
     "示範聯準會多位官員在會前公開談話中表示，就業市場降溫、通膨壓力較年初緩和，貨幣政策可以逐步回到中性水準。"
     "市場解讀為本週會議可能降息，美國公債殖利率應聲走低，長天期公債價格走揚，投資等級債同步受惠。",
     ["利率"], ["ig_bond"], [("GL_GOV", "up")]),
    ("2026-11-04", "示範歐洲央行維持利率不變，強調依數據決策",
     "示範歐洲央行本月會議決議維持政策利率不變，總裁表示區域內服務業通膨仍有黏性，未來將依據數據逐次決定。"
     "市場原本預期會釋出降息訊號，會後歐元走勢平淡，歐洲公債殖利率變動有限，資金仍偏好美國資產。",
     ["利率"], [], []),
    ("2026-11-05", "示範聯準會宣布降息一碼，政策利率降至 3.75%",
     "示範聯準會宣布將政策利率調降一碼至 3.75%，聲明指出勞動市場放緩，將持續觀察通膨變化再決定後續步調。"
     "消息公布後美國公債殖利率下滑，債券價格上漲，投資等級公司債與公債型基金淨值同步走高，股市也隨之反彈。",
     ["利率"], ["ig_bond", "us_equity"], [("GL_GOV", "up"), ("GL_IG", "up")]),
    ("2026-11-06", "美國公債殖利率走低，長天期債券價格表現居前",
     "降息決議公布後，美國十年期公債殖利率連續數日下滑，月內累計降幅明顯。債市交易員表示，資金由貨幣市場移往"
     "中長天期公債，帶動長天期債券價格表現居前；不過也有人提醒，若後續通膨數據偏高，殖利率仍可能反彈。",
     ["利率"], ["ig_bond"], [("GL_GOV", "up")]),
    ("2026-11-07", "示範美國失業率升至 4.4%，就業市場持續降溫",
     "示範勞動部公布十月失業率升至 4.4%，前值為 4.3%，新增就業人數低於市場預期，薪資成長也略為放緩。"
     "分析師認為，就業降溫讓聯準會有空間延續寬鬆，但消費動能是否因此轉弱，仍需觀察年底購物季的銷售表現。",
     ["總經", "利率"], ["us_equity"], []),
    ("2026-11-09", "示範能源談判陷入僵局，地緣政治風險受關注",
     "示範產油國與主要買家的長約談判陷入僵局，市場擔心明年供給安排出現變數。不過本月國際油價走勢反而偏弱，"
     "分析師認為需求面疲軟抵銷了供給疑慮；地緣政治事件仍是潛在風險，後續談判進度值得持續追蹤。",
     ["地緣政治"], [], []),
    ("2026-11-10", "投資等級公司債發行熱絡，信用利差收斂",
     "降息後企業把握低利窗口發行投資等級公司債，本月發行量創今年單月新高，但投資人認購踴躍，信用利差反而收斂。"
     "債券基金經理人表示，在利率下行與利差收斂雙重帶動下，投資等級債本月報酬表現優於多數年份的同月表現。",
     ["利率", "信用"], ["ig_bond"], [("GL_IG", "up")]),
    ("2026-11-11", "非投資等級債違約率維持低檔，資金回流高收益市場",
     "示範信評機構最新報告顯示，非投資等級債過去十二個月違約率維持低檔，企業財務體質大致穩健。"
     "隨著利率走低，追求收益的資金回流高收益債市場，本月相關基金轉為淨流入；但評價已不便宜，信用風險仍需留意。",
     ["信用"], ["hy_bond"], [("GL_HY", "up")]),
    ("2026-11-12", "示範 AI 伺服器大廠財報優於預期，帶動科技股走強",
     "示範 AI 伺服器大廠公布季報，營收與毛利率皆優於市場預期，並上修明年資本支出展望。消息帶動全球科技股走強，"
     "半導體與網通設備類股漲幅居前；不過也有分析師提醒，科技股本月漲幅已大，短線波動可能隨之放大。",
     ["科技"], ["us_equity", "tw_equity"], [("TECH", "up")]),
    ("2026-11-13", "示範美國 CPI 年增率 2.9%，高於前值 2.7%",
     "示範美國勞工統計局公布十月消費者物價指數年增率 2.9%，高於前值 2.7%，主要來自住房與保險項目上漲。"
     "數據公布後債市短暫回檔，市場開始討論降息步調是否放慢；也有經濟學家認為能源價格回落，通膨壓力可望逐步緩和。",
     ["通膨"], ["ig_bond"], []),
    ("2026-11-14", "半導體供應鏈訂單能見度延長至明年下半年",
     "示範半導體供應鏈業者表示，先進製程與先進封裝訂單能見度已延長至明年下半年，產能利用率維持高檔。"
     "台灣相關類股獲外資買超，帶動台股電子權值股表現；法人提醒，需求集中在少數大客戶，仍要留意訂單調整的風險。",
     ["科技"], ["tw_equity"], [("TECH", "up"), ("TW_EQ", "up")]),
    ("2026-11-17", "美股大型科技股領漲，主要指數走高",
     "美股本週由大型科技股領漲，主要指數同步走高，市場對降息與企業獲利成長的樂觀情緒延續。"
     "不過漲勢集中在少數權值股，市場寬度不如預期；策略師表示，評價偏高的類股對利率與財報變化較為敏感。",
     ["科技", "股市"], ["us_equity"], [("US_EQ", "up")]),
    ("2026-11-18", "外資回補台股，成交量明顯放大",
     "外資本月由賣轉買，回補台股電子權值股，集中市場成交量明顯放大。法人分析，資金回流主要受惠於半導體訂單"
     "能見度延長，以及新台幣走穩降低匯損疑慮；傳產與金融股表現相對溫和，類股輪動仍在進行。",
     ["股市"], ["tw_equity"], [("TW_EQ", "up")]),
    ("2026-11-18", "示範台灣十月出口年增 18.4%，電子零組件領軍",
     "示範財政部公布十月出口金額年增 18.4%，前值為 12.1%，電子零組件與資通訊產品出口持續成長，"
     "對美國與東協出口增幅最大。官員表示，人工智慧相關需求仍強，但傳統產業出口回溫緩慢，表現分歧。",
     ["總經", "科技"], ["tw_equity"], []),
    ("2026-11-19", "新台幣小幅升值，出口商年底拋匯",
     "出口商年底拋售美元，加上外資匯入台股，新台幣本月對美元小幅升值。匯銀人士表示，美國降息使美元走勢偏弱，"
     "但台灣央行對匯率波動仍保持關注，預期新台幣在區間內整理；外幣計價資產換回新台幣時要留意匯率影響。",
     ["匯率"], ["usd"], [("USDTWD", "down")]),
    ("2026-11-20", "示範新興國家財政赤字擴大，信評展望遭調降",
     "示範信評機構將一個示範新興國家的主權信評展望由穩定調為負向，理由是財政赤字擴大、債務占比上升。"
     "消息拖累新興市場債券價格，當地貨幣同步走弱；分析師提醒，新興市場內部體質分歧，個別國家風險需分開看待。",
     ["信用", "新興市場"], ["em_equity"], [("EM_BOND", "down")]),
    ("2026-11-21", "新興市場債券基金連續三週資金淨流出",
     "示範基金資金流向統計顯示，新興市場債券基金已連續三週資金淨流出，本月累計流出金額擴大。"
     "市場人士認為，部分國家財政疑慮升高，加上成熟市場債券因降息吸引力提升，資金轉向成熟市場；新興市場資產短期承壓。",
     ["新興市場", "資金流向"], ["em_equity"], [("EM_BOND", "down")]),
    ("2026-11-21", "黃金避險需求降溫，金價月線回落",
     "股市走強、風險偏好回升，黃金的避險需求降溫，國際金價本月回落。貴金屬分析師表示，降息雖然降低持有黃金的"
     "機會成本，但資金流向風險資產的力道更強；黃金仍可作為分散配置的工具，但短期走勢可能較為震盪。",
     ["商品"], [], [("GOLD", "down")]),
    ("2026-11-23", "示範中國十一月製造業 PMI 49.8，低於榮枯線",
     "示範統計單位公布十一月製造業採購經理人指數 49.8，前值為 50.1，重新跌落榮枯線之下，新訂單與出口訂單同步轉弱。"
     "市場認為內需復甦仍慢，可能牽動周邊新興市場的出口表現；部分外資對新興市場股市轉趨保守。",
     ["總經", "新興市場"], ["em_equity"], []),
    ("2026-11-24", "全球股市走高，成熟市場漲幅領先",
     "全球股市本月普遍走高，降息與企業獲利改善帶動風險偏好回升，成熟市場漲幅領先新興市場。策略師表示，"
     "本月漲勢有相當部分來自科技類股，產業集中度提高；投資人可留意配置是否過度集中在單一產業或單一市場。",
     ["股市"], ["us_equity"], [("GL_EQ", "up")]),
    ("2026-11-24", "多重資產基金受惠股債同漲，月報酬改善",
     "股市與債市本月同步上漲，股債搭配的多重資產基金與平衡型基金報酬改善。基金經理人表示，降息帶動債券價格"
     "上漲，股票部位又受惠科技股走強，兩者同時貢獻報酬；不過股債同漲的情況不一定持續，配置仍要留意相關性變化。",
     ["資產配置"], ["ig_bond"], [("MULTI", "up")]),
    ("2026-11-25", "示範美國 ISM 製造業指數 48.6，連續第三個月收縮",
     "示範供應管理協會公布十一月製造業指數 48.6，前值為 49.2，連續第三個月低於榮枯線，新訂單分項轉弱。"
     "經濟學家指出，製造業景氣放緩與服務業穩健形成對比；景氣放緩可能支持寬鬆政策，但也會影響企業獲利預期。",
     ["總經"], ["us_equity"], []),
    ("2026-11-25", "國際油價走弱，市場通膨預期略降",
     "國際油價本月走弱，主要受全球需求放緩與庫存回升影響。債券市場的通膨預期指標隨之略降，部分經濟學家認為，"
     "能源價格回落有助於緩和後續通膨數據；不過核心物價仍有黏性，央行的政策步調可能仍偏謹慎。",
     ["通膨", "商品"], [], []),
    ("2026-11-26", "示範台灣央行維持重貼現率 2% 不變",
     "示範台灣央行理監事會決議維持重貼現率 2% 不變，並表示國內通膨溫和、經濟成長受惠出口，將持續關注"
     "國際利率變化與資金流動。市場認為，美國降息後台美利差縮小，有助於減輕新台幣貶值壓力。",
     ["利率", "匯率"], ["usd"], []),
    ("2026-11-26", "示範區域航運受阻疑慮，運價短線波動",
     "示範區域航道傳出船隻受阻消息，部分航商調整航線，貨櫃運價短線波動。分析師表示，目前對全球供應鏈的影響有限，"
     "但若事件延長，可能推升運費與部分商品價格，進而影響通膨數據；地緣政治事件仍需持續追蹤。",
     ["地緣政治"], [], []),
    ("2026-11-27", "新興股市隨大盤上漲，但漲幅落後成熟市場",
     "新興市場股市本月跟隨全球股市上漲，但漲幅明顯落後成熟市場。分析師指出，部分新興國家財政疑慮升高、"
     "資金持續流出，加上示範中國製造業景氣轉弱，壓抑新興市場的表現；市場內部分歧擴大，挑選標的要更謹慎。",
     ["新興市場", "股市"], ["em_equity"], [("EM_SINGLE", "up")]),
    ("2026-11-27", "科技股評價升至近年高檔，市場關注修正風險",
     "科技股經過本月大漲，評價已升至近年高檔。部分策略師提醒，市場對人工智慧需求的預期已相當樂觀，"
     "若後續財報或資本支出不如預期，股價可能出現較大波動；建議投資人檢視科技類股在整體配置中的比重。",
     ["科技"], ["us_equity", "tw_equity"], []),
    ("2026-11-28", "美元指數走弱，非美貨幣普遍升值",
     "美國降息後美元指數本月走弱，多數非美貨幣對美元升值，新台幣也小幅走升。外匯分析師表示，台美利差縮小"
     "與外資匯入是主因；但美國經濟數據若優於預期，美元可能反彈，持有外幣資產的投資人要留意匯率波動。",
     ["匯率"], ["usd"], [("USDTWD", "down")]),
    ("2026-11-29", "示範新興國家貨幣貶值壓力升高",
     "示範新興國家貨幣本月普遍承壓，財政疑慮與資金外流使當地債券殖利率上升、價格下跌。分析師表示，"
     "雖然美元走弱，但個別國家體質轉弱抵銷了這個利多；新興市場債券的波動可能高於成熟市場，配置比重宜審慎。",
     ["匯率", "新興市場"], ["em_equity"], [("EM_BOND", "down")]),
    ("2026-11-30", "投信月底觀察：債券型基金申購回溫",
     "示範投信公會統計，本月債券型基金申購金額回溫，其中投資等級債與公債型基金最受青睞。業者表示，"
     "降息帶動債券價格上漲，加上殖利率仍在相對高檔，吸引資金配置；提醒投資人債券基金淨值仍會隨利率波動。",
     ["利率", "資金流向"], ["ig_bond"], [("GL_IG", "up")]),
]

# 總經（虛構）：(名稱, 地區, 單位, 最新值, 前值, 期間, 公布日)
MACRO: list[tuple[str, str, str, float, float, str, str]] = [
    ("示範美國 CPI 年增率", "美國", "%", 2.9, 2.7, "2026-10", "2026-11-13"),
    ("示範美國核心 PCE 年增率", "美國", "%", 2.8, 2.8, "2026-10", "2026-11-26"),
    ("示範美國政策利率（上限）", "美國", "%", 3.75, 4.0, "2026-11", "2026-11-05"),
    ("示範美國 10 年期公債殖利率（月底）", "美國", "%", 3.85, 4.2, "2026-11", "2026-11-30"),
    ("示範美國失業率", "美國", "%", 4.4, 4.3, "2026-10", "2026-11-07"),
    ("示範美國 ISM 製造業指數", "美國", "點", 48.6, 49.2, "2026-11", "2026-11-25"),
    ("示範台灣出口年增率", "台灣", "%", 18.4, 12.1, "2026-10", "2026-11-18"),
    ("示範台灣 CPI 年增率", "台灣", "%", 1.8, 1.9, "2026-10", "2026-11-06"),
    ("示範台灣央行重貼現率", "台灣", "%", 2.0, 2.0, "2026-11", "2026-11-26"),
    ("示範中國製造業 PMI", "中國", "點", 49.8, 50.1, "2026-11", "2026-11-23"),
    ("示範新興市場債券基金資金流向", "新興市場", "億美元", -42.0, -15.0, "2026-11", "2026-11-21"),
    ("示範美元指數月變動", "全球", "%", -1.2, 0.6, "2026-11", "2026-11-30"),
]

ASSET_CLASSES = [
    # (代碼, 名稱, 對應的市場序列)
    ("tw_equity", "台股", "TW_EQ"),
    ("us_equity", "美股", "US_EQ"),
    ("em_equity", "新興股", "EM_SINGLE"),
    ("ig_bond", "投資等級債", "GL_IG"),
    ("hy_bond", "非投資等級債", "GL_HY"),
    ("usd", "美元", "USDTWD"),
]

HOUSE_VIEW_PREV = [
    ("tw_equity", "overweight", "半導體出口動能延續，企業獲利預估上修"),
    ("us_equity", "neutral", "企業獲利穩健，但評價已不便宜"),
    ("em_equity", "neutral", "新興市場內部分歧，等待資金流向明朗"),
    ("ig_bond", "neutral", "降息訊號尚未明朗，先維持中性存續期間"),
    ("hy_bond", "neutral", "違約率低，但利差已處低檔"),
    ("usd", "neutral", "台美利差仍大，美元短期區間整理"),
]

# 月報段落範本（README 17.6）；max_chars 是工程預設
TEMPLATE_SECTIONS = [
    {"no": 0, "key": "cover", "title": "封面", "by": "program", "has_fact": True, "has_view": False,
     "advisor_only": False, "client": "full", "max_chars": None,
     "generated": ["report_id", "as_of", "author", "status", "ai_disclaimer"], "agent_writes": ""},
    {"no": 1, "key": "highlights", "title": "一頁重點", "by": "agent", "has_fact": True, "has_view": False,
     "advisor_only": False, "client": "full", "max_chars": 250, "generated": [],
     "agent_writes": "3 點重點，每點是事實＋出處"},
    {"no": 2, "key": "market_review", "title": "市場回顧", "by": "agent", "has_fact": True, "has_view": True,
     "advisor_only": False, "client": "simplified", "max_chars": 500, "generated": ["snapshot_table", "charts"],
     "agent_writes": "事實區＋觀點區"},
    {"no": 3, "key": "macro_events", "title": "總經與事件", "by": "agent", "has_fact": True, "has_view": True,
     "advisor_only": False, "client": "none", "max_chars": 450, "generated": ["macro_table"],
     "agent_writes": "事實區（引用 N-、MC-）＋觀點區"},
    {"no": 4, "key": "moves", "title": "顯著變動", "by": "agent", "has_fact": True, "has_view": False,
     "advisor_only": False, "client": "none", "max_chars": 400, "generated": ["moves_table"],
     "agent_writes": "每個變動的可能原因（事實區，引用新聞）；不確定就寫「原因待觀察」"},
    {"no": 5, "key": "house_view", "title": "資產觀點", "by": "agent", "has_fact": False, "has_view": True,
     "advisor_only": False, "client": "view_only", "max_chars": 450, "generated": ["house_view_table"],
     "agent_writes": "每個變更的理由（觀點區，引用證據）"},
    {"no": 6, "key": "risk_scenarios", "title": "風險情境", "by": "agent", "has_fact": True, "has_view": True,
     "advisor_only": False, "client": "one_paragraph", "max_chars": 250, "generated": ["stress_table"],
     "agent_writes": "一段說明"},
    {"no": 7, "key": "talking_points", "title": "理專面談重點", "by": "agent", "has_fact": False, "has_view": True,
     "advisor_only": True, "client": "none", "max_chars": 300, "generated": [],
     "agent_writes": "3～5 點話術（不得有保證、預測價位）"},
    {"no": 8, "key": "appendix", "title": "資料與方法、聲明", "by": "program", "has_fact": True, "has_view": False,
     "advisor_only": False, "client": "full", "max_chars": None,
     "generated": ["sources", "as_of", "methods", "disclaimers"], "agent_writes": ""},
]

POLICY = {
    "version": "RS-2026.12",
    "as_of": AS_OF,
    "move_sigma": 2,                    # 工程預設：本月報酬偏離過去 60 個月平均超過 2 個標準差
    "lookback_months": 60,              # 工程預設
    "std_ddof": 0,                      # 工程預設：標準差用母體公式（ddof=0）
    "move_exclude_series": ["TWD_MM", "USD_MM"],   # 工程預設：貨幣市場波動極小，不列入顯著變動
    "combo_signals": [                  # 工程預設清單
        {"signal_id": "CS-01", "name": "股債同跌", "rule": "all_below",
         "series": ["GL_EQ", "GL_IG"], "threshold": -0.01},
        {"signal_id": "CS-02", "name": "匯率大幅變動", "rule": "abs_at_least",
         "series": ["USDTWD"], "threshold": 0.02},
        {"signal_id": "CS-03", "name": "新興市場股債同跌", "rule": "all_below",
         "series": ["EM_SINGLE", "EM_BOND"], "threshold": -0.02},
        {"signal_id": "CS-04", "name": "股票與黃金同跌（避險失靈）", "rule": "all_below",
         "series": ["GL_EQ", "GOLD"], "threshold": -0.02},
    ],
    "max_revision_rounds": 3,
    "review_questions": {"min": 3, "max": 6},     # 工程預設
    "min_evidence_for_change": 2,                 # 示範內規
    "forecast_patterns": [                        # 示範內規：價位預測的辨識樣式（正規表示式）
        "目標價", "上看", "下看", "將漲到", "將跌到", "漲到\\s*\\d", "跌到\\s*\\d", "點位",
        "挑戰\\s*\\d[\\d,]*\\s*點", "站上\\s*\\d[\\d,]*\\s*點", "可望(突破|站上|攻上|創)", "目標區間",
    ],
    "certainty_phrases": ["必定", "一定會", "保證", "勢必", "絕對", "肯定會", "百分之百", "穩漲", "必然"],
    "negation_words": ["不", "非", "無", "未", "勿", "禁止", "避免", "並非"],
    "negation_window": 6,                         # 工程預設：命中詞前幾個字內有否定詞就不算
    "required_disclaimers": [                     # 示範內規
        {"id": "research", "text": "本報告僅供參考，不構成投資建議"},
        {"id": "data_source", "text": "資料來源"},
        {"id": "as_of", "text": "資料基準日：{as_of}"},
        {"id": "ai", "text": "本報告由 AI 輔助撰寫"},
    ],
    "client_required_disclaimers": [              # 客戶版另外要有（同 C 的基金警語）
        {"id": "fund", "text": "投資一定有風險，基金投資有賺有賠，申購前應詳閱公開說明書"},
    ],
    "internal_phrases": ["我們要推", "主推", "話術", "業績", "衝量", "僅供內部"],
    "client_max_sentence_chars": 80,              # 工程預設：客戶版句長上限
    "uncited_allowed_phrases": ["原因待觀察"],     # 事實區這類句子可以不附出處
    "standard_portfolio": {                       # 風險情境用的示範標準組合（工程預設）
        "name": "示範標準平衡組合",
        "amount": 1000000,
        "weights": {"WP-004": 0.3, "WP-007": 0.1, "WP-013": 0.3, "WP-017": 0.1, "WP-020": 0.1, "WP-001": 0.1},
    },
    "asset_classes": [{"asset_class": a, "label": n, "series_id": s} for a, n, s in ASSET_CLASSES],
}


def load_market() -> dict:
    return json.loads(MARKET_FILE.read_text(encoding="utf-8"))


def build_news(rng: random.Random, market: dict) -> list[dict]:
    months = market["months"]
    idx = months.index(PERIOD)
    series = dict(market["series"])
    series.update(market.get("fx", {}))
    ordered = sorted(enumerate(NEWS), key=lambda t: (t[1][0], t[0]))
    out = []
    for no, (_, (day, title, body, topics, assets, links)) in enumerate(ordered, start=1):
        if not (80 <= len(body) <= 150):
            raise SystemExit(f"新聞內文長度 {len(body)} 不在 80～150：{title}")
        if day > AS_OF:
            raise SystemExit(f"新聞日期 {day} 晚於基準日：{title}")
        for sid, direction in links:
            r = series[sid][idx]
            if (r > 0) != (direction == "up"):
                raise SystemExit(f"新聞「{title}」跟 {sid} 11 月走勢（{r:.4f}）對不上")
        out.append({
            "news_id": f"N-11-{no:02d}", "date": day, "title": title, "body": body,
            "topics": topics, "asset_classes": assets, "source": rng.choice(SOURCES),
            "market_links": [{"series_id": s, "direction": d} for s, d in links],
        })
    return out


def build_macro() -> list[dict]:
    out = []
    for no, (name, region, unit, latest, prev, period, released) in enumerate(MACRO, start=1):
        out.append({"indicator_id": f"MC-{no:02d}", "name": name, "region": region, "unit": unit,
                    "latest": latest, "previous": prev, "change": round(latest - prev, 4),
                    "period": period, "released_on": released, "source": "示範統計資料（虛構）"})
    return out


def _ret(market: dict, sid: str, month: str) -> float:
    series = dict(market["series"])
    series.update(market.get("fx", {}))
    return series[sid][market["months"].index(month)]


def build_reports(market: dict) -> list[dict]:
    """RS-2026-10（已發布，給上月對照）＋ RS-2026-11（起草中，段落由 store 依範本建）。"""
    tech = _ret(market, "TECH", "2026-10")
    ig = _ret(market, "GL_IG", "2026-10")
    gold = _ret(market, "GOLD", "2026-10")
    label = {"overweight": "加碼", "neutral": "中立", "underweight": "減碼"}
    names = {a: n for a, n, _ in ASSET_CLASSES}
    view_lines = "；".join(f"{names[a]}{label[v]}" for a, v, _ in HOUSE_VIEW_PREV)
    prev_sections = [
        {"section_id": "s1", "no": 1, "key": "highlights", "title": "一頁重點",
         "fact_text": (f"示範全球科技股指數 10 月上漲 {tech * 100:.2f}%[D-TECH-1M]。"
                       f"示範全球投資等級債指數 10 月上漲 {ig * 100:.2f}%[D-GL_IG-1M]。"
                       f"示範黃金指數 10 月下跌 {abs(gold) * 100:.2f}%[D-GOLD-1M]。"),
         "view_text": ""},
        {"section_id": "s5", "no": 5, "key": "house_view", "title": "資產觀點", "fact_text": "",
         "view_text": f"我們維持各類資產觀點：{view_lines}。降息訊號尚未明朗，債券先維持中性。"},
    ]
    return [
        {"report_id": "RS-2026-10", "kind": "monthly", "title": "2026 年 10 月市場月報", "period": "2026-10",
         "as_of": PREV_AS_OF, "status": "published", "author": "江研究（虛構）", "author_id": "RS01",
         "created_at": "2026-11-02T09:00:00+08:00", "updated_at": "2026-11-06T10:00:00+08:00",
         "published_by": "孫主管（虛構）", "published_at": "2026-11-06T10:00:00+08:00", "locked": True,
         "sections": prev_sections,
         "house_view": {"as_of": PREV_AS_OF, "prev_report_id": "RS-2026-09",
                        "items": [{"asset_class": a, "label": names[a], "prev_view": v, "view": v, "reason": r,
                                   "evidence": []} for a, v, r in HOUSE_VIEW_PREV]}},
        {"report_id": "RS-2026-11", "kind": "monthly", "title": "2026 年 11 月市場月報", "period": PERIOD,
         "as_of": AS_OF, "status": "drafting", "author": "江研究（虛構）", "author_id": "RS01",
         "created_at": "2026-12-01T09:00:00+08:00", "updated_at": "2026-12-01T09:00:00+08:00",
         "published_by": "", "published_at": "", "locked": False, "sections": [], "house_view": None},
    ]


def build(seed: int) -> dict[str, object]:
    rng = random.Random(seed)
    market = load_market()
    names = {a: n for a, n, _ in ASSET_CLASSES}
    return {
        "news": {"note": NOTE, "as_of": AS_OF, "items": build_news(rng, market)},
        "macro": {"note": NOTE, "as_of": AS_OF, "items": build_macro()},
        "house_view_prev": {"note": NOTE, "report_id": "RS-2026-10", "as_of": PREV_AS_OF,
                            "items": [{"asset_class": a, "label": names[a], "view": v, "reason": r}
                                      for a, v, r in HOUSE_VIEW_PREV]},
        "templates": {"note": NOTE, "items": [{"template_id": "monthly", "name": "市場月報",
                                               "sections": TEMPLATE_SECTIONS}]},
        "reports": {"note": NOTE, "items": build_reports(market)},
        "policy_research": {"note": NOTE, **POLICY},
    }


def write(data: dict[str, object], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, obj in data.items():
        text = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
        (out / f"{name}.json").write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=REPO / "data" / "research")
    args = parser.parse_args()
    data = build(args.seed)
    write(data, args.out)
    counts = {k: len(v["items"]) for k, v in data.items() if isinstance(v, dict) and "items" in v}  # type: ignore[arg-type]
    print(f"已寫入 {args.out}：{counts}")


if __name__ == "__main__":
    main()
