# syntax=docker/dockerfile:1.7
ARG BASE=gradellm/sandbox:latest
FROM ${BASE}

RUN --mount=type=secret,id=build_ca,target=/run/secrets/build_ca \
    if [ -r /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi \
    && apt-get update && apt-get install -y --no-install-recommends chromium-headless-shell fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && npm install --prefix /opt/gradellm --ignore-scripts --no-audit --no-fund playwright-core@1.62.1 \
    && npm cache clean --force
RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb xdotool python3-tk python3-pil chromium \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node:22-bookworm-slim /usr/local/bin/node /usr/local/bin/node
COPY --chmod=0644 infra/docker/browser.cjs infra/docker/desktop.py /opt/gradellm/
