# syntax=docker/dockerfile:1.7

FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/workspace

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-pip python3-venv \
        openjdk-17-jdk-headless \
        nodejs npm \
        golang-go \
        gcc g++ make \
        git \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN --mount=type=secret,id=build_ca,target=/run/secrets/build_ca \
    if [ -r /run/secrets/build_ca ]; then \
        export PIP_CERT=/run/secrets/build_ca \
            REQUESTS_CA_BUNDLE=/run/secrets/build_ca \
            NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; \
    fi \
    && pip3 install --break-system-packages --no-cache-dir \
        pytest==9.2.0 pytest-timeout==2.4.0 hypothesis==6.170.44 \
        numpy==2.4.6 pandas==3.1.2 \
    && npm install -g --silent jest@29.7.0 mocha@11.7.5 \
    && npm cache clean --force

RUN rm -f /usr/lib/python3*/EXTERNALLY-MANAGED

RUN ln -sf /usr/bin/python3 /usr/local/bin/python

WORKDIR /workspace

CMD ["sleep", "infinity"]
