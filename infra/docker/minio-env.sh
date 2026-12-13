#!/bin/sh
set -euC
umask 077
if [ -e .env.minio ]; then echo ".env.minio already exists. Keep the current credentials." >&2; exit 1; fi
docker run --rm --network none --entrypoint python gradellm/backend:dev -c '
import secrets
print("GRADELLM_MINIO_ADMIN=gradellm-admin")
print("GRADELLM_MINIO_PASSWORD=" + secrets.token_hex(32))
print("GRADELLM_MINIO_USER=gradellm-app")
print("GRADELLM_MINIO_SECRET=" + secrets.token_hex(32))
' > .env.minio
echo "Created .env.minio. Keep this file private and backed up."
