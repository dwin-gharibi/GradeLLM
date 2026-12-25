# Deploy GradeLLM

Use the Docker preview for local work. Choose one application release method per installation. The AWS module can provision data services for either Kubernetes layout.

| Goal | Release method | What to plan for |
| --- | --- | --- |
| Try a complete grade locally | [Docker preview](preview.md) | Private development host, four worker services and a configured judge |
| Operate a single server | [Ansible](../infra/ansible/README.md) | Docker Compose behind Caddy, local volumes and a maintenance window |
| Scale grading queues independently | [Helm](../infra/helm/gradellm/README.md) | Seven worker pools, dedicated execution nodes and shared storage |
| Maintain a smaller Kubernetes configuration | [Kustomize](../infra/k8s/README.md) | One shared worker pool and an explicit migration step |
| Provision AWS data services | [Terraform and OpenTofu](#terraform-and-opentofu) | Existing Kubernetes cluster, private connectivity and protected state |

The browser guides use the preview address. Replace it with the console origin for your installation. Start with [Docker and sign-in](http://localhost:3000/docs/deployment), [Ansible](http://localhost:3000/docs/ansible), [Kubernetes](http://localhost:3000/docs/kubernetes), [AWS infrastructure](http://localhost:3000/docs/infrastructure) or the [release checklist](http://localhost:3000/docs/release).

## Docker preview

To use a local S3 bucket, follow the [MinIO preview and migration guide](minio.md) before starting GradeLLM. Once the preview writes to MinIO, include its overlay last on every start so the API and workers keep reading the same files.

[Configure a judge](preview.md#choose-a-judge) before starting Compose. The preview reuses existing GradeLLM database and media volumes. The runner mounts the Docker socket and can control the host. Keep the preview private and use trusted practice submissions.

Run the following from the repository root. On Linux with a local Docker socket, first set `DOCKER_GROUP_ID` to its numeric group with `export DOCKER_GROUP_ID="$(stat -c %g /var/run/docker.sock)"`. The runner and daemon must see the same absolute directory at `GRADELLM_SANDBOX_ROOT`, which defaults to `/var/tmp/gradellm-sandbox`.

```sh
docker compose -f docker-compose.yml build api frontend sandbox-image
docker compose -f docker-compose.yml up -d --no-build
docker compose -f docker-compose.yml ps --all
```

The API applies migrations. The sandbox preparation container should exit successfully. The frontend serves the application built into its image. Check [API health](http://localhost:8000/api/v1/health/) and [the same request through the frontend](http://localhost:3000/api/v1/health/). If only the second fails, inspect the frontend logs and its connection to `http://api:8000`.

[Sign in](http://localhost:3000/signin) or [create a workspace](http://localhost:3000/signin/new), then [grade a known answer](first-evaluation.md). Compose publishes the console on port 3000 and the API on 8000. Test imports with **Sync now** before you enable scheduled polling.

To pause the base stack and keep its data, use the command below. Include any additional Compose files used at startup.

```sh
docker compose -f docker-compose.yml stop
```

## Ansible

Use a dedicated Debian or Ubuntu host with SSH, sudo and systemd. Point DNS at the host and allow Caddy to receive HTTP and HTTPS on ports 80 and 443. Follow the [single-server instructions](../infra/ansible/README.md#configure-and-deploy) to prepare the inventory, image references and production variables. Keep `gradellm_secret_key` and `gradellm_database_password` in Ansible Vault.

```sh
cd infra/ansible
ansible-playbook -i inventory.ini site.yml --syntax-check
ansible-playbook -i inventory.ini site.yml --ask-vault-pass -e @vault.yml -e @production.yml
```

For pending migrations the role stops application writers, takes a database and media backup and runs one temporary API container. The public proxy hides health and metrics paths. Verify the public console and `/api/auth/options/` through Caddy. Use the internal API health endpoint for dependency checks.

Public registration and password reset start disabled. On a new installation, replace these example details and run once in a private terminal on the server. Enter the password twice. The owner receives workspace permissions without Django staff access.

```sh
sudo docker compose -f /opt/gradellm/compose.yml exec api \
  python manage.py create_workspace --name 'Lab' --slug lab --email owner@example.edu
```

The default judge is `heuristic`. Executable grading starts disabled. Review the [runner and recovery procedure](../infra/ansible/README.md#execution-and-recovery) before enabling it. Copy backups off the server and rehearse a restore.

## Terraform and OpenTofu

Use one CLI, version 1.6 or newer, with [the AWS module](../infra/tofu/main.tf). It creates a VPC, RDS PostgreSQL, a TLS-enabled ElastiCache Redis replication group, a versioned private S3 bucket for submissions and `gradellm-secrets` in the configured Kubernetes namespace. Provision the cluster, namespace, workload identity, ingress, DNS, certificates and S3 state bucket separately.

1. Confirm the AWS account and Kubernetes context. The Kubernetes provider needs access to the intended cluster and namespace. The database and Redis security groups permit sources in the new VPC’s private subnet ranges. Verify routes, DNS and actual source addresses if the cluster is elsewhere.
2. Prepare a private S3 backend configuration with encryption, access controls, versioning and locking appropriate to your CLI. Use a distinct state key per environment. State and saved plans can contain database credentials and the Django signing key. Store both privately.
3. Copy [the example variables](../infra/tofu/terraform.tfvars.example) into your protected configuration directory. Review [region, zones, subnets, database versions and retention](../infra/tofu/variables.tf). Confirm that the generated bucket name is available. Production enables multi-AZ PostgreSQL and deletion protection.

For staging, the following example expects `staging.hcl` and `staging.tfvars` in the same protected directory. Run from the repository root and set `iac=terraform` to use Terraform.

```sh
cd infra/tofu
umask 077
iac=tofu
config_dir="$HOME/.config/gradellm"
export KUBE_CONFIG_PATH="$HOME/.kube/config"
aws sts get-caller-identity
kubectl --kubeconfig "$KUBE_CONFIG_PATH" config current-context
kubectl --kubeconfig "$KUBE_CONFIG_PATH" get namespace gradellm
"$iac" init -backend-config="$config_dir/staging.hcl"
"$iac" validate
"$iac" plan -var-file="$config_dir/staging.tfvars" -out="$config_dir/staging.tfplan"
"$iac" show "$config_dir/staging.tfplan"
```

Review costs, replacements and the destination of the Secret before applying. The next command provisions billable resources. Use the same shell and apply only the reviewed plan.

```sh
"$iac" apply "$config_dir/staging.tfplan"
"$iac" output -raw assets_bucket
kubectl --kubeconfig "$KUBE_CONFIG_PATH" -n gradellm get secret gradellm-secrets -o name
```

Set Helm’s `storage.bucket` to the bucket output and `storage.region` to the configured AWS region. Kustomize reads the bucket and region from the shared Secret. Grant storage access to the application identity and verify an API upload followed by a worker read. The Redis configuration relies on private networking and TLS. If your installation requires Redis authentication, configure it and update all three URLs together. Supply model credentials separately through your secret manager.

## Helm

Prepare a release namespace, application Secret, TLS certificate and storage access first. Follow the [chart instructions](../infra/helm/gradellm/README.md) to set image references, hostnames, mail, proxy ranges and egress. The default runner and agent placement needs nodes labelled `gradellm.io/untrusted-workloads=true`. For executable tests, verify an [isolated sandbox provider](../infra/helm/gradellm/README.md#sandbox-workers).

```sh
helm lint infra/helm/gradellm -f release.yaml
helm upgrade --install gradellm infra/helm/gradellm \
  --namespace gradellm --wait --timeout 20m -f release.yaml
helm test gradellm --namespace gradellm --timeout 5m
```

The pre-install and pre-upgrade hook runs migrations before application rollout. Use a timeout longer than the migration deadline. Check the API autoscaler and the seven worker pools. Queue-depth scaling needs KEDA connected to the broker.

## Kustomize

Use the [ordered release procedure](../infra/k8s/README.md). Render the production overlay once, apply the namespace and configuration, provision Secrets, run the migration Job and wait for completion. Then apply the remaining resources and verify each deployment. The production autoscalers need working resource metrics. A shared worker pool handles all seven queues.

## Sign-in, proxy and mail

- Set `GRADELLM_CONSOLE_URL` to the browser-facing HTTPS origin. Align `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` and `DJANGO_CSRF_TRUSTED_ORIGINS` with the public host. Keep internal probe hosts where required.
- At the TLS terminator, overwrite `X-Forwarded-Proto` with the actual incoming protocol and sanitize `X-Forwarded-For`. Restrict direct access to Django. `GRADELLM_TRUSTED_PROXIES` controls which hops supply client IPs for throttling and auditing. Django trusts the forwarded protocol separately.
- Check `GET /api/auth/options/` through the public origin before inviting anyone. A saved **Platform sign-in settings** override in the database takes precedence over the environment. **Inherit deployment default** restores the environment value. Disabling password sign-in also disables registration and reset.
- For password recovery, configure an API-only STARTTLS relay with a verified sender. See [Helm mail settings](../infra/helm/gradellm/README.md#password-recovery) or [Kustomize mail settings](../infra/k8s/README.md#password-recovery). Test **Forgotten your password?** with a practice account. Confirm that the email arrives and the link opens the intended console. A successful response alone does not establish delivery.

## Redis upgrades

The example uses database 0 for `CELERY_BROKER_URL`, 1 for `CELERY_RESULT_BACKEND` and 2 for `REDIS_URL`. Logical databases share capacity, availability and eviction policy. Prefer separate services when these requirements differ. If the old cache uses database 1, drain or migrate its keys before reusing that database. Keep the broker stable while tasks are queued. Helm installations without a result URL fall back to `django-db`. Never flush the broker to clear a dashboard.

## Verify a release

Keep one Beat scheduler in production. Check [capacity assumptions](capacity.md), back up the database and submitted files, and confirm schema compatibility with existing workers. Use an internal health check to verify the database, cache, broker and storage. Grade a known submission, confirm its evidence, then verify that a practice student sees the result only after release. Follow the [release checklist](http://localhost:3000/docs/release) and [operations guide](operations.md) before opening traffic. Rolling back an image leaves database migrations in place.

## Coolify

`docker-compose.coolify.yml` runs the whole product on one host: PostgreSQL, Redis,
the API, two Celery workers, the scheduler and the console. It publishes no ports, so
the platform's proxy must route the public domain to port 3000 of `frontend`.

Create a Docker Compose application from this repository and set these variables:

| Variable | Value |
| --- | --- |
| `GRADELLM_DOMAIN` | The public hostname, without `https://` |
| `DJANGO_SECRET_KEY` | A random value of at least 50 characters |
| `POSTGRES_PASSWORD` | A random value with only letters and digits |
| `OPENROUTER_API_KEY` | Required for the OpenRouter judges |
| `GRADELLM_DEFAULT_JUDGES` | For example `or-gemma-free,or-flint-free` |

Registration and password reset are closed unless you set
`GRADELLM_ALLOW_REGISTRATION` or `GRADELLM_ALLOW_PASSWORD_RESET` to `true`. This stack
does not run submitted code: that needs an isolated sandbox, see
[sandbox targets](sandbox-targets.md).

### Demo workspace

`python manage.py seed_showcase` creates a course with learners, assignments and
submissions, then grades it with the configured judges. Set
`SHOWCASE_ADMIN_PASSWORD` and `SHOWCASE_MEMBER_PASSWORD` first. If a rate limit or a
restart interrupts it, run it again and it continues.
