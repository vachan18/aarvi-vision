# ---- Stage 1: build the React app (frontend/) -------------------------------
# Node is only needed at build time; the runtime image ships the static files.
# Keep in step with NODE_VERSION in .github/workflows/ci.yml (#164)
FROM node:26-alpine AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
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

# Ensure runtime directories exist and setup non-root user
RUN mkdir -p data/faces models \
    && groupadd -r appuser && useradd -r -g appuser -d /app appuser \
    && chown -R appuser:appuser /app

USER appuser

# Production mode refuses to start without SECRET_KEY, ENCRYPTION_KEY and a hashed
# ADMIN_PASSCODE ([H4] #78). See README "Production mode".
ENV APP_ENV=production
ENV HOST=0.0.0.0
ENV PORT=5000
ENV FLASK_DEBUG=0

EXPOSE 5000

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 run:app"]
