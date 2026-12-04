"""T-HN-009（知識庫瀏覽 API 部分，F-17）。"""


def test_T_HN_009_api_list_documents(client, no_network):
    docs = client.get("/api/kb/docs").json()
    assert len(docs) == 60
    assert [d["doc_id"] for d in docs][:17] == (["KB-CASE-01", "KB-CASE-02"]
                                                + [f"KB-CR-{i:02d}" for i in range(1, 9)] + ["KB-DISC-01", "KB-FAQ-01"]
                                                + [f"KB-IND-{i:02d}" for i in range(1, 6)])
    assert {d["doc_id"] for d in docs} >= {"KB-PROD-WP001", "KB-PROD-WP024", "KB-REG-04", "KB-REG-07"}
    for d in docs:
        assert d["title"] and d["category"] and d["audience"] and d["version"] and d["effective_date"]
        assert d["passages"] >= 1


def test_T_HN_009_api_document_detail_matches_citation_ids(client, no_network):
    doc = client.get("/api/kb/docs/KB-PROD-WP007").json()
    assert "虛構" in doc["body"] and "WP-007" in doc["body"]
    ids = [p["id"] for p in doc["passage_list"]]
    assert ids and all(i.startswith("KB-PROD-WP007-") for i in ids)
    assert len(ids) == doc["passages"]


def test_T_HN_009_api_unknown_document_404(client):
    assert client.get("/api/kb/docs/KB-TEST-99").status_code == 404
