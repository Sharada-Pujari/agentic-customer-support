from app.rag.retriever import retrieve_policy


def test_refund_question_returns_the_refund_policy_source(db):
    result = retrieve_policy("What is the refund window after delivery?")
    assert result["verified"] is True
    assert result["chunks"]
    assert any(chunk["source"] == "refund_policy.md" for chunk in result["chunks"])
    assert any("30" in chunk["text"] for chunk in result["chunks"])


def test_unknown_policy_is_not_invented(db):
    result = retrieve_policy("What is your policy on cryptocurrency vouchers from Mars?")
    assert result["verified"] is False
    assert result["chunks"] == []
    assert "cannot verify" in result["message"].lower()


def test_missing_collection_is_explicit(tmp_path, monkeypatch):
    monkeypatch.setenv("CHROMA_PERSIST_DIR", str(tmp_path / "empty-chroma"))
    monkeypatch.setenv("EMBEDDING_BACKEND", "local")
    from app.config import reset_settings

    reset_settings()
    result = retrieve_policy("What is the warranty period?")
    assert result["error"] == "policies_unavailable"
    assert result["verified"] is False
