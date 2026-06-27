from __future__ import annotations

from src.ai.extraction.extractor import extract_knowledge_units, group_units_by_topic
from src.ai.sop.generator import generate_sop_for_topic
from src.core.logging import get_logger
from src.pipeline.indexer.knowledge_writer import index_knowledge_units
from src.tasks.celery_app import celery_app

logger = get_logger(__name__)


def _dump_unit(unit) -> dict:
    return unit.model_dump(mode="json")


def _dump_grouped_units(grouped_units: dict[str, list]) -> dict[str, list[dict]]:
    return {topic: [_dump_unit(unit) for unit in units] for topic, units in grouped_units.items()}


@celery_app.task(bind=True, autoretry_for=(Exception,), max_retries=3)
def extract_knowledge_task(
    self,
    source_id: str,
    chunks: list[dict],
    extraction_outputs: list[list[dict]] | None = None,
    index_writer=index_knowledge_units,
):
    try:
        self.update_state(state="PROGRESS", meta={"stage": "extracting", "progress": 20})
        result = extract_knowledge_units(chunks, extraction_outputs=extraction_outputs)

        self.update_state(state="PROGRESS", meta={"stage": "validating", "progress": 40})
        all_units = result["all_units"]

        self.update_state(state="PROGRESS", meta={"stage": "gating", "progress": 60})
        publishable = result["publishable"]
        review_needed = result["review_needed"]

        import json

        from src.api.deps import SessionLocal
        from src.models.knowledge_item import KnowledgeItem, KnowledgeStatus

        db = SessionLocal()
        try:
            for unit in all_units:
                db_item = KnowledgeItem(
                    fact=unit.fact,
                    topic=unit.topic,
                    confidence=unit.confidence,
                    source_refs=json.dumps([r.model_dump() for r in unit.source_refs]),
                    status=KnowledgeStatus.PUBLISHED if unit in publishable else KnowledgeStatus.PENDING
                )
                db.add(db_item)
                db.flush()
                unit.db_id = db_item.id
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error("Failed to save knowledge items to DB: %s", e)
        finally:
            db.close()

        self.update_state(state="PROGRESS", meta={"stage": "grouping", "progress": 80})
        grouped = group_units_by_topic(publishable)
        grouped_payload = _dump_grouped_units(grouped)

        indexed_count = index_writer(publishable)
        if grouped:
            generate_sop_task.delay(source_id=source_id, grouped_units=grouped_payload)

        self.update_state(state="PROGRESS", meta={"stage": "completed", "progress": 100})
        return {
            "status": "completed",
            "source_id": source_id,
            "all_units_count": len(all_units),
            "publishable_count": len(publishable),
            "review_needed_count": len(review_needed),
            "indexed_count": indexed_count,
            "grouped_topics": list(grouped.keys()),
            "grouped": grouped_payload,
            "publishable": [_dump_unit(unit) for unit in publishable],
            "review_needed": [_dump_unit(unit) for unit in review_needed],
        }
    except Exception as exc:
        logger.error("Knowledge extraction failed for source %s: %s", source_id, exc)
        self.update_state(state="FAILURE", meta={"error": str(exc)})
        raise


@celery_app.task(bind=True, autoretry_for=(Exception,), max_retries=3)
def generate_sop_task(self, source_id: str, grouped_units: dict[str, list[dict]]):
    try:
        from src.ai.extraction.schemas import KnowledgeUnit

        self.update_state(state="PROGRESS", meta={"stage": "generating", "progress": 50})
        topic_results = []
        for topic, units in grouped_units.items():
            parsed_units = [KnowledgeUnit.model_validate(unit) for unit in units]
            topic_result = generate_sop_for_topic(topic, parsed_units)
            if topic_result.get("sources"):
                topic_result["sources"] = [source.model_dump(mode="json") for source in topic_result["sources"]]
            topic_results.append(topic_result)
        self.update_state(state="PROGRESS", meta={"stage": "completed", "progress": 100})
        return {
            "status": "completed",
            "source_id": source_id,
            "topics": topic_results,
        }
    except Exception as exc:
        logger.error("SOP generation failed for source %s: %s", source_id, exc)
        self.update_state(state="FAILURE", meta={"error": str(exc)})
        raise
