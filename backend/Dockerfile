FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend /app/backend
COPY scripts /app/scripts
COPY models /app/models
COPY data/master_creators.csv /app/data/master_creators.csv
COPY data/processed/processed_videos.csv /app/data/processed/processed_videos.csv
COPY data/discovery/unseen_creators_registry.json /app/data/discovery/unseen_creators_registry.json
COPY data/discovery/domain_placements.json /app/data/discovery/domain_placements.json

RUN mkdir -p /app/database

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; port = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health')" || exit 1

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
