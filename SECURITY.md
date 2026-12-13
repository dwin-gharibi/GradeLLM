# Security Policy

## Reporting a Vulnerability

Please report security vulnerabilities privately to the maintainers rather than opening a public GitHub issue. Include:

- Affected component (`backend/`, `frontend/`, `sdk/`, or `infra/`)
- Reproduction steps or proof-of-concept
- Impact assessment

## Security Architecture Highlights

- **Multi-tenant isolation**: Tenant and membership resolution is bound strictly to the authenticated principal; inactive tenants are rejected.
- **RBAC**: Every tenant-scoped endpoint enforces explicit `RequirePermission` checks and `read_own` ownership filtering.
- **Sandbox isolation**: Production workloads run in hardened containers (`--cap-drop ALL`, `--read-only`, `--network none`, `--pids-limit`, `--ulimit fsize`).
- **SSRF & Webhooks**: Outbound integration requests route through `egress.client()` with IP pinning; inbound webhooks verify HMAC/provider signatures fail-closed.
