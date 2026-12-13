import django.db.models.deletion
import gradellm.boards.models
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("submissions", "0001_initial"),
        ("tenancy", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Scoreboard",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("slug", models.SlugField(max_length=64)),
                ("title", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True)),
                (
                    "visibility",
                    models.CharField(
                        choices=[
                            ("private", "Only people signed in to this workspace"),
                            ("link", "Anyone with the link"),
                            (
                                "participants",
                                "Only entrants, each through their own link",
                            ),
                        ],
                        default="private",
                        max_length=16,
                    ),
                ),
                (
                    "naming",
                    models.CharField(
                        choices=[
                            ("display_name", "Show entrants by name"),
                            ("handle", "Show a handle each entrant chose"),
                            ("anonymous", "Show a position only"),
                        ],
                        default="display_name",
                        max_length=16,
                    ),
                ),
                (
                    "ranking",
                    models.CharField(
                        choices=[
                            ("points", "Total points"),
                            ("percentage", "Percentage"),
                            ("best_of", "Best attempt"),
                            ("latest", "Latest attempt"),
                        ],
                        default="best_of",
                        max_length=16,
                    ),
                ),
                (
                    "share_token",
                    models.CharField(
                        default=gradellm.boards.models.new_token,
                        max_length=64,
                        unique=True,
                    ),
                ),
                ("released_only", models.BooleanField(default=True)),
                ("include_held", models.BooleanField(default=False)),
                ("hide_flagged", models.BooleanField(default=True)),
                ("frozen_at", models.DateTimeField(blank=True, null=True)),
                ("opens_at", models.DateTimeField(blank=True, null=True)),
                ("closes_at", models.DateTimeField(blank=True, null=True)),
                ("limit", models.PositiveSmallIntegerField(default=100)),
                ("refresh_seconds", models.PositiveSmallIntegerField(default=15)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                (
                    "assignments",
                    models.ManyToManyField(
                        blank=True,
                        related_name="scoreboards",
                        to="submissions.assignment",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="scoreboards",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(app_label)s_%(class)s_set",
                        to="tenancy.tenant",
                    ),
                ),
            ],
            options={
                "ordering": ("title",),
            },
        ),
        migrations.CreateModel(
            name="ParticipantLink",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "token",
                    models.CharField(
                        default=gradellm.boards.models.new_token,
                        max_length=64,
                        unique=True,
                    ),
                ),
                ("handle", models.CharField(blank=True, max_length=64)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                ("last_seen_at", models.DateTimeField(blank=True, null=True)),
                ("views", models.PositiveIntegerField(default=0)),
                (
                    "learner",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="participant_links",
                        to="submissions.learner",
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(app_label)s_%(class)s_set",
                        to="tenancy.tenant",
                    ),
                ),
                (
                    "scoreboard",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="participant_links",
                        to="boards.scoreboard",
                    ),
                ),
            ],
            options={
                "ordering": ("-created_at",),
            },
        ),
        migrations.AddConstraint(
            model_name="scoreboard",
            constraint=models.UniqueConstraint(
                fields=("tenant", "slug"), name="uniq_scoreboard_slug"
            ),
        ),
        migrations.AddIndex(
            model_name="participantlink",
            index=models.Index(
                fields=["tenant", "learner"], name="boards_part_tenant__a618c6_idx"
            ),
        ),
    ]
