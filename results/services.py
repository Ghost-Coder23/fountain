"""Class ranking and term summaries derived from examination marks."""
from django.db import transaction

from attendance.models import AttendanceRecord

from .models import GradeScale, StudentResult, TermSummary

PUBLISHED_STATUSES = ("approved", "locked")
RANKED_STATUSES = ("submitted", "approved", "locked")


def grade_scales_for(class_section):
    """Grading bands for a class, falling back to the school's general bands."""
    stage = class_section.class_level.education_stage
    scales = GradeScale.objects.filter(
        school_id=class_section.school_id, education_stage=stage
    ).order_by("-min_score")
    if not scales.exists() and stage != "other":
        scales = GradeScale.objects.filter(
            school_id=class_section.school_id, education_stage="other"
        ).order_by("-min_score")
    return list(scales)


def competition_positions(scores):
    """Yield (item, position) for (item, score) pairs already sorted high to low.

    Equal scores share a position and the next score skips it (1, 1, 3).
    """
    previous = position = None
    for index, (item, score) in enumerate(scores, 1):
        if previous is None or score != previous:
            position = index
        previous = score
        yield item, position


def refresh_subject_positions(class_section, subject, term):
    results = StudentResult.objects.filter(
        class_section=class_section, subject=subject, term=term
    )
    results.exclude(status__in=RANKED_STATUSES).update(position=None)
    ranked = results.filter(status__in=RANKED_STATUSES).order_by(
        "-total_score", "student__admission_number"
    )
    for result, position in competition_positions([(r, r.total_score) for r in ranked]):
        if result.position != position:
            result.position = position
            result.save(update_fields=["position"])


@transaction.atomic
def refresh_term_summaries(class_section, term):
    """Recalculate totals, averages and class positions from published marks."""
    totals = {}
    for student_id, score in StudentResult.objects.filter(
        class_section=class_section, term=term, status__in=PUBLISHED_STATUSES
    ).values_list("student_id", "total_score"):
        totals.setdefault(student_id, []).append(score)

    # Marks that were returned for correction no longer support a summary.
    stale = TermSummary.objects.filter(
        class_section=class_section, term=term
    ).exclude(student_id__in=totals)
    stale.filter(headmaster_comment="").delete()
    stale.update(total_marks=0, average=0, class_position=None, overall_grade="")

    attendance = {}
    for student_id in AttendanceRecord.objects.filter(
        student_id__in=totals, status__in=("present", "late"),
        session__is_finalized=True,
        session__date__range=(term.start_date, term.end_date),
    ).values_list("student_id", flat=True):
        attendance[student_id] = attendance.get(student_id, 0) + 1

    scales = grade_scales_for(class_section)
    averages = sorted(
        ((student_id, round(sum(scores) / len(scores), 2)) for student_id, scores in totals.items()),
        key=lambda row: row[1], reverse=True,
    )
    average_by_student = dict(averages)
    for student_id, position in competition_positions(averages):
        average = average_by_student[student_id]
        TermSummary.objects.update_or_create(
            student_id=student_id, term=term,
            defaults={
                "class_section": class_section,
                "total_marks": round(sum(totals[student_id]), 2),
                "average": average,
                "class_position": position,
                "overall_grade": StudentResult.grade_for(average, scales),
                "attendance_days": attendance.get(student_id, 0),
            },
        )


def refresh_after_status_change(result_ids):
    """Bring positions and summaries in line after results change status."""
    groups = {}
    for result in StudentResult.objects.filter(pk__in=result_ids).select_related(
        "class_section__class_level", "subject", "term"
    ):
        groups.setdefault((result.class_section_id, result.term_id), (
            result.class_section, result.term, {}
        ))[2][result.subject_id] = result.subject
    for class_section, term, subjects in groups.values():
        for subject in subjects.values():
            refresh_subject_positions(class_section, subject, term)
        refresh_term_summaries(class_section, term)


def get_term_summary(student, term):
    """Return a learner's summary, building it for marks published before summaries existed."""
    summary = TermSummary.objects.filter(student=student, term=term).first()
    if summary is None or summary.class_position is None:
        result = StudentResult.objects.filter(
            student=student, term=term, status__in=PUBLISHED_STATUSES
        ).select_related("class_section__class_level").first()
        if result is not None:
            refresh_term_summaries(result.class_section, term)
            summary = TermSummary.objects.filter(student=student, term=term).first()
    return summary
