from __future__ import annotations

import hashlib
import os
import pathlib
import time
from collections.abc import Iterator
from typing import Any

import httpx
from typing_extensions import Self

from gradellm_client.models import Capabilities, Judgement, Report, Run

DEFAULT_TIMEOUT = 30.0
SKIP_DIRECTORIES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        ".next",
        "target",
        ".gradle",
        ".idea",
        ".vscode",
        ".terraform",
    }
)


class GradeLLMError(RuntimeError):
    def __init__(self, message: str, status: int, detail: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail


class RateLimited(GradeLLMError):
    def __init__(self, retry_after: float | None) -> None:
        super().__init__("rate limited", 429)
        self.retry_after = retry_after


REPEATABLE = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})


class GradeLLM:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        *,
        tenant: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = 4,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("GRADELLM_URL", "")).rstrip("/")
        if not self.base_url:
            raise ValueError("base_url is required (or set GRADELLM_URL)")
        self.api_key = api_key or os.environ.get("GRADELLM_API_KEY", "")
        self.tenant = tenant or os.environ.get("GRADELLM_TENANT")
        self.max_retries = max_retries
        self._client = client or httpx.Client(timeout=timeout, follow_redirects=True)

    def _headers(self, extra: dict | None = None) -> dict:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.tenant:
            headers["X-Tenant"] = self.tenant
        headers.update(extra or {})
        return headers

    def _send_request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        follow = kwargs.pop("follow_redirects", self._client.follow_redirects)
        response = self._client.request(method, url, follow_redirects=False, **kwargs)
        redirects = 0
        while response.is_redirect:
            next_request = response.next_request
            if not follow or next_request is None:
                raise GradeLLMError(
                    f"{url} returned an unfollowed redirect", response.status_code
                )
            current, target = response.url, next_request.url
            same_origin = (current.scheme, current.port) == (target.scheme, target.port)
            https_upgrade = (
                current.scheme == "http"
                and target.scheme == "https"
                and current.port in (None, 80)
                and target.port in (None, 443)
            )
            if target.host != current.host or not (same_origin or https_upgrade):
                raise GradeLLMError(
                    f"Refusing redirect outside the API origin to {target.host}", 0
                )
            if redirects >= self._client.max_redirects:
                raise GradeLLMError(f"Too many redirects from {url}", response.status_code)
            redirects += 1
            response = self._client.send(next_request, follow_redirects=False)
        return response

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}/api/v1/{path.lstrip('/')}"
        headers = self._headers(kwargs.pop("headers", None))
        repeatable = method.upper() in REPEATABLE

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self._send_request(method, url, headers=headers, **kwargs)
            except httpx.TransportError as exc:
                last_error = exc
                if attempt == self.max_retries or not repeatable:
                    raise GradeLLMError(
                        f"could not reach {url}: {exc}"
                        + (
                            ""
                            if repeatable
                            else f". {method.upper()} was not retried, because the "
                            "server may have carried it out before the connection "
                            "broke and sending it again would repeat it."
                        ),
                        0,
                    ) from exc
                time.sleep(self._backoff(attempt))
                continue

            if response.status_code == 429:
                retry_after = _retry_after(response)
                if attempt == self.max_retries:
                    raise RateLimited(retry_after)
                time.sleep(retry_after if retry_after is not None else self._backoff(attempt))
                continue

            if response.status_code >= 500 and attempt < self.max_retries and repeatable:
                time.sleep(self._backoff(attempt))
                continue

            if response.status_code >= 400:
                detail: Any = None
                message = f"HTTP {response.status_code}"
                try:
                    detail = response.json()
                    if isinstance(detail, dict) and isinstance(detail.get("detail"), str):
                        message = detail["detail"]
                except ValueError:
                    detail = response.text[:500]
                raise GradeLLMError(message, response.status_code, detail)

            if response.status_code == 204 or not response.content:
                return None
            return response.json()

        raise GradeLLMError(str(last_error), 0)

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(2**attempt, 30)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def capabilities(self) -> Capabilities:
        return Capabilities.from_api(self.request("GET", "capabilities/"))

    def run(self, run_id: str) -> Run:
        return Run.from_api(self.request("GET", f"runs/{run_id}/"))

    def _pages(self, path: str, **filters: Any) -> Iterator[dict]:
        params = {k: v for k, v in filters.items() if v is not None}
        page = self.request("GET", path, params=params)
        while True:
            yield from page.get("results", [])
            nxt = page.get("next")
            if not nxt:
                return
            page = self.request("GET", nxt.split("/api/v1/", 1)[1])

    def runs(self, **filters: Any) -> Iterator[Run]:
        for row in self._pages("runs/", **filters):
            yield Run.from_api(row)

    def pipelines(self) -> Iterator[dict]:
        return self._pages("pipelines/")

    def pipeline(self, version_id: str) -> dict:
        return self.request("GET", f"pipelines/{version_id}/")

    def compare_pipeline(self, version_id: str, *, baseline: int | None = None) -> dict:
        params = {"baseline": baseline} if baseline is not None else None
        return self.request("GET", f"pipelines/{version_id}/comparison/", params=params)

    def publish_pipeline(
        self,
        *,
        title: str,
        stages: list[dict],
        parent_id: str | None = None,
        judge_mode: str | None = None,
        pass_threshold: float | None = None,
        review_confidence_threshold: float | None = None,
    ) -> dict:
        path = f"pipelines/{parent_id}/versions/" if parent_id else "pipelines/"
        options = {
            "judge_mode": judge_mode,
            "pass_threshold": pass_threshold,
            "review_confidence_threshold": review_confidence_threshold,
        }
        policy = {k: v for k, v in options.items() if v is not None}
        return self.request("POST", path, json={"title": title, "stages": stages, **policy})

    def run_evidence(
        self, run_id: str, group: str, *, criterion: str | None = None
    ) -> Iterator[dict]:
        params = {"group": group}
        if criterion:
            params["criterion"] = criterion
        return self._pages(f"runs/{run_id}/evidence/", **params)

    def run_pipeline(
        self, version_id: str, *, submission: str, wait: bool = False, timeout: float = 600.0
    ) -> Run:
        data = self.request(
            "POST", "runs/", json={"rubric": version_id, "submission": submission}
        )
        run = Run.from_api(data["run"])
        return self.wait_for(run.id, timeout=timeout) if wait else run

    def report(self, run_id: str) -> Report:
        return Report.from_api(self.request("GET", f"runs/{run_id}/report/"))

    def evidence(self, run_id: str) -> list[dict]:
        return self.request("GET", f"runs/{run_id}/timeline/")

    def review_queue(self) -> list[dict]:
        return _rows(self.request("GET", "review-queue/"))

    def inspect(self, *paths: str | pathlib.Path) -> list[dict]:
        if not paths:
            raise ValueError("name at least one file to inspect")

        files = []
        for name in paths:
            target = pathlib.Path(name)
            files.append({"path": target.name, "content_base64": _b64(target.read_bytes())})
        return (self.request("POST", "inspect/", json={"files": files}) or {}).get("read", [])

    def judges(self) -> list[dict]:
        return (self.request("GET", "judges/") or {}).get("judges", [])

    def tools(self) -> list[dict]:
        return (self.request("GET", "tools/") or {}).get("tools", [])

    def skills(self) -> list[dict]:
        return (self.request("GET", "skills/") or {}).get("skills", [])

    def test_suites(self, **filters: Any) -> list[dict]:
        params = {k: v for k, v in filters.items() if v is not None}
        page = self.request("GET", "test-suites/", params=params) or {}
        return _rows(page)

    def test_suite(self, suite_id: str) -> dict:
        return self.request("GET", f"test-suites/{suite_id}/")

    def test_plan(self, suite_id: str) -> dict:
        return self.request("GET", f"test-suites/{suite_id}/plan/")

    def test_catalogue(self) -> dict:
        return self.request("GET", "test-catalogue/")

    def create_test_suite(
        self,
        *,
        slug: str,
        title: str,
        cases: list[dict],
        assignment: str | None = None,
        rubric: str | None = None,
        **fields: Any,
    ) -> dict:
        if not assignment and not rubric:
            raise ValueError(
                "pass assignment= or rubric=; a suite attached to neither never runs"
            )
        body = {"slug": slug, "title": title, "cases": cases, **fields}
        if assignment:
            body["assignment"] = assignment
        if rubric:
            body["rubric"] = rubric
        return self.request("POST", "test-suites/", json=body)

    def update_test_suite(self, suite_id: str, **fields: Any) -> dict:
        return self.request("PATCH", f"test-suites/{suite_id}/", json=fields)

    def delete_test_suite(self, suite_id: str) -> None:
        self.request("DELETE", f"test-suites/{suite_id}/")

    def graders(self) -> list[dict]:
        page = self.request("GET", "graders/") or {}
        return _rows(page)

    def analytics(self, assignment: str | None = None) -> dict:
        params = {"assignment": assignment} if assignment else None
        return self.request("GET", "analytics/", params=params)

    def submit(
        self,
        path: str | pathlib.Path,
        *,
        assignment: str,
        learner_name: str = "",
        learner_email: str = "",
        external_ref: str = "",
        evaluate: bool = True,
        rubric_slug: str = "",
        max_bytes: int = 32 * 1024 * 1024,
    ) -> dict:
        files = list(_collect(pathlib.Path(path), max_bytes=max_bytes))
        if not files:
            raise ValueError(f"no gradable files under {path}")

        digest = hashlib.sha256()
        for name, data in files:
            digest.update(name.encode())
            digest.update(data)

        payload = {
            "assignment": assignment,
            "learner_name": learner_name,
            "learner_email": learner_email,
            "external_ref": external_ref or f"sdk:{digest.hexdigest()[:32]}",
            "auto_evaluate": evaluate,
            "source": "upload",
            "files": [{"path": name, "content_base64": _b64(data)} for name, data in files],
        }
        if rubric_slug:
            payload["rubric_slug"] = rubric_slug
        return self.request("POST", "submissions/", json=payload)

    def grade(
        self,
        path: str | pathlib.Path,
        *,
        assignment: str,
        wait: bool = False,
        timeout: float = 600.0,
        **kwargs: Any,
    ) -> Run:
        result = self.submit(path, assignment=assignment, evaluate=True, **kwargs)
        evaluation = result.get("evaluation") or {}
        run_id = evaluation.get("run_id")
        if not run_id:
            raise GradeLLMError(
                f"the submission was accepted but no run started: "
                f"{evaluation.get('reason', 'no reason given')}",
                200,
                result,
            )
        return self.wait_for(run_id, timeout=timeout) if wait else self.run(run_id)

    def wait_for(self, run_id: str, *, timeout: float = 600.0) -> Run:
        deadline = time.monotonic() + timeout
        interval = 0.5
        while True:
            run = self.run(run_id)
            if run.is_terminal:
                return run
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"run {run_id} was still {run.status} after {timeout:.0f}s "
                    f"({run.progress:.0%} of its steps done)"
                )
            time.sleep(interval)
            interval = min(interval * 1.5, 5.0)

    def override(self, run_id: str, *, criterion: str, points: float, reason: str) -> dict:
        return self.request(
            "POST",
            f"runs/{run_id}/override/",
            json={"criterion": criterion, "points": points, "reason": reason},
        )

    def release(self, run_id: str, *, reason: str) -> dict:
        return self.request("POST", f"runs/{run_id}/release/", json={"reason": reason})

    def judge(
        self,
        criterion: str,
        *,
        text: str | None = None,
        content: list[dict] | None = None,
        files: list[dict] | None = None,
        facts: list[dict] | None = None,
        judges: list[str] | None = None,
        key: str = "criterion",
        title: str = "",
        max_score: float = 10.0,
        guidance: str = "",
        instructions: str = "",
        anchors: list[dict] | None = None,
        mode: str = "balanced",
        strategy: str = "weighted",
        seed: int = 0,
    ) -> Judgement:
        if not text and not content and not files:
            raise ValueError(
                "pass text= for one piece of content, content= for several, or "
                "files= to have them read before they are judged"
            )

        payload: dict[str, Any] = {
            "criterion": criterion,
            "key": key,
            "max_score": max_score,
            "mode": mode,
            "strategy": strategy,
            "seed": seed,
        }
        if text:
            payload["text"] = text
        if content:
            payload["content"] = content
        if files:
            payload["files"] = files
        if facts:
            payload["facts"] = facts
        if judges:
            payload["judges"] = judges
        if title:
            payload["title"] = title
        if guidance:
            payload["guidance"] = guidance
        if instructions:
            payload["instructions"] = instructions
        if anchors:
            payload["anchors"] = anchors

        try:
            return Judgement.from_api(self.request("POST", "judge/", json=payload))
        except GradeLLMError as exc:
            if exc.status == 422 and isinstance(exc.detail, dict) and "blocked" in exc.detail:
                return Judgement.from_api(exc.detail)
            raise

    def judge_file(self, path: str | pathlib.Path, criterion: str, **kwargs: Any) -> Judgement:
        target = pathlib.Path(path)
        return self.judge(
            criterion,
            files=[{"path": target.name, "content_base64": _b64(target.read_bytes())}],
            **kwargs,
        )

    def replay(self, run_id: str) -> dict:
        return self.request("POST", f"runs/{run_id}/replay/")


def _rows(page: list[dict] | dict | None) -> list[dict]:
    return page if isinstance(page, list) else (page or {}).get("results", [])


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _b64(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode()


def _collect(root: pathlib.Path, *, max_bytes: int) -> Iterator[tuple[str, bytes]]:
    if root.is_file():
        yield root.name, root.read_bytes()
        return

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRECTORIES for part in path.parts):
            continue
        if path.stat().st_size > max_bytes:
            continue
        yield str(path.relative_to(root)), path.read_bytes()
