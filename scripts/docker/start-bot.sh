#!/bin/sh
set -eu

if [ -z "${TELEGRAM_BOT_TOKEN:-}" ]; then
  echo "TELEGRAM_BOT_TOKEN is not set; bot service will stay idle."
  exec tail -f /dev/null
fi

python /app/scripts/docker/wait-for-services.py postgres:5432 redis:6379 qdrant:6333 api:8000
exec python -m src.bot.telegram_app
