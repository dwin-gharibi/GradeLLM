# GradeLLM scaling and rollout

Apply the chart with the service-specific Secret and durable object storage already provisioned. The pre-install and pre-upgrade Job migrates the database before workloads roll out. Use a Helm timeout longer than the configured migration deadline. Keep migrations compatible with the currently serving version until all old consumers have drained. Keep one Beat replica.

## Prepare the release

Run the examples from the repository root. They assume a release and namespace both named `gradellm`. Confirm your cluster context and create the namespace before provisioning Secrets. The migration hook runs before the chart creates its service account. Check database connectivity, credentials and image pull access for the hook as well as the application.

1. Set `image.registry`, `image.repository`, `image.digest` and `frontend.image.tag` to published artifacts from the same release. Supply private registry credentials with `image.pullSecrets`. Check the runner and agent node selectors in [values.yaml](values.yaml) against available nodes.
2. Supply `DJANGO_SECRET_KEY` (at least 50 random characters), `DATABASE_URL`, `CELERY_BROKER_URL` and `REDIS_URL` in `existingSecret`, normally `gradellm-secrets`. Include `CELERY_RESULT_BACKEND` for separate task results. Keep credentials out of release values.
3. Set `storage.bucket`, `storage.region` and, for a custom S3 endpoint, `storage.endpoint`. Grant object access to API and worker identities. With the [AWS module](../../../docs/deployment.md#terraform-and-opentofu), copy the bucket output into the chart values even though the Secret also names the bucket.
4. With NetworkPolicy enabled, set `networkPolicy.allowedEgressCIDRs` for approved HTTPS destinations including object storage and judges. The default list is empty. The policies assume PostgreSQL on TCP 5432, Redis on TCP 6379, ingress in `ingress-nginx` and monitoring in `monitoring`. Adjust policies for different ports, namespaces and DNS paths before rollout.

For a separately operated MinIO service, use its HTTPS S3 endpoint in `storage.endpoint` and set `config.extraEnv.AWS_S3_ADDRESSING_STYLE` to `path` if required. Supply `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` through `existingSecret` when using access keys. See [S3-compatible storage](../../../docs/minio.md#other-s3-compatible-endpoints) for object permissions and migration requirements. The single-host Compose preview is separate from this chart.

## Public origin and proxy trust

Merge these nonsecret settings into your release values. Replace the example addresses with your HTTPS host and the actual proxy range seen by the API. The example starts with registration closed and an offline judge.

```yaml
ingress:
  host: grade.example.edu
  tls:
    enabled: true
    secretName: gradellm-tls
config:
  allowedHosts: grade.example.edu
  corsAllowedOrigins: https://grade.example.edu
  csrfTrustedOrigins: https://grade.example.edu
  trustedProxies: "192.0.2.8/32"
  defaultJudges: heuristic
  extraEnv:
    GRADELLM_ALLOW_REGISTRATION: "false"
```

The chart routes `/api` to Django and other paths to the frontend. It derives the API’s `GRADELLM_CONSOLE_URL` as `https://<ingress.host>`. Override `config.extraEnv.GRADELLM_CONSOLE_URL` when the browser-facing origin differs, including any nonstandard port. This origin determines where reset links open.

At the TLS terminator, preserve the intended host, overwrite `X-Forwarded-Proto` with the actual incoming protocol and strip untrusted forwarding headers before building `X-Forwarded-For`. Restrict direct access to the API. Production Django trusts the protocol header independently of the client IP configuration. A missing HTTPS indication can cause redirect loops. `config.trustedProxies` supplies a comma-separated list of IPs or CIDRs for client IP resolution. Leaving it empty can group every student behind the same proxy into one rate limit.

The frontend fallback proxy uses `API_UPSTREAM=http://<fullname>-api`. Its `PUBLIC_PROTO` is `https` only when both chart ingress and TLS are enabled. With a separate TLS terminator, route `/api` directly to Django with the correct forwarded protocol or adapt the frontend deployment for the public scheme.

## Password recovery

The default chart sets `GRADELLM_ALLOW_PASSWORD_RESET=false` on the API when no relay, custom mail backend, email host or explicit reset setting is configured. Setting `mail.host` removes that fallback and Django’s reset default is enabled. To stage the relay with recovery closed, set `config.extraEnv.GRADELLM_ALLOW_PASSWORD_RESET` to `"false"` until ready. Check any saved sign-in overrides as well.

Create a dedicated Secret in the release namespace containing `DJANGO_EMAIL_HOST_USER` and `DJANGO_EMAIL_HOST_PASSWORD`. Use `mail.existingSecret` for its name. Keep both keys out of `config.extraEnv` and the shared `secretKeys` map. Add this section alongside `config` and replace the relay name, verified sender and destination ranges.

```yaml
mail:
  host: relay.example.edu
  port: 587
  fromAddress: grades@example.edu
  existingSecret: gradellm-smtp
  egressCIDRs: ["192.0.2.25/32"]
```

Only API pods receive the relay configuration and credentials. The chart sets `DJANGO_EMAIL_USE_TLS=true` for SMTP STARTTLS. Use a relay offering STARTTLS on the selected port. With NetworkPolicy enabled, the chart requires `mail.egressCIDRs` and adds an API-only TCP rule for those addresses and `mail.port`. Verify all addresses returned by relay DNS. Rotate credentials through the Secret and restart the API pods so they load the change.

## Install and verify

Save the reviewed values as `release.yaml` and confirm that the referenced Secrets exist. Restrict access to rendered manifests and logs.

```sh
umask 077
chart=infra/helm/gradellm
kubectl config current-context
kubectl -n gradellm get secret gradellm-secrets gradellm-tls -o name
helm lint "$chart" -f release.yaml
helm template gradellm "$chart" -n gradellm -f release.yaml > rendered.yaml
```

Review the rendered images, API environment, Secret references and network policies. If you enabled recovery, confirm the SMTP Secret exists. Deploy from the same shell using the reviewed values.

```sh
helm upgrade --install gradellm "$chart" -n gradellm -f release.yaml --wait --timeout 20m
helm test gradellm -n gradellm --timeout 5m
kubectl -n gradellm get deployments,pods,jobs,hpa
curl -fsS https://grade.example.edu/api/auth/options/
```

The chart tests check API dependencies and migrations. Check the public response separately. It should return JSON with `registration`, `password_login`, `password_reset` and `key_login`. Password recovery requires both password flags. A disabled password login also disables registration. Explicit **Platform sign-in settings** in the database override environment defaults across workspaces. Select **Inherit deployment default** to follow the release values again.

Production disables Django admin by default. If needed, enable `config.adminEnabled`, set the management host and trusted CSRF origin and route a separate restricted HTTPS endpoint to Django. The public chart ingress sends `/admin/` to the frontend. Verify private administrative access before changing sign-in options.

On a fresh installation, use an interactive terminal to create a workspace owner. Replace the email and workspace details, and adjust the deployment name if the chart or release name differs.

```sh
kubectl -n gradellm exec -it deployment/gradellm-gradellm-api -- \
  python manage.py create_workspace --name 'Lab' --slug lab --email owner@example.edu
```

When recovery is enabled, request a reset for an eligible practice account using **Forgotten your password?**. Verify delivery and the link origin, then complete the reset. The endpoint deliberately gives a generic response. New local members depend on recovery for self-service password setup. Finally, grade a practice submission and verify the original files, worker evidence and release behavior. See the [Kubernetes walkthrough](http://localhost:3000/docs/kubernetes) and [release checklist](http://localhost:3000/docs/release).

## Scale by workload

The API uses a CPU HPA by default. The frontend and seven independent worker pools start at fixed sizes. The following example enables a frontend CPU HPA and selects Redis queue depth for workers. Provision the KEDA CRDs, controller and a TriggerAuthentication in the release namespace first. For CPU-based workers, enable `worker.autoscaling.enabled` and leave `worker.autoscaling.keda.enabled` false. Only one scaling controller owns each deployment.

```yaml
frontend:
  autoscaling:
    enabled: true
    minReplicas: 3
    maxReplicas: 20
worker:
  autoscaling:
    enabled: true
    keda:
      enabled: true
      brokerAddress: redis-broker.internal:6379
      brokerDatabase: 0
      enableTLS: true
      authenticationRef: gradellm-broker
  pools:
    runner:
      autoscaling: {minReplicas: 2, maxReplicas: 12, listLength: 3}
    grader:
      autoscaling: {minReplicas: 3, maxReplicas: 20, listLength: 12}
```

KEDA counts pending list entries, excluding active tasks. Choose a list length per replica based on measured arrival rate, processing time and acceptable wait. Bound sandbox worker counts by isolated node capacity and grader counts by provider quotas. CPU HPA uses the static pool size as its floor unless `autoscaling.minReplicas` overrides it. Worker scale-down stabilizes for ten minutes and removes at most 20 percent per minute by default. Keep capacity for rolling surge and draining pods. Set worker termination grace longer than the longest hard task limit, globally or per pool.

Worker probes start passing after Celery signals consumer readiness and stay healthy while its timer updates a local heartbeat. An age over 30 seconds fails the check. This avoids a Redis control broadcast on every probe. A fresh heartbeat gives no guarantee of task completion. Monitor oldest queue age, completed tasks, retry rate, broker reachability and provider errors separately.

## Data services and upgrades

Store the database URL, Django key and Redis connection URIs in the existing Secret. For a shared Redis service, dedicate database 0 to `CELERY_BROKER_URL`, 1 to `CELERY_RESULT_BACKEND`, and 2 to `REDIS_URL`. Prefer isolated services for independent eviction policies, capacity and high availability. KEDA must target the broker's database and TLS configuration. Omitting the optional result Secret key retains Django database results. Never repurpose a live cache for results. Preserve existing logical databases during migration and choose an unused result database first. Update the Secret and restart affected workloads as a controlled rollout.

Plan database connections across all replicas. At the default API ceiling, 50 pods × 4 processes × 4 threads can create up to 800 application-side connections before workers, jobs and rolling surge. Use a compatible connection pooler, budget worker concurrency independently and verify database saturation with load tests. A replica count alone does not establish user capacity.

## Sandbox workers

The default chart leaves Docker socket access off and renders the worker provider as `none`. It mounts no sandbox credentials and keeps service-account token automount disabled. Choose a shared provider for the runner and agent pools. Named reviewers take private copies after a shared session starts, so check both paths.

Only the `runner` and `agent` deployments receive the sandbox worker image, kubeconfig or OpenSandbox Secret references. The API, migration Job, scheduler, desktop and other workers receive none of them. Store these credentials in dedicated Kubernetes Secrets outside the release. The chart rejects sandbox credentials in `config.extraEnv` and `secretKeys`.

### Direct Kubernetes

Use this path to create one disposable Pod per session through a Kubernetes API. Prepare these resources before installation.

1. [Build a worker image](../../../docs/kubernetes-sandbox.md#build-the-kubernetes-runner) matching the backend release, with a trusted, version-pinned `kubectl` on its PATH. Verify its provenance and compatibility with the target cluster. Set `sandbox.workerImage` to the full image reference, preferably pinned by digest. Helm requires this setting whenever you supply `sandbox.kubernetes.kubeconfigSecret`, including when only named reviewers use Kubernetes.
2. In a separate sandbox namespace, create the `gradellm-sandbox` service account with no privileges. Configure and verify a sandboxed RuntimeClass, resource quotas and network isolation. Apply namespace-wide deny-all ingress and egress with an enforcing network plugin. Additional allow rules cause the driver to refuse work.
3. Supply a dedicated kubeconfig limited to that namespace. The worker needs to create, get and delete Pods, execute commands in them and list NetworkPolicies. Restrict Pod admission to the approved runtime, image, volumes and identity. Keep sensitive workloads and Secrets out of the sandbox namespace.
4. Store the complete kubeconfig and embedded CA data in a Secret in the GradeLLM release namespace, under the key `kubeconfig`. Use credentials that require no external login helper. Confirm the worker group can read the mounted file.
5. Set `sandbox.kubernetes.image` to a separate image for learner work with Python 3, a shell and the grading tools. It must support UID and GID 65532, a read-only root and writable `/workspace` and `/tmp` volumes. Set `isolationVerified` only after validating these protections.

Before Celery starts, the `check-kubectl` init container runs `kubectl version --client=true` in the worker image without mounting a kubeconfig. If this step fails, check the image reference, CPU architecture and executable permissions. Use the [connection check](#named-reviewers-and-checks) to verify cluster access and execution separately.

The following values use example digests and an example control-plane address. Replace them with your own. The sandbox runtime class applies to learner Pods. The separate `sandbox.runtimeClassName` applies to GradeLLM workers.

```yaml
sandbox:
  provider: kubernetes
  workerImage: registry.example.org/gradellm-runner@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
  kubernetes:
    kubeconfigSecret: grading-worker-access
    namespace: grading-jobs
    runtimeClass: gvisor
    image: registry.example.org/grading-tools@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
    isolationVerified: true
  controlPlaneEgress:
    - {cidr: "192.0.2.3/32", port: 6443}
```

### OpenSandbox

For an OpenSandbox service, use a dedicated Secret containing `GRADELLM_OPENSANDBOX_URL`, `GRADELLM_OPENSANDBOX_API_KEY` and `GRADELLM_OPENSANDBOX_IMAGE`. Use the HTTPS origin and an approved non-root image. The service must support the authenticated execd proxy and enforce deny-all egress through `dns+nft`.

```yaml
sandbox:
  provider: opensandbox
  opensandbox:
    existingSecret: grading-opensandbox
  controlPlaneEgress:
    - {cidr: "192.0.2.7/32", port: 443}
```

When chart NetworkPolicies are enabled, `sandbox.controlPlaneEgress` adds only the listed TCP destinations to the runner and agent pools. Verify which address and port your network plugin sees after service translation. These grants are additive to existing policies. Leave `sandbox.hostSocket.enabled` false for both remote providers.

### Named reviewers and checks

An operator maps target names to approved driver IDs and exact workspace slugs. For example, to make the direct Kubernetes driver available as a named profile in one workspace, add this non-secret setting alongside the worker configuration.

```yaml
config:
  extraEnv:
    GRADELLM_AGENT_SANDBOX_TARGETS: '{"algebra-lab":{"provider":"kubernetes","driver":"kubernetes","tenants":["algebra"]}}'
```

For multiple OpenSandbox endpoints, list `GRADELLM_OPENSANDBOX_DRIVERS` and each referenced `GRADELLM_OPENSANDBOX_KEY_*` name in `sandbox.opensandbox.keys`. The list replaces the defaults. Retain the three default keys when OpenSandbox is also the shared provider. Each named key must exist in the dedicated Secret. See [named sandbox targets](../../../docs/sandbox-targets.md) for the driver mapping.

After a Secret rotation, restart the runner and agent deployments to load the new values. In **Settings → Sandboxes**, save a profile and run its connection check. A successful check verifies a non-root command against a temporary test file. Also grade a practice submission with the intended reviewer and confirm the execution evidence. Check the runner and agent queues separately if only one operation succeeds.
