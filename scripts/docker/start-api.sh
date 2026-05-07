#!/bin/sh
set -eu

python /app/scripts/docker/wait-for-services.py postgres:5432 redis:6379 qdrant:6333
alembic upgrade head
exec uvicorn src.api.main:app --host 0.0.0.0 --port 8000
