# Implementation Plan: GradeLLM Additive Improvements

## Scope & Constraints

All 4 improvements are **additive, isolated, and reversible**:
- Preserve all existing behavior, public interfaces, and primary database schemas.
- Guard optional/new behavior behind environment variables or feature flags so it can be disabled without reverting code.
- Follow existing repository conventions (`backend/gradellm/`, `backend/tests/`, `infra/`, `frontend/`, `SECURITY.md`, `Makefile`).

## Explicit "Do Not Touch" Boundaries

The following core modules MUST NOT be modified:
- `backend/gradellm/evaluation/graph.py`, `orchestrator.py`, `services.py`, `tasks.py`, `locking.py`, `placement.py`
- `backend/gradellm/judges/` (existing judge invocation logic and registry)
- `backend/gradellm/scoring/` and `backend/gradellm/evidence/`
- `backend/gradellm/submissions/` and `backend/gradellm/rubrics/`
- Existing database migrations and primary grading record models (`EvaluationRun`, `Submission`, `Rubric`, `Evidence`)

## Technical Context

- **Backend**: Python 3.11+/Django REST Framework (`backend/gradellm/`)
- **Frontend**: Next.js / TypeScript (`frontend/src/`)
- **Infrastructure**: Kustomize / Kubernetes sandbox manifests (`infra/sandbox-kubernetes/`, `infra/k8s/`)
- **Tests**: pytest (`backend/tests/`), Jest/Vitest (`frontend/src/__tests__/`)
- **Security Policy**: `SECURITY.md`

---

## Feature Mapping

### 1. Course Benchmarks for Checking Graders (US1)
- **Existing**: `backend/gradellm/evaluation/harness.py` (`run_benchmark`, `load_benchmark_cases`) and 4 golden cases in `backend/tests/fixtures/benchmarks/golden_v1.json`.
- **Additive changes**:
  - `backend/tests/fixtures/benchmarks/courses/cs101_python.json`: Course-specific Python benchmark cases (correctness, edge cases, style, documentation, security basics).
  - `backend/tests/fixtures/benchmarks/courses/web_dev.json`: Course-specific Web Development benchmark cases (HTML semantics, API validation, accessibility).
  - `backend/gradellm/evaluation/course_benchmark.py`: Optional configurable runner wrapper (`run_course_benchmark`) supporting:
    - Env guard: `GRADELLM_ENABLE_COURSE_BENCHMARKS` (defaults to enabled for explicit CLI/test invocation, can be set to `0`/`false` to disable).
    - Course selection (`course="cs101_python"` or `"all"`).
    - Optional real-model mode (`use_live_model=True` gated by `GRADELLM_BENCHMARK_LIVE_MODEL=1` and explicit `judge_name`), defaulting to offline `heuristic` judge so CI never hits external LLMs unexpectedly.
    - Delegates directly to existing `gradellm.evaluation.harness.run_benchmark` without modifying it.
  - `backend/tests/test_course_benchmarks.py`: Tests verifying fixture loading, course filtering, offline heuristic execution, env-guard disabling, and non-regression of existing `golden_v1.json`.

### 2. Live Kubernetes Cluster Validation Harness (US2)
- **Existing**: `infra/sandbox-kubernetes/` manifests and `backend/tests/test_kubernetes_sandbox.py` (manifest/unit checks only).
- **Additive changes**:
  - `infra/scripts/test-k8s-live.sh`: Reproducible bash script that:
    - Checks prerequisites (`kubectl`, optional `kind` or `minikube`, or `K8S_CONTEXT`).
    - Creates an isolated test namespace (default: `gradellm-live-test`), configurable via `GRADELLM_K8S_TEST_NAMESPACE`.
    - Optionally creates/deletes a temporary `kind` cluster when `GRADELLM_K8S_CREATE_KIND=1`.
    - Applies `infra/sandbox-kubernetes` manifests (dry-run or live into the test namespace), deploys a minimal smoke-test grading pod running as non-root UID 65532 with read-only root, verifies execution output, and cleans up the namespace via `trap`.
    - Supports `--dry-run` mode so CI or developers without a cluster can validate the harness command sequence safely.
  - `infra/sandbox-kubernetes/README.md`: Append a short "Live Cluster Smoke Test" section documenting usage.
  - `Makefile`: Add optional `test-k8s-live` phony target calling `./infra/scripts/test-k8s-live.sh`.
  - `backend/tests/test_k8s_live_harness.py`: Unit tests validating script existence, executable flags/syntax basics, Makefile target presence, and `--dry-run` contract.

### 3. Student Regrade Request Flow (US3)
- **Existing**: `frontend/src/app/me/[token]/page.tsx` and `backend/gradellm/boards/api.py` (`participants/<token>/`), with no submission mechanism for regrades/appeals.
- **Additive changes**:
  - **Separate isolated storage** (does NOT touch primary grading tables or add migrations to core apps):
    - `backend/gradellm/api/regrade.py`: Standalone module implementing:
      - `RegradeRequest` dataclass with `id`, `participant_token_hash` (SHA-256 hashed so raw tokens are not leaked in storage), `submission_id`, `criterion_key` (optional), `reason`, `status` (`"pending"`), `created_at`.
      - Append-only JSONL file store (`RegradeRequestStore`) at `GRADELLM_REGRADE_STORE_PATH` (default: `<temp>/gradellm_regrade_requests.jsonl` or `backend/data/regrade_requests.jsonl`), using safe locking/append.
      - Feature flag guard: `GRADELLM_ENABLE_REGRADE_REQUESTS` (default `"1"`, returns HTTP 404/503 if set to `"0"`/`"false"`).
      - Input validation: non-empty `submission_id`, `reason` length between 10 and 2000 characters, sanitized strings.
      - In-memory sliding-window rate limiter (configurable via `GRADELLM_REGRADE_RATE_LIMIT`, default 5 requests per hour per hashed token).
      - DRF API view `RegradeRequestView` supporting `POST` (create request) and `GET` (list own requests for that participant token).
  - `backend/gradellm/api/urls.py`: Add one additive route `participants/<str:token>/regrades/` pointing to `RegradeRequestView`.
  - `frontend/src/components/regrade-request-form.tsx`: Minimal, self-contained client component for students to submit a regrade request on their dashboard (validation feedback, status confirmation, graceful error handling).
  - `backend/tests/test_regrade_requests.py`: Unit tests covering validation, separate JSONL persistence, token hashing, rate limiting, feature flag disablement, and duplicate/GET listing.

### 4. Private Security Vulnerability Disclosure Channel (US4)
- **Existing**: `SECURITY.md` states "report security vulnerabilities privately" with no contact channel.
- **Additive changes**:
  - `SECURITY.md`: Add dedicated private reporting email (`security@gradellm.example` — clearly marked as configurable placeholder if self-hosted), GitHub Security Advisories URL guidance, response SLA expectations, PGP/encryption guidance, and link to `/.well-known/security.txt`.
  - `frontend/public/.well-known/security.txt`: RFC 9116 compliant `security.txt` with `Contact`, `Expires`, `Preferred-Languages`, `Policy`, and `Canonical` fields (no secrets or PII).
  - `backend/tests/test_security_disclosure.py`: Automated check verifying `SECURITY.md` contains private contact info and `security.txt` follows RFC 9116 required fields (`Contact:`, `Expires:`) without exposing secrets or internal credentials.

---

## Gap Audit Remediation Plan (Gaps 1–15)

All fixes remain **additive, isolated, and reversible**. Core grading pipelines, LLM invocation logic, and primary database schemas remain untouched.

| Gap | Remediation | Target Files |
|-----|-------------|--------------|
| 1 | Add repository ownership routing | `.github/CODEOWNERS` |
| 2 | Add staff regrade review endpoint (list & status update on JSONL store) | `backend/gradellm/api/regrade.py`, `backend/gradellm/api/urls.py` |
| 3 | Document skipped-by-default live/PG/helm/kustomize/OpenSSL test suites | `docs/optional-verification.md` |
| 4 | Add cross-platform standalone test target | `Makefile` |
| 5 | Execute `test-k8s-live.sh --dry-run` in pytest | `backend/tests/test_k8s_live_harness.py` |
| 6 | Render `RegradeRequestForm` in student portal & fix `/api/v1/` URL | `frontend/src/components/regrade-request-form.tsx`, `frontend/src/app/me/[token]/page.tsx` |
| 7 | Wire `benchmark-courses` target | `Makefile` |
| 8 | Document all 8 new env vars | `.env.example` |
| 9 | Replace `.example` placeholder email with GitHub Security Advisories URL | `SECURITY.md`, `frontend/public/.well-known/security.txt` |
| 10 | Add optional IP rate limit & active `ParticipantLink` validation | `backend/gradellm/api/regrade.py` |
| 11 | Support optional Django cache backend for rate limiting | `backend/gradellm/api/regrade.py` |
| 12 | Change default store path to `backend/data/regrade_requests.jsonl` & add `GRADELLM_REGRADE_MAX_BYTES` cap | `backend/gradellm/api/regrade.py` |
| 13 | Use absolute HTTPS URLs in RFC 9116 `security.txt` | `frontend/public/.well-known/security.txt`, `backend/tests/test_security_disclosure.py` |
| 14 | Narrow DRF import exception guard to `(ImportError, ImproperlyConfigured)` & fix ruff `UP017` + formatting | `backend/gradellm/api/regrade.py` |
| 15 | Add `workflow_dispatch`-only optional checks job | `.github/workflows/ci.yml` |
