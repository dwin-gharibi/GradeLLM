# Connect multiple sandbox services

A named sandbox selects an operator-approved driver. Each driver has its own HTTPS service, image and key. Reviewers in a workspace can use only targets granted to that workspace.

## 1. Verify compatibility

GradeLLM uses the OpenSandbox lifecycle v1 API and the authenticated server proxy for foreground execd. The service must enforce deny-all egress with `dns+nft`. The approved image needs Python 3, a non-root user and an empty, writable `/workspace`.

The provider label describes the infrastructure. Use `kubernetes`, `vm`, `opensandbox`, `cubesandbox` or `custom` with this adapter only if the endpoint supports the same OpenSandbox protocol. For a Kubernetes API server use the built-in [direct Kubernetes driver](kubernetes-sandbox.md). An SSH host or unrelated vendor API needs its own installed isolation driver. Keep the existing deployment default separate from these profile-only connections.

## 2. Grant workspaces access

Set `GRADELLM_AGENT_SANDBOX_TARGETS` identically on the API and grading workers. Use exact workspace slugs. This example grants a Kubernetes-backed service to the algebra course and a VM-backed service to the programming course.

```json
{
  "algebra-lab": {
    "provider": "kubernetes",
    "driver": "math-pool",
    "tenants": ["algebra"]
  },
  "programming-lab": {
    "provider": "vm",
    "driver": "code-pool",
    "tenants": ["programming"]
  }
}
```

## 3. Install connections on the workers

For one service see [OpenSandbox setup](opensandbox.md). For several services in Compose, provide the named key variables through a private `env_file` on `worker-runner` only. Use one secret per driver. Keep the file outside version control. Restarting containers does not reload changed environment variables, so recreate the affected services after a change.

Set `GRADELLM_OPENSANDBOX_DRIVERS` on each worker running reviewer sessions or connection checks. Replace these example origins and images with your approved values.

```json
{
  "math-pool": {
    "url": "https://math.example.edu",
    "image": "registry.example.edu/grade/math:2026.1",
    "api_key_env": "GRADELLM_OPENSANDBOX_KEY_MATH"
  },
  "code-pool": {
    "url": "https://code.example.edu",
    "image": "registry.example.edu/grade/code:2026.1",
    "api_key_env": "GRADELLM_OPENSANDBOX_KEY_CODE"
  }
}
```

- Provide the two keys through the worker's secret store as separate environment variables. Keep secrets out of JSON, course settings and images.
- Each connection needs a unique reference starting with `GRADELLM_OPENSANDBOX_KEY_` followed by 1–64 uppercase letters, digits or underscores. Reusing a reference disables both entries.
- Use HTTPS origins without user information, paths, queries or fragments. Driver and target IDs accept letters, digits, hyphens and underscores up to 64 characters.
- Leave `GRADELLM_SANDBOX_PROVIDER` set to the normal parent provider. Use distinct driver IDs for named connections. A missing credential prevents registration. Connections never inherit the default OpenSandbox key.
- Restart affected processes after changing targets, connections or keys. The worker registry initializes at startup.

## 4. Check the connection before assignment

In the algebra workspace, open **Settings → Sandboxes**. Choose **Kubernetes**, enter `algebra-lab` as the target ID, set limits and save. **Configured** means the deployment recognizes the target.

With `tenant.manage`, choose **Check connection**. The worker starts a disposable session, checks that a non-root command can read a test file and removes the session. It uses no learner work. After the check passes, choose **New reviewer** or edit an existing reviewer in **Grader agents**. Confirm the named sandbox and effective tool permissions before saving.

For automation, send `POST /api/v1/sandbox-profiles/{id}/check/` with an empty JSON object. Expect HTTP 202 and a `check_id`. Poll `GET /api/v1/sandbox-profiles/{id}/check/?check_id={check_id}` every two seconds until the status becomes `passed` or `failed`. The console stops waiting after 150 seconds. Allow 15 seconds between new checks in the same workspace.

If a target needs setup, verify the provider, target ID and workspace slug. If the check fails, verify the worker's driver ID, secret reference, compatible service and image. A pending result can indicate a worker or queue problem. Pause affected profiles during maintenance and check again after rotating credentials.
