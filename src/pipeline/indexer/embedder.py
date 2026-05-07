from __future__ import annotations

from openai import OpenAI

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)


class Embedder:
    def __init__(
        self,
        dense_model: str = settings.dense_model_name,
        sparse_model: str | None = settings.sparse_model_name,
    ):
        self._dense_model = dense_model
        self._sparse_model = sparse_model
        self._client = OpenAI(
            api_key=settings.embedding_api_key,
            base_url=settings.embedding_base_url,
        )

        if sparse_model:
            logger.warning("Sparse embeddings are disabled; ignoring configured sparse model %s", sparse_model)

    def embed_batch(self, texts: list[str], *, input_type: str = "passage") -> tuple[list[list[float]], None]:
        if not texts:
            return [], None

        response = self._client.embeddings.create(
            model=self._dense_model,
            input=texts,
            encoding_format="float",
            extra_body={
                "input_type": input_type,
                "truncate": settings.embedding_truncate,
            },
        )
        dense_vectors = [item.embedding for item in response.data]
        return dense_vectors, None
