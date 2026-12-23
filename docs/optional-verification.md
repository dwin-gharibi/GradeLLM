# Optional & Skipped-by-Default Verification Suites

Some tests in `backend/tests/` skip automatically when external services or CLI tools are unavailable.

| Suite / File | Requirement | How to Run |
|--------------|-------------|------------|
| `test_agent_graph.py`, `test_agent_harness.py`, `test_live_agent_team.py`, `test_live_litellm.py`, `test_live_openrouter.py` | `GRADELLM_LIVE_TESTS=1` and provider API key | Set env vars and run `pytest backend/tests/test_live_*.py` |
| `test_cohort_filters.py` | PostgreSQL (`DATABASE_URL`) | Run via CI `backend` job or local Postgres |
| `test_deployment_contract.py`, `test_image_contract.py` | `helm` and `kustomize` binaries | Install `helm`/`kustomize` or run CI `charts` job |
| `test_egress.py` | `openssl` binary | Install OpenSSL and re-run `pytest backend/tests/test_egress.py` |
| `infra/scripts/test-k8s-live.sh` | `kubectl` (and optional `kind`) | `make test-k8s-live` or `./infra/scripts/test-k8s-live.sh --dry-run` |
| `backend/gradellm/evaluation/course_benchmark.py` | Optional; live mode requires `GRADELLM_BENCHMARK_LIVE_MODEL=1` | `make benchmark-courses` |

For standalone unit tests that do not require Django settings or `backend/.venv`:

```sh
make test-standalone
```
