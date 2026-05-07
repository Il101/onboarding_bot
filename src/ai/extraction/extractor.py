from __future__ import annotations

import json
from collections import defaultdict
from typing import Iterable

from src.ai.extraction.publish_policy import should_publish_knowledge
from src.ai.extraction.schemas import KnowledgeUnit
from src.ai.llm_client import llm_chat
from src.core.logging import get_logger

logger = get_logger(__name__)

_EXTRACTION_SYSTEM_PROMPT = """\
You are a knowledge analyst. Your task is to extract structured business knowledge from text.

For each explicit fact, instruction, or process, return an object:
{
  "fact": "specific fact or step-by-step instruction (1-3 sentences)",
  "topic": "topic in English (Sales | Support | CRM | Onboarding | Operations | Finance | Tech | Other)",
  "confidence": 0.0-1.0
}

Rules:
- Include only specific, reusable knowledge
- Do NOT include casual chat, greetings, or opinions
- If there is no knowledge, return an empty array []
- Return strict JSON array only, no commentary
"""

_EXTRACTION_REPAIR_PROMPT = """\
You repair malformed JSON produced by another model.

Return a strict JSON array only.
Do not add commentary.
Do not wrap in markdown fences.
If the content cannot be repaired into a valid array of objects, return [].
"""


def _clean_json_text(response: str) -> str:
    return response.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()


def _try_parse_json_array(response: str) -> list[dict] | None:
    cleaned = _clean_json_text(response)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, list) else None
    except json.JSONDecodeError:
        pass

    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start != -1 and end != -1 and end > start:
        candidate = cleaned[start : end + 1]
        try:
            parsed = json.loads(candidate)
            return parsed if isinstance(parsed, list) else None
        except json.JSONDecodeError:
            return None
    return None


def _repair_json_array(response: str, source_id: str) -> list[dict]:
    try:
        repaired = llm_chat(
            messages=[
                {"role": "system", "content": _EXTRACTION_REPAIR_PROMPT},
                {"role": "user", "content": response},
            ],
            temperature=0.0,
            max_tokens=1200,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM extraction repair failed for source %s: %s", source_id, exc)
        return []

    repaired_units = _try_parse_json_array(repaired)
    return repaired_units or []


def _extract_from_chunk(chunk: dict) -> list[dict]:
    """Call LLM to extract knowledge units from a single chunk."""
    text = chunk.get("text", "").strip()
    if not text or len(text) < 50:  # Skip very short chunks
        return []

    source_id = chunk.get("metadata", {}).get("source_id", "unknown")
    timestamp = chunk.get("metadata", {}).get("date_range") or chunk.get("metadata", {}).get("timestamp")
    page = chunk.get("metadata", {}).get("page")
    if page is None:
        page = chunk.get("metadata", {}).get("chunk_index")

    try:
        response = llm_chat(
            messages=[
                {"role": "system", "content": _EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": text},
            ],
            temperature=0.1,
            max_tokens=1000,
        )
        raw_units = _try_parse_json_array(response)
        if raw_units is None:
            raw_units = _repair_json_array(response, source_id)
    except Exception as exc:
        logger.warning("LLM extraction failed for source %s: %s", source_id, exc)
        return []

    if not isinstance(raw_units, list):
        return []

    # Attach source attribution to each extracted unit
    enriched: list[dict] = []
    for unit in raw_units:
        if not isinstance(unit, dict):
            continue
        source_ref: dict = {"source_id": source_id, "excerpt": text[:200]}
        if timestamp:
            source_ref["timestamp"] = str(timestamp)
        elif page is not None:
            source_ref["page"] = int(page)
        else:
            source_ref["timestamp"] = "1970-01-01T00:00:00"
        unit["source_refs"] = [source_ref]
        enriched.append(unit)

    return enriched


def group_units_by_topic(units: Iterable[KnowledgeUnit]) -> dict[str, list[KnowledgeUnit]]:
    grouped: dict[str, list[KnowledgeUnit]] = defaultdict(list)
    for unit in units:
        grouped[unit.topic].append(unit)
    return {topic: grouped[topic] for topic in sorted(grouped)}


def extract_knowledge_units(
    chunks: list[dict],
    *,
    extraction_outputs: list[list[dict]] | None = None,
) -> dict[str, list[KnowledgeUnit]]:
    # If extraction_outputs not provided — run real LLM extraction
    if extraction_outputs is None:
        logger.info("Running LLM knowledge extraction on %d chunks", len(chunks))
        extraction_outputs = [_extract_from_chunk(chunk) for chunk in chunks]

    all_units: list[KnowledgeUnit] = []
    publishable: list[KnowledgeUnit] = []
    review_needed: list[KnowledgeUnit] = []

    for chunk_output in extraction_outputs:
        for candidate in chunk_output:
            try:
                unit = KnowledgeUnit.model_validate(candidate)
                all_units.append(unit)
            except Exception as exc:
                logger.warning("Skipping invalid knowledge unit: %s — %s", candidate, exc)

    for unit in all_units:
        decision = should_publish_knowledge(unit)
        if decision.publish:
            publishable.append(unit)
        else:
            review_needed.append(unit)

    logger.info(
        "Extraction complete: total=%d publishable=%d review_needed=%d",
        len(all_units),
        len(publishable),
        len(review_needed),
    )

    return {
        "all_units": all_units,
        "publishable": publishable,
        "review_needed": review_needed,
    }
