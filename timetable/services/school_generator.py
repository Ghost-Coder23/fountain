"""Whole-school timetable generation using a bounded constraint solver.

The solver schedules every selected class in one shared search space. Class,
teacher and room occupancy are global constraints; existing published schedules
outside the selected campus are treated as fixed reservations.
"""
import random
from dataclasses import dataclass

from django.db import transaction
from django.core.exceptions import ValidationError


@dataclass
class SchoolGenerationOutcome:
    success: bool
    entries_created: int = 0
    classes_scheduled: int = 0
    conflicts: list = None
    message: str = ""
    solver_backend: str = "custom_csp"
    solver_status: str = ""
    solver_wall_time_seconds: float = 0.0
    lessons_requested: int = 0
    candidate_variables: int = 0
    validation_passed: bool = False
    proposal: list = None

    def to_dict(self):
        return {
            "success": self.success,
            "entries_created": self.entries_created,
            "classes_scheduled": self.classes_scheduled,
            "conflicts": self.conflicts or [],
            "message": self.message,
            "solver_backend": self.solver_backend,
            "solver_status": self.solver_status,
            "solver_wall_time_seconds": self.solver_wall_time_seconds,
            "lessons_requested": self.lessons_requested,
            "candidate_variables": self.candidate_variables,
            "validation_passed": self.validation_passed,
            "proposal": self.proposal or [],
        }


def generate_school_timetable(*, school, academic_year, term, created_by=None, campus_id=None,
                              max_search_nodes=180000, seed=17, persist=True, solver_max_seconds=20):
    """Build a complete, conflict-free schedule for all selected classes.

    Uses constraint programming techniques: minimum-remaining-values (MRV),
    degree/eligibility ordering, forward checking, least-constraining-value
    scoring, load balancing, deterministic restarts and bounded backtracking.
    Nothing is written until every required lesson has a valid assignment.
    """
    from types import SimpleNamespace
    from timetable.models import (
        SchoolClass, Timetable, TimetableEntry, Subject, Teacher, Classroom, Period,
    )
    from timetable.services.generator import _class_curriculum

    classes_qs = SchoolClass.objects.filter(school=school).select_related("campus", "class_teacher")
    if campus_id:
        classes_qs = classes_qs.filter(campus_id=campus_id)
    classes = list(classes_qs.order_by("grade_level", "section", "class_name"))
    if not classes:
        return SchoolGenerationOutcome(False, conflicts=[{"type": "NO_CLASSES", "description": "No classes were found in the selected school/campus."}], message="There are no classes to schedule.")

    if school.campuses.filter(is_active=True).count() > 1 and any(not c.campus_id for c in classes):
        return SchoolGenerationOutcome(False, conflicts=[{"type": "MISSING_CAMPUS", "description": "Every class must be assigned to a campus before whole-school generation."}], message="Some classes have no campus assignment. No timetable was changed.")

    periods = list(Period.objects.filter(school=school).order_by("order", "start_time"))
    teaching_periods = [p for p in periods if not p.is_break]
    for i, p in enumerate(periods):
        for q in periods[i + 1:]:
            if p.start_time < q.end_time and p.end_time > q.start_time:
                return SchoolGenerationOutcome(False, conflicts=[{"type": "PERIOD_OVERLAP", "description": f'"{p.label}" overlaps "{q.label}". Correct the bell schedule first.'}], message="School periods overlap. No timetable was changed.")
    if not teaching_periods:
        return SchoolGenerationOutcome(False, message="Create teaching periods before generating the timetable.")

    existing = list(Timetable.objects.filter(
        school=school, academic_year=academic_year, term=term
    ).select_related("school_class"))
    target_ids = {c.pk for c in classes}
    existing_by_class = {}
    for timetable in existing:
        if timetable.school_class_id in target_ids:
            existing_by_class.setdefault(timetable.school_class_id, []).append(timetable)
    duplicates = [items[0].school_class.class_name for items in existing_by_class.values() if len(items) > 1]
    if duplicates:
        return SchoolGenerationOutcome(False, conflicts=[{"type": "DUPLICATE_TIMETABLE", "description": f"More than one timetable exists for {name}. Remove duplicate drafts before generating."} for name in duplicates[:10]], message="Duplicate class timetable records must be resolved first. No timetable was changed.")
    published_targets = [t for t in existing if t.school_class_id in target_ids and t.published]
    if published_targets:
        names = ", ".join(t.school_class.class_name for t in published_targets[:5])
        return SchoolGenerationOutcome(False, conflicts=[{"type": "PUBLISHED_TIMETABLE", "description": f"Unpublish the existing timetable(s) first: {names}."}], message="Published timetables are protected. Unpublish the selected schedule before regenerating.")

    # A timetable proxy is sufficient for the shared Academics curriculum helper.
    subjects_by_class = {}
    teacher_rules = {}
    all_subjects = list(Subject.objects.filter(school=school).prefetch_related("teachers"))
    teachers = list(Teacher.objects.filter(school=school).prefetch_related("subjects"))
    rooms_by_campus = {}
    for c in classes:
        proxy = SimpleNamespace(school_class=c, academic_year=academic_year, school_id=school.pk)
        curriculum_ids, assigned = _class_curriculum(proxy)
        subjects = [s for s in all_subjects if not curriculum_ids or s.pk in curriculum_ids]
        if not subjects:
            return SchoolGenerationOutcome(False, conflicts=[{"type": "NO_SUBJECTS", "description": f"{c.class_name} has no subjects in the Academics curriculum or timetable catalogue."}], message=f"No subjects are configured for {c.class_name}.")
        subjects_by_class[c.pk] = subjects
        teacher_rules[c.pk] = assigned
        if c.campus_id not in rooms_by_campus:
            room_query = Classroom.objects.filter(school=school)
            if c.campus_id:
                room_query = room_query.filter(campus_id=c.campus_id)
            elif school.campuses.filter(is_active=True).count() > 1:
                return SchoolGenerationOutcome(False, conflicts=[{"type": "MISSING_CAMPUS", "description": f"{c.class_name} has no campus assignment."}], message="Assign every class to a campus before generating a multi-campus timetable.")
            rooms_by_campus[c.campus_id] = list(room_query)
        if not rooms_by_campus[c.campus_id]:
            return SchoolGenerationOutcome(False, conflicts=[{"type": "NO_ROOMS", "description": f"No classrooms are configured for {c.class_name}'s campus."}], message=f"No classrooms are available for {c.class_name}.")

    if not teachers:
        return SchoolGenerationOutcome(False, message="Add teachers before generating the timetable.")

    teacher_subjects = {t.pk: set(t.subjects.values_list("pk", flat=True)) for t in teachers}
    teacher_by_id = {t.pk: t for t in teachers}
    tasks = []
    for c in classes:
        for subject in subjects_by_class[c.pk]:
            eligible_ids = teacher_rules[c.pk].get(subject.pk)
            eligible = [teacher_by_id[i] for i in eligible_ids if i in teacher_by_id] if eligible_ids else [t for t in teachers if subject.pk in teacher_subjects[t.pk]]
            if not eligible:
                return SchoolGenerationOutcome(False, conflicts=[{"type": "NO_TEACHER", "description": f"No eligible teacher is assigned to {subject.name} for {c.class_name}."}], message="Assign qualified teachers to every class subject before generating.")
            for occurrence in range(subject.periods_per_week):
                tasks.append({"class": c, "subject": subject, "teachers": eligible, "rooms": rooms_by_campus[c.campus_id], "occurrence": occurrence})

    # Schedules outside the selected campus are fixed reservations (published
    # or draft) so a campus-scoped run cannot collide with another campus.
    fixed_entries = list(TimetableEntry.objects.filter(
        school=school, timetable__academic_year=academic_year, timetable__term=term,
    ).exclude(timetable__school_class_id__in=target_ids).select_related("period", "teacher", "classroom", "timetable__school_class"))
    class_busy = set()
    teacher_busy = set()
    room_busy = set()
    teacher_day = {}
    for e in fixed_entries:
        slot = (e.day_of_week, e.period_id)
        class_busy.add((e.timetable.school_class_id, *slot))
        teacher_busy.add((e.teacher_id, *slot))
        room_busy.add((e.classroom_id, *slot))
        teacher_day[(e.teacher_id, e.day_of_week)] = teacher_day.get((e.teacher_id, e.day_of_week), 0) + 1

    slots = [(day, p) for day in range(1, 6) for p in teaching_periods]
    rng = random.Random(seed)
    rng.shuffle(slots)
    assignments = []
    class_day = {}
    class_subject_day = {}
    teacher_load = dict(teacher_day)
    nodes = 0
    exhausted = False

    def candidates(task):
        c, subject = task["class"], task["subject"]
        found = []
        for day, period in slots:
            key = (day, period.pk)
            if (c.pk, *key) in class_busy:
                continue
            # Spread repeated subjects across the week when possible.
            same_subject = class_subject_day.get((c.pk, subject.pk, day), 0)
            for teacher in task["teachers"]:
                if day not in (teacher.available_days or [1, 2, 3, 4, 5]):
                    continue
                if (teacher.pk, *key) in teacher_busy:
                    continue
                if teacher_load.get((teacher.pk, day), 0) >= teacher.max_periods_per_day:
                    continue
                for room in task["rooms"]:
                    if (room.pk, *key) in room_busy:
                        continue
                    # LCV: prefer less-loaded days, spread a subject, and balance
                    # teacher workload; tiny seeded jitter explores alternatives.
                    score = (
                        class_day.get((c.pk, day), 0) * 8
                        + same_subject * 25
                        + teacher_load.get((teacher.pk, day), 0) * 3
                        + rng.random()
                    )
                    found.append((score, day, period, teacher, room))
        found.sort(key=lambda x: x[0])
        return found

    def mark(task, candidate, add=True):
        _, day, period, teacher, room = candidate
        c, subject = task["class"], task["subject"]
        slot = (day, period.pk)
        values = (
            ((c.pk, *slot), class_busy),
            ((teacher.pk, *slot), teacher_busy),
            ((room.pk, *slot), room_busy),
        )
        if add:
            for key, target in values:
                target.add(key)
            teacher_load[(teacher.pk, day)] = teacher_load.get((teacher.pk, day), 0) + 1
            class_day[(c.pk, day)] = class_day.get((c.pk, day), 0) + 1
            class_subject_day[(c.pk, subject.pk, day)] = class_subject_day.get((c.pk, subject.pk, day), 0) + 1
            assignments.append((task, candidate))
        else:
            for key, target in values:
                target.remove(key)
            teacher_load[(teacher.pk, day)] -= 1
            class_day[(c.pk, day)] -= 1
            class_subject_day[(c.pk, subject.pk, day)] -= 1
            assignments.pop()

    # Static MRV ordering is used to keep large schools tractable: lessons
    # with fewer eligible teachers/rooms are placed first. Dynamic full-domain
    # scans at every recursion level become prohibitively expensive at school
    # scale, so candidate values are evaluated only for the next task.
    tasks.sort(key=lambda t: (
        len(t["teachers"]) * len(t["rooms"]),
        len(t["teachers"]),
        len(t["rooms"]),
        -t["subject"].periods_per_week,
        t["class"].grade_level,
        t["subject"].name,
    ))

    # CP-SAT is the preferred backend when OR-Tools is installed. The
    # existing bounded CSP search remains a fallback for portability and
    # environments where the CP-SAT model is too large or reaches its limit.
    solved = False
    solver_backend = "custom_csp"
    solver_status = ""
    solver_wall_time = 0.0
    candidate_variables = 0
    try:
        from timetable.services.cpsat_solver import solve_cpsat
        domains = [candidates(task) for task in tasks]
        candidate_variables = sum(len(domain) for domain in domains)
        cp_result = solve_cpsat(
            tasks=tasks,
            candidate_domains=domains,
            fixed_teacher_day_load=teacher_day,
            max_variables=150000,
            max_seconds=solver_max_seconds,
            random_seed=seed,
        )
        if cp_result is not None and cp_result.get("assignments") is not None:
            for task, candidate in zip(tasks, cp_result["assignments"]):
                mark(task, candidate, True)
            solved = True
            solver_backend = "google_ortools_cp_sat"
            solver_status = cp_result.get("status", "")
            solver_wall_time = cp_result.get("wall_time", 0.0)
    except (ImportError, RuntimeError, ValueError):
        # Keep timetable generation available if the optional solver cannot
        # be loaded or its model cannot be built.
        solved = False

    # Fallback: iterative bounded backtracking avoids Python recursion-depth
    # failures and retains the original CSP/MRV/forward-checking behaviour.
    if not solved:
        solver_backend = "custom_csp"
        solver_status = "fallback"
        assignments.clear()
        class_busy = {(e.timetable.school_class_id, e.day_of_week, e.period_id) for e in fixed_entries}
        teacher_busy = {(e.teacher_id, e.day_of_week, e.period_id) for e in fixed_entries}
        room_busy = {(e.classroom_id, e.day_of_week, e.period_id) for e in fixed_entries}
        teacher_load = dict(teacher_day)
        class_day.clear()
        class_subject_day.clear()
        frames = []
        index = 0
        exhausted = False
        while True:
            if index >= len(tasks):
                solved = True
                break
            if nodes >= max_search_nodes:
                exhausted = True
                break
            if len(frames) == index:
                nodes += 1
                frames.append({"domain": candidates(tasks[index]), "next": 0, "placed": None})
            frame = frames[index]
            if frame["placed"] is not None:
                mark(tasks[index], frame["placed"], False)
                frame["placed"] = None

            advanced = False
            while frame["next"] < len(frame["domain"]):
                nodes += 1
                if nodes > max_search_nodes:
                    exhausted = True
                    break
                candidate = frame["domain"][frame["next"]]
                frame["next"] += 1
                mark(tasks[index], candidate, True)
                feasible = all(candidates(other) for other in tasks[index + 1:index + 6])
                if feasible:
                    frame["placed"] = candidate
                    index += 1
                    advanced = True
                    break
                mark(tasks[index], candidate, False)

            if advanced:
                continue
            if exhausted:
                break
            frames.pop()
            if index == 0:
                break
            index -= 1

    if not solved:
        reason = f"Search limit reached after {nodes:,} solver steps." if exhausted else "The constraints cannot all be satisfied with the current teacher, room, subject and period allocations."
        return SchoolGenerationOutcome(False, conflicts=[{"type": "UNPLACEABLE", "description": reason}], message=f"Could not create a complete school timetable ({len(assignments)} of {len(tasks)} lessons placed). Existing timetables were left unchanged. Review teacher assignments, availability, daily limits, rooms and periods.")

    # Independently validate the complete proposed solution before any database
    # writes. This validator does not trust the solver's constraint model.
    from timetable.services.validation import validate_school_assignments
    validation_conflicts = validate_school_assignments(
        tasks=tasks, assignments=assignments, fixed_entries=fixed_entries,
    )
    if validation_conflicts:
        return SchoolGenerationOutcome(
            False,
            conflicts=validation_conflicts,
            message="The proposed timetable failed independent validation. No timetable was changed.",
            solver_backend=solver_backend,
            solver_status=solver_status,
            solver_wall_time_seconds=solver_wall_time,
            lessons_requested=len(tasks),
            candidate_variables=candidate_variables,
            validation_passed=False,
        )

    proposal = [
        {
            "class_id": str(task["class"].pk),
            "class_name": task["class"].class_name,
            "subject_id": str(task["subject"].pk),
            "subject": task["subject"].name,
            "day": candidate[1],
            "day_label": dict(TimetableEntry.DAY_CHOICES).get(candidate[1], str(candidate[1])),
            "period_id": str(candidate[2].pk),
            "period": candidate[2].label,
            "period_order": candidate[2].order,
            "teacher_id": str(candidate[3].pk),
            "teacher": candidate[3].name,
            "classroom_id": str(candidate[4].pk),
            "classroom": candidate[4].room_name,
        }
        for task, candidate in assignments
    ]
    proposal.sort(key=lambda item: (item["day"], item["period_order"], item["class_name"], item["subject"]))
    if not persist:
        return SchoolGenerationOutcome(
            True, entries_created=len(proposal), classes_scheduled=len(classes),
            conflicts=[], message=f"Validated an alternative timetable with {len(proposal)} lessons across {len(classes)} classes. No records were changed.",
            solver_backend=solver_backend, solver_status=solver_status,
            solver_wall_time_seconds=solver_wall_time,
            lessons_requested=len(tasks), candidate_variables=candidate_variables,
            validation_passed=True, proposal=proposal,
        )

    # Persist atomically only after the entire school solution is found.
    with transaction.atomic():
        timetable_by_class = {}
        for c in classes:
            timetable, _ = Timetable.objects.get_or_create(
                school=school, school_class=c, academic_year=academic_year, term=term,
                defaults={"created_by": created_by, "generated_by": "auto", "published": False},
            )
            if timetable.published:
                raise ValidationError(f"{c.class_name} has a published timetable. Unpublish it before regenerating.")
            timetable.entries.all().delete()
            timetable.generated_by = "auto"
            if created_by:
                timetable.created_by = created_by
            timetable.save()
            timetable_by_class[c.pk] = timetable
        entries = [
            TimetableEntry(
                school=school, timetable=timetable_by_class[task["class"].pk],
                day_of_week=candidate[1], period=candidate[2],
                subject=task["subject"], teacher=candidate[3], classroom=candidate[4],
            )
            for task, candidate in assignments
        ]
        TimetableEntry.objects.bulk_create(entries)
    return SchoolGenerationOutcome(
        True, entries_created=len(entries), classes_scheduled=len(classes),
        conflicts=[], message=f"Successfully generated {len(entries)} lessons across all {len(classes)} classes. Review the school-wide draft before publishing.",
        solver_backend=solver_backend, solver_status=solver_status,
        solver_wall_time_seconds=solver_wall_time,
        lessons_requested=len(tasks), candidate_variables=candidate_variables,
        validation_passed=True,
    )
