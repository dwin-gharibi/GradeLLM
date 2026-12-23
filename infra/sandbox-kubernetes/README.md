# Disposable Kubernetes sandboxes

This opt-in Kustomization provisions the namespace and permissions for the
native `kubernetes` driver. It creates no running workloads and leaves the
standard GradeLLM releases unchanged. The trusted worker uses `kubectl` to
start a pod for each session. The untrusted process runs in that pod.

## Prepare the cluster

1. Use a new, dedicated `gradellm-sandboxes` namespace. The worker's own
   namespace (`gradellm`) must already exist. If it has a different name,
   change the worker ServiceAccount namespace and the RoleBinding subject
   in [access.yaml](access.yaml). Keep the worker outside the sandbox
   namespace. Avoid a global Kustomize namespace override.
2. Verify [Pod Security Admission](https://kubernetes.io/docs/concepts/security/pod-security-admission/)
   enforces Restricted without exemptions. Provision an isolated Linux
   [RuntimeClass](https://kubernetes.io/docs/concepts/containers/runtime-class/)
   on suitable nodes. Verify its handler and account for its overhead.
   Disable automatic sidecar and credential injection for sandbox pods.
3. Enforce the approved runtime, image digest, sandbox service account,
   disabled token mount, bounded resources and disposable volumes through
   admission policy. Keep credentials, privileged identities and other
   workloads out of this namespace. [Pod creation](https://kubernetes.io/docs/concepts/security/rbac-good-practices/#workload-creation)
   can indirectly grant access to mounted data or another service account.
   The worker can exec into and delete any pod in this namespace.
4. Require a CNI that enforces both directions of [NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/).
   Kubernetes network policies are additive and allow node-local traffic.
   Enforce host and metadata isolation separately. Verify the deny policy
   with synthetic workloads across nodes, including DNS, cluster services
   and external destinations. The driver's policy check cannot prove packet
   filtering. Leave the driver disabled until isolation is verified.

From the repository root, review the rendered resources before applying them
to the intended cluster. Do this before granting any worker credentials.

```sh
kubectl config current-context
kubectl kustomize infra/sandbox-kubernetes
kubectl apply -k infra/sandbox-kubernetes
kubectl -n gradellm-sandboxes get networkpolicy,resourcequota
```

## Configure trusted workers

The `runner` queue handles connection checks and the `agent` queue handles
reviewer sessions. Install a compatible `kubectl` on the dedicated workers
and allow those workers to contact the Kubernetes API. The supplied roles
grant pod create/get/delete, exec get/create, and a read-only list of network
policies for preflight. No pod list, log, watch, secret or policy-write
permissions are required.

For in-cluster credentials, set these **worker pod** fields in your deployment
overlay. The base worker templates disable automounting. Only use this
override on a dedicated trusted worker with no other containers. For a
remote worker, supply a protected, short-lived equivalent via `KUBECONFIG`.
Keep both forms of access away from the API and disposable pods.

```yaml
spec:
  template:
    spec:
      serviceAccountName: gradellm-sandbox-worker
      automountServiceAccountToken: true
```

An administrator with impersonation permission can spot-check effective
access. Expect three approvals and two denials.

```sh
worker=system:serviceaccount:gradellm:gradellm-sandbox-worker
ns=gradellm-sandboxes
kubectl auth can-i create pods -n "$ns" --as="$worker"
kubectl auth can-i create pods --subresource=exec -n "$ns" --as="$worker"
kubectl auth can-i list networkpolicies.networking.k8s.io -n "$ns" --as="$worker"
kubectl auth can-i get secrets -n "$ns" --as="$worker"
kubectl auth can-i create pods -n gradellm --as="$worker"
```

On the workers, set `GRADELLM_KUBERNETES_NAMESPACE=gradellm-sandboxes`,
`GRADELLM_KUBERNETES_RUNTIME_CLASS` to the verified runtime name and
`GRADELLM_KUBERNETES_IMAGE` to an approved image pinned by `@sha256` digest.
Provide Python 3, `/bin/sh`, `id` and `cat` for the runner and file check.
Use node-managed image pulls. The quota prohibits Secrets and persistent
volume claims. Verify the image works with UID 65532, read-only root,
and temporary storage in `/workspace` and `/tmp`. Only after isolation checks
pass, set `GRADELLM_KUBERNETES_ISOLATION_VERIFIED=1`.

For a named reviewer target, merge the following entry into
`GRADELLM_AGENT_SANDBOX_TARGETS` on the API and workers. Replace `algebra`
with the exact workspace slug.

```json
{"course-lab":{"provider":"kubernetes","driver":"kubernetes","tenants":["algebra"]}}
```

Restart the affected processes. In **Settings → Sandboxes**, create a
Kubernetes profile targeting `course-lab`. Choose **Check connection** before
assigning reviewers. The check reads a synthetic file as a non-root user.
Confirm the pod disappears when the check completes.

## Capacity and cleanup

The [quota](https://kubernetes.io/docs/concepts/policy/resource-quotas/) caps
nonterminal pods at eight and aggregate CPU, memory and ephemeral storage
at eight cores, 8 GiB and 8 GiB respectively. Concurrency may be lower due
to runtime overhead and profile limits. Watch quota usage and pending pods.

The driver requests deletion after each session. A pod deadline limits
execution time but leaves a pod record if a worker dies. Use an independent
operator cleanup process to review failed, completed and long-pending pods
in this namespace with label `app.kubernetes.io/name=gradellm-sandbox`.
Confirm age, phase, UID and absence of an active session before cleanup.
Keep janitor privileges separate from the worker. To retire the target,
pause the profiles, drain active sessions and remove the worker binding
and credentials before decommissioning the namespace.

## Live Cluster Smoke Test

An optional live-cluster validation script is provided in
[`infra/scripts/test-k8s-live.sh`](../scripts/test-k8s-live.sh) so normal CI
remains fast and unaffected:

```sh
# Preview commands without touching a cluster
./infra/scripts/test-k8s-live.sh --dry-run

# Run against the current kubectl context (creates & cleans up gradellm-live-test)
make test-k8s-live

# Or spin up an ephemeral kind cluster automatically
GRADELLM_K8S_CREATE_KIND=1 make test-k8s-live
```
