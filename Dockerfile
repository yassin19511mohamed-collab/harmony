# Build the frontend, then serve it and the API from one container.
#   docker build -t harmony .
#   docker run -p 8000:8000 -e HARMONY_SECRET_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(48))") harmony
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HARMONY_ENV=production

WORKDIR /srv
RUN useradd --create-home --uid 10001 harmony

COPY backend/ /srv/backend/
RUN pip install --no-cache-dir "/srv/backend[postgres]"

# app/main.py resolves the bundle as <repo>/frontend/dist.
COPY --from=web /web/dist /srv/frontend/dist

RUN mkdir -p /srv/backend/data && chown -R harmony:harmony /srv
USER harmony
WORKDIR /srv/backend

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-server-header"]
