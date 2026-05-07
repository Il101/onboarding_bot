import uuid

from qdrant_client import QdrantClient, models
from qdrant_client.models import SparseVectorParams


class QdrantStore:
    COLLECTION_NAME = "knowledge"

    def __init__(self, client: QdrantClient):
        self.client = client

    @staticmethod
    def _normalize_point_id(raw_id: str | int) -> str | int:
        if isinstance(raw_id, int):
            return raw_id
        try:
            return str(uuid.UUID(str(raw_id)))
        except (TypeError, ValueError):
            return str(uuid.uuid5(uuid.NAMESPACE_URL, str(raw_id)))

    @staticmethod
    def _extract_dense_size(collection_info) -> int | None:
        vectors = getattr(getattr(collection_info, "config", None), "params", None)
        vectors = getattr(vectors, "vectors", None)
        if isinstance(vectors, dict):
            dense = vectors.get("dense")
            return getattr(dense, "size", None)
        return getattr(vectors, "size", None)

    def ensure_collection(self, dense_size: int = 1024, *, with_sparse: bool = False):
        create_kwargs = dict(
            collection_name=self.COLLECTION_NAME,
            vectors_config={
                "dense": models.VectorParams(
                    size=dense_size,
                    distance=models.Distance.COSINE,
                    hnsw_config=models.HnswConfigDiff(m=16, ef_construct=100),
                )
            },
        )
        if with_sparse:
            create_kwargs["sparse_vectors_config"] = {
                "sparse": SparseVectorParams(
                    index=models.SparseIndexParams(),
                )
            }

        if not self.client.collection_exists(self.COLLECTION_NAME):
            self.client.create_collection(**create_kwargs)
            return

        collection_info = self.client.get_collection(self.COLLECTION_NAME)
        current_dense_size = self._extract_dense_size(collection_info)
        if current_dense_size == dense_size:
            return

        self.client.delete_collection(self.COLLECTION_NAME)
        self.client.create_collection(**create_kwargs)

    def upsert_chunks(self, chunks: list[dict]) -> int:
        points = []
        for chunk in chunks:
            raw_id = chunk["id"]
            vectors = {"dense": chunk["dense_vector"]}
            sparse_vector = chunk.get("sparse_vector")
            if sparse_vector is not None:
                vectors["sparse"] = models.SparseVector(
                    indices=sparse_vector.indices,
                    values=sparse_vector.values,
                )
            points.append(
                models.PointStruct(
                    id=self._normalize_point_id(raw_id),
                    vector=vectors,
                    payload={"text": chunk["text"], "chunk_id": str(raw_id), **chunk["metadata"]},
                )
            )
        self.client.upsert(self.COLLECTION_NAME, points=points)
        return len(points)

    def delete_by_source(self, source_id: str):
        self.client.delete(
            self.COLLECTION_NAME,
            models.Filter(
                must=[
                    models.FieldCondition(
                        key="source_id",
                        match=models.MatchValue(value=source_id),
                    )
                ]
            ),
        )
