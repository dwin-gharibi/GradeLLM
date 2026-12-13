# Contributing to GradeLLM

Start with the [Docker preview](docs/preview.md) or the [development setup](docs/setup.md). Check the [grading pipeline](docs/system-design.md) before changing how a submission earns points.

## Development tools

1. Install the [backend dependencies](backend/README.md) with Python 3.11 or newer.
2. Use Node 22 and `npm ci` in [frontend](frontend/README.md).
3. Run `pre-commit install` from the repository root.

For documentation changes, follow the [guide checklist](docs/README.md#edit-a-guide) and [screenshot guide](docs/tour.md#refresh-these-screenshots).

## Local files

Use `.scratch/` for one-off scripts, upload receipts and notes. Keep learner data and keys outside the checkout. Git ignores local files by name and Docker excludes them from the application build context.

| Work in progress | When ready to share |
| --- | --- |
| `probe.local.py` or `probe.scratch.py` | Move reusable code into the component that uses it. Keep migrations, tests and load tools under version control. |
| `docs/drafts/`, `*.draft.md` or `*.local.md` | Publish the guide under `docs/` and check its links. The same suffixes work for `.rst` files. |
| `docs/_build/`, `docs/site/` or `docs/assets/guide-frames/` | Commit the finished illustrations, diagrams and reviewed light-theme screenshots in their published locations. |

Use `git check-ignore -v <path>` to find the rule hiding a new file. For personal naming conventions, add a rule to `.git/info/exclude`.

## Checks before opening a pull request

Start at the repository root.

```bash
# Backend
cd backend
ruff check gradellm config tests
ruff format --check gradellm config tests
mypy --follow-imports=silent gradellm/judges/pipeline.py gradellm/judges/providers/agentic.py gradellm/integrations/egress.py gradellm/integrations/providers/delivery.py
python manage.py makemigrations --check --dry-run
pytest

# Security (local pre-PR)
cd ..
./infra/scripts/scan-secrets.sh --untracked
./infra/scripts/check-compose.sh
cd backend
DJANGO_SETTINGS_MODULE=config.settings.prod \
  DJANGO_SECRET_KEY=ci-dummy-not-a-secret-0123456789 \
  DJANGO_ALLOWED_HOSTS=gradellm.example.edu \
  DATABASE_URL=postgres://gradellm:gradellm@localhost:5432/gradellm \
  CELERY_BROKER_URL=redis://localhost:6379/0 \
  REDIS_URL=redis://localhost:6379/1 \
  CORS_ALLOWED_ORIGINS=https://gradellm.example.edu \
  AWS_STORAGE_BUCKET_NAME=gradellm-submissions \
  python manage.py check --deploy --fail-level WARNING --tag security

# Frontend
cd ../frontend
npm run lint
npx tsc --noEmit
npx prettier --check "src/**/*.{ts,tsx,css}"
npm test
npm run build
npx playwright test
```

## Scoring changes

Workers, rules, sandboxes, and judges only emit `Evidence`; only the aggregator (`gradellm/scoring/aggregator.py`) computes `Grade`. Every bug fix or security hardening PR must include a regression test.
