from __future__ import annotations

from qdrant_client import QdrantClient

from src.api.deps import SessionLocal
from src.core.config import settings
from src.core.logging import get_logger
from src.models.ingest_job import IngestJob
from src.models.source import IngestStatus, Source
from src.pipeline.anonymizer.engine import anonymize_text, create_analyzer, create_anonymizer
from src.pipeline.chunker.telegram_chunker import chunk_telegram_messages
from src.pipeline.chunker.text_chunker import chunk_text
from src.pipeline.filters.noise import filter_messages
from src.pipeline.indexer.embedder import Embedder
from src.pipeline.indexer.qdrant_store import QdrantStore
from src.pipeline.parsers.pdf import extract_pdf_text
from src.pipeline.parsers.telegram import parse_telegram_export
from src.pipeline.parsers.voice import transcribe_voice_messages
from src.tasks.celery_app import celery_app
from src.tasks.knowledge import extract_knowledge_task

logger = get_logger(__name__)


def _validate_source_id(source_id: str) -> str:
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("Invalid source_id for dispatch payload")
    return source_id.strip()


def _validate_chunks_for_dispatch(chunks: list[dict]) -> None:
    for idx, chunk in enumerate(chunks):
        if not isinstance(chunk, dict):
            raise ValueError(f"Invalid chunk payload at index {idx}: expected dict")
        if not isinstance(chunk.get("text"), str):
            raise ValueError(f"Invalid chunk payload at index {idx}: missing text")
        if not isinstance(chunk.get("metadata"), dict):
            raise ValueError(f"Invalid chunk payload at index {idx}: missing metadata")


def _serialize_chunks_for_extraction(chunks: list[dict]) -> list[dict]:
    serialized: list[dict] = []
    for chunk in chunks:
        serialized.append({"text": chunk["text"], "metadata": dict(chunk["metadata"])})
    return serialized


def _vector_to_list(vector) -> list[float]:
    if hasattr(vector, "tolist"):
        return list(vector.tolist())
    return list(vector)


def _sync_ingest_tracking(
    *,
    source_id: str,
    task_id: str | None,
    source_status: IngestStatus | None = None,
    job_status: str | None = None,
    current_stage: str | None = None,
    progress: int | None = None,
    messages_count: int | None = None,
    chunks_indexed: int | None = None,
    error_message: str | None = None,
    result: dict | None = None,
    error: str | None = None,
) -> None:
    db = SessionLocal()
    try:
        source = db.query(Source).filter(Source.id == source_id).first()
        if source:
            if source_status is not None:
                source.status = source_status
            if messages_count is not None:
                source.messages_count = messages_count
            if chunks_indexed is not None:
                source.chunks_indexed = chunks_indexed
            if error_message is not None:
                source.error_message = error_message

        job = None
        if task_id:
            job = (
                db.query(IngestJob)
                .filter(IngestJob.source_id == source_id, IngestJob.celery_task_id == task_id)
                .order_by(IngestJob.created_at.desc())
                .first()
            )
        if job:
            if job_status is not None:
                job.status = job_status
            if current_stage is not None:
                job.current_stage = current_stage
            if progress is not None:
                job.progress = progress
            if result is not None:
                job.result = result
            if error is not None:
                job.error = error

        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.error("Failed to sync ingest tracking for source %s: %s", source_id, exc)
    finally:
        db.close()


def _record_progress(task, *, source_id: str, stage: str, progress: int) -> None:
    task.update_state(state="PROGRESS", meta={"stage": stage, "progress": progress})
    _sync_ingest_tracking(
        source_id=source_id,
        task_id=task.request.id,
        source_status=IngestStatus.PROCESSING,
        job_status="PROGRESS",
        current_stage=stage,
        progress=progress,
        error_message=None,
        error=None,
    )


@celery_app.task(bind=True, autoretry_for=(Exception,), max_retries=3)
def ingest_telegram(self, source_id: str, json_path: str, voice_dir: str):
    try:
        source_id = _validate_source_id(source_id)
        _record_progress(self, source_id=source_id, stage="parsing", progress=10)
        messages = parse_telegram_export(json_path)

        _record_progress(self, source_id=source_id, stage="transcribing", progress=20)
        messages = transcribe_voice_messages(messages, voice_dir)

        _record_progress(self, source_id=source_id, stage="anonymizing", progress=35)
        analyzer = create_analyzer()
        anonymizer = create_anonymizer()
        for msg in messages:
            msg.text = anonymize_text(msg.text, analyzer, anonymizer)

        _record_progress(self, source_id=source_id, stage="filtering", progress=50)
        messages = filter_messages(messages)

        _record_progress(self, source_id=source_id, stage="chunking", progress=65)
        chunks = chunk_telegram_messages(messages)

        _record_progress(self, source_id=source_id, stage="indexing", progress=80)
        embedder = Embedder()
        store = QdrantStore(QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port))

        for chunk in chunks:
            if not isinstance(chunk.get("metadata"), dict):
                raise ValueError("Invalid chunk payload: missing metadata")
            chunk["metadata"]["source_id"] = source_id

        texts = [c["text"] for c in chunks]
        dense_vectors, sparse_vectors = embedder.embed_batch(texts, input_type="passage")
        if dense_vectors:
            first_dense = _vector_to_list(dense_vectors[0])
            store.ensure_collection(dense_size=len(first_dense), with_sparse=bool(sparse_vectors))

        for i, chunk in enumerate(chunks):
            chunk["dense_vector"] = _vector_to_list(dense_vectors[i])
            chunk["sparse_vector"] = sparse_vectors[i] if sparse_vectors else None
            chunk["id"] = f"telegram:{source_id}:{i}"

        count = store.upsert_chunks(chunks)
        dispatch_chunks = _serialize_chunks_for_extraction(chunks)
        _validate_chunks_for_dispatch(dispatch_chunks)
        extract_knowledge_task.delay(source_id=source_id, chunks=dispatch_chunks)
        result = {"status": "completed", "messages_processed": len(messages), "chunks_indexed": count}
        _sync_ingest_tracking(
            source_id=source_id,
            task_id=self.request.id,
            source_status=IngestStatus.COMPLETED,
            job_status="SUCCESS",
            current_stage="completed",
            progress=100,
            messages_count=len(messages),
            chunks_indexed=count,
            error_message="",
            result=result,
            error="",
        )
        return result
    except Exception as exc:
        logger.error("Ingestion failed for source %s: %s", source_id, exc)
        _sync_ingest_tracking(
            source_id=source_id,
            task_id=self.request.id,
            source_status=IngestStatus.FAILED,
            job_status="FAILURE",
            current_stage="failed",
            error_message=str(exc),
            error=str(exc),
        )
        raise


@celery_app.task(bind=True, autoretry_for=(Exception,), max_retries=3)
def ingest_pdf(self, source_id: str, file_path: str):
    try:
        source_id = _validate_source_id(source_id)
        _record_progress(self, source_id=source_id, stage="parsing", progress=15)
        markdown = extract_pdf_text(file_path)

        _record_progress(self, source_id=source_id, stage="anonymizing", progress=30)
        analyzer = create_analyzer()
        anonymizer = create_anonymizer()
        markdown = anonymize_text(markdown, analyzer, anonymizer)

        _record_progress(self, source_id=source_id, stage="chunking", progress=50)
        text_chunks = chunk_text(markdown)
        chunks = []
        for idx, chunk in enumerate(text_chunks):
            chunks.append(
                {"text": chunk, "metadata": {"source_type": "pdf", "source_id": source_id, "chunk_index": idx}}
            )

        _record_progress(self, source_id=source_id, stage="indexing", progress=75)
        embedder = Embedder()
        store = QdrantStore(QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port))

        texts = [c["text"] for c in chunks]
        dense_vectors, sparse_vectors = embedder.embed_batch(texts, input_type="passage")
        if dense_vectors:
            first_dense = _vector_to_list(dense_vectors[0])
            store.ensure_collection(dense_size=len(first_dense), with_sparse=bool(sparse_vectors))
        for i, chunk in enumerate(chunks):
            chunk["dense_vector"] = _vector_to_list(dense_vectors[i])
            chunk["sparse_vector"] = sparse_vectors[i] if sparse_vectors else None
            chunk["id"] = f"pdf:{source_id}:{i}"

        count = store.upsert_chunks(chunks)
        dispatch_chunks = _serialize_chunks_for_extraction(chunks)
        _validate_chunks_for_dispatch(dispatch_chunks)
        extract_knowledge_task.delay(source_id=source_id, chunks=dispatch_chunks)
        result = {"status": "completed", "chunks_indexed": count}
        _sync_ingest_tracking(
            source_id=source_id,
            task_id=self.request.id,
            source_status=IngestStatus.COMPLETED,
            job_status="SUCCESS",
            current_stage="completed",
            progress=100,
            chunks_indexed=count,
            error_message="",
            result=result,
            error="",
        )
        return result
    except Exception as exc:
        logger.error("PDF ingestion failed for source %s: %s", source_id, exc)
        _sync_ingest_tracking(
            source_id=source_id,
            task_id=self.request.id,
            source_status=IngestStatus.FAILED,
            job_status="FAILURE",
            current_stage="failed",
            error_message=str(exc),
            error=str(exc),
        )
        raise
