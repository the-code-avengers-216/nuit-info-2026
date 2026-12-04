# DocAgent — one image: FastAPI serves the API and the built React frontend.
#   docker build -t docagent .
#   docker run -p 8000:8000 --env-file backend/.env docagent

# ---------- 1. frontend build ------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /src
COPY package.json package-lock.json ./
COPY frontend/package.json frontend/
RUN npm ci --no-audit --no-fund
COPY frontend frontend
# Same-origin API in the image: no VITE_API_BASE_URL needed.
RUN npm run build

# ---------- 2. runtime ------------------------------------------------------
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATA_DIR=/data \
    PORT=8000

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app:app /data
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

USER app
# Pre-download the local embedding model (ONNX all-MiniLM-L6-v2, ~80 MB) so the container needs no network
# for retrieval. If it fails, the app still runs with BM25-only retrieval and says so in Settings.
RUN python -c "from chromadb.utils.embedding_functions import DefaultEmbeddingFunction as F; F()(['warm-up'])" \
    || echo "WARNING: embedding model not cached; retrieval will be BM25-only unless it can be downloaded at runtime"

COPY --chown=app:app backend backend
COPY --chown=app:app demo demo
COPY --from=web --chown=app:app /src/dist backend/static

WORKDIR /app/backend
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=4)" || exit 1
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
