FROM python:3.12-slim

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
