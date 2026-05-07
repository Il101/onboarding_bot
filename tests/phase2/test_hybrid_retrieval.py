def test_retriever_defaults_to_hybrid_mode():
    from src.ai.rag.retriever import HybridRetriever

    retriever = HybridRetriever(index=object())
    assert retriever.query_mode == "hybrid"


def test_retriever_queries_named_dense_vector():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from src.ai.rag.retriever import HybridRetriever

    client = MagicMock()
    client.query_points.return_value = SimpleNamespace(points=[])
    index = SimpleNamespace(client=client, COLLECTION_NAME="knowledge")
    embedder = MagicMock()
    embedder.embed_batch.return_value = ([[0.1, 0.2, 0.3]], None)

    retriever = HybridRetriever(index=index, embedder=embedder)
    retriever.retrieve("where is the crm rule")

    _, kwargs = client.query_points.call_args
    assert kwargs["using"] == "dense"


def test_retriever_normalizes_raw_chunk_locators():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from src.ai.rag.retriever import HybridRetriever

    point = SimpleNamespace(
        score=0.87,
        payload={
            "text": "If payment is pending, escalate to finance.",
            "source_id": "src-1",
            "date_range": "2026-05-06T10:00:00 - 2026-05-06T10:09:00",
            "chunk_index": 0,
        },
    )
    client = MagicMock()
    client.query_points.return_value = SimpleNamespace(points=[point])
    index = SimpleNamespace(client=client, COLLECTION_NAME="knowledge")
    embedder = MagicMock()
    embedder.embed_batch.return_value = ([[0.1, 0.2, 0.3]], None)

    retriever = HybridRetriever(index=index, embedder=embedder)
    candidates = retriever.retrieve("finance escalation")

    assert candidates[0]["metadata"]["timestamp"] == "2026-05-06T10:00:00 - 2026-05-06T10:09:00"
    assert candidates[0]["metadata"]["page"] == 0


def test_rerank_truncates_to_configured_top_k():
    from src.ai.rag.reranker import rerank_candidates

    candidates = [
        {"text": "A", "score": 0.2},
        {"text": "B", "score": 0.9},
        {"text": "C", "score": 0.7},
    ]
    ranked = rerank_candidates(candidates, top_k=2)
    assert len(ranked) == 2
    assert ranked[0]["text"] == "B"


def test_attribution_formatter_emits_required_fields():
    from src.ai.rag.attribution import format_attribution

    nodes = [
        {
            "score": 0.88,
            "text": "Open CRM and check status",
            "metadata": {"source_id": "src1", "timestamp": "2026-04-12T11:00:00"},
        }
    ]
    out = format_attribution(nodes)
    assert out[0].source_id == "src1"
    assert out[0].excerpt
    assert out[0].timestamp == "2026-04-12T11:00:00"


def test_attribution_preserves_score_for_auditability():
    from src.ai.rag.attribution import format_attribution

    nodes = [{"score": 0.42, "text": "x", "metadata": {"source_id": "src1", "page": 2}}]
    out = format_attribution(nodes)
    assert out[0].score == 0.42
