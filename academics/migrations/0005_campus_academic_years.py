import uuid

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Q


def assign_academic_years_to_campuses(apps, schema_editor):
    AcademicYear = apps.get_model("academics", "AcademicYear")
    Campus = apps.get_model("schools", "Campus")
    ClassSection = apps.get_model("academics", "ClassSection")
    Assignment = apps.get_model("academics", "TeacherSubjectAssignment")
    Term = apps.get_model("results", "Term")
    StudentResult = apps.get_model("results", "StudentResult")
    TermSummary = apps.get_model("results", "TermSummary")
    YearlyResult = apps.get_model("results", "YearlyResult")

    for year in AcademicYear.objects.all().iterator():
        class_rows = list(ClassSection.objects.filter(academic_year_id=year.pk).values("id", "campus_id"))
        campus_ids = list(dict.fromkeys(row["campus_id"] for row in class_rows if row["campus_id"]))
        default = Campus.objects.filter(school_id=year.school_id, is_default=True).first()
        if not campus_ids:
            campus = default or Campus.objects.filter(school_id=year.school_id).first()
            if campus:
                year.campus_id = campus.pk
                year.save(update_fields=["campus"])
            continue

        primary_campus_id = default.pk if default and default.pk in campus_ids else campus_ids[0]
        year.campus_id = primary_campus_id
        year.save(update_fields=["campus"])

        for campus_id in campus_ids:
            if campus_id == primary_campus_id:
                continue
            clone = AcademicYear.objects.create(
                school_id=year.school_id,
                campus_id=campus_id,
                name=year.name,
                start_date=year.start_date,
                end_date=year.end_date,
                is_current=year.is_current,
                is_deleted=year.is_deleted,
            )
            term_map = {}
            for old_term in Term.objects.filter(academic_year_id=year.pk):
                new_term = Term.objects.create(
                    academic_year_id=clone.pk,
                    term_number=old_term.term_number,
                    name=old_term.name,
                    start_date=old_term.start_date,
                    end_date=old_term.end_date,
                    is_current=old_term.is_current,
                    is_deleted=old_term.is_deleted,
                )
                term_map[old_term.pk] = new_term.pk

            class_ids = [row["id"] for row in class_rows if row["campus_id"] == campus_id]
            ClassSection.objects.filter(pk__in=class_ids).update(academic_year_id=clone.pk)
            Assignment.objects.filter(
                class_section_id__in=class_ids, academic_year_id=year.pk
            ).update(academic_year_id=clone.pk)

            for old_term_id, new_term_id in term_map.items():
                StudentResult.objects.filter(
                    class_section_id__in=class_ids, term_id=old_term_id
                ).update(term_id=new_term_id)
                TermSummary.objects.filter(
                    class_section_id__in=class_ids, term_id=old_term_id
                ).update(term_id=new_term_id)

            student_ids = ClassSection.objects.filter(
                pk__in=class_ids
            ).values_list("students__pk", flat=True).distinct()
            for result in YearlyResult.objects.filter(
                academic_year_id=year.pk, student_id__in=student_ids
            ).iterator():
                YearlyResult.objects.get_or_create(
                    student_id=result.student_id,
                    academic_year_id=clone.pk,
                    defaults={
                        "term1_average": result.term1_average,
                        "term2_average": result.term2_average,
                        "term3_average": result.term3_average,
                        "yearly_average": result.yearly_average,
                        "final_position": result.final_position,
                        "promotion_status": result.promotion_status,
                        "is_generated": result.is_generated,
                        "generated_at": result.generated_at,
                    },
                )

    for campus in Campus.objects.all().iterator():
        current_years = AcademicYear.objects.filter(
            campus_id=campus.pk, is_current=True
        ).order_by("-start_date", "-created_at")
        keep = current_years.first()
        if keep:
            current_years.exclude(pk=keep.pk).update(is_current=False)


class Migration(migrations.Migration):
    dependencies = [
        ("academics", "0004_campus_enrolment_foundation"),
        ("results", "0002_assessmentcomponent_studentresultcomponent"),
    ]

    operations = [
        migrations.AddField(
            model_name="academicyear",
            name="campus",
            field=models.ForeignKey(
                to="schools.campus",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="academic_years",
                null=True,
            ),
        ),
        migrations.RunPython(assign_academic_years_to_campuses, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="academicyear",
            name="campus",
            field=models.ForeignKey(
                to="schools.campus",
                on_delete=django.db.models.deletion.PROTECT,
                related_name="academic_years",
            ),
        ),
        migrations.AddConstraint(
            model_name="academicyear",
            constraint=models.UniqueConstraint(
                fields=("campus", "name"),
                name="unique_campus_academic_year_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="academicyear",
            constraint=models.UniqueConstraint(
                fields=("campus",),
                condition=Q(("is_current", True)),
                name="one_current_academic_year_per_campus",
            ),
        ),
    ]
