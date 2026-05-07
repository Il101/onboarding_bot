FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.8.15 /uv /uvx /bin/

COPY pyproject.toml uv.lock alembic.ini ./
COPY alembic ./alembic
COPY src ./src
COPY scripts/docker ./scripts/docker
COPY .env.example ./.env.example

RUN uv sync --frozen --no-dev
RUN ./.venv/bin/python -m spacy download ru_core_news_md

ENV PATH="/app/.venv/bin:$PATH"

RUN chmod +x /app/scripts/docker/*.sh

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
