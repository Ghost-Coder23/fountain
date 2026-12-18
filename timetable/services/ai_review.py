"""Read-only AI quality review for generated school timetables.

Deterministic conflict validation remains authoritative. The AI layer reviews
the same schedule for overlooked clashes and quality risks; it never edits,
publishes, or repairs timetable records.
"""
import json
import re

from django.db.models import Q
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.utils import timezone

from core.permissions import has_school_permission
from schools.models import SchoolUser
from ai.models import AIWorkspaceAccess, AIUsageEvent
from ai.services import request_completion, get_max_response_tokens


def review_timetable_with_ai(*, timetable, user):
    school = timetable.school
    membership = SchoolUser.objects.filter(
        school=school, user=user, is_active=True
    ).first()
    if not user.is_superuser and (
        membership is None
        or not has_school_permission(user, "timetable", "read", school)
        or not has_school_permission(user, "ai", "access", school)
    ):
        raise PermissionDenied("You need timetable read access and AI access to run this review.")

    access = AIWorkspaceAccess.objects.filter(school=school).first()
    if access is None or (
        not access.provider_is_configured
        and not access.provider_credentials.filter(is_active=True).exists()
    ):
        return {
            "status": "not_configured",
            "summary": "AI review could not run because this school has not configured an AI provider.",
            "findings": [],
        }

    from timetable.models import TimetableEntry
    from timetable.services.generator import detect_conflicts
    from timetable.services.schedule import concurrent_entries

    entries = list(
        TimetableEntry.objects.filter(timetable=timetable)
        .select_related("period", "subject", "teacher", "classroom")
        .order_by("day_of_week", "period__start_time")
    )
    target_teacher_ids = {entry.teacher_id for entry in entries}
    target_room_ids = {entry.classroom_id for entry in entries}
    # Only include external lessons that share a resource with this draft.
    # This keeps the AI review useful without exposing unrelated campus schedules.
    other_entries = list(
        concurrent_entries(timetable).filter(
            Q(teacher_id__in=target_teacher_ids) | Q(classroom_id__in=target_room_ids)
        )
        .select_related("period", "subject", "teacher", "classroom", "timetable__school_class")
        .order_by("day_of_week", "period__start_time")
    )
    all_entries = entries + other_entries

    school_wide_access = bool(
        user.is_superuser or (membership and membership.role in {"admin", "headmaster"})
    )
    accessible_campus_ids = set(
        membership.campus_assignments.filter(is_active=True).values_list("campus_id", flat=True)
    ) if membership else set()

    rows = []
    for entry in all_entries:
        external_entry = entry.timetable_id != timetable.pk
        outside_campus_scope = (
            external_entry and not school_wide_access
            and entry.timetable.school_class.campus_id not in accessible_campus_ids
        )
        rows.append({
            "entry_id": str(entry.pk),
            "timetable_id": str(entry.timetable_id) if not outside_campus_scope else "external",
            "class_id": str(entry.timetable.school_class_id) if not outside_campus_scope else "external",
            "class_label": (
                "Another class outside the user's assigned campus"
                if outside_campus_scope else entry.timetable.school_class.class_name
            ),
            "day": entry.day_of_week,
            "period_id": str(entry.period_id),
            "start": entry.period.start_time.strftime("%H:%M"),
            "end": entry.period.end_time.strftime("%H:%M"),
            "is_break": entry.period.is_break,
            "subject_id": str(entry.subject_id),
            "subject": "External campus subject" if outside_campus_scope else entry.subject.name,
            "teacher_id": str(entry.teacher_id),
            "teacher": "Shared teacher resource" if outside_campus_scope else entry.teacher.name,
            "room_id": str(entry.classroom_id),
            "room": "Shared room resource" if outside_campus_scope else entry.classroom.room_name,
            "room_capacity": None if outside_campus_scope else entry.classroom.capacity,
        })

    current_ids = {str(entry.pk) for entry in entries}
    from timetable.services.generator import _class_curriculum
    from timetable.services.schedule import academic_section
    from timetable.models import Subject, Teacher
    curriculum_section = academic_section(timetable.school_class, timetable.academic_year)
    curriculum_ids, _assigned_teachers = _class_curriculum(timetable)
    subject_queryset = Subject.objects.filter(school=school)
    if curriculum_section:
        subject_queryset = subject_queryset.filter(pk__in=curriculum_ids)
    else:
        subject_queryset = subject_queryset.none()
    actual_counts = {}
    for entry in entries:
        actual_counts[entry.subject_id] = actual_counts.get(entry.subject_id, 0) + 1
    subject_requirements = [
        {
            "subject_id": str(subject.pk),
            "subject": subject.name,
            "required_periods_per_week": subject.periods_per_week,
            "scheduled_periods": actual_counts.get(subject.pk, 0),
        }
        for subject in subject_queryset.order_by("name")
    ]
    teacher_constraints = [
        {
            "teacher_id": str(teacher.pk),
            "teacher": teacher.name,
            "available_days": teacher.available_days or [1, 2, 3, 4, 5],
            "maximum_periods_per_day": teacher.max_periods_per_day,
        }
        for teacher in Teacher.objects.filter(
            school=school, pk__in={entry.teacher_id for entry in entries}
        ).order_by("name")
    ]
    deterministic_records = [item.to_dict() for item in detect_conflicts(str(timetable.pk))]
    deterministic = deterministic_records if school_wide_access else [
        {
            "type": item["type"],
            "day_of_week": item["day_of_week"],
            "period_id": str(item["period_id"]),
        }
        for item in deterministic_records
    ]
    prompt_data = {
        "school_class": timetable.school_class.class_name,
        "academic_year": timetable.academic_year,
        "term": timetable.term,
        "target_timetable_id": str(timetable.pk),
        "target_entry_ids": sorted(current_ids),
        "schedule_entries": rows,
        "curriculum_mapping_found": bool(curriculum_section),
        "subject_requirements": subject_requirements,
        "teacher_constraints": teacher_constraints,
        "deterministic_validator_findings": deterministic,
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are AcademiaLink's independent timetable quality reviewer. "
                "Review the supplied timetable data only. You are read-only: never "
                "claim to edit, move, delete, generate, or publish lessons. "
                "Look for teacher, room, class, and time overlaps; invalid use of "
                "break periods; teacher workload/availability issues when the data "
                "supports them; missing or uneven subject coverage; and suspicious "
                "patterns worth a human review. Distinguish proven clashes from "
                "possible quality concerns. If curriculum_mapping_found is false, "
                "do not infer missing curriculum subjects. No class enrolment counts "
                "are supplied, so do not judge room capacity. The deterministic validator findings "
                "are supplied as an independent reference. Do not invent missing "
                "constraints or assume a rule not present in the data. Return only "
                "valid JSON with keys summary and findings. Each finding must have "
                "entry_ids (array of supplied IDs), category (teacher_clash, "
                "room_clash, class_clash, break_period, workload, subject_coverage, "
                "distribution, or other), severity (critical, warning, info), "
                "title, explanation, and recommendation. Only refer to supplied IDs."
            ),
        },
        {
            "role": "user",
            "content": "Independently review this generated timetable. JSON data:\n"
            + json.dumps(prompt_data, default=str),
        },
    ]
    month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used_tokens = AIUsageEvent.objects.filter(
        school=school, created_at__gte=month_start
    ).aggregate(total=Sum("total_tokens"))["total"] or 0
    estimated_tokens = sum(len(str(item.get("content", ""))) for item in messages) // 4
    reservation = estimated_tokens + get_max_response_tokens()
    if access.monthly_token_limit and used_tokens + reservation > access.monthly_token_limit:
        return {
            "status": "limit_reached",
            "summary": "AI review was not run because the school's monthly AI token limit has been reached.",
            "findings": [],
        }

    try:
        answer, usage, model = request_completion(messages, access)
        AIUsageEvent.objects.create(
            school=school,
            user=user,
            provider=access.provider_name,
            model=model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            total_tokens=int(usage.get("total_tokens") or 0),
            provider_cost=usage.get("cost") or None,
        )
        cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", answer.strip(), flags=re.I)
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise ValueError("The AI provider returned an unexpected review format.")
        allowed_categories = {
            "teacher_clash", "room_clash", "class_clash", "break_period",
            "workload", "subject_coverage", "distribution", "other",
        }
        allowed_severities = {"critical", "warning", "info"}
        findings = []
        for item in parsed.get("findings", [])[:30]:
            if not isinstance(item, dict):
                continue
            ids = [str(value) for value in item.get("entry_ids", []) if str(value) in current_ids]
            if not ids:
                continue
            category = item.get("category")
            severity = item.get("severity")
            if category not in allowed_categories or severity not in allowed_severities:
                continue
            findings.append({
                "entry_ids": ids,
                "category": category,
                "severity": severity,
                "title": str(item.get("title") or "Review finding")[:160],
                "explanation": str(item.get("explanation") or "")[:1200],
                "recommendation": str(item.get("recommendation") or "")[:800],
            })
        return {
            "status": "completed",
            "summary": str(parsed.get("summary") or "AI timetable review completed.")[:1000],
            "findings": findings,
            "model": model,
            "deterministic_conflict_count": len(deterministic_records),
        }
    except (RuntimeError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return {
            "status": "failed",
            "summary": f"AI review could not be completed: {str(exc)[:400]}",
            "findings": [],
            "deterministic_conflict_count": len(deterministic),
        }


def review_school_generation_with_ai(*, generation_run, user):
    """Perform one read-only AI review over a complete generated school scope."""
    school = generation_run.school
    membership = SchoolUser.objects.filter(
        school=school, user=user, is_active=True
    ).first()
    if not user.is_superuser and (
        membership is None
        or not has_school_permission(user, "timetable", "read", school)
        or not has_school_permission(user, "ai", "access", school)
    ):
        raise PermissionDenied("You need timetable read access and AI access to run this review.")

    from timetable.models import Timetable, TimetableEntry
    class_ids = Timetable.objects.filter(
        school=school, academic_year=generation_run.academic_year,
        term=generation_run.term,
    )
    if generation_run.campus_id:
        class_ids = class_ids.filter(school_class__campus_id=generation_run.campus_id)
    timetable_ids = list(class_ids.values_list("pk", flat=True))
    entries = list(
        TimetableEntry.objects.filter(timetable_id__in=timetable_ids)
        .select_related("period", "subject", "teacher", "classroom", "timetable__school_class")
        .order_by("timetable__school_class__class_name", "day_of_week", "period__order")
    )
    if not entries:
        return {"status": "failed", "summary": "No timetable entries were found for this generation.", "findings": []}
    if len(entries) > 600:
        return {
            "status": "too_large",
            "summary": "This timetable is too large for one AI review request. Use manual review; deterministic validation has still passed.",
            "findings": [],
        }

    access = AIWorkspaceAccess.objects.filter(school=school).first()
    if access is None or (
        not access.provider_is_configured
        and not access.provider_credentials.filter(is_active=True).exists()
    ):
        return {
            "status": "not_configured",
            "summary": "AI review could not run because this school has not configured an AI provider.",
            "findings": [],
        }

    rows = [{
        "entry_id": str(entry.pk),
        "class": entry.timetable.school_class.class_name,
        "day": entry.day_of_week,
        "period": entry.period.label,
        "start": entry.period.start_time.strftime("%H:%M"),
        "end": entry.period.end_time.strftime("%H:%M"),
        "subject": entry.subject.name,
        "teacher": entry.teacher.name,
        "room": entry.classroom.room_name,
    } for entry in entries]
    workload = {}
    for entry in entries:
        key = (entry.teacher_id, entry.day_of_week)
        workload.setdefault(key, {"teacher": entry.teacher.name, "count": 0, "limit": entry.teacher.max_periods_per_day})
        workload[key]["count"] += 1
    alternative_proposals = []
    alternative_note = ""
    if len(entries) <= 120:
        from timetable.services.alternatives import generate_alternative_proposals
        alternative_proposals = generate_alternative_proposals(
            generation_run=generation_run, max_alternatives=2,
        )
        if not alternative_proposals:
            alternative_note = "No distinct additional solution was found within the alternative search budget."
    else:
        alternative_note = "Alternative timetable comparison was skipped because this school schedule is too large for a compact AI comparison. Manual review remains available."

    prompt_data = {
        "school": school.name,
        "academic_year": generation_run.academic_year,
        "term": generation_run.term,
        "classes": generation_run.classes_scheduled,
        "schedule_entries": rows,
        "teacher_daily_loads": list(workload.values()),
        "deterministic_validation_passed": generation_run.validation_passed,
        "alternative_proposals": alternative_proposals,
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You are AcademiaLink's read-only whole-school timetable reviewer. "
                "The deterministic validator is authoritative for hard constraints. "
                "Review distribution, workload patterns, subject spacing and possible "
                "quality issues. Do not claim to change, approve or publish anything. "
                "Do not infer constraints not supplied. Return valid JSON with summary "
                "and findings. Each finding must have category, severity, title, "
                "explanation, recommendation, and entry_ids drawn only from supplied IDs. "
                "Also assess each supplied alternative_proposal by proposal_id and return "
                "alternative_assessments with proposal_id, summary, strengths, risks, and "
                "recommendation. Do not invent or modify lesson assignments. "
                "Use categories teacher_clash, room_clash, class_clash, workload, "
                "subject_coverage, distribution, or other; severity critical, warning, info."
            ),
        },
        {"role": "user", "content": "Review this complete school timetable:\\n" + json.dumps(prompt_data)},
    ]
    month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used_tokens = AIUsageEvent.objects.filter(
        school=school, created_at__gte=month_start
    ).aggregate(total=Sum("total_tokens"))["total"] or 0
    reservation = sum(len(str(item.get("content", ""))) for item in messages) // 4 + get_max_response_tokens()
    if access.monthly_token_limit and used_tokens + reservation > access.monthly_token_limit:
        return {"status": "limit_reached", "summary": "AI review was not run because the school's monthly AI token limit has been reached.", "findings": []}

    try:
        answer, usage, model = request_completion(messages, access)
        AIUsageEvent.objects.create(
            school=school, user=user, provider=access.provider_name, model=model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            total_tokens=int(usage.get("total_tokens") or 0),
            provider_cost=usage.get("cost") or None,
        )
        cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", answer.strip(), flags=re.I)
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise ValueError("The AI provider returned an unexpected review format.")
        allowed_categories = {"teacher_clash", "room_clash", "class_clash", "workload", "subject_coverage", "distribution", "other"}
        allowed_severities = {"critical", "warning", "info"}
        valid_ids = {row["entry_id"] for row in rows}
        findings = []
        for item in parsed.get("findings", [])[:30]:
            if not isinstance(item, dict) or item.get("category") not in allowed_categories or item.get("severity") not in allowed_severities:
                continue
            ids = [str(value) for value in item.get("entry_ids", []) if str(value) in valid_ids]
            if not ids:
                continue
            findings.append({
                "entry_ids": ids, "category": item["category"], "severity": item["severity"],
                "title": str(item.get("title") or "Review finding")[:160],
                "explanation": str(item.get("explanation") or "")[:1200],
                "recommendation": str(item.get("recommendation") or "")[:800],
            })
        proposal_map = {item["proposal_id"]: item for item in alternative_proposals}
        assessments = {}
        for item in parsed.get("alternative_assessments", [])[:len(alternative_proposals)]:
            if not isinstance(item, dict) or item.get("proposal_id") not in proposal_map:
                continue
            proposal_id = item["proposal_id"]
            assessments[proposal_id] = {
                "summary": str(item.get("summary") or "")[:600],
                "strengths": [str(value)[:300] for value in item.get("strengths", [])[:5]],
                "risks": [str(value)[:300] for value in item.get("risks", [])[:5]],
                "recommendation": str(item.get("recommendation") or "")[:600],
            }
        alternatives = []
        for proposal_id, proposal in proposal_map.items():
            alternatives.append({
                **proposal,
                "ai_assessment": assessments.get(proposal_id, {
                    "summary": "AI did not provide a comparison for this alternative.",
                    "strengths": [], "risks": [],
                    "recommendation": "Compare this independently validated version manually.",
                }),
            })
        return {
            "status": "completed",
            "summary": str(parsed.get("summary") or "AI whole-school review completed.")[:1000],
            "findings": findings,
            "alternatives": alternatives,
            "alternative_note": alternative_note,
            "model": model,
        }
    except (RuntimeError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return {"status": "failed", "summary": f"AI review could not be completed: {str(exc)[:400]}", "findings": []}
