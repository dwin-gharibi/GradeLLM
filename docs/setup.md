# Local development

To try GradeLLM in Docker, start the [local preview](preview.md) and follow the [first evaluation](first-evaluation.md). The commands below cover local development and a separate Compose setup. Use a disposable database when running tests.

## Prerequisites

- Make and uv for the setup commands below. The Makefile requests Python 3.11.
- **Node.js** 22+ and **npm**
- **Docker & Docker Compose** (for Postgres 16, Redis 7, and `DockerSandbox`)
- Install `tesseract-ocr` for OCR or `ffmpeg` for audio and video.

## Create a practice workspace

```bash
make setup        # creates backend/.venv and installs backend + frontend deps
make migrate      # applies Django migrations
make seed         # creates the demo workspace and grades the bundled exercise
make test         # runs backend pytest suite
```

Run the seed command only in a development environment. It selects local execution for the bundled exercise and preserves an existing demo workspace. Running it again reports that the tenant already exists. Use `--reset` on `seed_demo` only when you intend to delete that workspace and its records.

## Run the full stack with Docker Compose

```bash
test -e .env || cp .env.example .env
make check-compose
make up           # Postgres, Redis, API, 4 worker pools, beat, frontend
```

Check the [local setup guide](preview.md#choose-a-judge) for provider settings, Docker socket access and service ports. To include Prometheus, Grafana and Alertmanager, start Compose with the monitoring overlay.

```bash
docker compose -f docker-compose.yml -f docker-compose.observability.yml up -d
```

## Run the frontend against a local API

```bash
cd frontend
npm ci
API_UPSTREAM=http://localhost:8000 npm run dev
```
