#!/bin/sh
set -eu

python /app/scripts/docker/wait-for-services.py postgres:5432 redis:6379 qdrant:6333 api:8000
exec celery -A src.tasks.celery_app worker --pool=solo --loglevel=info
