# GradeLLM SDK

[Project](../README.md) · [Documentation](../docs/README.md) · [API reference](../docs/platform.md#api) · [Python examples](python/README.md)

The Python package provides the `gradellm_client` library and `gradellm` command for Python 3.10 and newer. From the repository root, install both with `python -m pip install './sdk/python[cli]'` or use the disposable Docker example below.

## Try the client

With the [Docker preview](../docs/preview.md) running, check judge availability and worker and connector counts. This read-only request needs no API key. Run it from the repository root and replace `gradellm_default` if you changed the Compose project name.

```sh
docker run --rm --network gradellm_default -w /work \
  -v "$PWD/sdk/python:/source:ro" python:3.11-slim sh -ec '
    cp -R /source/gradellm_client /source/README.md /source/pyproject.toml .
    python -m pip install -q ".[cli]"
    gradellm --url http://api:8000 capabilities
  '
```

To grade an assignment, follow the [workspace setup and permission steps](../docs/platform.md#python-sdk-and-cli). The [Python examples](python/README.md) cover polling, feedback and interrupted uploads.

## Package layout

| File | Responsibility |
| --- | --- |
| [client.py](python/gradellm_client/client.py) | HTTP requests, uploads, retries and polling |
| [models.py](python/gradellm_client/models.py) | Typed responses for runs, grades, reports and citations |
| [cli.py](python/gradellm_client/cli.py) | Command options, output and exit codes |
| [test_client.py](python/tests/test_client.py) | HTTP request and response contracts |
| [pyproject.toml](python/pyproject.toml) | Package metadata, dependencies and command entry point |

## Check a package change

From the repository root, run the tests and check the built distributions. Tests use HTTPX’s mock transport and need no GradeLLM services.

```sh
docker run --rm -w /work -v "$PWD/sdk/python:/source:ro" python:3.11-slim sh -ec '
  cp -R /source/gradellm_client /source/tests /source/README.md /source/pyproject.toml .
  python -m pip install -q -e ".[cli]" pytest ruff build twine
  ruff check gradellm_client tests
  ruff format --check gradellm_client tests
  python -m pytest -q
  python -m build
  python -m twine check dist/*
'
```

Include a sample API response in tests when changing a model. [CI](../.github/workflows/ci.yml) also installs the wheel in a clean environment and verifies public imports.
