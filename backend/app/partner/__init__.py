"""客戶端（AI 金融夥伴，組員的 sme-loan-agent 照抄進來，F-213）。來源見 data/partner/SOURCE.md。

API 在 api.py（/api/partner/...，不需行員登入）；模型呼叫一律走本 repo 的 LLM 閘道（llm/gateway.py 轉接）。
"""
