# ---- Stage 1: build the React app (frontend/) -------------------------------
# Node is only needed at build time; the runtime image ships the static files.
# Keep in step with NODE_VERSION in .github/workflows/ci.yml (#164)
FROM node:26-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# The blink tests import the worker's core module from app/static/js; tsc -b
# type-checks them during the build and needs its declarations at that path.
COPY app/static/js/eye_blink_core.d.ts /app/static/js/eye_blink_core.d.ts
RUN npm run build

# ---- Stage 2: Python runtime -------------------------------------------------
# Keep in step with PYTHON_VERSION in .github/workflows/ci.yml and render.yaml (#164)
FROM python:3.15-slim

# Install system dependencies required by OpenCV and image handling
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first for caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files and models
COPY . .
# The built React app, served by Flask at /app/* ([O1] #140)
COPY --from=frontend /frontend/dist ./frontend/dist

# The committed models must match their pinned SHA-256, or the build stops ([I6] #211).
RUN python scripts/download_models.py --verify-only

# Code stays owned by root and read-only for the app user; only data/ is writable.
# chmod also clears the read-only bit a Windows build context can carry ([I6] #211).
# data/faces must not be in the image: overlayfs cannot rename a directory from an image
# layer (EXDEV), and a restore renames it. The app creates it on start.
RUN mkdir -p data \
    && groupadd -r appuser && useradd -r -g appuser -d /app appuser \
    && chown -R appuser:appuser data \
    && chmod -R u+rwX,go-rwx data

USER appuser

# Production mode refuses to start without SECRET_KEY, ENCRYPTION_KEY, API_KEY and a
# hashed ADMIN_PASSCODE ([H4] #78, [I6] #211). See docs/deployment.md.
ENV APP_ENV=production
ENV HOST=0.0.0.0
ENV PORT=5000
ENV FLASK_DEBUG=0

EXPOSE 5000

# Mount persistent storage at /app/data (`docker run -v aarvi-data:/app/data ...`) or
# set DATA_DIR to one: it holds the database, encrypted photos and erasure ledger.

# Ready = database answers, data dir writable, models load (GET /api/health/ready).
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health/ready' % os.environ.get('PORT', '5000'), timeout=4)"

# Exec form: gunicorn is PID 1 and receives SIGTERM directly for a graceful stop.
CMD ["gunicorn", "--config", "gunicorn.conf.py", "run:app"]
