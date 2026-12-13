# GradeLLM local preview

The [Compose stack](../docker-compose.yml) runs Next.js on port 3000, Django on 8000, PostgreSQL on 5432 and Redis on 6379. It starts four worker services and Celery Beat. Keep this debug installation on a private development host. Its published ports can accept connections from other machines, and the runner can control the Docker daemon.

**Already using MinIO?** Keep `docker-compose.minio.yml` last. Define [`gradellm_store`](minio.md#build-and-provision) in each new shell and use it in place of `docker compose -f docker-compose.yml` throughout this page. Use the same Compose project name and local settings on every start so existing data stays attached.

## Choose a judge

The default judge is `claude`. Provide `ANTHROPIC_API_KEY` in your private environment to use it. For OpenRouter, set `OPENROUTER_API_KEY` and select an installed judge such as `GRADELLM_DEFAULT_JUDGES=or-qwen`. Compose accepts these settings from the shell or the repository's ignored `.env` file. Keep keys out of screenshots, terminal logs and source control.

Review the provider's rates and data policy before sending an answer. Use a practice workspace and check **Judges** for availability. After a run, inspect **Judge arena** for the responding model. The optional `heuristic` judge uses measured signals locally and cannot assess open-ended instructions.

## Start or resume

Run these commands from the repository root. For a local Linux Docker socket, first run `export DOCKER_GROUP_ID="$(stat -c %g /var/run/docker.sock)"`. The runner and daemon must see the same staging directory at `GRADELLM_SANDBOX_ROOT`. The default is `/var/tmp/gradellm-sandbox`.

```sh
docker compose -f docker-compose.yml build api frontend sandbox-image
docker compose -f docker-compose.yml up -d --no-build
docker compose -f docker-compose.yml ps --all
```

The API runs migrations as it starts. The `sandbox-image` preparation container should exit with code 0. On a restart with unchanged images, skip the build. If you use private overrides, include them after the base file and before the MinIO overlay. Check the published ports with `docker compose -f docker-compose.yml ps` using the same overrides.

Open [Sign in](http://localhost:3000/signin) or [create a workspace](http://localhost:3000/signin/new). Compare [API health](http://localhost:8000/api/v1/health/) with the [same request through Next.js](http://localhost:3000/api/v1/health/). If a proxy intercepts local traffic, exclude both loopback addresses and use one hostname throughout the session. For a local port override, substitute the mapped console address throughout these guides.

### Update or pause the stack

Rebuild after frontend changes. When the API is already healthy, update just the console with the same Compose files you used at startup.

```sh
docker compose -f docker-compose.yml build frontend
docker compose -f docker-compose.yml up -d --no-build --no-deps frontend
```

Django reloads mounted source files. After changing grading code, let active jobs finish, then restart the worker services and Beat. Recreate services with `up -d --no-build` to apply environment changes. To pause the stack without deleting its volumes, run `docker compose -f docker-compose.yml stop`.

## Registration and sign-in

Open [Platform sign-in settings](http://localhost:8000/admin/tenancy/platformaccess/1/change/) on the API server. Sign in with a Django superuser or a staff account granted only `tenancy.change_platformaccess`. An administrator of an individual workspace cannot change sign-in for other workspaces. For a new installation without a platform administrator, create one interactively inside the API container.

```sh
docker compose -f docker-compose.yml exec api python manage.py createsuperuser
```

Choose **Enabled**, **Disabled** or **Inherit deployment default**, then **Save**. Reload [sign in](http://localhost:3000/signin) in a private window. Check the effective settings at [auth options](http://localhost:3000/api/auth/options/).

| Setting | Effect when disabled | Deployment default |
| --- | --- | --- |
| Public registration | Visitors cannot create a new workspace. Existing members can sign in. | `GRADELLM_ALLOW_REGISTRATION` |
| Password sign-in | Blocks new password tokens, token refresh, self-registration, password changes and reset links. Existing access tokens last until expiry. | `GRADELLM_ALLOW_PASSWORD_LOGIN` |
| Password reset | Stops recovery requests and redemption of previous reset links. | `GRADELLM_ALLOW_PASSWORD_RESET` |
| API key sign-in in the console | Hides the console key field. Existing service keys still authenticate API requests. | `GRADELLM_ALLOW_KEY_LOGIN` |

All four environment defaults are true. The database stores explicit overrides. To return a setting to its environment value, choose **Inherit**. Django admin access remains available independently. For production, restrict the admin interface to an appropriate management network. Revoke compromised keys under **Members & API keys**.

Password reset links default to `http://localhost:3000`. If you change the public address, set `GRADELLM_CONSOLE_URL` in the API container through a private Compose override and recreate the API. The development mail backend prints messages in the API logs. Treat reset links as private.

## Try a grade

[Grade your first Python solution](first-evaluation.md) walks through a question,
a rubric, a passing and a failing answer, and a test that explains the difference.
Use [Grade work](http://localhost:3000/grade) to record an attempt and a run.
Choose **Existing submission** to evaluate imported work again with different
judges or tests while keeping the same files and attempt.

Use [Judge anything](http://localhost:3000/judge) for a quick second opinion
on pasted text or up to eight files totaling 8 MiB. Check what the file
reader extracted before asking for a score. It can read code, notebook
sources, text PDFs and supported Office documents. Convert legacy Word files
to DOCX and apply OCR to scans first. The offline judge can work with the
available text and facts. Assessing image content requires a configured
visual judge. A dimension check alone cannot assess an image.

![Code editor and grading options](../frontend/public/guides/judging-editor.jpg)

In the code editor use **Ctrl+F** or **⌘F** to find text and press **Esc**,
then **Tab**, to leave. In Grade work, enter solution text to reveal the
filename field. A name such as `solution.py` enables language highlighting
and ensures your test can import the file.

## Connect a class

[Import submissions](http://localhost:3000/integrations?view=catalog&task=import)
from a course or repository. Map the external reference, inspect a source
and choose whether to grade on import. Use **Sync now** for the first import.
Scheduled polling requires an active connection and a running Beat scheduler. Open **Submissions** to inspect the
files or grade one attempt. [Configure result delivery](integrations.md)
with a paused destination first. Keep learner data inside a private workspace.

For an S3 course folder, use a [separate read-only inbox](integrations.md#import-from-an-s3-bucket).
The [MinIO verification guide](minio.md#verify-intake-grading-and-download)
walks through a two-file exercise in a disposable workspace. Use the backend
test to verify the stored bytes and the Chromium test to follow an import
through the running workers to a downloadable archive.

[See the complete product tour](tour.md) · [Explore the API](http://localhost:3000/docs/api)

## Inspect a result

These screenshots use the demo cohort. Open a graded run and select a
criterion to see the evidence behind its points. In **Judge arena**, select
the same criterion and a judge to read that judge's assessment.

| [Score breakdown](assets/screenshots/score-breakdown.jpg) | [Judge arena](assets/screenshots/judge-arena.jpg) |
| --- | --- |
| ![Criterion score and contributions from each evidence source](assets/screenshots/score-breakdown.jpg) | ![Selected judge, points and recorded assessment](assets/screenshots/judge-arena.jpg) |

The [file reader](assets/screenshots/submission-reader.jpg) keeps learner work beside
its file list. In [Compare](assets/screenshots/compare-runs.jpg), the open marker
shows the baseline and the filled marker shows the second run. Each position
represents the fraction of available points earned on that criterion.

## Customize

- Select a layer in an illustration to open its guide. Use **Reduce motion** under appearance or the motion setting on your device. The dashboard links each desk object to its tool.
- **Customize** on the dashboard controls panel order, visibility, and the
  illustration. **Customize appearance** in the toolbar changes accent color,
  shadows, density, motion, and artwork for the browser.
- [Rubrics](assets/screenshots/rubric-library.jpg) lets you edit criteria and scoring
  weights. A protected rubric saves changes to a new version. Review linked
  tests before using that version. The editor identifies reference checks
  that the grader does not evaluate automatically.
- [Role comparison](../frontend/public/guides/roles-comparison.jpg) lets you look up access by task or permission ID. Check privileges before sharing scores or configuring an external service.
- [Settings](assets/screenshots/settings-index.jpg) includes assignment-specific overrides,
  validation and change history. The [Gateway](assets/screenshots/gateway-usage.jpg)
  separates model availability, service keys and call history. External
  providers require deployment credentials.

This development configuration uses debug mode and defaults to a local
media volume. Keep it private. For a public installation, follow the
[deployment guide](deployment.md).
