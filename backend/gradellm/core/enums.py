from __future__ import annotations

from django.db import models


class AssetKind(models.TextChoices):
    SOURCE_CODE = "source_code", "Source code"
    NOTEBOOK = "notebook", "Notebook"
    PDF = "pdf", "PDF document"
    MARKDOWN = "markdown", "Markdown"
    DOCUMENT = "document", "Word/text document"
    SLIDES = "slides", "Presentation"
    SPREADSHEET = "spreadsheet", "Spreadsheet"
    IMAGE = "image", "Image"
    VIDEO = "video", "Video"
    AUDIO = "audio", "Audio"
    ARCHIVE = "archive", "Archive"
    REPOSITORY = "repository", "Source repository"
    WEBSITE = "website", "Website / web app"
    FIGMA = "figma", "Figma design"
    MOBILE_APP = "mobile_app", "Mobile application"
    CAD = "cad", "CAD model"
    MODEL_3D = "model_3d", "3D model"
    DATASET = "dataset", "Dataset"
    CONFIG = "config", "Configuration"
    UNKNOWN = "unknown", "Unknown"


class EvidenceKind(models.TextChoices):
    METRIC = "metric", "Metric"
    OBSERVATION = "observation", "Observation"
    VIOLATION = "violation", "Violation"
    SATISFACTION = "satisfaction", "Satisfaction"
    JUDGMENT = "judgment", "Judgment"
    ARTIFACT = "artifact", "Artifact"
    ERROR = "error", "Error"
    ANNOTATION = "annotation", "Annotation"


class Modality(models.TextChoices):
    RULE = "rule", "Rule engine"
    STATIC = "static", "Static analysis"
    EXECUTION = "execution", "Sandbox execution"
    JUDGE = "judge", "LLM judge"
    VISION = "vision", "Vision model"
    EXTERNAL = "external", "External service"
    HUMAN = "human", "Human"
    DERIVED = "derived", "Derived"


class Severity(models.TextChoices):
    INFO = "info", "Info"
    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


SEVERITY_WEIGHT: dict[str, float] = {
    Severity.INFO: 0.0,
    Severity.LOW: 0.25,
    Severity.MEDIUM: 0.5,
    Severity.HIGH: 0.8,
    Severity.CRITICAL: 1.0,
}


class RunStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    DETECTING = "detecting", "Detecting assets"
    RUNNING = "running", "Running"
    AGGREGATING = "aggregating", "Aggregating"
    NEEDS_REVIEW = "needs_review", "Needs human review"
    COMPLETED = "completed", "Completed"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"

    @classmethod
    def terminal(cls) -> set[str]:
        return {cls.COMPLETED, cls.NEEDS_REVIEW, cls.FAILED, cls.CANCELLED}


class StepStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    READY = "ready", "Ready"
    RUNNING = "running", "Running"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    SKIPPED = "skipped", "Skipped"
    CACHED = "cached", "Cached"

    @classmethod
    def terminal(cls) -> set[str]:
        return {cls.SUCCEEDED, cls.FAILED, cls.SKIPPED, cls.CACHED}

    @classmethod
    def satisfied(cls) -> set[str]:
        return {cls.SUCCEEDED, cls.CACHED, cls.SKIPPED}


class JudgeMode(models.TextChoices):
    STRICT = "strict", "Strict"
    BALANCED = "balanced", "Balanced"
    EDUCATIONAL = "educational", "Educational"
    INDUSTRY = "industry", "Industry"
    EXAM = "exam", "Exam"
    RECRUITER = "recruiter", "Recruiter"


class VotingStrategy(models.TextChoices):
    MEAN = "mean", "Mean"
    MEDIAN = "median", "Median"
    MAJORITY = "majority", "Majority vote"
    WEIGHTED = "weighted", "Weighted by judge reliability"
    CONFIDENCE_WEIGHTED = "confidence_weighted", "Weighted by self-reported confidence"
    TRIMMED_MEAN = "trimmed_mean", "Trimmed mean (drop outliers)"


class SourceKind(models.TextChoices):
    UPLOAD = "upload", "Direct upload"
    GITHUB = "github", "GitHub"
    GITLAB = "gitlab", "GitLab"
    TELEGRAM = "telegram", "Telegram bot"
    MOODLE = "moodle", "Moodle"
    QUERA = "quera", "Quera"
    JUNIORA = "juniora", "Juniora"
    CANVAS = "canvas", "Canvas LMS"
    GOOGLE_CLASSROOM = "google_classroom", "Google Classroom"
    GOOGLE_DRIVE = "google_drive", "Google Drive"
    FIGMA = "figma", "Figma"
    S3 = "s3", "Object storage"
    URL = "url", "Public URL"
    API = "api", "API"
