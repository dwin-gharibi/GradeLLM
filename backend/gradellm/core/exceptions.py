from __future__ import annotations


class GradeLLMError(Exception):
    pass


class ConfigurationError(GradeLLMError):
    pass


class TransientError(GradeLLMError):
    pass


class ProviderRateLimited(TransientError):
    def __init__(self, provider: str, retry_after: float | None = None) -> None:
        super().__init__(f"{provider} rate limited")
        self.provider = provider
        self.retry_after = retry_after


class ProviderUnavailable(TransientError):
    pass


class WorkerError(GradeLLMError):
    def __init__(self, worker: str, message: str) -> None:
        super().__init__(f"[{worker}] {message}")
        self.worker = worker


class UnsupportedAsset(GradeLLMError):
    pass


class SandboxError(GradeLLMError):
    pass


class SandboxTimeout(SandboxError):
    pass


class RuleError(GradeLLMError):
    pass


class JudgeError(GradeLLMError):
    pass


class BudgetExceeded(GradeLLMError):
    pass


class RunCancelled(GradeLLMError):
    pass


class CyclicDependency(ConfigurationError):
    pass
