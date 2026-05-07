from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.ai.rag.retriever import HybridRetriever
from src.ai.rag.synthesizer import synthesize_answer
from src.core.config import settings
from src.core.logging import get_logger

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])
logger = get_logger(__name__)


class KnowledgeQueryRequest(BaseModel):
    query: str = Field(min_length=1)
    top_k: int | None = Field(default=None, ge=1, le=settings.rag_hybrid_top_k)


@router.post("/query")
async def query_knowledge(payload: KnowledgeQueryRequest):
    try:
        effective_top_k = payload.top_k or settings.rag_hybrid_top_k
        retriever = HybridRetriever()
        candidates = retriever.retrieve(payload.query)
        result = synthesize_answer(
            payload.query,
            candidates=candidates[:effective_top_k],
        )
        return {
            "answer": result.answer,
            "confidence": result.confidence,
            "sources": [item.model_dump() for item in result.sources],
            "fallback_used": result.fallback_used,
        }
    except Exception as exc:
        logger.exception("Knowledge query failed for query=%r: %s", payload.query, exc)
        return {
            "answer": "Not enough data for a reliable answer. Please review the nearest sources.",
            "confidence": 0.0,
            "sources": [
                {
                    "source_id": "policy:error",
                    "excerpt": "Temporary retrieval-path error; safe fallback returned.",
                    "score": 0.0,
                    "timestamp": "1970-01-01T00:00:00",
                    "page": None,
                }
            ],
            "fallback_used": True,
        }
