from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml
from django.conf import settings

REPO = Path(settings.BASE_DIR).parent
DOCKER = REPO / "infra/docker"
CHART = REPO / "infra/helm/gradellm"


def dockerfile(name: str) -> str:
    return re.sub(r"\\\n\s*", " ", (DOCKER / name).read_text())


def cmd_argv(name: str) -> list[str]:
    match = re.search(r"^CMD\s+(\[[^\]]*\])", dockerfile(name), re.M)
    assert match, f"{name} has no exec-form CMD"
    return json.loads(match.group(1))


def env_of(text: str, key: str) -> str | None:
    match = re.search(rf"^ENV\b[^\n]*?\b{re.escape(key)}=(\S+)", text, re.M)
    return match.group(1).strip('"') if match else None


def expand(value: str) -> str:
    value = re.sub(r"\$\{(\w+):-([^}]*)\}", r"\2", value)
    return re.sub(r"\$\{(\w+)\}", "", value)


def compose() -> dict:
    return yaml.safe_load((REPO / "docker-compose.yml").read_text())


def volumes_of(service: dict) -> list[str]:
    return [expand(str(entry)) for entry in service.get("volumes") or []]


def rendered_with_socket() -> list[dict]:
    try:
        result = subprocess.run(
            [
                "helm",
                "template",
                "gradellm",
                str(CHART),
                "--set",
                "sandbox.hostSocket.enabled=true",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        pytest.skip("helm is not installed")
    if result.returncode != 0:
        pytest.skip(f"helm failed: {result.stderr[:200]}")
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def test_the_backend_image_ships_the_server_its_cmd_names():
    server = cmd_argv("backend.Dockerfile")[0]
    requirements = (REPO / "backend/requirements/base.txt").read_text()
    named = {
        re.split(r"[=<>\[]", line, maxsplit=1)[0].strip().lower()
        for line in requirements.splitlines()
        if line.strip() and not line.startswith("#")
    }

    assert server in named, (
        f"the image's CMD is {server}, which requirements/base.txt never installs, "
        "so a container started as shipped exits immediately"
    )


def test_the_backend_image_installs_everything_its_dockerfile_runs():
    text = dockerfile("backend.Dockerfile")
    assert "requirements/base.txt" in text
    assert (
        "requirements/dev.txt" not in text
    ), "a production image that installs the dev requirements ships a test runner"


def test_the_image_that_runs_sandboxes_has_a_client_for_them():
    text = dockerfile("backend.Dockerfile")
    assert "/usr/local/bin/docker" in text, (
        "the docker sandbox provider shells out to the docker CLI, and the "
        "image it runs in does not contain one"
    )


def test_the_console_image_gets_the_build_output_it_copies():
    text = dockerfile("frontend.Dockerfile")
    config = (REPO / "frontend/next.config.mjs").read_text()

    if ".next/standalone" in text:
        assert re.search(r'output:\s*"standalone"', config), (
            "the image copies .next/standalone, which next build only writes "
            'when next.config sets output: "standalone" - without it the COPY '
            "fails and no console image is ever produced"
        )


def test_the_console_server_binds_where_its_healthcheck_looks():
    text = dockerfile("frontend.Dockerfile")
    assert env_of(text, "HOSTNAME") == "0.0.0.0", (
        "docker sets HOSTNAME to the container id and the Next standalone "
        "server binds to whatever it finds there, so the healthcheck on "
        "loopback never connects and the container never reports healthy"
    )
    assert re.search(
        r"^HEALTHCHECK .*http://127\.0\.0\.1:3000/", text, re.M
    ), "Alpine wget can resolve localhost to ::1, which the IPv4 listener cannot serve"


def test_the_build_context_leaves_out_what_must_not_ship():
    ignored = {
        line.strip()
        for line in (REPO / ".dockerignore").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    }
    for pattern in (".git", "**/node_modules", "**/.env", "**/.venv"):
        assert pattern in ignored, f".dockerignore lets {pattern} into every image"


def test_the_taskfile_only_names_services_the_stack_defines():
    import re as _re

    tasks = (REPO / "Taskfile.yml").read_text()
    defined = set(compose()["services"])
    for overlay in REPO.glob("docker-compose.*.yml"):
        root = yaml.compose(overlay.read_text(), Loader=yaml.SafeLoader)
        services = next(value for key, value in root.value if key.value == "services")
        defined.update(key.value for key, _ in services.value)

    for line in tasks.splitlines():
        match = _re.search(r"\{\{\.COMPOSE\}\}(.*)", line)
        if not match or " logs " not in match.group(1):
            continue
        tail = match.group(1).split(" logs ")[1].strip().strip('"')
        named = [word for word in tail.split() if not word.startswith("-")]
        unknown = [name for name in named if name not in defined]
        assert not unknown, f"a task tails {unknown}, which the stack never defines"


def test_a_container_that_serves_no_page_is_not_asked_for_one():
    import re as _re

    web = _re.search(r"HEALTHCHECK[^\n]*\n?\s*CMD\s+(.+)", dockerfile("backend.Dockerfile"))
    assert web, "the backend image has no healthcheck"

    for name, service in compose()["services"].items():
        command = str(service.get("command", ""))
        if "celery" not in command:
            continue

        override = service.get("healthcheck")
        assert override, (
            f"compose service {name} runs celery and inherits the image's web "
            "healthcheck, so it reports unhealthy for as long as it runs and "
            "`docker compose up --wait` never returns"
        )
        assert "curl" not in str(override["test"])
        assert "healthcheck" in " ".join(override["test"])


def test_every_probe_the_deployments_run_is_a_check_that_exists():
    import re as _re

    source = (Path(settings.BASE_DIR) / "gradellm/core/healthcheck.py").read_text()
    known = set(_re.findall(r'"(\w+)":\s*check_\w+', source))
    assert known, "the healthcheck module registers nothing"

    wanted: set[str] = set()
    for path in (CHART / "templates").glob("*.yaml"):
        for match in _re.finditer(r'gradellm\.core\.healthcheck",\s*"(\w+)"', path.read_text()):
            wanted.add(match.group(1))
    for service in compose()["services"].values():
        test = (service.get("healthcheck") or {}).get("test") or []
        joined = " ".join(str(part) for part in test)
        if "gradellm.core.healthcheck" in joined:
            wanted.add(joined.split()[-1])

    unknown = wanted - known
    assert not unknown, f"a probe runs {sorted(unknown)}, which the module does not define"


def test_only_a_service_that_can_reach_the_daemon_asks_for_a_sandbox():
    for name, service in compose()["services"].items():
        environment = service.get("environment")
        if not isinstance(environment, dict):
            continue
        if environment.get("GRADELLM_SANDBOX_PROVIDER") != "docker":
            continue
        assert any("docker.sock" in volume for volume in volumes_of(service)), (
            f"compose service {name} is told to sandbox with docker and has no "
            "socket to do it with, so every sandboxed step silently does nothing"
        )


def test_a_worker_holding_the_socket_shares_a_workspace_path_with_the_daemon():
    for name, service in compose()["services"].items():
        mounts = volumes_of(service)
        if not any("docker.sock" in volume for volume in mounts):
            continue

        root = (service.get("environment") or {}).get("GRADELLM_SANDBOX_WORKDIR_ROOT")
        assert root, (
            f"compose service {name} can start sandboxes but names no shared "
            "workspace, so it stages files at a path the daemon cannot resolve"
        )
        root = expand(str(root))
        assert f"{root}:{root}" in mounts, (
            f"compose service {name} stages sandboxes in {root}, which is not "
            "bind-mounted from the identical host path - the daemon would mount "
            "an empty directory and the sandbox would see no submission"
        )
        assert service.get("group_add"), (
            f"compose service {name} is given the socket as a non-root user "
            "and no group that can open it"
        )


def test_the_kustomize_base_does_not_promise_a_sandbox_it_cannot_start():
    import yaml as _yaml

    base = REPO / "infra/k8s/base"
    docs = [
        doc
        for path in base.glob("*.yaml")
        for doc in _yaml.safe_load_all(path.read_text())
        if doc
    ]
    config = next(
        doc["data"]
        for doc in docs
        if doc.get("kind") == "ConfigMap" and "GRADELLM_SANDBOX_PROVIDER" in doc["data"]
    )
    if config["GRADELLM_SANDBOX_PROVIDER"] == "none":
        return

    sockets = [
        volume
        for doc in docs
        if doc.get("kind") == "Deployment"
        for volume in doc["spec"]["template"]["spec"].get("volumes") or []
        if "docker.sock" in str(volume)
    ]
    assert sockets, (
        "the base tells every pod to sandbox with docker and gives none of them "
        "a socket, so every sandboxed step quietly produces no evidence"
    )


def test_the_ansible_worker_shares_a_workspace_path_with_the_daemon():
    template = (REPO / "infra/ansible/roles/gradellm/templates/compose.yml.j2").read_text()
    if "docker.sock" not in template:
        return

    root = "{{ gradellm_sandbox_workdir_root }}"
    assert f"{root}:{root}" in template, (
        "the ansible worker mounts the socket but stages sandboxes at a path " "only it can see"
    )
    assert "group_add" in template, "the ansible worker cannot open the socket it mounts"
    assert (
        "GRADELLM_SANDBOX_WORKDIR_ROOT"
        in (REPO / "infra/ansible/roles/gradellm/templates/env.j2").read_text()
    )


def test_the_chart_gives_its_sandbox_pools_a_path_the_node_shares():
    seen = 0
    for doc in rendered_with_socket():
        if doc.get("kind") != "Deployment":
            continue
        spec = doc["spec"]["template"]["spec"]
        volumes = {volume["name"]: volume for volume in spec.get("volumes") or []}
        if "container-socket" not in volumes:
            continue

        seen += 1
        name = doc["metadata"]["name"]
        container = spec["containers"][0]
        environment = {
            entry["name"]: entry.get("value", "") for entry in container.get("env") or []
        }
        root = environment.get("GRADELLM_SANDBOX_WORKDIR_ROOT")
        assert root, f"{name} can start sandboxes but names no shared workspace"

        assert "sandbox-workdir" in volumes, f"{name} has no shared workspace volume"
        assert volumes["sandbox-workdir"]["hostPath"]["path"] == root, (
            f"{name} stages sandboxes in {root} and mounts a different host path, "
            "so the node's daemon would hand every sandbox an empty directory"
        )
        mounts = {
            mount["name"]: mount["mountPath"] for mount in container.get("volumeMounts") or []
        }
        assert mounts.get("sandbox-workdir") == root

    assert seen, "no pool in the chart was given the container socket"


def test_the_chart_makes_the_shared_workspace_writable_before_the_worker_starts():
    for doc in rendered_with_socket():
        if doc.get("kind") != "Deployment":
            continue
        spec = doc["spec"]["template"]["spec"]
        if not any(
            volume["name"] == "container-socket" for volume in spec.get("volumes") or []
        ):
            continue

        initialisers = spec.get("initContainers") or []
        assert initialisers, (
            f"{doc['metadata']['name']} mounts a hostPath the kubelet creates as "
            "root and mode 0755, and then runs unprivileged inside it"
        )
        assert any("chmod" in " ".join(step.get("command") or []) for step in initialisers)


def kustomize() -> str:
    import shutil as _shutil

    binary = _shutil.which("kustomize")
    if binary:
        arguments = [binary, "build"]
    elif _shutil.which("kubectl"):
        arguments = [_shutil.which("kubectl"), "kustomize"]
    else:
        pytest.skip("neither kustomize nor kubectl is installed")

    result = subprocess.run(
        [*arguments, str(REPO / "infra/k8s/overlays/production")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"the production overlay does not build: {result.stderr}"
    assert not result.stderr.strip(), f"kustomize warned: {result.stderr.strip()}"
    return result.stdout


def test_the_production_overlay_builds_without_complaint():
    docs = [doc for doc in yaml.safe_load_all(kustomize()) if doc]
    kinds = {doc["kind"] for doc in docs}
    assert {"Deployment", "ConfigMap", "Service"} <= kinds or "Deployment" in kinds


def test_the_overlay_keeps_every_deployment_selectable():
    for doc in (doc for doc in yaml.safe_load_all(kustomize()) if doc):
        if doc.get("kind") != "Deployment":
            continue
        selector = doc["spec"]["selector"]["matchLabels"]
        labels = doc["spec"]["template"]["metadata"]["labels"]
        missing = {k: v for k, v in selector.items() if labels.get(k) != v}
        assert not missing, (
            f"{doc['metadata']['name']} selects on {missing}, which its own pods "
            "do not carry, so it would run zero replicas"
        )


def declared_version() -> str:
    return (REPO / "VERSION").read_text().strip()


def test_every_release_artefact_names_the_same_version():
    import json as _json

    version = declared_version()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"VERSION holds {version!r}"

    chart = yaml.safe_load((CHART / "Chart.yaml").read_text())
    sdk = (REPO / "sdk/python/pyproject.toml").read_text()
    console = _json.loads((REPO / "frontend/package.json").read_text())
    overlay = yaml.safe_load(
        (REPO / "infra/k8s/overlays/production/kustomization.yaml").read_text()
    )

    import gradellm

    declared = {
        "chart version": chart["version"],
        "chart appVersion": str(chart["appVersion"]),
        "sdk": re.search(r'^version = "(.*)"$', sdk, re.M).group(1),
        "console": console["version"],
        "the backend package": gradellm.__version__,
    }
    for name, found in declared.items():
        assert found == version, (
            f"{name} says {found} and VERSION says {version}; a release built "
            "from this tree would ship parts labelled differently"
        )

    for image in overlay["images"]:
        assert image["newTag"] == f"v{version}", (
            f"the production overlay pins {image['name']} at {image['newTag']}, "
            f"which is not the {version} everything else in this tree is"
        )


def test_everything_that_runs_the_backend_is_given_a_shared_cache():
    sources = {
        "compose": (REPO / "docker-compose.yml").read_text(),
        "ansible": (REPO / "infra/ansible/roles/gradellm/templates/env.j2").read_text(),
        "kustomize": (REPO / "infra/k8s/base/configmap.yaml").read_text(),
        "helm": (REPO / "infra/helm/gradellm/templates/_helpers.tpl").read_text(),
    }
    for label, text in sources.items():
        assert "REDIS_URL" in text, (
            f"{label} never sets REDIS_URL, so the cache falls back to the "
            "container's own localhost where nothing listens. Every rate limit "
            "and quota then fails open, logging a warning per request instead "
            "of enforcing anything."
        )


def test_the_compose_cache_is_not_the_broker_or_the_result_backend():
    text = (REPO / "docker-compose.yml").read_text()
    urls = {
        name: re.search(rf"^\s+{name}: (\S+)$", text, re.M)
        for name in ("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND")
    }
    found = {name: match.group(1) for name, match in urls.items() if match}
    assert len(found) == 3, f"compose is missing one of {sorted(urls)}"
    assert len(set(found.values())) == 3, (
        f"two of these share a redis database: {found}. Celery expires and "
        "flushes keys the cache expects to still be there."
    )
