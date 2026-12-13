import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("evaluation", "0001_initial"),
        ("rubrics", "0001_initial"),
        ("submissions", "0001_initial"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Evidence",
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
                    "kind",
                    models.CharField(
                        choices=[
                            ("metric", "Metric"),
                            ("observation", "Observation"),
                            ("violation", "Violation"),
                            ("satisfaction", "Satisfaction"),
                            ("judgment", "Judgment"),
                            ("artifact", "Artifact"),
                            ("error", "Error"),
                            ("annotation", "Annotation"),
                        ],
                        db_index=True,
                        max_length=32,
                    ),
                ),
                (
                    "modality",
                    models.CharField(
                        choices=[
                            ("rule", "Rule engine"),
                            ("static", "Static analysis"),
                            ("execution", "Sandbox execution"),
                            ("judge", "LLM judge"),
                            ("vision", "Vision model"),
                            ("external", "External service"),
                            ("human", "Human"),
                            ("derived", "Derived"),
                        ],
                        db_index=True,
                        max_length=32,
                    ),
                ),
                (
                    "severity",
                    models.CharField(
                        choices=[
                            ("info", "Info"),
                            ("low", "Low"),
                            ("medium", "Medium"),
                            ("high", "High"),
                            ("critical", "Critical"),
                        ],
                        default="info",
                        max_length=16,
                    ),
                ),
                ("key", models.CharField(db_index=True, max_length=255)),
                ("summary", models.TextField(blank=True)),
                ("value", models.JSONField(blank=True, default=dict)),
                ("normalized_value", models.FloatField(blank=True, null=True)),
                ("confidence", models.FloatField(default=1.0)),
                ("weight", models.FloatField(default=1.0)),
                ("producer", models.CharField(db_index=True, max_length=128)),
                ("producer_version", models.CharField(default="0.0.0", max_length=32)),
                ("locator", models.JSONField(blank=True, default=dict)),
                ("artifacts", models.JSONField(blank=True, default=dict)),
                (
                    "input_hash",
                    models.CharField(blank=True, db_index=True, max_length=64),
                ),
                ("duration_ms", models.PositiveIntegerField(default=0)),
                (
                    "cost_usd",
                    models.DecimalField(decimal_places=6, default=0, max_digits=10),
                ),
                ("tokens_used", models.PositiveIntegerField(default=0)),
                (
                    "asset",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="evidence",
                        to="submissions.asset",
                    ),
                ),
                (
                    "criterion",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="evidence",
                        to="rubrics.criterion",
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="evidence",
                        to="evaluation.evaluationrun",
                    ),
                ),
                (
                    "step",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="evidence",
                        to="evaluation.evaluationstep",
                    ),
                ),
                (
                    "superseded_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="supersedes",
                        to="evidence.evidence",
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
                "verbose_name_plural": "evidence",
                "ordering": ("created_at", "key"),
            },
        ),
        migrations.CreateModel(
            name="EvidenceLink",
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
                    "relation",
                    models.CharField(
                        choices=[
                            ("cites", "Cites"),
                            ("derived_from", "Derived from"),
                            ("contradicts", "Contradicts"),
                            ("corroborates", "Corroborates"),
                            ("overrides", "Overrides"),
                        ],
                        max_length=32,
                    ),
                ),
                ("note", models.TextField(blank=True)),
                (
                    "source",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="outgoing_links",
                        to="evidence.evidence",
                    ),
                ),
                (
                    "target",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="incoming_links",
                        to="evidence.evidence",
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
        ),
        migrations.AddIndex(
            model_name="evidence",
            index=models.Index(
                fields=["run", "kind"], name="evidence_ev_run_id_105b7b_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="evidence",
            index=models.Index(
                fields=["run", "criterion"], name="evidence_ev_run_id_08805a_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="evidence",
            index=models.Index(
                fields=["tenant", "key", "-created_at"],
                name="evidence_ev_tenant__3e94b9_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="evidence",
            index=models.Index(
                fields=["producer", "producer_version"],
                name="evidence_ev_produce_ee2544_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="evidencelink",
            constraint=models.UniqueConstraint(
                fields=("source", "target", "relation"), name="uniq_evidence_link"
            ),
        ),
    ]
