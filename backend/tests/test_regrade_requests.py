from __future__ import annotations

from pathlib import Path

import pytest

from gradellm.api.regrade import (
    RateLimitExceeded,
    RegradeRequestStore,
    SlidingWindowRateLimiter,
    ValidationError,
    hash_participant_token,
    submit_regrade_request,
)


def test_submit_and_list_regrade_requests_isolated_store(tmp_path: Path):
    store = RegradeRequestStore(path=tmp_path / "regrades.jsonl")
    limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=3600)

    record = submit_regrade_request(
        participant_token="tok-student-1",
        payload={
            "submission_id": "sub-123",
            "criterion_key": "correctness",
            "reason": "The edge case test was passing locally with Python 3.12.",
        },
        store=store,
        limiter=limiter,
    )
    assert record.status == "pending"
    assert record.participant_token_hash == hash_participant_token("tok-student-1")
    # Ensure raw participant token is never written to disk
    raw_contents = store.path.read_text(encoding="utf-8")
    assert "tok-student-1" not in raw_contents

    items = store.list_for_token("tok-student-1")
    assert len(items) == 1
    assert items[0].submission_id == "sub-123"
    assert store.list_for_token("tok-other-student") == []


def test_regrade_request_validation(tmp_path: Path):
    store = RegradeRequestStore(path=tmp_path / "regrades.jsonl")
    limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=3600)

    with pytest.raises(ValidationError, match="submission_id"):
        submit_regrade_request(
            participant_token="tok-1",
            payload={"reason": "This is a valid length reason."},
            store=store,
            limiter=limiter,
        )

    with pytest.raises(ValidationError, match="at least 10 characters"):
        submit_regrade_request(
            participant_token="tok-1",
            payload={"submission_id": "sub-1", "reason": "too short"},
            store=store,
            limiter=limiter,
        )


def test_regrade_request_rate_limiting(tmp_path: Path):
    store = RegradeRequestStore(path=tmp_path / "regrades.jsonl")
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=3600)

    for idx in range(2):
        submit_regrade_request(
            participant_token="tok-rate",
            payload={
                "submission_id": f"sub-{idx}",
                "reason": "Please review the rubric grading for this item.",
            },
            store=store,
            limiter=limiter,
        )

    with pytest.raises(RateLimitExceeded):
        submit_regrade_request(
            participant_token="tok-rate",
            payload={
                "submission_id": "sub-3",
                "reason": "One more request that should be rate limited.",
            },
            store=store,
            limiter=limiter,
        )


def test_regrade_request_feature_flag_disable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("GRADELLM_ENABLE_REGRADE_REQUESTS", "0")
    store = RegradeRequestStore(path=tmp_path / "regrades.jsonl")
    with pytest.raises(PermissionError, match="disabled"):
        submit_regrade_request(
            participant_token="tok-1",
            payload={
                "submission_id": "sub-1",
                "reason": "This should fail while feature flag is off.",
            },
            store=store,
        )
