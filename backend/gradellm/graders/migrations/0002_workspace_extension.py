import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('graders', '0001_initial'),
        ('tenancy', '0001_initial'),
    ]

    operations = [
        migrations.CreateModel(
            name='WorkspaceExtension',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('kind', models.CharField(choices=[('skill', 'Skill'), ('plugin', 'Plugin'), ('mcp', 'MCP')], max_length=12)),
                ('title', models.CharField(max_length=96)),
                ('description', models.CharField(max_length=480)),
                ('sample', models.TextField(blank=True)),
                ('instructions', models.TextField(blank=True, max_length=4096)),
                ('terms', models.JSONField(blank=True, default=list)),
                ('checks', models.JSONField(blank=True, default=list)),
                ('endpoint', models.URLField(blank=True, max_length=1024)),
                ('remote_tool', models.CharField(blank=True, max_length=128)),
                ('arguments', models.JSONField(blank=True, default=dict)),
                ('encrypted_token', models.TextField(blank=True)),
                ('is_active', models.BooleanField(default=True)),
                ('tenant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='%(app_label)s_%(class)s_set', to='tenancy.tenant')),
            ],
            options={
                'ordering': ('title', 'id'),
                'constraints': [models.UniqueConstraint(fields=('tenant', 'title'), name='uniq_extension_title_per_tenant')],
            },
        ),
    ]
