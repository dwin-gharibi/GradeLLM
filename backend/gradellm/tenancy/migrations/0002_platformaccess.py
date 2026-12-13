from django.db import migrations, models


def create_settings(apps, schema_editor):
    access = apps.get_model("tenancy", "PlatformAccess")
    access.objects.using(schema_editor.connection.alias).create(id=1)


class Migration(migrations.Migration):
    dependencies = [("tenancy", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="PlatformAccess",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "registration",
                    models.BooleanField(
                        blank=True, null=True, verbose_name="public registration"
                    ),
                ),
                (
                    "password_login",
                    models.BooleanField(blank=True, null=True, verbose_name="password sign-in"),
                ),
                (
                    "password_reset",
                    models.BooleanField(blank=True, null=True, verbose_name="password reset"),
                ),
                (
                    "key_login",
                    models.BooleanField(
                        blank=True, null=True, verbose_name="API key sign-in in the console"
                    ),
                ),
            ],
            options={
                "verbose_name": "platform sign-in settings",
                "verbose_name_plural": "platform sign-in settings",
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(id=1), name="single_platform_access"
                    )
                ],
            },
        ),
        migrations.RunPython(create_settings, migrations.RunPython.noop),
    ]
