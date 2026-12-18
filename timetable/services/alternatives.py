"""Build additional validated timetable versions without changing stored drafts."""
from timetable.models import Timetable, TimetableEntry
from timetable.services.school_generator import generate_school_timetable


def generate_alternative_proposals(*, generation_run, max_alternatives=2):
    """Return distinct, independently validated alternatives; never persist them."""
    target = Timetable.objects.filter(
        school=generation_run.school,
        academic_year=generation_run.academic_year,
        term=generation_run.term,
    )
    if generation_run.campus_id:
        target = target.filter(school_class__campus_id=generation_run.campus_id)
    target_ids = list(target.values_list("school_class_id", flat=True))
    current = list(
        TimetableEntry.objects.filter(timetable__in=target)
        .values_list(
            "timetable__school_class_id", "subject_id", "day_of_week",
            "period_id", "teacher_id", "classroom_id",
        )
    )
    current_signature = frozenset(current)
    seen = {current_signature}
    proposals = []
    for seed in (29, 43, 71, 97):
        outcome = generate_school_timetable(
            school=generation_run.school,
            academic_year=generation_run.academic_year,
            term=generation_run.term,
            created_by=generation_run.created_by,
            campus_id=generation_run.campus_id,
            seed=seed,
            persist=False,
            solver_max_seconds=8,
        )
        if not outcome.success or not outcome.validation_passed:
            continue
        signature = frozenset(
            (
                item["class_id"], item["subject_id"], item["day"],
                item["period_id"], item["teacher_id"], item["classroom_id"],
            )
            for item in outcome.proposal
        )
        if not signature or signature in seen:
            continue
        seen.add(signature)
        label = f"Alternative {chr(65 + len(proposals))}"
        proposals.append({
            "proposal_id": label.replace(" ", "_").lower(),
            "label": label,
            "entries": outcome.proposal,
            "entries_created": outcome.entries_created,
            "classes_scheduled": outcome.classes_scheduled,
            "solver_backend": outcome.solver_backend,
            "solver_wall_time_seconds": outcome.solver_wall_time_seconds,
            "validation_passed": outcome.validation_passed,
        })
        if len(proposals) >= max_alternatives:
            break
    return proposals
