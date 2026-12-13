import django.db.models.deletion
import gradellm.graders.models
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="GraderProfile",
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
                ("title", models.CharField(max_length=128)),
                (
                    "description",
                    models.TextField(
                        help_text="What this reviewer is for. The planner reads this to decide when to use it."
                    ),
                ),
                (
                    "brief",
                    models.TextField(
                        help_text="How the reviewer is briefed. Its system prompt."
                    ),
                ),
                (
                    "skills",
                    models.JSONField(
                        blank=True,
                        default=list,
                        validators=[gradellm.graders.models.validate_skills],
                    ),
                ),
                ("triggers", models.JSONField(blank=True, default=list)),
                ("model", models.CharField(blank=True, max_length=128)),
                ("max_steps", models.PositiveSmallIntegerField(default=24)),
                ("is_active", models.BooleanField(default=True)),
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
                "ordering": ("slug",),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant", "slug"),
                        name="uniq_grader_profile_tenant_slug",
                    )
                ],
            },
        ),
    ]
