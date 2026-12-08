# AcademiaLink Academic Management

## Scope

Academic Management extends the existing academics and results applications. It reuses the existing AcademicYear, Term, ClassLevel, ClassSection, Subject, TeacherSubjectAssignment, and Student records rather than creating parallel school structures.

## Supported school structures

- Class levels and academic years are tagged as Early Years, Primary, Secondary, or Other.
- A campus can have separate current academic years and term calendars for primary and secondary sections.
- Class levels are validated against the education stage of their academic year; legacy Other records remain compatible until classified.
- Existing campus-specific terms remain the source of truth for examinations.

## Curriculum

- SubjectCombination defines reusable primary or secondary pathways.
- SubjectCombinationSubject links subjects to a combination.
- ClassSubjectOffering defines the subjects available to a class in a specific academic year.
- Existing teacher-subject assignments remain responsible for assigning teaching staff.

## Grading

GradeScale records are tagged by education stage. Result entry selects the matching stage's grading scale and falls back to legacy Other scales when no stage-specific scale has been configured.

## Academic calendar

AcademicCalendarEvent stores school dates such as holidays, examinations, meetings, school events and deadlines. Events are tied to an academic year and may be campus-specific or school-wide.

## Student progression

StudentAcademicHistory stores the student's previous academic year, class and outcome. The progression workflow:
1. Selects a source class and a destination class in a later academic year.
2. Restricts student selection to active students in the source class and accessible campuses.
3. Validates that the destination is in the same school and campus.
4. Requires repeated students to remain at the same class level and prevents promoted students moving down a level.
5. Writes history and updates the student's current class in one database transaction.

Historical class and academic-year records are protected from deletion through the history foreign keys.

## Routes

- /academics/management/
- /academics/management/subject-offerings/
- /academics/management/subject-combinations/
- /academics/management/calendar/
- /academics/management/progression/
- /academics/students/<student-id>/academic-history/

Management screens are restricted to school administrators and headmasters. Existing academic year, term, class, subject, teacher and results screens remain available.

## Release note

Automated Django system checks, migration-state verification, migration application, 60 tests and static collection passed for the academic management implementation. Browser QA and live staging verification remain separate release checks.
