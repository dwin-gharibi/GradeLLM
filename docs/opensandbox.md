# Run grading commands in OpenSandbox

The `opensandbox` provider creates a fresh remote sandbox for a grading session.
The grading worker stages the submission in a private temporary directory and
uploads it over HTTPS. Commands run on the remote service. The provider has no
local execution fallback and does not mount a host directory or Docker socket.

## Prepare the service

Use an OpenSandbox deployment you operate and trust to process learner data.
The integration uses the [v1 lifecycle API](https://github.com/opensandbox-group/OpenSandbox/blob/main/specs/sandbox-lifecycle.yml)
and the [execd API](https://github.com/opensandbox-group/OpenSandbox/blob/main/specs/execd-api.yaml)
through the authenticated same-origin server proxy on port 44772. The HTTP client
is included with GradeLLM. No separate Python SDK is required.

- Terminate TLS with a certificate trusted by the worker. Expose only the
  authenticated server to grading workers. Keep sandbox ports private.
  OpenSandbox places its [server proxy in maintenance mode](https://github.com/opensandbox-group/OpenSandbox/blob/main/server/configuration.md#proxy).
  A deployment that disables this path, including Kubernetes execd signing
  configurations that reject proxy requests, needs another integration.
- Use a current server and execd supporting foreground native `argv`, command
  timeouts and network policy readback. Configure the
  [egress sidecar](https://github.com/opensandbox-group/OpenSandbox/blob/main/server/configuration.md#egress)
  with `mode = "dns+nft"` and `disable_ipv6 = true`. On Docker, use bridge networking.
  GradeLLM requests deny-all with no exceptions, then checks the sidecar policy
  before uploading files. DNS-only filtering is insufficient. Enforce isolation,
  CPU, memory, disk and process quotas at the runtime too.
- Prepare an operator-owned Linux image with a non-root UID and primary GID,
  an empty writable `/workspace`, `tail`, Python 3 with the standard `resource`
  module, `/bin/sh` and all dependencies needed by your tests. Use an immutable
  image digest in production. Keep credentials out of the image. Do not grant
  privileged mode, host mounts or access to management services.

## Configure the workers

Supply these variables to workers that can execute sandboxes. Replace the
example origin and image with your own. Inject `GRADELLM_OPENSANDBOX_API_KEY`
from your server secret store. The origin must omit paths, credentials, queries
and fragments, including the API's `/v1` prefix.

```dotenv
GRADELLM_OPENSANDBOX_URL=https://sandboxes.example.edu
GRADELLM_OPENSANDBOX_IMAGE=registry.example.edu/grading/python:2026-12
```

To make OpenSandbox the default runner for that worker pool, set
`GRADELLM_SANDBOX_PROVIDER=opensandbox`. In the supplied Compose project, set `GRADELLM_RUNNER_PROVIDER=opensandbox` to select this worker setting. Remove the Docker socket and group from remote-only runners as shown in the [runner override](kubernetes-sandbox.md#build-the-kubernetes-runner), omitting its kubeconfig mount and Kubernetes variables. Keep the network setting disabled.
To offer a named sandbox only to selected workspaces, configure an operator
target in the API and worker environments. This example authorizes the
`course-demo` workspace to use a target named `remote-python`.

```dotenv
GRADELLM_AGENT_SANDBOX_TARGETS={"remote-python":{"provider":"opensandbox","driver":"opensandbox","tenants":["course-demo"]}}
```

In **Settings**, open **Sandboxes** and choose **New sandbox**. Choose
**OpenSandbox**, enter `remote-python` as the **Target ID**, and set the
reviewer's limits. Assign the named sandbox to a reviewer. An approved target
selects a registered driver. Instructors cannot change its URL, image or API key.

## Verify before grading

Select **Check connection** on the saved profile. The runner creates a session, verifies a random file with a non-root command and closes the session. A green result checks one worker. Verify the agent path separately.

Start with a small practice assignment that prints a known string. Check its
run for the expected output and verify on the service that the sandbox was
deleted. A configuration check alone does not prove connectivity, image access,
or network enforcement. A missing key, policy mismatch, root image, unsupported
proxy or failed upload stops the session.

The service receives CPU and memory limits at creation and a millisecond timeout
for each command. GradeLLM also limits file size and process count in the remote
launcher. The mirror accepts up to 2,000 files and 256 MiB total. Absolute paths,
traversal, links, backslashes and environment-variable expansion are refused.
Staged files and reviewer edits are readable through the local mirror. Changes
made by running a command persist remotely for subsequent commands. Read those
outputs through a command, since remote filesystem changes are never copied back
into the worker.

Standard output and standard error share the configured byte budget, capped at
2 MiB. A broken execution stream, excessive transport output or timeout closes
the session. Closing requests deletion and removes the worker's mirror. A
mandatory remote expiry of 2 to 60 minutes limits orphaned sessions if a worker
or the control plane becomes unavailable. Monitor `sandbox.remote_cleanup_failed`
events and check the affected session IDs on the service.
