# 計畫：只做客戶端＋人機互動三大核心

## 共用（不寫死成貸款）
- `app/evidence.py`：Facts（數字 → 出處）、文字標記 `⟦文字|fact_id⟧`、把模型輸出的數字對回 fact（對不到就不採用）。
- `app/panels.py`：工作頁 spec 驗證（元件白名單）、面板堆疊。
- `app/progress.py`：進度軸；讀取時依時間推進，不用執行緒、輪詢不碰模型。
- `app/bank.py`：銀行端介面（auto＝逐站通過；external＝朋友專案推事件）。
- `app/modules/registry.py`：模組登記與第一句話分派。
- 前端 `components/`：Evidence（可點數字、憑證檢視器）、Panels、Progress。

## 企業貸款模組 `app/modules/sme_loan/`
service（動作）、facts（數字與出處）、present（白話文字）、flow（面板與規則回話）、forms（三張表）、tools（Agent 工具）。

## 順序
1. 砍行員端、改名、單一案件狀態 2. 憑證圖＋manifest＋evidence 3. 工作頁 4. 可點數字與檢視器 5. 進度軸 6. 測試、demo 腳本、瀏覽器驗收
