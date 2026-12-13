from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from gradellm_client.client import GradeLLM, GradeLLMError, RateLimited
from gradellm_client.models import (
    Capabilities,
    Citation,
    CriterionScore,
    FeedbackItem,
    Grade,
    Judgement,
    Report,
    Run,
    Verdict,
)

try:
    __version__ = version("gradellm-client")
except PackageNotFoundError:
    __version__ = "0.0.0.dev0"

__all__ = [
    "Capabilities",
    "Citation",
    "CriterionScore",
    "FeedbackItem",
    "Grade",
    "GradeLLM",
    "GradeLLMError",
    "Judgement",
    "RateLimited",
    "Report",
    "Run",
    "Verdict",
    "__version__",
]
