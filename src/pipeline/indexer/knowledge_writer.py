from __future__ import annotations

from qdrant_client import QdrantClient

from src.ai.extraction.schemas import KnowledgeUnit
from src.core.config import settings
from src.pipeline.indexer.embedder import Embedder
from src.pipeline.indexer.qdrant_store import QdrantStore


def _vector_to_list(vector: object) -> list[float]:
    if hasattr(vector, "tolist"):
        return vector.tolist()
    return list(vector)


def index_knowledge_units(
    units: list[KnowledgeUnit],
    store: QdrantStore | None = None,
    embedder: Embedder | None = None,
) -> int:
    if not units:
        return 0

    qdrant_store = store or QdrantStore(QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port))
    embedder_instance = embedder or Embedder(
        dense_model=settings.dense_model_name,
        sparse_model=settings.sparse_model_name,
    )
    texts = [unit.fact for unit in units]
    dense_vectors, sparse_vectors = embedder_instance.embed_batch(texts, input_type="passage")
    if hasattr(qdrant_store, "ensure_collection") and dense_vectors:
        qdrant_store.ensure_collection(
            dense_size=len(_vector_to_list(dense_vectors[0])),
            with_sparse=bool(sparse_vectors),
        )

    import uuid
    chunks: list[dict] = []
    for idx, unit in enumerate(units):
        ref = unit.source_refs[0] if unit.source_refs else None
        
        if unit.db_id is not None:
            chunk_id = unit.db_id
        else:
            # Fallback for old scripts that don't have db_id
            chunk_id = str(uuid.uuid5(uuid.NAMESPACE_OID, f"{unit.topic}:{unit.fact}"))
            
        chunks.append(
            {
                "id": chunk_id,
                "text": unit.fact,
                "dense_vector": _vector_to_list(dense_vectors[idx]),
                "sparse_vector": sparse_vectors[idx] if sparse_vectors else None,
                "metadata": {
                    "source_id": ref.source_id if ref else "unknown",
                    "excerpt": ref.excerpt if ref else unit.fact[:200],
                    "timestamp": ref.timestamp if ref else "1970-01-01T00:00:00",
                    "page": ref.page if ref else None,
                    "topic": unit.topic,
                    "confidence": unit.confidence,
                },
            }
        )

    return qdrant_store.upsert_chunks(chunks)
