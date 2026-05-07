# V-Brain — AI Knowledge Extractor & Mentor

A system that converts company Telegram chats and PDF documents into a searchable knowledge base and a Telegram assistant for faster onboarding.

New employees ask questions in the bot and receive grounded answers with source citations based on internal materials.

---

## Recruiter quick read (30 seconds)

- **Problem:** operational knowledge is fragmented across chats and documents.
- **Solution:** end-to-end AI pipeline: ingestion -> PII anonymization -> extraction -> RAG -> Telegram assistant.
- **Outcome:** fast, source-backed answers in chat instead of constant manual mentoring.
- **Engineering scope:** production-style architecture with workers, vector search, admin panel, tests, and CI.

---

## Core capabilities

- Ingests Telegram JSON exports and PDF files via web admin panel
- Performs PII anonymization before LLM/indexing stages
- Extracts structured knowledge units and groups them by topic
- Runs dense retrieval over remotely generated embeddings
- Returns Telegram bot answers with source attribution
- Restricts bot access with Telegram user role whitelist
- Captures answer feedback (thumbs up/down)

---

## Architecture (high level)

```mermaid
flowchart LR
    A["Telegram JSON / PDF"] --> B["FastAPI ingestion API"]
    B --> C["Celery workers"]
    C --> D["PII anonymization"]
    D --> E["Parsing and chunking"]
    E --> F["Remote NVIDIA embeddings"]
    E --> G["Knowledge extraction"]
    F --> H["Qdrant"]
    G --> I["PostgreSQL"]

    J["Telegram user"] --> K["Telegram bot"]
    K --> L["LangGraph orchestration"]
    L --> M["FastAPI retrieval API"]
    M --> H
    M --> I
    L --> N["Grounded answer with citations"]
```

---

## Demo surfaces

### Admin panel

![Sources page](screenshots/admin-sources.png)
![Knowledge review page](screenshots/admin-knowledge.png)
![Users page](screenshots/admin-users.png)
![Analytics page](screenshots/admin-analytics.png)

### Typical reviewer flow

1. Upload a Telegram export or PDF in the admin panel.
2. Let Celery parse, anonymize, chunk, and index the content.
3. Review extracted knowledge items and publish only high-confidence facts.
4. Ask the Telegram bot an onboarding question and receive a grounded answer with source attribution.

### Example product outcome

**Question:** "How do I book a meeting room?"  
**Answer shape:** a concise instruction derived from published knowledge, followed by source references from the indexed corpus.

This repository includes demo-data scripts so the admin panel can be evaluated without internal company data.

---

## Tech stack

**Backend / AI:** Python 3.12, FastAPI, LangGraph, OpenAI-compatible clients  
**Data / Infra:** PostgreSQL, Redis, Celery, Qdrant  
**Ingestion / NLP:** pypdfium2, optional Docling fallback, Presidio, NVIDIA embeddings API  
**Bot / UI:** python-telegram-bot, Jinja2 templates  
**Quality:** pytest, ruff, GitHub Actions

---

## Quick start

### 1. Requirements

- Python 3.12+
- Docker + Docker Compose
- `uv` (`pip install uv`)

### 2. Install dependencies

```bash
uv sync --extra dev
```

### 3. Configure `.env`

Copy `.env.example` to `.env` and fill required values:

```env
LLM_PROVIDER=openai
LLM_MODEL=gpt-4o-mini
LLM_API_KEY=
EMBEDDING_API_KEY=
EMBEDDING_BASE_URL=https://integrate.api.nvidia.com/v1
DENSE_MODEL_NAME=nvidia/llama-nemotron-embed-1b-v2

ADMIN_PASSWORD=
TELEGRAM_BOT_TOKEN=
TELEGRAM_USER_ROLES={}

DATABASE_URL=postgresql+psycopg2://vbrain:vbrain@localhost:5432/vbrain
REDIS_URL=redis://localhost:6379/0
QDRANT_HOST=localhost
QDRANT_PORT=6333
```

`ADMIN_PASSWORD` should be a bcrypt hash (see `.env.example`).

### 4. Start everything with Docker

For the full local stack, including API, Celery worker, Telegram bot container, PostgreSQL, Redis, and Qdrant:

```bash
docker compose up -d
```

The `api` container waits for dependencies and runs migrations automatically on startup.

### 5. Configure `.env` for Docker

When running inside Docker Compose, set these values in `.env`:

```env
KNOWLEDGE_API_BASE_URL=http://api:8000
QDRANT_HOST=qdrant
REDIS_URL=redis://redis:6379/0
DATABASE_URL=postgresql+psycopg2://vbrain:vbrain@postgres:5432/vbrain
UPLOAD_DIR=/app/data/uploads
```

If `TELEGRAM_BOT_TOKEN` is empty, the `bot` container stays idle instead of crash-looping.

### 6. Manual local run (without Docker app services)

```bash
uv run uvicorn src.api.main:app --reload --port 8000

# Celery worker (with macOS fork safety fix)
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES uv run celery -A src.tasks.celery_app worker --pool=solo --loglevel=info

# Telegram bot
uv run python -m src.bot.telegram_app
```

---

## Entry points

- **Admin panel:** `http://localhost:8000/admin`
- **API docs:** `http://localhost:8000/docs`
- **Bot:** Telegram (requires user ID in `TELEGRAM_USER_ROLES`)

---

## Quality checks

```bash
uv run ruff check .
uv run pytest -q
```

CI runs the same checks on push/pull requests:

- `.github/workflows/ci.yml`

---

## Demo Data

To populate the admin panel with demo data (fake users, feedback events, analytics):

```bash
# Create test knowledge items
uv run python scripts/create_test_data.py

# Index knowledge into Qdrant
uv run python scripts/index_knowledge.py

# Add demo users and feedback for analytics
uv run python scripts/add_demo_data.py
```

This will show realistic usage patterns in the admin panel for demonstration purposes.

---

## Engineering decisions

- **PII before LLM/indexing:** chat and document content is anonymized before downstream extraction or retrieval stages.
- **Asynchronous ingestion:** parsing, transcription, extraction, and indexing run in Celery workers to keep the admin API responsive.
- **Remote embeddings contract:** document chunks and user queries are embedded through NVIDIA's hosted `/v1/embeddings` API, so local embedding models are not required on the workstation.
- **Human review gate:** extracted facts land in review before publication, which keeps the bot grounded on curated knowledge instead of raw ingestion output.

---

## Security and MVP constraints

- **PII anonymization** is built into the ingestion pipeline (phones, emails, names are masked)
- **spaCy model:** if `ru_core_news_md` is installed it is used for richer Russian NER; otherwise the app falls back to offline tokenization and keeps regex-based PII masking available
- **Bot access** is restricted to whitelisted Telegram users
- **Data sources** (MVP): Telegram JSON exports and PDF documents
- **Language** primarily Russian, configured in prompts and policies
- **Admin auth** is intentionally lightweight for MVP/local deployment; session storage is not yet designed for multi-admin or distributed deployment
