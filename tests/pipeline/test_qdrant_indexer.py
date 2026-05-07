import uuid
from types import SimpleNamespace
from unittest.mock import patch

from src.pipeline.indexer.embedder import Embedder
from src.pipeline.indexer.qdrant_store import QdrantStore


def test_embed_batch_returns_tuple():
    with patch("src.pipeline.indexer.embedder.OpenAI") as openai_cls:
        openai_cls.return_value.embeddings.create.return_value = SimpleNamespace(
            data=[
                SimpleNamespace(embedding=[0.0, 0.0]),
                SimpleNamespace(embedding=[1.0, 1.0]),
            ]
        )
        embedder = Embedder()
        dense, sparse = embedder.embed_batch(["text 1", "text 2"])
        assert dense == [[0.0, 0.0], [1.0, 1.0]]
        assert sparse is None


def test_dense_vector_dimensionality():
    with patch("src.pipeline.indexer.embedder.OpenAI") as openai_cls:
        openai_cls.return_value.embeddings.create.return_value = SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.0] * 1024)]
        )
        embedder = Embedder()
        dense, _ = embedder.embed_batch(["text"])
        assert len(dense[0]) == 1024


def test_embedder_sends_input_type_to_remote_api():
    with patch("src.pipeline.indexer.embedder.OpenAI") as openai_cls:
        openai_cls.return_value.embeddings.create.return_value = SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.0, 1.0])]
        )
        embedder = Embedder()
        embedder.embed_batch(["text"], input_type="query")
        kwargs = openai_cls.return_value.embeddings.create.call_args.kwargs
        assert kwargs["model"] == embedder._dense_model
        assert kwargs["extra_body"]["input_type"] == "query"


def test_ensure_collection_creates_with_config(mock_qdrant_client):
    store = QdrantStore(mock_qdrant_client)
    mock_qdrant_client.collection_exists.return_value = False
    store.ensure_collection()
    mock_qdrant_client.create_collection.assert_called_once()
    kwargs = mock_qdrant_client.create_collection.call_args.kwargs
    assert kwargs["vectors_config"]["dense"].size == 1024
    assert "sparse_vectors_config" not in kwargs


def test_ensure_collection_can_enable_sparse(mock_qdrant_client):
    store = QdrantStore(mock_qdrant_client)
    mock_qdrant_client.collection_exists.return_value = False
    store.ensure_collection(with_sparse=True)
    kwargs = mock_qdrant_client.create_collection.call_args.kwargs
    assert "sparse" in kwargs["sparse_vectors_config"]


def test_upsert_chunks_correct_format(mock_qdrant_client):
    store = QdrantStore(mock_qdrant_client)
    chunks = [
        {
            "id": "telegram:src1:0",
            "text": "text",
            "dense_vector": [0.1] * 1024,
            "sparse_vector": None,
            "metadata": {"source_type": "telegram", "source_id": "src1", "date_range": "..."},
        }
    ]
    count = store.upsert_chunks(chunks)
    assert count == 1
    mock_qdrant_client.upsert.assert_called_once()


def test_composite_ids(mock_qdrant_client):
    store = QdrantStore(mock_qdrant_client)
    chunks = [
        {
            "id": "telegram:source123:0",
            "text": "t",
            "dense_vector": [0.1] * 1024,
            "sparse_vector": None,
            "metadata": {"source_id": "source123", "source_type": "telegram"},
        }
    ]
    store.upsert_chunks(chunks)
    points = mock_qdrant_client.upsert.call_args.kwargs["points"]
    assert points[0].id == str(uuid.uuid5(uuid.NAMESPACE_URL, "telegram:source123:0"))
    assert points[0].payload["chunk_id"] == "telegram:source123:0"


def test_delete_by_source(mock_qdrant_client):
    store = QdrantStore(mock_qdrant_client)
    store.delete_by_source("source123")
    mock_qdrant_client.delete.assert_called_once()


def test_payload_includes_text_and_metadata(mock_qdrant_client):
    store = QdrantStore(mock_qdrant_client)
    chunks = [
        {
            "id": "t:1:0",
            "text": "text",
            "dense_vector": [0.1] * 1024,
            "sparse_vector": None,
            "metadata": {"source_type": "pdf", "source_id": "1"},
        }
    ]
    store.upsert_chunks(chunks)
    points = mock_qdrant_client.upsert.call_args.kwargs["points"]
    assert points[0].payload["text"] == "text"
    assert points[0].payload["chunk_id"] == "t:1:0"
    assert points[0].payload["source_type"] == "pdf"
