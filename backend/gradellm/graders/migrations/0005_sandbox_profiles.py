import uuid

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("graders", "0004_judge_profile"),
        ("tenancy", "0002_platformaccess"),
    ]

    operations = [
        migrations.CreateModel(
            name="SandboxProfile",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("title", models.CharField(max_length=128)),
                (
                    "provider",
                    models.CharField(
                        choices=[
                            ("docker", "Docker"),
                            ("vm", "VM"),
                            ("opensandbox", "OpenSandbox"),
                            ("cubesandbox", "CubeSandbox"),
                            ("kubernetes", "Kubernetes"),
                            ("custom", "Custom"),
                        ],
                        max_length=16,
                    ),
                ),
                ("target", models.SlugField(max_length=64)),
                (
                    "timeout_s",
                    models.PositiveSmallIntegerField(
                        default=60,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(3600),
                        ],
                    ),
                ),
                (
                    "memory_mb",
                    models.PositiveSmallIntegerField(
                        default=512,
                        validators=[
                            django.core.validators.MinValueValidator(64),
                            django.core.validators.MaxValueValidator(8192),
                        ],
                    ),
                ),
                (
                    "cpus",
                    models.FloatField(
                        default=0.5,
                        validators=[
                            django.core.validators.MinValueValidator(0.1),
                            django.core.validators.MaxValueValidator(8),
                        ],
                    ),
                ),
                (
                    "max_commands",
                    models.PositiveSmallIntegerField(
                        default=20,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(200),
                        ],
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
                "ordering": ("title", "id"),
            },
        ),
        migrations.AddField(
            model_name="graderprofile",
            name="sandbox_profile",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="reviewers",
                to="graders.sandboxprofile",
            ),
        ),
        migrations.AddConstraint(
            model_name="sandboxprofile",
            constraint=models.UniqueConstraint(
                fields=("tenant", "title"), name="unique_sandbox_per_tenant"
            ),
        ),
    ]
