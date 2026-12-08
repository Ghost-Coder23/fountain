from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('reports', '0001_initial'),
    ]

    operations = [
        migrations.AddField(model_name='reportcardtemplate', name='page_size', field=models.CharField(choices=[('A4', 'A4'), ('LETTER', 'Letter'), ('LEGAL', 'Legal')], default='A4', max_length=12)),
        migrations.AddField(model_name='reportcardtemplate', name='orientation', field=models.CharField(choices=[('portrait', 'Portrait'), ('landscape', 'Landscape')], default='portrait', max_length=12)),
        migrations.AddField(model_name='reportcardtemplate', name='accent_color', field=models.CharField(default='#2563EB', max_length=7)),
        migrations.AddField(model_name='reportcardtemplate', name='report_heading', field=models.CharField(default='STUDENT ACADEMIC REPORT', max_length=120)),
        migrations.AddField(model_name='reportcardtemplate', name='footer_text', field=models.CharField(blank=True, default='Powered by AcademiaLink', max_length=240)),
        migrations.AddField(model_name='reportcardtemplate', name='show_admission_number', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_gender', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_subject_position', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_grade', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_teacher_comment_column', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_total_marks', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_average', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_overall_grade', field=models.BooleanField(default=True)),
        migrations.AddField(model_name='reportcardtemplate', name='show_signatures', field=models.BooleanField(default=True)),
    ]
