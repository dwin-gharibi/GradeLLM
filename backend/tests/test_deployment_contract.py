from __future__ import annotations

import importlib
import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from django.conf import settings

REPO = Path(settings.BASE_DIR).parent
CHART = REPO / "infra/helm/gradellm"


def chart_values() -> dict:
    return yaml.safe_load((CHART / "values.yaml").read_text())


def helm(*arguments: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["helm", *arguments], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        pytest.skip("helm is not installed")


def rendered() -> list[dict]:
    result = helm("template", "gradellm", str(CHART))
    assert result.returncode == 0, result.stderr[:400]
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def pod_env(doc: dict) -> dict[str, str]:
    container = doc["spec"]["template"]["spec"]["containers"][0]
    return {
        entry["name"]: ("<secret>" if "valueFrom" in entry else entry.get("value", ""))
        for entry in container.get("env") or []
    }


def backend_deployments() -> list[dict]:
    return [
        doc
        for doc in rendered()
        if doc.get("kind") == "Deployment" and "frontend" not in doc["metadata"]["name"]
    ]


def test_the_chart_names_a_settings_module_that_exists():
    module = chart_values()["config"]["djangoSettingsModule"]
    assert (
        importlib.util.find_spec(module) is not None
    ), f"the chart points every pod at {module!r}, which does not exist"


def test_the_worker_healthcheck_names_a_settings_module_that_exists():
    source = (Path(settings.BASE_DIR) / "gradellm/core/healthcheck.py").read_text()
    for module in re.findall(r'"(config\.settings\.[a-z_]+)"', source):
        assert importlib.util.find_spec(module) is not None, f"{module} does not exist"


def test_every_setting_production_refuses_to_start_without_reaches_the_pods():
    required = {
        "DATABASE_URL",
        "CELERY_BROKER_URL",
        "REDIS_URL",
        "DJANGO_SECRET_KEY",
        "DJANGO_ALLOWED_HOSTS",
        "CORS_ALLOWED_ORIGINS",
    }

    for doc in backend_deployments():
        present = set(pod_env(doc))
        missing = required - present
        storage_ok = "AWS_STORAGE_BUCKET_NAME" in present or (
            "GRADELLM_ALLOW_LOCAL_STORAGE" in present
        )
        assert (
            not missing
        ), f"{doc['metadata']['name']} would not start: missing {sorted(missing)}"
        assert storage_ok, f"{doc['metadata']['name']} has nowhere durable to put a submission"


def test_the_credentials_a_deployment_cannot_run_without_are_not_optional():
    hard = {"DATABASE_URL", "REDIS_URL", "CELERY_BROKER_URL", "DJANGO_SECRET_KEY"}

    for doc in backend_deployments():
        container = doc["spec"]["template"]["spec"]["containers"][0]
        for entry in container.get("env") or []:
            ref = (entry.get("valueFrom") or {}).get("secretKeyRef")
            if ref and entry["name"] in hard:
                assert (
                    ref.get("optional") is False
                ), f"{entry['name']} is optional; a missing one starts a pod that cannot work"


def test_the_pod_runs_as_the_user_the_image_creates():
    dockerfile = (REPO / "infra/docker/backend.Dockerfile").read_text()
    uid = int(re.search(r"useradd --system --uid (\d+)", dockerfile).group(1))

    security = chart_values()["podSecurityContext"]
    assert (
        security["runAsUser"] == uid
    ), f"the image builds uid {uid} and the chart runs {security['runAsUser']}"
    assert security["runAsNonRoot"] is True


def test_the_admin_is_off_in_the_shipped_values():
    assert chart_values()["config"]["adminEnabled"] == "false"


def test_the_values_schema_rejects_a_settings_module_that_does_not_exist():
    schema = json.loads((CHART / "values.schema.json").read_text())
    allowed = schema["properties"]["config"]["properties"]["djangoSettingsModule"]["enum"]

    for module in allowed:
        assert importlib.util.find_spec(module) is not None, f"{module} does not exist"
    assert "config.settings.production" not in allowed


def test_no_container_can_write_to_its_own_root_filesystem():
    values = chart_values()
    assert values["containerSecurityContext"]["readOnlyRootFilesystem"] is True
    assert values["containerSecurityContext"]["allowPrivilegeEscalation"] is False
    assert values["containerSecurityContext"]["capabilities"]["drop"] == ["ALL"]


def test_every_pod_declares_what_it_needs_and_what_it_may_take():
    for doc in rendered():
        if doc.get("kind") != "Deployment":
            continue
        for container in doc["spec"]["template"]["spec"]["containers"]:
            resources = container.get("resources") or {}
            assert resources.get("requests", {}).get(
                "memory"
            ), f"{doc['metadata']['name']} requests no memory; the scheduler is guessing"
            assert resources.get("limits", {}).get(
                "memory"
            ), f"{doc['metadata']['name']} has no memory limit; one leak evicts its neighbours"


def test_nothing_secret_is_written_into_the_chart():
    text = (CHART / "values.yaml").read_text()
    for pattern in (r"sk-[a-zA-Z0-9-]{20,}", r"glm_[A-Za-z0-9_-]{20,}", r"AKIA[0-9A-Z]{16}"):
        assert not re.search(pattern, text), f"values.yaml carries something matching {pattern}"


def test_a_chart_with_nowhere_to_put_a_submission_refuses_to_render():
    result = helm(
        "template",
        "gradellm",
        str(CHART),
        "--set",
        "storage.bucket=",
        "--set",
        "storage.allowLocal=false",
    )

    assert result.returncode != 0, "a chart with no storage rendered happily"
    assert "storage.bucket" in result.stderr


def test_every_deployment_tells_the_console_where_the_api_is():
    proxy = (REPO / "frontend/src/app/api/[...path]/route.ts").read_text()
    accepted = set(re.findall(r"process\.env\.([A-Z_]+)", proxy))

    sources = {
        "helm": REPO / "infra/helm/gradellm/templates/frontend-deployment.yaml",
        "kustomize": REPO / "infra/k8s/base/frontend.yaml",
        "compose": REPO / "docker-compose.yml",
        "ansible": REPO / "infra/ansible/roles/gradellm/templates/compose.yml.j2",
    }

    for label, path in sources.items():
        text = path.read_text()
        named = set(re.findall(r"\b(API_UPSTREAM|API_ORIGIN|NEXT_PUBLIC_API_URL)\b", text))
        assert named, f"{label} tells the console nothing about where the API is"
        assert named <= accepted, (
            f"{label} sets {sorted(named - accepted)}, which next.config.mjs never reads, "
            "so the console proxies to its own container and every call fails"
        )


def test_the_console_chooses_its_upstream_at_run_time():
    manifest = REPO / "frontend/.next/routes-manifest.json"
    config = (REPO / "frontend/next.config.mjs").read_text()

    assert "rewrites" not in config, (
        "next.config rewrites are resolved at build time and written into "
        "routes-manifest.json, so the upstream would be fixed when the image is "
        "built and no environment variable could move it"
    )

    if manifest.exists():
        rewrites = json.loads(manifest.read_text()).get("rewrites") or []
        if isinstance(rewrites, dict):
            rewrites = [entry for group in rewrites.values() for entry in group]
        assert not rewrites, f"the build baked an upstream: {rewrites}"


def test_compose_names_a_settings_module_that_exists():
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text())
    for name, service in compose["services"].items():
        environment = service.get("environment")
        if not isinstance(environment, dict):
            continue
        module = environment.get("DJANGO_SETTINGS_MODULE")
        if module:
            assert (
                importlib.util.find_spec(module) is not None
            ), f"compose service {name} names {module!r}, which does not exist"


def rendered_with(*overrides: str) -> subprocess.CompletedProcess:
    return helm("template", "gradellm", str(CHART), *overrides)


def test_a_setting_the_chart_does_not_name_can_still_reach_the_pods():
    result = rendered_with("--set", "config.extraEnv.THROTTLE_SHARE=60/minute")

    assert result.returncode == 0, result.stderr[:300]
    docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
    deployments = [
        doc
        for doc in docs
        if doc.get("kind") == "Deployment" and "frontend" not in doc["metadata"]["name"]
    ]
    assert deployments
    for doc in deployments:
        assert pod_env(doc).get("THROTTLE_SHARE") == "60/minute", (
            f"{doc['metadata']['name']} did not receive it; without a passthrough "
            "every environment-driven setting needs a chart change to tune"
        )


def test_an_extra_setting_cannot_quietly_shadow_one_the_chart_owns():
    result = rendered_with("--set", "config.extraEnv.GRADELLM_LOG_LEVEL=DEBUG")

    assert result.returncode != 0, (
        "two env entries with one name leave Kubernetes keeping the last, so "
        "the override would depend on template ordering rather than on values"
    )
    assert "GRADELLM_LOG_LEVEL" in result.stderr


def test_an_extra_setting_cannot_move_a_credential_out_of_the_secret():
    result = rendered_with("--set", "config.extraEnv.DJANGO_SECRET_KEY=not-a-secret")

    assert result.returncode != 0, (
        "an env value written in the release is readable by anyone who can run "
        "helm get values, which is the whole reason the secret exists"
    )
    assert "DJANGO_SECRET_KEY" in result.stderr


def test_the_migrations_job_runs_migrations_for_every_app():
    jobs = [doc for doc in rendered() if doc.get("kind") == "Job"]

    assert jobs, "nothing applies the schema, so a new app's tables never appear"
    commands = [
        " ".join(
            (job["spec"]["template"]["spec"]["containers"][0].get("command") or [])
            + (job["spec"]["template"]["spec"]["containers"][0].get("args") or [])
        )
        for job in jobs
    ]
    assert any(
        "manage.py migrate" in command for command in commands
    ), f"no job runs migrate; found {commands}"
    assert not any("--app" in command for command in commands), (
        "naming apps one by one means the next app added ships without its "
        "tables; migrate with no arguments covers whatever is installed"
    )


def test_every_queue_the_application_dispatches_to_has_a_worker():
    from gradellm.workers.base import POOLS

    docs = rendered()
    consumed: set[str] = set()
    for doc in docs:
        if doc.get("kind") != "Deployment":
            continue
        container = doc["spec"]["template"]["spec"]["containers"][0]
        for argument in (container.get("args") or []) + (container.get("command") or []):
            if argument.startswith("--queues="):
                consumed.update(argument.removeprefix("--queues=").split(","))

    missing = [pool for pool in POOLS if pool not in consumed and pool != "cpu"]
    assert not missing, (
        f"{missing} have no deployment consuming them, so any step placed there "
        f"waits forever. Consumed: {sorted(consumed)}"
    )


def test_enabled_litellm_routes_api_and_workers_through_a_private_service():
    result = rendered_with("--set", "litellm.enabled=true")
    assert result.returncode == 0, result.stderr
    docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
    proxy = next(
        doc
        for doc in docs
        if doc["kind"] == "Deployment" and doc["metadata"]["name"].endswith("-litellm")
    )
    name = proxy["metadata"]["name"]
    service = next(
        doc for doc in docs if doc["kind"] == "Service" and doc["metadata"]["name"] == name
    )
    assert service["spec"]["type"] == "ClusterIP"
    assert service["spec"]["ports"][0]["port"] == 4000
    pod = proxy["spec"]["template"]["spec"]
    assert pod["automountServiceAccountToken"] is False
    container = pod["containers"][0]
    assert container["securityContext"]["readOnlyRootFilesystem"] is True
    assert "@sha256:" in container["image"]
    keys = {
        e["name"]: e["valueFrom"]["secretKeyRef"]["name"]
        for e in container["env"]
        if "valueFrom" in e
    }
    assert keys == {
        "OPENROUTER_API_KEY": "gradellm-litellm",
        "LITELLM_MASTER_KEY": "gradellm-litellm",
    }
    for doc in docs:
        if doc["kind"] != "Deployment":
            continue
        component = doc["spec"]["template"]["metadata"]["labels"]["app.kubernetes.io/component"]
        if component not in {"api", "worker"}:
            continue
        env = pod_env(doc)
        assert env["LITELLM_BASE_URL"] == f"http://{name}:4000/v1"
        assert env["LITELLM_API_KEY"] == "<secret>"
        assert env["GRADELLM_DEFAULT_JUDGES"] == "litellm,litellm-text"
        assert env["GRADELLM_AGENT_MODEL"].startswith("litellm:")
        assert "OPENROUTER_API_KEY" not in env


def test_worker_ready_and_heartbeats_drive_local_checks_without_broker(tmp_path, monkeypatch):
    import os
    import time

    from celery import signals
    from celery.utils.dispatch import Signal

    from gradellm.core.healthcheck import check_worker
    from gradellm.observability.worker import _install_heartbeat

    for name in ("worker_init", "worker_ready", "heartbeat_sent", "worker_shutdown"):
        monkeypatch.setattr(signals, name, Signal(name=name))
    path = tmp_path / "worker.heartbeat"
    monkeypatch.setenv("GRADELLM_WORKER_HEARTBEAT_FILE", str(path))
    _install_heartbeat(path)
    path.touch()
    signals.worker_init.send(sender=None)
    signals.heartbeat_sent.send(sender=None)
    assert not check_worker()[0]
    signals.worker_ready.send(sender=None)
    assert check_worker()[0]
    stale = time.time() - 90
    os.utime(path, (stale, stale))
    assert not check_worker()[0]
    signals.heartbeat_sent.send(sender=None)
    assert check_worker()[0]
    signals.worker_shutdown.send(sender=None)
    assert not check_worker()[0]


@pytest.mark.parametrize("keda", [True, False])
def test_each_pool_has_one_scaler_and_can_drain_old_consumers(keda):
    result = rendered_with(
        "--set",
        "worker.autoscaling.enabled=true",
        "--set",
        f"worker.autoscaling.keda.enabled={str(keda).lower()}",
        "--set",
        "worker.autoscaling.keda.brokerAddress=broker:6379",
        "--set",
        "worker.autoscaling.keda.brokerDatabase=4",
        "--set",
        "worker.pools.runner.autoscaling.maxReplicas=9",
        "--set",
        "frontend.autoscaling.enabled=true",
    )
    assert result.returncode == 0, result.stderr
    docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
    for deployment in (doc for doc in docs if doc["kind"] == "Deployment"):
        name = deployment["metadata"]["name"]
        if name.endswith("-beat"):
            continue
        spec = deployment["spec"]
        assert "replicas" not in spec
        assert spec["strategy"]["rollingUpdate"]["maxUnavailable"] == 0
        scalers = [
            doc
            for doc in docs
            if doc["kind"] in {"HorizontalPodAutoscaler", "ScaledObject"}
            and doc["spec"]["scaleTargetRef"]["name"] == name
        ]
        assert len(scalers) == 1
        if "-worker-" not in name:
            continue
        assert pod_env(deployment)["GRADELLM_WORKER_HEARTBEAT_FILE"]
        scale = scalers[0]["spec"]
        if name.endswith("-runner"):
            assert scale["maxReplicaCount" if keda else "maxReplicas"] == 9
        if keda:
            assert scalers[0]["kind"] == "ScaledObject"
            trigger = scale["triggers"][0]["metadata"]
            assert trigger["databaseIndex"] == "4"
            assert trigger["listName"] == name.rsplit("-worker-", 1)[1]
        else:
            assert scalers[0]["kind"] == "HorizontalPodAutoscaler"


def test_kustomize_separates_redis_roles_and_migrates_once():
    root = REPO / "infra/k8s/base"
    docs = [d for p in root.glob("*.yaml") for d in yaml.safe_load_all(p.read_text()) if d]
    config = next(d["data"] for d in docs if d["kind"] == "ConfigMap")
    keys = ("CELERY_BROKER_URL", "CELERY_RESULT_BACKEND", "REDIS_URL")
    assert [config[k].rsplit("/", 1)[-1] for k in keys] == ["0", "1", "2"]
    assert set(keys) <= set(chart_values()["secretKeys"].values())
    assert len([doc for doc in docs if doc["kind"] == "Job"]) == 1
    for doc in docs:
        if doc["kind"] != "Deployment":
            continue
        spec = doc["spec"]
        assert "migrate" not in str(spec["template"]["spec"].get("initContainers"))
        if doc["metadata"]["name"] != "gradellm-beat":
            assert "replicas" not in spec


KUBE_WORKER_OPTIONS = (
    "sandbox.kubernetes.kubeconfigSecret=grading-access,"
    "sandbox.kubernetes.namespace=grading-jobs,"
    "sandbox.kubernetes.runtimeClass=gvisor,"
    "sandbox.kubernetes.isolationVerified=true,"
    "sandbox.kubernetes.image=registry.example/tests@sha256:" + "a" * 64
)


@pytest.mark.parametrize(
    "shared",
    [
        "sandbox.provider=kubernetes",
        "sandbox.provider=opensandbox,sandbox.opensandbox.existingSecret=remote-access",
    ],
)
def test_kubernetes_requires_a_worker_image_for_shared_and_named_sandboxes(shared):
    result = rendered_with("--set", shared, "--set", KUBE_WORKER_OPTIONS)
    assert result.returncode != 0
    assert "sandbox.workerImage" in result.stderr and "kubectl" in result.stderr


@pytest.mark.parametrize("provider", ["disabled", "kubernetes", "opensandbox"])
def test_sandbox_control_plane_is_private_to_runner_and_agent(provider):
    flags = []
    if provider == "kubernetes":
        flags = [
            "--set",
            "sandbox.provider=kubernetes,sandbox.workerImage=registry.example/runner:1",
            "--set",
            KUBE_WORKER_OPTIONS,
            "--set",
            "sandbox.controlPlaneEgress[0].cidr=192.0.2.3/32,"
            "sandbox.controlPlaneEgress[0].port=6443",
        ]
    elif provider == "opensandbox":
        flags = [
            "--set",
            "sandbox.provider=opensandbox,sandbox.opensandbox.existingSecret=grading-access",
        ]
    result = rendered_with(*flags)
    assert result.returncode == 0, result.stderr[:400]
    docs = [doc for doc in yaml.safe_load_all(result.stdout) if doc]
    isolated = set()
    for doc in docs:
        if doc["kind"] not in {"Deployment", "Job"}:
            continue
        pod = doc["spec"]["template"]
        pool = pod["metadata"]["labels"].get("gradellm.io/pool")
        spec = pod["spec"]
        container = spec["containers"][0]
        env = pod_env(doc)
        assert not any("hostPath" in vol for vol in spec.get("volumes", []))
        client_checks = [
            step for step in spec.get("initContainers", []) if step["name"] == "check-kubectl"
        ]
        if provider == "kubernetes" and pool in {"runner", "agent"}:
            (check,) = client_checks
            assert check["image"] == container["image"]
            assert check["command"] == ["kubectl", "version", "--client=true"]
            assert check["securityContext"] == container["securityContext"]
            assert not {"env", "envFrom", "volumeMounts"}.intersection(check)
        else:
            assert not client_checks
        if provider == "disabled" or pool not in {"runner", "agent"}:
            assert "grading-access" not in str(spec)
            assert "KUBECONFIG" not in env
            assert not any(
                key.startswith(("GRADELLM_KUBERNETES_", "GRADELLM_OPENSANDBOX_")) for key in env
            )
            assert env.get("GRADELLM_SANDBOX_PROVIDER", "none") == "none"
            continue
        assert spec["automountServiceAccountToken"] is False
        assert env["GRADELLM_SANDBOX_PROVIDER"] == provider
        assert "envFrom" not in container
        isolated.add(pool)
        if provider == "kubernetes":
            assert container["image"] == "registry.example/runner:1"
            volumes = {vol["name"]: vol for vol in spec["volumes"]}
            secret = volumes["sandbox-kubeconfig"]["secret"]
            assert secret["secretName"] == "grading-access"
            assert secret["items"] == [{"key": "kubeconfig", "path": "kubeconfig"}]
            mounts = {item["name"]: item for item in container["volumeMounts"]}
            mount = mounts["sandbox-kubeconfig"]
            assert mount["readOnly"] is True
            assert env["KUBECONFIG"] == mount["mountPath"] + "/kubeconfig"
            assert env["GRADELLM_KUBERNETES_NAMESPACE"] == "grading-jobs"
            assert env["GRADELLM_KUBERNETES_RUNTIME_CLASS"] == "gvisor"
            assert env["GRADELLM_KUBERNETES_ISOLATION_VERIFIED"] == "1"
        else:
            refs = {
                item["name"]: item["valueFrom"]["secretKeyRef"]
                for item in container["env"]
                if item["name"].startswith("GRADELLM_OPENSANDBOX_")
            }
            assert set(refs) == {
                "GRADELLM_OPENSANDBOX_URL",
                "GRADELLM_OPENSANDBOX_API_KEY",
                "GRADELLM_OPENSANDBOX_IMAGE",
            }
            for key, secret in refs.items():
                assert secret == {"name": "grading-access", "key": key}
    assert isolated == (set() if provider == "disabled" else {"runner", "agent"})
    policies = [
        doc["spec"]
        for doc in docs
        if doc["kind"] == "NetworkPolicy"
        and doc["metadata"]["name"].endswith("-sandbox-control")
    ]
    if provider == "kubernetes":
        (policy,) = policies
        assert policy["podSelector"]["matchExpressions"] == [
            {"key": "gradellm.io/pool", "operator": "In", "values": ["runner", "agent"]}
        ]
        assert policy["egress"] == [
            {
                "to": [{"ipBlock": {"cidr": "192.0.2.3/32"}}],
                "ports": [{"protocol": "TCP", "port": 6443}],
            }
        ]
    else:
        assert not policies


@pytest.mark.parametrize(
    "value",
    [
        "sandbox.provider=opensandbox",
        "sandbox.provider=kubernetes",
        "sandbox.provider=kubernetes,sandbox.kubernetes.kubeconfigSecret=unverified",
        "sandbox.provider=opensandbox,sandbox.hostSocket.enabled=true",
        "config.extraEnv.GRADELLM_OPENSANDBOX_KEY_EXAMPLE=redacted",
        "secretKeys.sandbox=GRADELLM_OPENSANDBOX_API_KEY",
    ],
)
def test_chart_refuses_incomplete_or_shared_sandbox_access(value):
    assert rendered_with("--set", value).returncode != 0


def test_chart_binds_recovery_to_public_origin_and_api_only_mail():
    api = next(d for d in backend_deployments() if d["metadata"]["name"].endswith("-api"))
    assert pod_env(api)["GRADELLM_ALLOW_PASSWORD_RESET"] == "false"
    assert (
        pod_env(api)["GRADELLM_CONSOLE_URL"] == "https://" + chart_values()["ingress"]["host"]
    )
    result = rendered_with(
        "--set",
        "mail.host=relay.example.edu,mail.existingSecret=smtp,mail.fromAddress=grades@example.edu",
        "--set",
        "mail.egressCIDRs[0]=192.0.2.25/32",
    )
    assert result.returncode == 0, result.stderr
    docs = [d for d in yaml.safe_load_all(result.stdout) if d]
    for deployment in (d for d in docs if d["kind"] == "Deployment"):
        env = pod_env(deployment)
        if deployment["metadata"]["name"].endswith("-api"):
            assert env["DJANGO_EMAIL_HOST_PASSWORD"] == "<secret>"
            assert env["DJANGO_EMAIL_HOST"] == "relay.example.edu"
            assert "GRADELLM_ALLOW_PASSWORD_RESET" not in env
        else:
            assert "DJANGO_EMAIL_HOST_PASSWORD" not in env
    policy = next(d["spec"] for d in docs if d["metadata"]["name"].endswith("-api-mail"))
    assert policy["podSelector"]["matchLabels"]["app.kubernetes.io/component"] == "api"
    assert policy["egress"][0]["to"] == [{"ipBlock": {"cidr": "192.0.2.25/32"}}]
    assert policy["egress"][0]["ports"][0]["port"] == 587


def test_chart_refuses_unscoped_or_plaintext_mail_settings():
    for flag in ("mail.host=relay.example.edu", "config.extraEnv.DJANGO_EMAIL_HOST_PASSWORD=x"):
        assert rendered_with("--set", flag).returncode != 0
