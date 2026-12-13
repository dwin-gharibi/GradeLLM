import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("rubrics", "0001_initial"),
        ("submissions", "0001_initial"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="TestSuite",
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
                ("title", models.CharField(max_length=160)),
                ("description", models.TextField(blank=True)),
                (
                    "runtime",
                    models.CharField(
                        choices=[
                            ("shell", "Shell"),
                            ("python", "Python"),
                            ("node", "Node"),
                            ("go", "Go"),
                            ("rust", "Rust"),
                            ("java", "Java"),
                            ("ruby", "Ruby"),
                        ],
                        default="shell",
                        max_length=16,
                    ),
                ),
                ("setup_command", models.TextField(blank=True)),
                ("working_directory", models.CharField(blank=True, max_length=255)),
                ("environment", models.JSONField(blank=True, default=dict)),
                ("timeout_s", models.PositiveSmallIntegerField(default=120)),
                ("criterion_key", models.SlugField(blank=True, max_length=128)),
                ("weight", models.FloatField(default=1.0)),
                ("stop_on_failure", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(default=True)),
                (
                    "assignment",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="test_suites",
                        to="submissions.assignment",
                    ),
                ),
                (
                    "rubric",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="test_suites",
                        to="rubrics.rubric",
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
                "ordering": ("slug",),
            },
        ),
        migrations.CreateModel(
            name="TestCase",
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
                ("key", models.SlugField(max_length=64)),
                ("title", models.CharField(blank=True, max_length=200)),
                ("command", models.TextField()),
                ("stdin", models.TextField(blank=True)),
                (
                    "expectation",
                    models.CharField(
                        choices=[
                            ("exit_code", "Exit code"),
                            ("stdout_equals", "Standard output equals"),
                            ("stdout_contains", "Standard output contains"),
                            ("stdout_matches", "Standard output matches a pattern"),
                            ("stderr_contains", "Standard error contains"),
                            ("json_equals", "Standard output parses to this JSON"),
                            ("file_exists", "A file exists afterwards"),
                        ],
                        default="exit_code",
                        max_length=20,
                    ),
                ),
                ("expected", models.TextField(blank=True)),
                ("expected_exit_code", models.IntegerField(default=0)),
                ("timeout_s", models.PositiveSmallIntegerField(default=0)),
                ("points", models.FloatField(default=1.0)),
                ("is_blocking", models.BooleanField(default=False)),
                ("hidden", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(default=True)),
                ("order", models.PositiveSmallIntegerField(default=0)),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(app_label)s_%(class)s_set",
                        to="tenancy.tenant",
                    ),
                ),
                (
                    "suite",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="cases",
                        to="gradellm_testing.testsuite",
                    ),
                ),
            ],
            options={
                "ordering": ("order", "key"),
            },
        ),
        migrations.AddIndex(
            model_name="testsuite",
            index=models.Index(
                fields=["tenant", "is_active"], name="gradellm_te_tenant__d6b7b9_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="testsuite",
            constraint=models.UniqueConstraint(
                fields=("tenant", "slug"), name="uniq_test_suite_slug"
            ),
        ),
        migrations.AddConstraint(
            model_name="testcase",
            constraint=models.UniqueConstraint(
                fields=("suite", "key"), name="uniq_test_case_key"
            ),
        ),
    ]
