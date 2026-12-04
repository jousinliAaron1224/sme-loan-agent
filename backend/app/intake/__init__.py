"""銀行後台收件（交接 #2）：企業端各模組送件後產生一筆案件，行員在後台推進節點。

案件：{module, case_id, submitted_at, customer, payload, internal, nodes:[{id,label,status}], current}
- payload：客戶看得到的內容；internal：內部欄位（洗錢風險評分、婉拒情形、媒體檔原文），只在 /api/intake/*（要行員登入），
  絕不出現在 /api/partner/*（鐵律 30）。
- 只存記憶體；稽核只增不改（store.AUDIT）。
- 企業端節點與後台的對應：partner/bank.py。BANK_MODE=intake（或 PUT /api/intake/mode）時銀行端節點等後台推進；預設 auto 逐站通過。
"""
