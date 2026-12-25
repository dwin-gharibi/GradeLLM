#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."

export GRADELLM_MINIO_USER=validation GRADELLM_MINIO_SECRET=validation
export GRADELLM_MINIO_ADMIN=validation GRADELLM_MINIO_PASSWORD=validation
export LITELLM_MASTER_KEY=validation OPENROUTER_API_KEY=validation

check_compose() {
  printf 'Checking Compose configuration %s\n' "${*:-base}"
  docker compose --env-file /dev/null -f docker-compose.yml "$@" config --quiet
}

check_compose
for overlay in observability visual litellm minio; do
  check_compose -f "docker-compose.$overlay.yml"
done

export GRADELLM_DOMAIN=grading.example DJANGO_SECRET_KEY=validation POSTGRES_PASSWORD=validation
printf 'Checking Compose configuration docker-compose.coolify.yml\n'
docker compose --env-file /dev/null -f docker-compose.coolify.yml config --quiet
