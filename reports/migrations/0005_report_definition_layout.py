from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('reports', '0004_report_definition_filters')]

    operations = [
        migrations.AddField(
            model_name='reportdefinition', name='page_size',
            field=models.CharField(choices=[('A4', 'A4'), ('LETTER', 'Letter'), ('LEGAL', 'Legal')], default='A4', max_length=12),
        ),
        migrations.AddField(
            model_name='reportdefinition', name='orientation',
            field=models.CharField(choices=[('portrait', 'Portrait'), ('landscape', 'Landscape')], default='landscape', max_length=12),
        ),
        migrations.AddField(
            model_name='reportdefinition', name='accent_color',
            field=models.CharField(default='#2563EB', max_length=7),
        ),
    ]
