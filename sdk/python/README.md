# gradellm-client

Python 3.10+ library and command line client for the [GradeLLM](../../README.md) evaluation API.

## Install and configure

From the repository root, install the library and CLI in your Python environment.

```sh
python -m pip install './sdk/python[cli]'
```

Set `GRADELLM_URL` to the server origin, such as `https://gradellm.example.com`. The client adds `/api/v1/`. Set `GRADELLM_TENANT` to the workspace slug and supply `GRADELLM_API_KEY` through your secret store. Check [service permissions](../../docs/platform.md#python-sdk-and-cli) before grading.

## Grade one submission

Use a practice assignment with a default rubric. Replace `integer-sums` with its slug and `solution.py` with your file. The Python and CLI examples each submit work, so choose one for a given attempt.

```python
from gradellm_client import GradeLLM

with GradeLLM() as client:
    run = client.grade(
        "solution.py", assignment="integer-sums", external_ref="practice-001"
    )
    print("Run ID", run.id, flush=True)
    run = client.wait_for(run.id)
    if run.grade is None:
        raise RuntimeError(run.error or run.status)
    print(f"{run.grade.percentage:.1f}% at {run.grade.confidence:.0%} confidence")

    for item in client.report(run.id).weaknesses:
        print(item.body)
        for citation in item.citations:
            print("   ", citation.modality, citation.key, citation.summary)
```

## CLI

```sh
gradellm capabilities
gradellm grade solution.py --assignment integer-sums --ref practice-001 --wait
```

Set `RUN_ID` to the printed ID to inspect the report, filter the evidence or check the review queue.

```sh
gradellm report "$RUN_ID"
gradellm evidence "$RUN_ID" --deterministic-only
gradellm queue
```

| `grade --wait` exit code | Meaning |
| --- | --- |
| 0 | Passing grade |
| 1 | Failing grade |
| 2 | Human review required |
| 3 | Error or missing grade |

Use `--require-judges` followed by judge names to check availability before upload. Choose the grading panel in the assignment settings.

## Recover from an interruption

- **Polling timed out.** Resume with `client.wait_for(run_id)`. Polls start half a second apart and back off to five seconds. The client also honors `Retry-After` on HTTP 429 responses.
- **Upload timed out.** The server may have accepted the upload, so the client skips automatic retries after a connection failure. Check for the submission and run before sending the file again.
- **Reusing a reference.** Assign a distinct `external_ref` (CLI `--ref`) per learner and attempt. The default hashes file paths and contents. Reusing a reference can replace files before a run exists or create another attempt once a run exists.

## Read the evidence

`client.runs()` returns summaries. Check `run.is_summary` or call `run.require_detail()` before reading criterion scores. Fetch the full result with `client.run(run_id)`.

`citation.is_deterministic` identifies rule, static and execution evidence. `citation.scores` excludes external and derived observations, including integrity findings for a human reviewer.

See the [SDK development guide](../README.md#check-a-package-change) for tests and packaging checks.
