# Configuration Reference

GradeLLM resolves settings in three layers: environment variables (`backend/config/settings/`), tenant configuration (`Configuration` model), and per-assignment overrides.

## Core Django & Database

| Variable | Default | Description |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev` | Settings module (`dev`, `test`, `prod`) |
| `DJANGO_SECRET_KEY` | dev key | Required in `prod` |
| `DJANGO_ALLOWED_HOSTS` | `localhost` | Comma-separated allowed hosts (required in `prod`) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:3000` | Comma-separated CORS origins (required in `prod`) |
| `DATABASE_URL` | `postgres://...` | PostgreSQL 16 connection URL |
| `REDIS_URL` | `redis://localhost:6379/1` | Cache & throttle Redis URL |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Celery broker Redis URL |

## Storage & Sandbox

| Variable | Default | Description |
|---|---|---|
| `AWS_STORAGE_BUCKET_NAME` | `""` | S3-compatible bucket (required in `prod` unless `GRADELLM_ALLOW_LOCAL_STORAGE=1`) |
| `AWS_S3_ENDPOINT_URL` | `""` | Custom S3/MinIO endpoint |
| `GRADELLM_SANDBOX_PROVIDER` | `none` | `none`, `local` (dev only), or `docker` |
| `GRADELLM_SANDBOX_IMAGE` | `gradellm/sandbox:latest` | Container image for `DockerSandbox` |
| `GRADELLM_SANDBOX_WORKDIR_ROOT` | `""` | Shared host path for bind-mounting `/workspace` |

## Frontend

| Variable | Default | Description |
|---|---|---|
| `API_UPSTREAM` | `http://localhost:8000` | Full origin URL of the Django API |
| `TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-*` headers behind ingress/Caddy |
| `PUBLIC_PROTO` | `http` | Public scheme (`https` behind TLS termination) |

## Console and grading controls

Open **Settings → Edit configuration**. Pick an assignment or the organization
and search by a field name such as `grading.seed`. Use the inherited value
to remove an override. Validation and configuration history are available
from the same page. Changes to grading options apply to new runs.

- `console` controls the workspace title, accent, density, run page size,
  dashboard refresh interval, charts and review activity.
- `judges` controls panels, concurrency, stage score sharing and media mode.
- `agents` selects the lead and available subagents. See the
  [interactive testing guide](interactive-testing.md).
- `sandbox` can lower worker resource limits. It cannot enable network access
  on an offline worker or switch the worker to an unisolated provider.
- `integrations` limits events and allowed connectors. Each destination also
  has its own event subscription.

## Personal appearance

Choose the palette icon next to the workspace name in the sidebar to open
**Customize appearance**. On small screens open **Sections** first. Choose
an accent color, compact or comfortable spacing, tinted, outline or bold
navigation icons, and a motion preference. Changes apply immediately in
this browser across workspaces. Other tabs update automatically.

Choose **Workspace** to use the organization's accent or spacing. **Reset
appearance** restores both workspace defaults, tinted icons and device
motion preferences. The separate light, dark and system theme control
remains available. An operating system request to reduce motion takes
precedence over animations.

## Additional delivery options

Create a connection and select its events. Put the token in the credentials
field. Use an HTTPS endpoint that accepts the submitted data. The default
outbound network policy may reject private addresses.

| Connector | Configuration | Credentials |
| --- | --- | --- |
| ntfy | Server root URL in `endpoint_url` and a `topic` | Bearer `token` |
| Gotify | Server root URL in `endpoint_url`, GradeLLM appends `/message` | Application `token` |
| CloudEvents 1.0 | Receiver URL in `endpoint_url` | Bearer `token` |

CloudEvents uses structured JSON, a unique event ID, a tenant-specific
source, and event types such as `org.gradellm.run.completed`. Recipients
should handle repeated deliveries. Review the submitted fields before
connecting a destination to a real organization.
