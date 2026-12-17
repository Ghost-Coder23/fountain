# Timetable management — operational guide

## Purpose and source of truth

Timetable schedules the school's official Academics curriculum across classes, teachers, rooms, days and periods. The Academics subject catalogue is authoritative. Timetable synchronises its subject list from Academics; users should not create duplicate timetable-only subjects. Class/subject offerings and teacher-subject allocations configured in Academics are used when they can be matched to the timetable class.

A timetable belongs to one school class, academic year and term. Drafts are proposals; only a published timetable is intended for operational use by teachers, students and parents. A class should have one active timetable for a given academic year and term.

## Prerequisites and setup order

Before generating a timetable, verify each item:

1. The school has configured the correct campus and active academic year.
2. The class exists in the correct campus and matches the corresponding Academics class section.
3. The Academics subject catalogue contains every subject the class should take.
4. ClassSubjectOffering records identify the active subjects for the class section.
5. TeacherSubjectAssignment records identify the teacher(s) assigned to each subject and class.
6. Timetable teacher records exist and are linked to the correct school staff email; each teacher has the correct subjects, available weekdays and maximum periods per day.
7. Classrooms exist at the same campus as the class, with realistic capacities and room types.
8. The school period structure is complete. Each period has a start and end time; breaks are marked as breaks. Periods and breaks must not overlap.
9. Each subject has a realistic periods-per-week requirement.

If Academics has no matching class section, the timetable generator may fall back to the school's timetable subject list and general teacher subject assignments. The AI must disclose that the class-specific curriculum mapping was not found rather than imply that the official curriculum was used.

## Generation behaviour

Generation creates a draft schedule for Monday to Friday using non-break periods. It attempts to satisfy each subject's periods-per-week requirement, teacher subject eligibility, teacher available days, teacher daily maximum, classroom availability and other classes' existing entries in the same academic year/term.

Generation must be treated as successful only when every required lesson is placed. If any subject has no eligible teacher or a required lesson cannot be placed, the operation must report failure and preserve the existing timetable rather than silently replacing it with a partial schedule. Users should resolve missing allocations or capacity constraints and retry.

Other classes' draft entries are considered during generation so that two draft timetables are less likely to reserve the same teacher or room. This means classes may need to be generated in a coordinated sequence; if a draft is changed later, all affected timetables should be checked again.

## Clash validation

The system should detect and block, where configured:

- One teacher assigned to two classes at overlapping times.
- One room assigned to two classes at overlapping times.
- Two lessons overlapping within the same class timetable.
- A lesson placed during a break.
- A teacher assigned to a subject they are not authorised to teach, where the school's subject-match rule is enabled.
- Teacher daily load above the configured maximum or a lesson on an unavailable day during generation.

Time overlap means the intervals intersect, not merely that two lessons share the same period identifier. For example, 09:00–09:40 overlaps 09:30–10:10. Period setup should prevent such overlaps at source.

The school may configure teacher double-booking prevention, room double-booking prevention and teacher-subject matching. These settings control manual entry validation and publication checks. A school should keep teacher and room double-booking prevention enabled unless it has a documented exception. AI review must not weaken or override these controls.

## AI review after generation

After a complete generation, AcademiaLink AI should independently review the generated schedule and the other class schedules in the same year/term. It should look for teacher/room/class overlaps, break-period use, unsupported teacher allocations, workload issues, missing subject coverage and suspicious distribution patterns where the data supports those conclusions.

The AI review is advisory and read-only. It must cite the affected lesson identifiers in its structured findings, explain why each item may be a problem and recommend a human action. It must never move a lesson, change a teacher/room, delete entries, regenerate or publish a timetable. The deterministic validator remains authoritative for actual conflicts. AI observations must be distinguished from proven clashes and reviewed by an authorised timetable administrator.

If AI provider credentials are not configured, the interface must say that AI review could not run; it must not claim that the timetable passed AI review. Users can configure a provider in the separate AI Provider Settings area. The school user chat should not expose provider keys or provider administration.

## Manual changes

Manual entry creation and editing should validate the target class, school, campus, period, teacher, subject and room. Lessons cannot be added to a published timetable; an authorised user must unpublish it first. Manual changes should be followed by a fresh conflict check and AI review before publication.

Cloning copies a timetable into a new draft. A cloned timetable is not automatically safe for its target class: verify class curriculum, teacher allocations, campus, room suitability, period availability and clashes before publishing.

## Publication and portal behaviour

Before publishing, the system must check for an existing published timetable for the same class/year/term and run deterministic clash validation against timetables already in force. A blocking teacher or room clash must prevent publication when the corresponding school rule is enabled. Publication is an authorised human action. AI review is not approval and cannot publish.

Teachers see their own published lessons. Students see the published timetable for their current class. Parents see a child's timetable only when that child is linked to the parent's account. Draft schedules and other classes' private timetable details must not be exposed through family portals.

## Troubleshooting

- No subjects appear: add/activate subjects in Academics, then reopen Timetable to synchronise.
- A subject is omitted: verify the matching Academics class section and active ClassSubjectOffering.
- No teacher can be selected: verify the teacher record, email link, subject assignment and teacher availability.
- No rooms are available: check campus assignment and room records for the class campus.
- Generation is incomplete: inspect NO_TEACHER and UNPLACEABLE findings; adjust curriculum requirements, teacher assignments, availability, maximum daily load, room availability or periods.
- A teacher/room clash appears: inspect all classes in the same academic year/term, including drafts; compare actual start/end times, not just period labels.
- AI review is unavailable: confirm an authorised administrator configured at least one working provider credential. The deterministic conflict check remains available.
- A published timetable looks stale: confirm the correct class, academic year and term, then verify that the intended timetable is published.

## Data and privacy boundaries

AI review receives timetable metadata needed to compare lessons, such as class labels, subject labels, teacher/room identifiers and period times. It must not receive student names, student identifiers, parent details, grades, attendance, fees, staff contact details or payroll information. Review results should be limited to the signed-in user's school and campus permissions.
