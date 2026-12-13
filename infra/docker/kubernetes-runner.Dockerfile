# syntax=docker/dockerfile:1.7
ARG BACKEND_IMAGE=gradellm/backend:dev
FROM ${BACKEND_IMAGE} AS client
ARG TARGETARCH
ARG KUBECTL_VERSION
ARG KUBECTL_SHA256
USER root
RUN set -eu; \
    printf '%s\n' "$KUBECTL_VERSION" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$'; \
    printf '%s\n' "$KUBECTL_SHA256" | grep -Eq '^[a-f0-9]{64}$'; \
    curl --proto '=https' --proto-redir '=https' -fsSL --retry 2 \
      "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${TARGETARCH}/kubectl" -o /tmp/kubectl; \
    printf '%s  /tmp/kubectl\n' "$KUBECTL_SHA256" | sha256sum -c -

FROM ${BACKEND_IMAGE}
COPY --from=client --chmod=0755 /tmp/kubectl /usr/local/bin/kubectl
USER gradellm
RUN kubectl version --client=true
