# Security Policy

## Reporting a Vulnerability

Please report security vulnerabilities **privately** to the maintainers rather than opening a public GitHub issue.

### Private Disclosure Channels

- **GitHub Security Advisories (primary)**: Submit a private report at <https://github.com/mahajialirezaei/GradeLLM/security/advisories/new>.
- **Machine-readable policy (`security.txt`)**: Served at `/.well-known/security.txt` (RFC 9116), sourced from `frontend/public/.well-known/security.txt`.
- **Self-hosted deployments**: Operators running their own instance should replace the contact URL in `frontend/public/.well-known/security.txt` with their own monitored security inbox or advisory form.

### What to Include

- Affected component (`backend/`, `frontend/`, `sdk/`, or `infra/`)
- Reproduction steps or proof-of-concept
- Impact assessment and any suggested remediation

### Response Expectations

- **Acknowledgement**: Within 3 business days of receipt.
- **Triage & status update**: Within 7 business days.
- **Coordinated disclosure**: Please allow maintainers reasonable time to prepare and release a fix before publishing details.

Do **not** include production secrets, API keys, or personal student data in vulnerability reports.

## Security Architecture Highlights

- **Multi-tenant isolation**: Tenant and membership resolution is bound strictly to the authenticated principal; inactive tenants are rejected.
- **RBAC**: Every tenant-scoped endpoint enforces explicit `RequirePermission` checks and `read_own` ownership filtering.
- **Sandbox isolation**: Production workloads run in hardened containers (`--cap-drop ALL`, `--read-only`, `--network none`, `--pids-limit`, `--ulimit fsize`).
- **SSRF & Webhooks**: Outbound integration requests route through `egress.client()` with IP pinning; inbound webhooks verify HMAC/provider signatures fail-closed.
