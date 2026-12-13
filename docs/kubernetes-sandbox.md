# Direct Kubernetes sandboxes

The `kubernetes` driver asks the Kubernetes API for a fresh Linux Pod per
grading session. It uses the official `kubectl` client on the grading worker.
There is no OpenSandbox server in this path. Unavailable isolation stops the
session without running learner code on the worker.

## Prepare a dedicated namespace

Use the [runner setup](../infra/sandbox-kubernetes/) as an operator-reviewed
starting point. Keep application workloads, Secrets and privileged service
accounts outside the sandbox namespace. Limit the **worker's** access to
these namespaced Kubernetes resources.

| Resource | Verbs |
| --- | --- |
| `pods` | `create`, `get`, `delete` |
| `pods/exec` | `get`, `create` |
| `networkpolicies.networking.k8s.io` | `list` |

The sandbox Pod uses a separate account named `gradellm-sandbox` with no
grants and token automount disabled. Restrict the worker's Pod creation
rights with admission policy. Require the pinned runner image, isolated
RuntimeClass, unprivileged identity, restricted mounts, CPU and memory
limits and a deadline. Disable sidecar injection. Enforce the Kubernetes
[Restricted Pod Security Standard](https://kubernetes.io/docs/concepts/security/pod-security-standards/)
and set namespace quotas and kubelet Pod PID limits.

Install a namespace-wide [deny-all NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/)
with `podSelector: {}`, both `Ingress` and `Egress` in `policyTypes`, and
no allow rules. The driver checks the full policy list before provisioning,
after readiness and before new commands or writes. Kubernetes combines
allow rules across policies. This driver rejects any such rule in this
dedicated namespace.

**Verify enforcement independently.** Policy objects cannot prove that a CNI
enforces them. Use a synthetic canary with the same runtime and labels to
verify isolation from peers, the internet, cluster DNS, the API server, cloud
metadata and the node itself. NetworkPolicy alone can permit node traffic.
Use node firewalls or runtime isolation to block it. Keep the worker unable
to change policies. Repeat verification after cluster or CNI changes.

## Build the Kubernetes runner

Start with the same GradeLLM backend image as the application. Follow the
[Kubernetes Linux client instructions](https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/)
to select a cluster-compatible version and verify the download digest for your
target architecture. Set `KUBECTL_VERSION` to the full version including v,
`KUBECTL_SHA256` to its verified hash and `BACKEND_IMAGE` to the backend image
reference. Build a single architecture at a time.

```sh
docker build -f infra/docker/kubernetes-runner.Dockerfile \
  --build-arg BACKEND_IMAGE="$BACKEND_IMAGE" \
  --build-arg KUBECTL_VERSION="$KUBECTL_VERSION" \
  --build-arg KUBECTL_SHA256="$KUBECTL_SHA256" \
  -t gradellm/kubernetes-runner:dev .
```

For production use the [Helm runner-only settings](../infra/helm/gradellm/README.md#direct-kubernetes)
and a pinned image digest. For an isolated Compose deployment, supply a
runner-only override. This example uses a dedicated remote cluster. It
removes the Docker socket, shared sandbox directory and Docker group. It
requires the worker's normal database and Redis configuration from the base
Compose file. Mount a trusted kubeconfig readable by UID 1001.

```yaml
services:
  worker-runner:
    image: gradellm/kubernetes-runner:dev
    group_add: !reset []
    volumes: !override
      - ./backend:/app:ro
      - media-data:/app/mediafiles
      - ${GRADING_KUBECONFIG:?set a kubeconfig path}:/run/worker/kubeconfig:ro
    environment:
      KUBECONFIG: /run/worker/kubeconfig
      GRADELLM_SANDBOX_PROVIDER: kubernetes
```

Configure the shared provider consistently with any workspace or assignment
override. To use a private reviewer profile, grant a workspace target as
described in [the sandbox guide](http://localhost:3000/docs/sandboxes#targets).
For example, a target named `cluster-lab` can have both provider and driver
set to `kubernetes`. Use **Check connection** on the saved sandbox, then
grade a practice submission to verify the agent queue too.

## Configure the worker

Install a cluster-compatible version of `kubectl` on the worker's trusted
PATH. Use the worker Pod's in-cluster identity or set `KUBECONFIG` to one
absolute path to an operator-managed kubeconfig. Use a verified TLS
connection and a dedicated short-lived identity. The driver does not pass
through cloud auth environment variables or proxy settings. Keep cluster
access off the API, web and learner containers.

| Worker setting | Value |
| --- | --- |
| `GRADELLM_KUBERNETES_NAMESPACE` | Dedicated namespace such as `gradellm-sandboxes` |
| `GRADELLM_KUBERNETES_IMAGE` | Trusted Linux image pinned as `registry/repository@sha256:<64 lowercase hex digits>` |
| `GRADELLM_KUBERNETES_RUNTIME_CLASS` | Installed isolated RuntimeClass such as a verified gVisor or Kata class |
| `GRADELLM_KUBERNETES_ISOLATION_VERIFIED` | Set to `1` only after the checks above pass |
| `GRADELLM_SANDBOX_PROVIDER` | Set to `kubernetes` to make this the worker's default provider |

The runner image needs Python 3 with the standard library, `/bin/sh` and
all tools for your tests preinstalled. Run as UID and GID 65532. The root
filesystem stays read-only. Two disposable `emptyDir` volumes provide
`/workspace` (512 MiB) and `/tmp` (128 MiB). Each Pod requests its full
CPU and memory limits plus 768 MiB ephemeral storage. Plan additional
capacity for RuntimeClass overhead and the worker's own private staging
and temporary upload files.

## Verify a session

Use a synthetic submission first. Check for one Pod labeled
`app.kubernetes.io/name=gradellm-sandbox` and a successful test that reads
the submitted file. Check that a nonzero test result retains its exit code
and that closing the session removes the Pod. The provider's availability
check validates local configuration only. Provisioning verifies admission,
readiness, identity and network policy before uploading work.

- The worker mirrors up to 2,000 regular files and 256 MiB per session.
  [Pod exec](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_exec/)
  streams binary uploads and command data over stdin. The worker never
  extracts an archive returned by a Pod. Files created by learner commands
  stay in the Pod. Mirror reads expose the staged files and reviewer edits.
- CPU, memory and ephemeral-storage limits apply to the Pod's sole
  container. The launcher also limits processes, file size and command
  duration. Combined stdout and stderr are capped at the configured budget
  or 2 MiB, whichever is smaller. A timeout, truncated output or broken
  transport closes the session.
- Cleanup uses the Pod UID as a delete precondition. The
  [Pod active deadline](https://kubernetes.io/docs/reference/kubernetes-api/core/pod-v1/)
  caps runtime at one hour. It does not delete a failed Pod or expire an
  unscheduled one. Monitor `sandbox.kubernetes_cleanup_failed` events and
  use a separately authorized operator job to reclaim abandoned Pods in
  the dedicated namespace.
