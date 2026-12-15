# Serves the item kNN model (ADR-0004). The model file is mounted at runtime, never baked in:
#   docker build -t music-recsys .
#   docker run -p 8000:8000 -v "$PWD/models:/models" music-recsys
# Accounts (ADR-0007) live in /home/app/data; mount a volume there to keep them:
#   -v music-recsys-data:/home/app/data
FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[serve]" && useradd --create-home app
USER app

ENV MUSIC_RECSYS_MODEL=/models/knn30d.npz \
    MUSIC_RECSYS_DB=/home/app/data/app.db
EXPOSE 8000
CMD ["uvicorn", "music_recsys.api:app", "--host", "0.0.0.0", "--port", "8000"]
