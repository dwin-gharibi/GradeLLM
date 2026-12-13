# Kubernetes releases

The base runs one shared worker deployment for all seven queues. The production overlay sets minimum replicas to five API pods, three frontend pods and eight workers. The HorizontalPodAutoscalers own replica counts. Check Metrics Server availability, requested CPU, node headroom and database capacity before rollout.

Use the [Helm chart](../helm/gradellm/README.md) for separate worker pools, queue-depth scaling or sandbox nodes. The base does not mount a container runtime socket.

## Prepare a release

1. Check the cluster context. Pin matching backend and frontend images in the [production overlay](overlays/production/kustomization.yaml). Replace the example hosts and origins and decide whether to enable recovery mail before rendering.
2. Use a shared PostgreSQL database, Redis and object storage. Verify the API can write an asset and a worker can read it. For managed AWS resources, review the [Terraform and OpenTofu setup](../../docs/deployment.md#terraform-and-opentofu).
3. Choose a configured judge in `GRADELLM_DEFAULT_JUDGES`. The base names `claude`. Set it to `heuristic` for a smoke test without a paid model. Leave `GRADELLM_SANDBOX_PROVIDER=none` on the shared pool. Use [isolated workers](../helm/gradellm/README.md#sandbox-workers) for executable tests.

For a separately operated MinIO service, include `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_REGION_NAME` and the HTTPS `AWS_S3_ENDPOINT_URL` in `gradellm-secrets`. Add `AWS_S3_ADDRESSING_STYLE=path` if required and supply `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` when using access keys. Check egress for the endpoint port. See [S3-compatible storage](../../docs/minio.md#other-s3-compatible-endpoints) for migration requirements. The single-host Compose preview is separate from this release.

## Public origin and proxy trust

Set the [Ingress](base/ingress.yaml) TLS host, routing host and certificate Secret for the public domain. Check the example certificate issuer against your cluster. In [gradellm-config](base/configmap.yaml), update all four host settings together.

| Setting | Example |
| --- | --- |
| `DJANGO_ALLOWED_HOSTS` | `grade.example.edu,gradellm-api` |
| `GRADELLM_CONSOLE_URL` | `https://grade.example.edu` |
| `CORS_ALLOWED_ORIGINS` | `https://grade.example.edu` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://grade.example.edu` |

Keep `gradellm-api` for kubelet probes. The console URL supplies the origin for password links. The Ingress routes `/api` and `/admin` to Django and other paths to the frontend. Django admin starts disabled. Before enabling `DJANGO_ADMIN_ENABLED`, remove the public admin route and provide a separate private HTTPS route with its own host and trusted CSRF origin. Protect health details and metrics at the edge.

Restrict direct access to Django to trusted sources. The base API NetworkPolicy covers egress only. The TLS terminator must overwrite `X-Forwarded-Proto` with the actual protocol, preserve the expected host and sanitize `X-Forwarded-For`. Production Django checks the protocol header independently of the client IP trust list. A missing HTTPS indication can cause redirects back to the same URL.

Add `GRADELLM_TRUSTED_PROXIES` to the ConfigMap with a comma-separated list of actual proxy addresses or CIDRs. An empty list uses the direct peer, which can give the whole class one rate limit. The frontend fallback proxy uses `PUBLIC_PROTO=https` and `API_UPSTREAM=http://gradellm-api:8000`. Keep forwarding headers under the ingress controller’s control.

## Password recovery

The base sets `GRADELLM_ALLOW_PASSWORD_RESET=false`. Public registration has its own switch. Set `GRADELLM_ALLOW_REGISTRATION=false` in the ConfigMap if only operators should create workspaces. For recovery, prepare a verified sender and a relay offering authenticated SMTP STARTTLS. Create a separate `gradellm-smtp` Secret in the release namespace containing `DJANGO_EMAIL_HOST_USER` and `DJANGO_EMAIL_HOST_PASSWORD`. Keep those keys out of `gradellm-secrets`, which is shared with workers, Beat and the migration Job.

To enable recovery only on the API, save this strategic merge patch as `overlays/production/api-mail.yaml` and append `- path: api-mail.yaml` to the existing `patches` list. Replace the relay and sender. The explicit `env` values on this container take precedence over the inherited `envFrom` settings.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: gradellm-api
  namespace: gradellm
spec:
  template:
    spec:
      containers:
        - name: api
          env:
            - {name: DJANGO_EMAIL_HOST, value: relay.example.edu}
            - {name: DJANGO_EMAIL_PORT, value: "587"}
            - {name: DJANGO_EMAIL_USE_TLS, value: "true"}
            - {name: DJANGO_DEFAULT_FROM_EMAIL, value: grades@example.edu}
            - name: DJANGO_EMAIL_HOST_USER
              valueFrom:
                secretKeyRef: {name: gradellm-smtp, key: DJANGO_EMAIL_HOST_USER}
            - name: DJANGO_EMAIL_HOST_PASSWORD
              valueFrom:
                secretKeyRef: {name: gradellm-smtp, key: DJANGO_EMAIL_HOST_PASSWORD}
            - {name: GRADELLM_ALLOW_PASSWORD_RESET, value: "true"}
```

For an external relay, save the following as `overlays/production/api-mail-egress.yaml` and append `- api-mail-egress.yaml` to `resources`. Replace the example IP with the relay’s actual destination CIDRs and match the configured port. This adds an egress allowance for API pods alongside the existing policy.

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: gradellm-api-mail
  namespace: gradellm
spec:
  podSelector:
    matchLabels: {app: gradellm-api}
  policyTypes: [Egress]
  egress:
    - to: [{ipBlock: {cidr: "192.0.2.25/32"}}]
      ports: [{protocol: TCP, port: 587}]
```

## Render the overlay

From the repository root, render once. Review the result, apply the namespace and ConfigMap, then provision the required Secrets through your secret manager. The commands use Mike Farah’s yq v4.

```sh
kubectl config current-context
kustomize build infra/k8s/overlays/production > release.yaml
yq 'select(.kind == "Namespace" or .kind == "ConfigMap")' release.yaml | kubectl apply -f -
```

The `gradellm-secrets` Secret needs `DJANGO_SECRET_KEY` (at least 50 random characters), `DATABASE_URL`, `AWS_STORAGE_BUCKET_NAME`, storage credentials or workload identity, and any configured provider credentials. Set authenticated Redis URLs for all three roles together. Secret entries override the base ConfigMap. The base example uses Redis database 0 for `CELERY_BROKER_URL`, 1 for `CELERY_RESULT_BACKEND`, and 2 for `REDIS_URL`. Use separate instances with database 0 for Redis services that support only a single database. The base API egress policy needs a site-specific allowance if the database or broker is outside its namespace. Limit access to the required hosts and ports.

## Apply migrations before rolling pods

Run one release at a time. Schema changes must support both the current and incoming versions until the previous pods have drained. An API scale-out never runs migrations. The migration Job retains its status for one day. If a previous Job still exists, inspect its status and logs first. Remove only a completed Job before reusing its name because its pod template is immutable. Investigate a failed Job before replacing it. Never interrupt a running migration.

```sh
set -eu
kubectl -n gradellm get secret gradellm-secrets -o name
if kubectl -n gradellm get job/gradellm-migrate -o name --ignore-not-found | grep -q .; then
  kubectl -n gradellm wait --for=condition=Complete job/gradellm-migrate --timeout=5s
  kubectl -n gradellm delete job/gradellm-migrate --wait=true
fi
yq 'select(.kind == "Job")' release.yaml | kubectl apply -f -
kubectl -n gradellm wait --for=condition=Complete job/gradellm-migrate --timeout=16m
yq 'select(.kind != "Job" and .kind != "Namespace" and .kind != "ConfigMap")' release.yaml | kubectl apply -f -
for component in api worker beat frontend; do
  kubectl -n gradellm rollout status "deployment/gradellm-$component" --timeout=65m
done
```

For a config-only release, restart the affected deployments after migrations so the new environment reaches running processes. Keep a single Beat instance. On failure, inspect Job logs and pending migrations before proceeding. A rollback to previous images requires a compatible schema and queued tasks. Rolling back an image does not undo migrations.

During migration from older manifests, keep the old cache on its current database until its keys expire or can be migrated. Set the new result backend to an unused database or `django-db` while draining pending results. Preserve the broker URL throughout. Removing fixed replicas from previously applied deployments may cause one reconciliation at the Kubernetes default replica count. Ensure HPA ownership before upgrading and check available replicas while rolling out.

## Check sign-in and grading

Run `curl -fsS https://grade.example.edu/api/auth/options/` against the actual public origin. Confirm that it returns JSON and that `registration`, `password_login`, `password_reset` and `key_login` match policy. The database’s **Platform sign-in settings** override deployment defaults across workspaces. Select **Inherit deployment default** to use environment settings again. Disabling password sign-in also disables registration and reset.

On a fresh installation, run the following once in a private terminal. Replace the example details and enter the owner’s password twice.

```sh
kubectl -n gradellm exec -it deployment/gradellm-api -- \
  python manage.py create_workspace --name 'Lab' --slug lab --email owner@example.edu
```

If recovery is enabled, use **Forgotten your password?** with a practice account. Verify the message arrives, the link opens the correct HTTPS console and the new password works. The generic API response does not confirm delivery. Newly added local members need working recovery to set their first password themselves. After SMTP Secret rotation, restart `deployment/gradellm-api` and repeat the check.

Submit a known answer, confirm the worker’s evidence and release one practice grade. See the [Kubernetes walkthrough](http://localhost:3000/docs/kubernetes#kustomize) and [release checklist](http://localhost:3000/docs/release) before admitting a class.
