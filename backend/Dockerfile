# Kavach FastAPI Backend — Production Container (Render / Managed Docker PaaS)
# Build context: backend/ (e.g. `docker build -t kavach-backend backend/`)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

# Minimal OS runtime libraries for opencv-python-headless and Pillow.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Run strictly as an unprivileged user.
RUN groupadd --system --gid 10001 kavach \
    && useradd --system --uid 10001 --gid kavach --home-dir /app --shell /usr/sbin/nologin kavach

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy runtime packages only (never .env, tests, local databases, or credentials).
COPY --chown=kavach:kavach app/ ./app/
COPY --chown=kavach:kavach scripts/ ./scripts/

USER kavach

EXPOSE 8000

# `exec` ensures Uvicorn runs as PID 1 and receives SIGTERM directly for graceful shutdown.
# Proxy header forwarding is intentionally NOT enabled by default until hop count is verified.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-graceful-shutdown 15"]
