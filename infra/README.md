# GradeLLM infrastructure

[Project](../README.md) · [Documentation](../docs/README.md) · [Docker preview](../docs/preview.md) · [Deployment guide](../docs/deployment.md)

Start with the [service diagram](../docs/architecture.md) to see how the API, workers and storage fit together. The [backend](../backend/README.md) selects queues. Each enabled queue needs a worker in the deployment.

## Find the right files

| Task | Files | Deployment notes |
| --- | --- | --- |
| Build application images | [Backend](docker/backend.Dockerfile), [frontend](docker/frontend.Dockerfile) | The API, workers and Beat share a Python image. The console runs separately. |
| Run a local stack | [Base Compose file](../docker-compose.yml), [startup guide](../docs/preview.md) | Compose starts four worker services and one Beat scheduler. |
| Share files | [MinIO overlay](../docker-compose.minio.yml), [bucket setup](docker/minio-init.sh), [migration guide](../docs/minio.md) | Keep MinIO last in the overlay order after migration. |
| Deploy on one server | [Ansible playbook](ansible/site.yml), [operator guide](ansible/README.md) | The role manages Compose, Caddy, migrations and local backups. |
| Deploy on Kubernetes | [Helm](helm/gradellm/README.md) or [Kustomize](k8s/README.md) | Helm separates worker pools. Kustomize uses a shared pool. |
| Isolate learner code | [Kubernetes runner](docker/kubernetes-runner.Dockerfile), [sandbox namespace](sandbox-kubernetes/README.md) | Keep application data and credentials out of disposable learner pods. |
| Provision AWS services | [Terraform and OpenTofu module](tofu/main.tf), [provisioning guide](../docs/deployment.md#terraform-and-opentofu) | Supply the Kubernetes cluster separately. |
| Monitor services | [Prometheus](observability/prometheus.yml), [alerts](observability/alerts.yaml), [Grafana dashboard](observability/grafana/dashboards/gradellm.json) | Match queries to [backend metrics](../backend/gradellm/observability/metrics.py). |

The [sandbox image](docker/sandbox.Dockerfile) runs learner code. The [browser image](docker/browser.Dockerfile) supports [interactive testing](../docs/interactive-testing.md). In the Docker preview, only the runner mounts the Docker socket. Treat that container as having host-level access.

## Check a change

From the repository root, run [the Compose checks](scripts/check-compose.sh) to validate the base stack, individual overlays and supported combinations. The script uses temporary values for required MinIO and LiteLLM settings and starts no services. Then validate the files and settings you plan to deploy.

```sh
make check-compose
docker compose -f docker-compose.yml config --quiet
```

Use the installation’s overlay order for [model routing](../docker-compose.litellm.yml), [visual testing](../docker-compose.visual.yml), [monitoring](../docker-compose.observability.yml) or shared storage.

| Change | Checks |
| --- | --- |
| Images and mounts | [Image contracts](../backend/tests/test_image_contract.py) |
| Templates, probes and worker pools | [Deployment contracts](../backend/tests/test_deployment_contract.py), [queue placement](../backend/tests/test_placement.py) |
| Dashboards and alerts | [Observability contracts](../backend/tests/test_observability_contract.py) |
| Storage | [Migration](../backend/tests/test_migrate_object_storage.py), [delivery](../backend/tests/test_storage_delivery.py) |

[CI](../.github/workflows/ci.yml) checks deployment files with Helm and Kustomize available. Use a disposable workspace for the [browser fixture script](scripts/seed-e2e.py) and [load exercises](load/). Consult the [capacity guide](../docs/capacity.md) before choosing a workload.
