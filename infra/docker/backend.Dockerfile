# syntax=docker/dockerfile:1.7
FROM docker:27-cli AS dockercli

FROM python:3.11-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 libatomic1 \
        curl \
        tesseract-ocr tesseract-ocr-eng tesseract-ocr-fas tesseract-ocr-ara \
        ffmpeg \
        espeak-ng \
    && rm -rf /var/lib/apt/lists/*

FROM base AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY backend/requirements/ requirements/
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install pip==26.3.1 \
    && /opt/venv/bin/pip install -r requirements/base.txt

FROM base AS runtime
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.prod

COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker

RUN python -c "import vosk" \
    && groupadd --system --gid 1001 gradellm \
    && useradd --system --uid 1001 --gid gradellm --create-home gradellm

WORKDIR /app
COPY --chown=gradellm:gradellm backend/ .
RUN mkdir -p /app/staticfiles /app/mediafiles \
    && chown -R gradellm:gradellm /app/staticfiles /app/mediafiles

USER gradellm
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://localhost:8000/api/v1/health/ || exit 1

CMD ["gunicorn", "config.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "4", \
     "--threads", "4", \
     "--worker-class", "gthread", \
     "--worker-tmp-dir", "/dev/shm", \
     "--max-requests", "2000", \
     "--max-requests-jitter", "400", \
     "--timeout", "120", \
     "--graceful-timeout", "30", \
     "--access-logfile", "-", \
     "--access-logformat", "%(m)s %({gradellm.route}e)s %(s)s %(D)sus", \
     "--error-logfile", "-"]
