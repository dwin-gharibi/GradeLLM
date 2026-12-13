#!/bin/sh
set -eu
umask 077
bucket=${AWS_STORAGE_BUCKET_NAME:?}
case "$bucket" in ""|*[!a-z0-9-]*) echo "Use a lowercase bucket name with letters, digits or hyphens." >&2; exit 1;; esac
: "${MINIO_ROOT_USER:?}" "${MINIO_ROOT_PASSWORD:?}" "${AWS_ACCESS_KEY_ID:?}" "${AWS_SECRET_ACCESS_KEY:?}"
export MC_CONFIG_DIR="$(mktemp -d)"
trap 'rm -rf "$MC_CONFIG_DIR"' EXIT
retries=45
until mc alias set store "${AWS_S3_ENDPOINT_URL:?}" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null 2>&1; do
  retries=$((retries - 1))
  if [ "$retries" -eq 0 ]; then echo "MinIO is unavailable or refused the provisioning account." >&2; exit 1; fi
  sleep 1
done
mc mb --ignore-existing "store/$bucket"
mc anonymous set none "store/$bucket"
cat >"$MC_CONFIG_DIR/policy.json" <<EOF
{
  "Version":"2012-10-17",
  "Statement":[
    {"Effect":"Allow","Action":["s3:GetBucketLocation","s3:ListBucket","s3:ListBucketMultipartUploads"],"Resource":["arn:aws:s3:::$bucket"]},
    {"Effect":"Allow","Action":["s3:PutObject","s3:GetObject","s3:AbortMultipartUpload","s3:ListMultipartUploadParts"],"Resource":["arn:aws:s3:::$bucket/assets/*","arn:aws:s3:::$bucket/exports/*","arn:aws:s3:::$bucket/health/*"]},
    {"Effect":"Allow","Action":["s3:DeleteObject"],"Resource":["arn:aws:s3:::$bucket/exports/*","arn:aws:s3:::$bucket/health/*"]}
  ]
}
EOF
mc admin policy create store gradellm-app "$MC_CONFIG_DIR/policy.json" >/dev/null
mc admin user add store "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" >/dev/null
mc admin policy attach store gradellm-app --user "$AWS_ACCESS_KEY_ID" >/dev/null
mc alias set app "$AWS_S3_ENDPOINT_URL" "$AWS_ACCESS_KEY_ID" "$AWS_SECRET_ACCESS_KEY" >/dev/null
mc ls "app/$bucket/" >/dev/null
echo "Verified private GradeLLM storage in $bucket."
