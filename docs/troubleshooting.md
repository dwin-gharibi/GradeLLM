# Troubleshooting

## Local preview

If the console fails to load, check the mapped ports with `docker compose -f docker-compose.yml ps` and include the same overrides you used at startup. The [base stack](preview.md) publishes the console on 3000 and the API on 8000. Test [Django](http://localhost:8000/api/v1/health/) and [the frontend proxy](http://localhost:3000/api/v1/health/) separately. If only the proxy fails, check the frontend logs and its API_UPSTREAM setting. Keep the same hostname throughout sign-in.

If a grade stays queued, check the consumer for its [worker queue](system-design.md#2-pick-a-worker-for-the-whole-run). For imports check **Activity** and assignment mapping. For a missing grade notification check **Active**, assignment scope, subscribed events, workspace policy and release status before resending anything.

## Development and deployment

- **`DockerSandbox` cannot mount `/workspace`**: Ensure `GRADELLM_SANDBOX_WORKDIR_ROOT` is identical on the host and worker container, and the worker runs with the host `docker` group GID.
- **`prod.py` raises `ImproperlyConfigured`**: Ensure `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, and `AWS_STORAGE_BUCKET_NAME` (or `GRADELLM_ALLOW_LOCAL_STORAGE=1`) are set, and `GRADELLM_SANDBOX_PROVIDER` is not `local`.
- **Local `VendorServer` tests return `400 Bad Request` behind a proxy**: Unset `HTTP_PROXY`/`HTTPS_PROXY` or set `NO_PROXY=127.0.0.1,localhost`.
- **Windows `pytest` sandbox tests**: `LocalSandbox` POSIX `RLIMIT_*` and `/bin/sh` process-group tests are skipped or require Linux/WSL/Docker.
