from __future__ import annotations

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from gradellm.api import views
from gradellm.api.asset_preview import AssetPreviewView
from gradellm.api.regrade import RegradeRequestView, RegradeResolveView, RegradeReviewView
from gradellm.boards.api import (
    ParticipantDashboardView,
    ParticipantLinkViewSet,
    ParticipantStandingsView,
    PublicScoreboardView,
    ScoreboardViewSet,
)
from gradellm.exports import urls as export_urls
from gradellm.graders.api import GraderProfileViewSet, SkillCatalogueView, SkillPreviewView
from gradellm.graders.extensions import ExtensionViewSet
from gradellm.graders.pipelines import PipelineViewSet
from gradellm.graders.sandboxes import SandboxProfileViewSet
from gradellm.integrations.api import ConnectionViewSet, ConnectorCatalogueView
from gradellm.integrity.api import ReviewFlagViewSet
from gradellm.judges.api import JudgeCatalogueView, JudgeProfileViewSet, JudgeView
from gradellm.judges.inspect_api import InspectView
from gradellm.tenancy.api import (
    ApiKeyViewSet,
    AuditLogViewSet,
    MembershipViewSet,
    RoleCatalogueView,
)
from gradellm.testing.api import TestCatalogueView, TestSuiteViewSet
from gradellm.tools.api import ToolCatalogueView

router = DefaultRouter()
router.register("assignments", views.AssignmentViewSet, basename="assignment")
router.register("learners", views.LearnerViewSet, basename="learner")
router.register("rubrics", views.RubricViewSet, basename="rubric")
router.register("rule-sets", views.RuleSetViewSet, basename="ruleset")
router.register("submissions", views.SubmissionViewSet, basename="submission")
router.register("runs", views.EvaluationRunViewSet, basename="run")

export_urls.register(router)

router.register("connections", ConnectionViewSet, basename="connection")

router.register("members", MembershipViewSet, basename="membership")
router.register("api-keys", ApiKeyViewSet, basename="apikey")
router.register("audit", AuditLogViewSet, basename="audit")

router.register("pipelines", PipelineViewSet, basename="pipeline")
router.register("extensions", ExtensionViewSet, basename="workspace-extension")
router.register("graders", GraderProfileViewSet, basename="grader")
router.register("sandbox-profiles", SandboxProfileViewSet, basename="sandbox-profile")
router.register("judge-profiles", JudgeProfileViewSet, basename="judge-profile")

router.register("review-flags", ReviewFlagViewSet, basename="reviewflag")

router.register("scoreboards", ScoreboardViewSet, basename="scoreboard")
router.register("participant-links", ParticipantLinkViewSet, basename="participantlink")

router.register("test-suites", TestSuiteViewSet, basename="testsuite")

urlpatterns = [
    path("", include(router.urls)),
    path(
        "submissions/<uuid:submission_id>/assets/<uuid:asset_id>/preview/",
        AssetPreviewView.as_view(),
        name="submission-asset-preview",
    ),
    path("review-queue/", views.ReviewQueueView.as_view(), name="review-queue"),
    path(
        "boards/<str:token>/",
        PublicScoreboardView.as_view(),
        name="public-scoreboard",
    ),
    path(
        "participants/<str:token>/",
        ParticipantDashboardView.as_view(),
        name="participant-dashboard",
    ),
    path(
        "participants/<str:token>/standings/",
        ParticipantStandingsView.as_view(),
        name="participant-standings",
    ),
    path(
        "participants/<str:token>/regrades/",
        RegradeRequestView.as_view(),
        name="participant-regrades",
    ),
    path(
        "regrades/",
        RegradeReviewView.as_view(),
        name="regrade-review",
    ),
    path(
        "regrades/<uuid:pk>/resolve/",
        RegradeResolveView.as_view(),
        name="regrade-resolve",
    ),
    path("analytics/", views.AnalyticsView.as_view(), name="analytics"),
    path("analytics/judges/", views.JudgeReliabilityView.as_view(), name="judge-reliability"),
    path("capabilities/", views.CapabilitiesView.as_view(), name="capabilities"),
    path("connectors/", ConnectorCatalogueView.as_view(), name="connector-catalogue"),
    path("roles/", RoleCatalogueView.as_view(), name="role-catalogue"),
    path("skills/preview/", SkillPreviewView.as_view(), name="skill-preview"),
    path("skills/", SkillCatalogueView.as_view(), name="skill-catalogue"),
    path("tools/", ToolCatalogueView.as_view(), name="tool-catalogue"),
    path("test-catalogue/", TestCatalogueView.as_view(), name="test-catalogue"),
    path("judge/", JudgeView.as_view(), name="judge"),
    path("judges/", JudgeCatalogueView.as_view(), name="judge-catalogue"),
    path("inspect/", InspectView.as_view(), name="inspect"),
    path("me/", views.MeView.as_view(), name="me"),
    path("metrics", views.metrics_view, name="metrics"),
    path("stats/", views.stats, name="stats"),
    path("health/", views.health, name="health"),
    path("health/live/", views.liveness, name="liveness"),
    path("health/ready/", views.readiness, name="readiness"),
    path("notifications/", include("gradellm.notifications.urls")),
    path("gateway/", include("gradellm.gateway.urls")),
    path("spend/", include("gradellm.spend.urls")),
    path("webhooks/", include("gradellm.integrations.urls")),
]
