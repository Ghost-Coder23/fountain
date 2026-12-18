"""Independent validation for coordinated whole-school timetable proposals.

This module intentionally validates the proposed assignments separately from
CP-SAT/CSP. It is called before persistence and again by publish validation.
"""
from collections import Counter, defaultdict


def validate_school_assignments(*, tasks, assignments, fixed_entries=()):
    """Return hard-constraint violations for a proposed whole-school schedule."""
    conflicts = []
    expected = Counter(
        (task["class"].pk, task["subject"].pk) for task in tasks
    )
    actual = Counter()
    records = []

    if len(assignments) != len(tasks):
        conflicts.append({
            "type": "LESSON_COUNT",
            "description": f"Expected {len(tasks)} lessons but the solver returned {len(assignments)}.",
        })

    for task, candidate in assignments:
        _, day, period, teacher, room = candidate
        school_class, subject = task["class"], task["subject"]
        actual[(school_class.pk, subject.pk)] += 1
        if day not in (1, 2, 3, 4, 5):
            conflicts.append({"type": "INVALID_DAY", "description": f"{school_class.class_name}: invalid teaching day {day}."})
        if period.is_break:
            conflicts.append({"type": "BREAK_PERIOD", "description": f"{school_class.class_name}: {period.label} is a break period."})
        if day not in (teacher.available_days or [1, 2, 3, 4, 5]):
            conflicts.append({"type": "TEACHER_UNAVAILABLE", "description": f"{teacher.name} is unavailable on day {day}."})
        if teacher not in task["teachers"]:
            conflicts.append({"type": "INELIGIBLE_TEACHER", "description": f"{teacher.name} is not assigned to teach {subject.name} for {school_class.class_name}."})
        if room not in task["rooms"]:
            conflicts.append({"type": "INVALID_ROOM", "description": f"{room.room_name} is not available to {school_class.class_name}."})
        if school_class.campus_id and room.campus_id != school_class.campus_id:
            conflicts.append({"type": "CAMPUS_ROOM_MISMATCH", "description": f"{room.room_name} is not on {school_class.class_name}'s campus."})
        if period.school_id != school_class.school_id or teacher.school_id != school_class.school_id or room.school_id != school_class.school_id:
            conflicts.append({"type": "CROSS_SCHOOL_RESOURCE", "description": f"{school_class.class_name} uses a resource from another school."})
        records.append({
            "class_id": school_class.pk, "day": day, "period_id": period.pk,
            "teacher_id": teacher.pk, "teacher": teacher,
            "room_id": room.pk, "class_name": school_class.class_name,
        })

    for key, count in expected.items():
        if actual[key] != count:
            conflicts.append({
                "type": "SUBJECT_WEEKLY_LOAD",
                "description": f"Class/subject {key[0]}/{key[1]} requires {count} lessons but the proposal contains {actual[key]}.",
            })
    for key, count in actual.items():
        if key not in expected or count > expected[key]:
            conflicts.append({"type": "UNEXPECTED_LESSON", "description": f"Unexpected extra lesson for class/subject {key[0]}/{key[1]}."})

    for entry in fixed_entries:
        school_class = entry.timetable.school_class
        records.append({
            "class_id": school_class.pk, "day": entry.day_of_week,
            "period_id": entry.period_id, "teacher_id": entry.teacher_id,
            "teacher": entry.teacher, "room_id": entry.classroom_id,
            "class_name": school_class.class_name,
        })
        available_days = entry.teacher.available_days or [1, 2, 3, 4, 5]
        if entry.day_of_week not in available_days:
            conflicts.append({
                "type": "FIXED_TEACHER_UNAVAILABLE",
                "description": f"{entry.teacher.name} is unavailable on day {entry.day_of_week} in an existing timetable.",
            })

    class_slots, teacher_slots, room_slots = defaultdict(list), defaultdict(list), defaultdict(list)
    teacher_daily = defaultdict(int)
    teachers = {}
    for record in records:
        slot = (record["day"], record["period_id"])
        class_slots[(record["class_id"], *slot)].append(record["class_name"])
        teacher_slots[(record["teacher_id"], *slot)].append(record["class_name"])
        room_slots[(record["room_id"], *slot)].append(record["class_name"])
        teacher_daily[(record["teacher_id"], record["day"])] += 1
        teachers[record["teacher_id"]] = record["teacher"]

    for slot, names in class_slots.items():
        if len(names) > 1:
            conflicts.append({"type": "CLASS_CLASH", "description": f"{names[0]} has multiple lessons in the same period."})
    for slot, names in teacher_slots.items():
        if len(names) > 1:
            conflicts.append({"type": "TEACHER_CLASH", "description": f"A teacher is assigned to multiple classes in the same period ({', '.join(sorted(set(names)))})."})
    for slot, names in room_slots.items():
        if len(names) > 1:
            conflicts.append({"type": "ROOM_CLASH", "description": f"A classroom is double-booked ({', '.join(sorted(set(names)))})."})
    for (teacher_id, day), count in teacher_daily.items():
        teacher = teachers[teacher_id]
        if count > teacher.max_periods_per_day:
            conflicts.append({
                "type": "TEACHER_DAILY_LIMIT",
                "description": f"{teacher.name} has {count} lessons on day {day}, above the daily limit of {teacher.max_periods_per_day}.",
            })

    # Keep the report deterministic and compact for UI and audit storage.
    unique = {}
    for item in conflicts:
        unique[(item["type"], item["description"])] = item
    return list(unique.values())
