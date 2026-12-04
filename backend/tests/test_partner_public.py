"""T-HN-127 客戶端掛載（README 第 19 節，照抄版）：不用行員登入就能用 /api/partner/*；行員端 API 照樣要登入；重置 Demo 也重置客戶端。"""


def test_T_HN_127_partner_api_is_public(anon_client, no_network):
    assert anon_client.get("/api/partner/health").status_code == 200
    r = anon_client.get("/api/partner/customer")
    assert r.status_code == 200, r.text
    assert anon_client.get("/api/me").status_code == 401, "行員端 API 仍要登入"
    assert anon_client.get("/api/health").status_code == 200


def test_T_HN_127_reset_includes_partner(client, no_network):
    assert client.post("/api/reset").status_code == 200
    assert client.get("/api/partner/customer").status_code == 200
