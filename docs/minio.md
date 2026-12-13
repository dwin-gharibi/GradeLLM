# Use MinIO with the Docker preview

The [MinIO overlay](../docker-compose.minio.yml) lets the GradeLLM API and workers share a private S3 bucket on one development host. Use it to move an existing preview off its media volume or to try object storage with a practice class. PostgreSQL still holds the workspace, submission records, grades and access rules.

The preview uses one server, one Docker volume and HTTP on a Docker network. Losing the host can lose both the database and the files. Keep it private. For a managed deployment, see [other S3-compatible endpoints](#other-s3-compatible-endpoints).

**After migration, always keep the MinIO overlay last.** Use [`gradellm_store`](#build-and-provision) for every start, rebuild, worker recreation and management command. Starting the base file alone can switch services back to the old media volume while PostgreSQL still points to files written only to MinIO. See [rollback](#pause-or-roll-back) before changing stores.

## What goes into the bucket

| Data | Where to find it |
| --- | --- |
| Files saved through normal submission ingestion | Original bytes under `assets/<workspace>/…`, keyed by SHA-256 and filename. Small files may also have text in the database. |
| Assignment archives created in **Exports** | ZIP files under `exports/<workspace>/<job-id>/`. Retention and access still follow the export job. |
| CSV or JSON submission imports | **Preview import** writes no objects. **Confirm import** saves each submitted file's UTF-8 bytes under `assets/<workspace>/…` and keeps its text in PostgreSQL. A single `text` field becomes `answer.txt`. |
| Files inspected or judged in **Judge anything** | Processed for the request. They do not become saved submission objects. Check the chosen judge’s data policy before sharing private work. |
| Storage checks | A temporary object under `health/`. The API writes a byte, reads it back and attempts to delete it. |

The application account can list the bucket and read and write objects under those three prefixes. Its delete permission covers only `exports/` and `health/`. The [provisioning script](../infra/docker/minio-init.sh) disables anonymous access and verifies bucket listing as the application. Keep operator credentials separate from the application account.

**If an import fails**, its database changes roll back. Objects already written may remain. A retry can reuse an object with the same workspace, hash and filename. Preserve those objects until you have checked all asset references and ruled out pending writes. Deleting files by import time alone can break another submission.

## Build and provision

Run the examples from the repository root in the same private shell. Keep the current Compose project name so that PostgreSQL and the legacy media volume stay attached. Check the [preview requirements](deployment.md#docker-preview), including Docker socket permissions and the shared sandbox directory. Allow disk space for both copies of your files.

Build the backend first. The credential generator runs Python inside that image with networking disabled. If you already have `.env.minio`, keep it and skip the generator.

```sh
docker compose -f docker-compose.yml build api frontend sandbox-image
sh infra/docker/minio-env.sh
```

Back up `.env.minio` privately alongside your recovery material. It contains separate owner and application credentials. Avoid sharing shell traces, container inspection output or rendered Compose configuration. Source only the trusted local file you generated.

Run this block again in each new shell. Always include the MinIO overlay last when starting GradeLLM or running management commands against this bucket.

```sh
set -a
. ./.env.minio
set +a
gradellm_store() {
  docker compose -f docker-compose.yml -f docker-compose.minio.yml "$@"
}
```

The default bucket is `gradellm`. To choose a different name, set `GRADELLM_MINIO_BUCKET` consistently before provisioning and on every subsequent start. Use a dedicated bucket. Provisioning changes its access policy.

```sh
gradellm_store build minio
gradellm_store up -d --no-build minio
gradellm_store run --rm --no-deps minio-init
```

Wait for the provisioning command to succeed. The [MinIO console](http://localhost:9101) is available on loopback. Use `GRADELLM_MINIO_ADMIN` and `GRADELLM_MINIO_PASSWORD` from the protected file to inspect the bucket. GradeLLM uses `GRADELLM_MINIO_USER` and `GRADELLM_MINIO_SECRET` at `http://minio:9000` inside Docker. The S3 port is unpublished. Keep using [GradeLLM on port 3000](http://localhost:3000) with your workspace login.

## Prepare the database and media volume

### Existing preview

1. Schedule a period with no submissions, integrations or exports. Pause scheduled intake and wait for uploads to finish. Stop the scheduler, frontend and API.

   ```sh
   gradellm_store stop beat frontend api
   ```

2. Let queued and running tasks finish. Check worker logs and confirm that no other process writes to this database or media volume. Once idle, stop the preview workers.

   ```sh
   gradellm_store stop worker-general worker-runner worker-grader worker-evaluation
   gradellm_store up -d --no-build --wait postgres redis
   ```

3. Take a coordinated backup of PostgreSQL and `media-data` before continuing. Include the new `gradellm-objects` volume if it already has data. Preserve the original volume and project name until you have verified a restore.

### Fresh installation

With a new, empty database, skip the pause and backup of existing data. Start the database and Redis and initialize the database schema before checking references.

```sh
gradellm_store up -d --no-build --wait postgres redis
gradellm_store run --no-deps --rm api python manage.py migrate --noinput
```

## Copy and verify files

The remaining steps apply to both paths. Use an API image matching the database schema. The one-off API container sees the old volume at `/app/mediafiles` and the selected S3 destination. The [migration command](../backend/gradellm/submissions/management/commands/migrate_object_storage.py) checks database references to stored assets and ready export archives. It skips unrelated files on disk and rows without a storage key. Earlier text-only imports, including those made in filesystem mode, remain readable from PostgreSQL without a bucket copy.

Preview the copy first. This reads both stores without writing objects.

```sh
gradellm_store run --no-deps --rm api python manage.py migrate_object_storage
```

Review the totals. To inspect one workspace, append `--tenant my-class` using its slug. The storage setting applies to all workspaces, so finish with an unfiltered verification before reopening access.

| Count | Meaning |
| --- | --- |
| `would_copy` | A local file is available and the destination key is missing. |
| `copied` | The command wrote a missing object and read it back to check its size and SHA-256. |
| `verified` | The destination matched a known digest or local file. |
| `size_only` | A ready export has neither a local copy nor recorded checksum. Only its size could be compared. Check the archive separately. |
| `failed` | A reference failed validation, access or verification. Resolve the reported record before continuing. |

Counts are per database reference. Several submissions can share a key. An unexpected zero on an existing installation is a reason to check the project name, database and workspace filter.

Run each step separately and stop on error. The copy preserves keys, leaves local files and database rows intact, and requests a conditional write only for missing objects. It records the SHA-256 in object metadata. A failed run can leave successfully copied files in place. Correct the cause and repeat the preview.

```sh
gradellm_store run --no-deps --rm api python manage.py migrate_object_storage --apply
gradellm_store run --no-deps --rm api python manage.py migrate_object_storage --verify-only
```

Verification requires every referenced destination object and can run after the local copy is gone. A missing source and destination, checksum mismatch or conflicting object causes a nonzero exit. Preserve both copies when investigating. The command never deletes or replaces an existing object.

## Start and check the application

After successful verification, recreate the application with the base file and MinIO overlay. Use this same start command after a restart.

```sh
gradellm_store up -d --no-build
gradellm_store ps --all
```

1. Check [full API health](http://localhost:8000/api/v1/health/). Look for `"storage": "ok"` under `checks`. A storage failure can still return HTTP 200 with `status` set to `degraded`. The API can cache its storage result for 60 seconds. Readiness and liveness alone do not test the bucket.
2. Open an existing submission and a still-valid assignment archive. Confirm the files match the originals. For a new preview, [create a workspace](http://localhost:3000/signin/new) first.
3. [Grade a practice file](first-evaluation.md). Confirm a new asset appears under the correct workspace and the worker finishes grading. In [Exports](http://localhost:3000/exports), create and download an assignment archive. Open the ZIP and check its contents.
4. To check bulk imports, choose **Submissions** and **Import** in Exports. Preview a practice row with unique text and a new `external_ref`. The preview leaves the bucket unchanged. Select **Review and import**, then **Confirm import**. Verify that `answer.txt` appears under the workspace prefix. Importing a submission does not start grading.

If the probe works but a worker cannot read files, check that every worker was recreated with the same bucket, endpoint, credentials and overlay. For an access error, check the initialization job and policy. If provisioning fails, check `gradellm_store logs minio` and preserve the original credentials.

## Verify intake, grading and download

Use disposable Docker or OpenSandbox test environments and synthetic data. The [backend tests](../backend/tests/test_minio_live.py) check the bytes in object storage. The [browser test](../frontend/e2e/s3-intake.spec.ts) checks the running console, API and worker queues. Each is opt-in. Supply credentials privately to the runner that needs them and keep signed download links out of logs.

### Prepare a read-only inbox

Create a separate private source bucket in `us-east-1`. In an empty fixture directory, prepare exactly these two files, preserving the space, UTF-8 filename and final newlines.

```sh
mkdir -p 'answers/team-1/data'
printf 'Observation 17: sample A reached 42 metres in six minutes.\n' > 'answers/team-1/report 1.md'
printf 'metres,minutes\n42,6\n' > 'answers/team-1/data/اندازه.csv'
```

Use a provisioning account to upload both files with those exact keys at the bucket root. Keep all other objects out of `answers/`. GradeLLM groups the files into one submission for `team-1`.

Give a dedicated reader `s3:ListBucket` limited to the `answers/` prefix and `s3:GetObject` on `answers/*`. Keep the source bucket name and reader ID distinct from GradeLLM’s application bucket and account. Give both test runners these four variables for intake.

| Variable | Value |
| --- | --- |
| `GRADELLM_TEST_SOURCE_ENDPOINT` | S3 API origin reachable from the reader, without a bucket path or credentials. |
| `GRADELLM_TEST_SOURCE_BUCKET` | The inbox bucket name. |
| `GRADELLM_TEST_SOURCE_ID` | The read-only access key ID. |
| `GRADELLM_TEST_SOURCE_SECRET` | The corresponding secret access key. |

### Check storage through the backend

Provision a separate private **test destination**. Its test account needs `s3:ListBucket` for existence checks and `s3:GetObject`, `s3:PutObject` and **`s3:DeleteObject`** on `gradellm-tests/*`. The tests use a unique prefix per tenant. Leave the preview application policy unchanged.

Inject the destination’s `AWS_S3_ENDPOINT_URL`, `AWS_STORAGE_BUCKET_NAME`, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` into a backend test container. `AWS_S3_REGION_NAME` defaults to `us-east-1`. From `backend/`, with the test dependencies installed, run

```sh
GRADELLM_LIVE_MINIO=1 python -m pytest -m live tests/test_minio_live.py -q -rs
```

Expect three passes with the inbox configured. Omitting `GRADELLM_TEST_SOURCE_ENDPOINT` skips the intake case. The suite creates its own test tenants and assignments.

- Intake probes without importing, syncs twice, and checks for one submission, both original files, one graded run and a matching signed ZIP download.
- Bulk import checks that preview writes nothing and confirmed UTF-8 entries with identical content and filenames reuse an object.
- Upload sends a file larger than the inline cache, reads it from a fresh reviewer workspace, verifies the archive and checks that another tenant cannot access the records or mint a link.

The S3 requests are live. Django handles API requests in process and runs Celery tasks eagerly. The upload case scripts the model replies and uses local temporary directories for the read-only reviewer. It exercises file restoration and the agent graph without contacting a model provider or provisioning a remote sandbox.

### Check intake through Chromium

1. Start a disposable preview with MinIO and the four worker services. Approve the exact HTTPS source hostname via `GRADELLM_EGRESS_ALLOW_HOSTS` following the [S3 intake instructions](integrations.md#import-from-an-s3-bucket). Set it in the container environment of both `api` and `worker-general`, for example with a private Compose override between the base and MinIO files. Recreate those services after changes. The backend test’s temporary host approval does not carry over to the running application.
2. In a fresh workspace with **zero runs**, create an assignment with slug `lab` and select a default rubric. A ten-point criterion asking for distance in metres and time in minutes works with a [configured judge](preview.md#choose-a-judge). Leave automatic grading on for intake.
3. In a Playwright container with Chromium, set `E2E_BASE_URL` to the trusted frontend origin reachable from that container (for example, `http://frontend:3000` on the preview network). Supply the four source variables, `GRADELLM_E2E_TENANT` as the workspace slug and `GRADELLM_E2E_KEY` as a temporary workspace API key with `integration.manage`, `analytics.read`, `rubric.read` and `run.read`. Keep the destination credentials on the application services.
4. From `frontend/`, run this single test against the empty workspace.

   ```sh
   GRADELLM_LIVE_S3_INTAKE=1 npm run e2e -- s3-intake.spec.ts --retries=0
   ```

The browser creates a connection, checks for **1 ready to import** and verifies zero runs before **Sync now**. It opens the single completed or review-pending run for `team-1`. The test requests a `run.json` export through the API, waits for the worker and checks the signed ZIP for `manifest.json`.

### Clean up after verification

The backend suite deletes only destination keys it recorded writing. After an interruption, inspect its unique `gradellm-tests/<tenant>/` prefix for leftovers. The browser test attempts to remove its connection even on failure, but leaves the submission, run and archive. Check for a leftover **Practice inbox** connection, let workers finish and retire the disposable workspace and its storage before repeating. Revoke temporary keys. Remove the two inbox objects with the provisioning account once both tests are done. The reader cannot delete them.

## Pause or roll back

After workers finish, use `gradellm_store stop` to keep the containers and volumes. Avoid `down -v` and volume pruning. Keep coordinated backups of the database, object store and credentials outside the host.

**Before the first new write**, if the original media volume still matches the database, stop the MinIO preview and resume the [original base stack](preview.md#start-or-resume). Confirm the existing files open before resuming work.

**After new uploads, submission imports or exports**, starting only the base file can strand those objects. Pause writers and preserve both stores. Restore a matching database and storage backup, or reconcile and verify every new key in the target store before switching. The migration command copies in one direction only.

## Other S3-compatible endpoints

The [Django settings](../backend/config/settings/base.py) select S3 when `AWS_STORAGE_BUCKET_NAME` is set. Supply the same bucket, `AWS_S3_REGION_NAME` and `AWS_S3_ENDPOINT_URL` to all clients. Use the S3 API origin, including the correct scheme and port. Set `AWS_S3_ADDRESSING_STYLE=path` for services that require path-style requests. GradeLLM uses Signature Version 4. Use workload identity where supported or inject `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from a secret manager.

For a cluster, provision a durable private service with TLS, backups and network access from the API and workers. Review the [application permissions](#what-goes-into-the-bucket). Check that the endpoint supports conditional `PutObject` with `If-None-Match: *` and SHA-256 upload checksums before migrating. See the [Helm chart](../infra/helm/gradellm/README.md) or [Kustomize release guide](../infra/k8s/README.md).

## Image provenance

The [preview Dockerfile](../infra/docker/minio.Dockerfile) repackages a Linux amd64 or arm64 MinIO server from the third-party [easybill/minio-builds release RELEASE.2025-10-15T17-29-55Z](https://github.com/easybill/minio-builds/releases/tag/RELEASE.2025-10-15T17-29-55Z) together with the [official MinIO client RELEASE.2025-08-13T08-35-41Z](https://github.com/minio/mc/releases/tag/RELEASE.2025-08-13T08-35-41Z). The build checks both downloads against architecture-specific SHA-256 values. Both release repositories are archived. Review the binaries and their maintenance status before use. The bundled image is intended for private development only.
