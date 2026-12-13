from __future__ import annotations

from gradellm.core.exceptions import ConfigurationError, GradeLLMError
from gradellm.gateway.completion import Attempt


class FailureClass:
    RATE_LIMIT = "rate_limit"
    AUTH = "auth"
    CONTEXT_LENGTH = "context_length"
    CONTENT_FILTER = "content_filter"
    TRANSPORT = "transport"
    INVALID_REQUEST = "invalid_request"
    BAD_RESPONSE = "bad_response"

    ALL = (
        RATE_LIMIT,
        AUTH,
        CONTEXT_LENGTH,
        CONTENT_FILTER,
        TRANSPORT,
        INVALID_REQUEST,
        BAD_RESPONSE,
    )


RETRY_SAME_DEPLOYMENT = frozenset({FailureClass.RATE_LIMIT, FailureClass.TRANSPORT})

COUNTS_AGAINST_HEALTH = frozenset(
    {FailureClass.RATE_LIMIT, FailureClass.TRANSPORT, FailureClass.BAD_RESPONSE}
)


class GatewayError(GradeLLMError):
    pass


class NoDeploymentAvailable(ConfigurationError):
    pass


class DeploymentFailure(GatewayError):
    def __init__(
        self,
        failure: str,
        message: str,
        *,
        retry_after: float | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.failure = failure
        self.message = message
        self.retry_after = retry_after
        self.status = status


class ContentFiltered(GatewayError):
    def __init__(self, message: str, *, deployment: str = "", group: str = "") -> None:
        super().__init__(message)
        self.deployment = deployment
        self.group = group


class GatewayExhausted(GatewayError):
    def __init__(
        self,
        message: str,
        *,
        failure: str = FailureClass.TRANSPORT,
        attempts: tuple[Attempt, ...] = (),
        retry_after: float | None = None,
        group: str = "",
    ) -> None:
        super().__init__(message)
        self.detail = message
        self.failure = failure
        self.attempts = attempts
        self.retry_after = retry_after
        self.group = group


__all__ = [
    "COUNTS_AGAINST_HEALTH",
    "RETRY_SAME_DEPLOYMENT",
    "ContentFiltered",
    "DeploymentFailure",
    "FailureClass",
    "GatewayError",
    "GatewayExhausted",
    "NoDeploymentAvailable",
]
