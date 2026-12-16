from django.db import migrations, models
import django.db.models.deletion


def link_existing_timetable_subjects(apps, schema_editor):
    TimetableSubject = apps.get_model("timetable", "Subject")
    AcademicSubject = apps.get_model("academics", "Subject")
    db = schema_editor.connection.alias
    for source in AcademicSubject.objects.using(db).order_by("pk"):
        code = (source.code or f"A{source.pk}")[:20]
        target = TimetableSubject.objects.using(db).filter(
            school_id=source.school_id, academic_subject__isnull=True, code=code
        ).first()
        if target is None:
            target = TimetableSubject.objects.using(db).filter(
                school_id=source.school_id, academic_subject__isnull=True,
                name__iexact=source.name,
            ).first()
        if target is not None:
            target.academic_subject_id = source.pk
            target.name = source.name
            target.save(using=db, update_fields=["academic_subject", "name"])


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0008_public_admissions_portal"),
        ("timetable", "0003_campus_scoped_timetable_resources"),
    ]

    operations = [
        migrations.AddField(
            model_name="subject",
            name="academic_subject",
            field=models.OneToOneField(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="timetable_subject", to="academics.subject",
            ),
        ),
        migrations.RunPython(link_existing_timetable_subjects, migrations.RunPython.noop),
    ]
