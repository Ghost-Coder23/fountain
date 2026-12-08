from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('reports', '0003_report_definition')]

    operations = [
        migrations.AddField(
            model_name='reportdefinition',
            name='filters',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
