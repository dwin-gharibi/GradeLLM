ARG BASE=debian:bookworm-slim
FROM gradellm/backend:dev AS download
ARG TARGETARCH
RUN set -eu; \
    case "${TARGETARCH}" in \
    arm64) server=5bd4c35a9975fb2703173adc36fb1e8ace266453ec8146b3e103236128f006a1; client=14c8c9616cfce4636add161304353244e8de383b2e2752c0e9dad01d4c27c12c ;; \
    amd64) server=cd34277b983e38e1d73fc022a8ab3f70e5e1858a727b4dcc92f4683ad52ac5a0; client=01f866e9c5f9b87c2b09116fa5d7c06695b106242d829a8bb32990c00312e891 ;; \
    *) exit 1 ;; esac; \
    curl --proto '=https' -fsSL --retry 3 'https://github.com/easybill/minio-builds/releases/download/RELEASE.2025-10-15T17-29-55Z/minio-linux-'"${TARGETARCH}" -o /tmp/minio; \
    curl --proto '=https' -fsSL --retry 3 'https://github.com/minio/mc/releases/download/RELEASE.2025-08-13T08-35-41Z/mc.linux-'"${TARGETARCH}".RELEASE.2025-08-13T08-35-41Z -o /tmp/mc; \
    echo "$server  /tmp/minio" | sha256sum -c -; \
    echo "$client  /tmp/mc" | sha256sum -c -

FROM ${BASE}
COPY --from=download --chmod=0755 /tmp/minio /tmp/mc /usr/local/bin/
COPY --chmod=0555 minio-init.sh /usr/local/bin/minio-init
RUN mkdir /data && chown 1001:1001 /data
USER 1001:1001
ENV HOME=/tmp
WORKDIR /data
ENTRYPOINT ["/usr/local/bin/minio"]
CMD ["server", "/data", "--console-address", ":9001"]
