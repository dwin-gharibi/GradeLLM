# Tasks: GradeLLM Additive Improvements

**Input**: Design documents from `specs/plan.md`  
**Prerequisites**: No modifications to core grading pipelines, LLM invocation logic, or primary database schemas.

## Phase 1: Setup & Boundaries

- [X] T001 Verify core "do not touch" boundaries and create `specs/plan.md` and `specs/tasks.md`

## Phase 2: User Story 1 — Course Benchmarks for Checking Graders (P1)

**Goal**: Provide configurable course-specific evaluation benchmarks integrated optionally with the existing `run_benchmark` harness without altering default grading behavior.  
**Independent Test**: Load and run `run_course_benchmark` offline with `heuristic` judge across course fixtures and confirm env-guard disables it cleanly.

- [X] T002 [P] [US1] Create Python CS101 course benchmark fixtures in `backend/tests/fixtures/benchmarks/courses/cs101_python.json`
- [X] T003 [P] [US1] Create Web Dev course benchmark fixtures in `backend/tests/fixtures/benchmarks/courses/web_dev.json`
- [X] T004 [US1] Implement configurable course benchmark runner wrapper in `backend/gradellm/evaluation/course_benchmark.py` (with `GRADELLM_ENABLE_COURSE_BENCHMARKS` and `GRADELLM_BENCHMARK_LIVE_MODEL` guards)
- [X] T005 [US1] Add unit tests for course benchmarks in `backend/tests/test_course_benchmarks.py`

## Phase 3: User Story 2 — Live Kubernetes Cluster Validation Harness (P2)

**Goal**: Provide an optional, reproducible live Kubernetes smoke-test harness that leaves normal CI fast and unaffected.  
**Independent Test**: Run `infra/scripts/test-k8s-live.sh --dry-run` and verify `make test-k8s-live` target exists and validates sandbox pod execution sequence.

- [X] T006 [US2] Create live Kubernetes validation script in `infra/scripts/test-k8s-live.sh`
- [X] T007 [P] [US2] Add optional `test-k8s-live` target to `Makefile`
- [X] T008 [P] [US2] Document live cluster smoke test usage in `infra/sandbox-kubernetes/README.md`
- [X] T009 [US2] Add harness contract tests in `backend/tests/test_k8s_live_harness.py`

## Phase 4: User Story 3 — Student Regrade Request Flow (P3)

**Goal**: Let students submit and view regrade requests via a dedicated API endpoint and optional UI component using separate JSONL storage, validation, rate limiting, and feature flag control.  
**Independent Test**: Submit valid/invalid regrade requests, verify persistence in separate JSONL store with hashed token, verify rate limiting, and verify feature flag disables the endpoint.

- [X] T010 [US3] Implement isolated regrade request store, validation, rate limiter, and DRF view in `backend/gradellm/api/regrade.py`
- [X] T011 [US3] Register additive `participants/<str:token>/regrades/` route in `backend/gradellm/api/urls.py`
- [X] T012 [P] [US3] Create student regrade request UI component in `frontend/src/components/regrade-request-form.tsx`
- [X] T013 [US3] Add unit tests for regrade request storage, validation, rate limiting, and feature flag in `backend/tests/test_regrade_requests.py`

## Phase 5: User Story 4 — Private Security Vulnerability Disclosure (P4)

**Goal**: Provide a documented private disclosure channel in `SECURITY.md` and RFC 9116 `security.txt` without exposing secrets or PII.  
**Independent Test**: Validate `SECURITY.md` and `frontend/public/.well-known/security.txt` contain required disclosure fields.

- [X] T014 [P] [US4] Update `SECURITY.md` with private disclosure email, advisory link, SLA, and `security.txt` reference
- [X] T015 [P] [US4] Create RFC 9116 disclosure file in `frontend/public/.well-known/security.txt`
- [X] T016 [US4] Add security disclosure contract test in `backend/tests/test_security_disclosure.py`

## Phase 6: Final Verification & Reporting

- [X] T017 Run available tests and syntax checks, verify all new files are isolated and reversible, mark tasks complete in `specs/tasks.md`, and report summary

## Dependencies & Execution Order

- **Phase 1** blocks nothing and is completed first.
- **US1 (T002–T005)**, **US2 (T006–T009)**, **US3 (T010–T013)**, and **US4 (T014–T016)** are completely independent of each other and touch disjoint files.
- **Phase 6 (T017)** runs after all story phases complete.

## Phase 7: Gap Audit Remediation (Gaps 1–15)

- [X] T018 [P] Add `.github/CODEOWNERS` (Gap 1)
- [X] T019 [P] Document skipped/optional verification suites in `docs/optional-verification.md` (Gap 3)
- [X] T020 [P] Document all new env vars in `.env.example` (Gap 8)
- [X] T021 [P] Add `benchmark-courses` and `test-standalone` targets in `Makefile` (Gaps 4, 7)
- [X] T022 [P] Update `SECURITY.md`, `frontend/public/.well-known/security.txt`, and `backend/tests/test_security_disclosure.py` with real GitHub advisory URL and RFC 9116 absolute URIs (Gaps 9, 13)
- [X] T023 [P] Add dry-run execution test in `backend/tests/test_k8s_live_harness.py` (Gap 5)
- [X] T024 Update `backend/gradellm/api/regrade.py` for staff review view, IP rate limit, optional `ParticipantLink` validation, optional Django cache limiter, persistent default path + size cap, narrowed exception guard, and `datetime.UTC` (Gaps 2, 10, 11, 12, 14)
- [X] T025 Register staff `regrades/` route in `backend/gradellm/api/urls.py` (Gap 2)
- [X] T026 Fix `/api/v1/` path in `frontend/src/components/regrade-request-form.tsx` and wire it into `frontend/src/app/me/[token]/page.tsx` (Gap 6)
- [X] T027 Add `workflow_dispatch` optional checks job in `.github/workflows/ci.yml` (Gap 15)
- [X] T028 Update `backend/tests/test_regrade_requests.py` for new store cap, IP limiter, and staff review helpers
- [X] T029 Run ruff, prettier/syntax checks, standalone pytest, commit, push, and verify GitHub Actions status on `main`
