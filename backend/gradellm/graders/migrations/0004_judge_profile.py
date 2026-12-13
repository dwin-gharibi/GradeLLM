import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("graders", "0003_grader_profile_controls"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="JudgeProfile",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("slug", models.SlugField(max_length=64)),
                ("title", models.CharField(max_length=128)),
                ("base_judge", models.CharField(max_length=64)),
                ("instructions", models.TextField(max_length=4096)),
                (
                    "mode",
                    models.CharField(
                        choices=[
                            ("balanced", "Balanced"),
                            ("strict", "Strict"),
                            ("generous", "Generous"),
                            ("educational", "Educational"),
                        ],
                        default="balanced",
                        max_length=16,
                    ),
                ),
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
                "ordering": ("title", "slug"),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant", "slug"), name="uniq_judge_profile_tenant_slug"
                    )
                ],
            },
        )
    ]
