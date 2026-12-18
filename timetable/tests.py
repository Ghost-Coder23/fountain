import json
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.contrib.auth.models import User
from schools.models import School, Campus, CampusUserAssignment, SchoolUser
from academics.models import Subject as AcademicSubject
from .models import Subject, Teacher, Classroom, SchoolClass, Period, Timetable, TimetableEntry


class TimetableSchoolIntegrityTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name='North School', subdomain='north-test', email='north@example.test')
        self.other_school = School.objects.create(name='South School', subdomain='south-test', email='south@example.test')
        self.user = User.objects.create_user(username='scheduler', password='test-pass-123')
        self.subject = Subject.objects.create(school=self.school, name='Mathematics', code='MATH', periods_per_week=4)
        self.teacher = Teacher.objects.create(school=self.school, name='Teacher One', email='teacher@north.example.test')
        self.teacher.subjects.add(self.subject)
        self.classroom = Classroom.objects.create(school=self.school, room_name='Room 1', capacity=30)
        self.school_class = SchoolClass.objects.create(school=self.school, class_name='Grade 5 A', grade_level=5, section='A', class_teacher=self.teacher)
        self.period = Period.objects.create(school=self.school, start_time='08:00', end_time='08:40', label='Period 1', order=1)
        self.timetable = Timetable.objects.create(school=self.school, school_class=self.school_class, academic_year='2026', term='term1', created_by=self.user)

    def test_period_must_end_after_it_starts(self):
        with self.assertRaises(ValidationError):
            Period.objects.create(school=self.school, start_time='09:00', end_time='08:30', label='Invalid', order=2)

    def test_periods_cannot_overlap_with_another_period_or_break(self):
        with self.assertRaises(ValidationError):
            Period.objects.create(
                school=self.school, start_time='08:30', end_time='09:10',
                label='Overlapping Period', order=2,
            )

    def test_class_teacher_must_belong_to_same_school(self):
        with self.assertRaises(ValidationError):
            SchoolClass.objects.create(school=self.school, class_name='Grade 6 A', grade_level=6, section='A', class_teacher=Teacher.objects.create(school=self.other_school, name='Other Teacher', email='teacher@south.example.test'))

    def test_timetable_class_must_belong_to_same_school(self):
        foreign_class = SchoolClass.objects.create(school=self.other_school, class_name='Grade 5 B', grade_level=5, section='B')
        with self.assertRaises(ValidationError):
            Timetable.objects.create(school=self.school, school_class=foreign_class, academic_year='2026', term='term1')

    def test_entry_cannot_mix_resources_from_another_school(self):
        foreign_room = Classroom.objects.create(school=self.other_school, room_name='Foreign Room', capacity=20)
        with self.assertRaises(ValidationError):
            TimetableEntry.objects.create(school=self.school, timetable=self.timetable, day_of_week=1, period=self.period, subject=self.subject, teacher=self.teacher, classroom=foreign_room)

    def test_one_class_cannot_have_two_entries_in_the_same_slot(self):
        TimetableEntry.objects.create(school=self.school, timetable=self.timetable, day_of_week=1, period=self.period, subject=self.subject, teacher=self.teacher, classroom=self.classroom)
        with self.assertRaises(ValidationError):
            TimetableEntry.objects.create(school=self.school, timetable=self.timetable, day_of_week=1, period=self.period, subject=self.subject, teacher=self.teacher, classroom=self.classroom)

    def test_teacher_subjects_cannot_cross_school(self):
        foreign_subject = Subject.objects.create(school=self.other_school, name='Physics', code='PHY', periods_per_week=3)
        with self.assertRaises(ValidationError):
            self.teacher.subjects.add(foreign_subject)

    def test_timetable_subject_must_link_to_academic_subject_from_same_school(self):
        academic_subject = AcademicSubject.objects.create(
            school=self.school, name='Mathematics', code='MATH'
        )
        self.subject.academic_subject = academic_subject
        self.subject.save()
        foreign_academic_subject = AcademicSubject.objects.create(
            school=self.other_school, name='Physics', code='PHY'
        )
        self.subject.academic_subject = foreign_academic_subject
        with self.assertRaises(ValidationError):
            self.subject.save()

    def test_manual_lesson_rejects_teacher_unavailable_day(self):
        from .views import _check_lesson

        self.teacher.available_days = [2]
        self.teacher.save()
        with self.assertRaisesMessage(ValidationError, 'not available'):
            _check_lesson(
                self.timetable, day=1, period_id=self.period.pk,
                subject_id=self.subject.pk, teacher_id=self.teacher.pk,
                classroom_id=self.classroom.pk,
            )

    def test_manual_lesson_enforces_teacher_daily_period_limit(self):
        from .views import _check_lesson

        self.teacher.max_periods_per_day = 1
        self.teacher.save()
        existing = TimetableEntry.objects.create(
            school=self.school, timetable=self.timetable, day_of_week=1,
            period=self.period, subject=self.subject, teacher=self.teacher,
            classroom=self.classroom,
        )
        second_period = Period.objects.create(
            school=self.school, start_time='08:45', end_time='09:25',
            label='Period 2', order=2,
        )
        with self.assertRaisesMessage(ValidationError, 'maximum of 1 periods'):
            _check_lesson(
                self.timetable, day=1, period_id=second_period.pk,
                subject_id=self.subject.pk, teacher_id=self.teacher.pk,
                classroom_id=self.classroom.pk,
            )

    def test_editing_lesson_does_not_count_itself_towards_daily_limit(self):
        from .views import _check_lesson

        self.teacher.max_periods_per_day = 1
        self.teacher.save()
        existing = TimetableEntry.objects.create(
            school=self.school, timetable=self.timetable, day_of_week=1,
            period=self.period, subject=self.subject, teacher=self.teacher,
            classroom=self.classroom,
        )
        _check_lesson(
            self.timetable, day=1, period_id=self.period.pk,
            subject_id=self.subject.pk, teacher_id=self.teacher.pk,
            classroom_id=self.classroom.pk, exclude_entry_id=existing.pk,
        )

    def test_publish_validation_rejects_teacher_unavailable_day(self):
        from .views import _timetable_publish_blockers

        self.teacher.available_days = [2]
        self.teacher.save()
        TimetableEntry.objects.create(
            school=self.school, timetable=self.timetable, day_of_week=1,
            period=self.period, subject=self.subject, teacher=self.teacher,
            classroom=self.classroom,
        )
        blockers = _timetable_publish_blockers(self.timetable)
        self.assertTrue(any("unavailable on Monday" in item for item in blockers))

    def test_publish_validation_rejects_daily_teacher_workload_over_limit(self):
        from .views import _timetable_publish_blockers

        self.teacher.max_periods_per_day = 1
        self.teacher.save()
        second_period = Period.objects.create(
            school=self.school, start_time='08:45', end_time='09:25',
            label='Period 2', order=2,
        )
        for period in (self.period, second_period):
            TimetableEntry.objects.create(
                school=self.school, timetable=self.timetable, day_of_week=1,
                period=period, subject=self.subject, teacher=self.teacher,
                classroom=self.classroom,
            )
        blockers = _timetable_publish_blockers(self.timetable)
        self.assertTrue(any("above the daily limit of 1" in item for item in blockers))

    def test_publish_validation_counts_teacher_lessons_in_other_published_classes(self):
        from .views import _timetable_publish_blockers

        self.teacher.max_periods_per_day = 1
        self.teacher.save()
        other_class = SchoolClass.objects.create(
            school=self.school, class_name="Grade 6 A", grade_level=6,
            section="A", class_teacher=self.teacher,
        )
        other_timetable = Timetable.objects.create(
            school=self.school, school_class=other_class,
            academic_year="2026", term="term1", published=True,
        )
        other_room = Classroom.objects.create(
            school=self.school, room_name="Room 2", capacity=30,
        )
        TimetableEntry.objects.create(
            school=self.school, timetable=other_timetable, day_of_week=1,
            period=self.period, subject=self.subject, teacher=self.teacher,
            classroom=other_room,
        )
        TimetableEntry.objects.create(
            school=self.school, timetable=self.timetable, day_of_week=1,
            period=self.period, subject=self.subject, teacher=self.teacher,
            classroom=self.classroom,
        )
        blockers = _timetable_publish_blockers(self.timetable)
        self.assertTrue(any("above the daily limit of 1" in item for item in blockers))

    def test_publish_validation_accepts_valid_basic_timetable(self):
        from .views import _timetable_publish_blockers

        TimetableEntry.objects.create(
            school=self.school, timetable=self.timetable, day_of_week=1,
            period=self.period, subject=self.subject, teacher=self.teacher,
            classroom=self.classroom,
        )
        self.assertEqual(_timetable_publish_blockers(self.timetable), [])

    def test_generator_places_all_required_lessons_without_conflicts(self):
        from timetable.services.generator import generate_timetable, detect_conflicts

        outcome = generate_timetable(str(self.timetable.pk))

        self.assertTrue(outcome.success)
        self.assertEqual(outcome.entries_created, 4)
        self.assertEqual(self.timetable.entries.count(), 4)
        self.assertEqual(detect_conflicts(str(self.timetable.pk)), [])

    def test_incomplete_generation_preserves_existing_timetable(self):
        from timetable.services.generator import generate_timetable

        existing = TimetableEntry.objects.create(
            school=self.school, timetable=self.timetable, day_of_week=1,
            period=self.period, subject=self.subject, teacher=self.teacher,
            classroom=self.classroom,
        )
        Subject.objects.create(
            school=self.school, name='Unassigned Physics', code='PHY',
            periods_per_week=1,
        )

        outcome = generate_timetable(str(self.timetable.pk))

        self.assertFalse(outcome.success)
        self.assertEqual(outcome.entries_created, 0)
        self.assertTrue(TimetableEntry.objects.filter(pk=existing.pk).exists())
        self.assertEqual(self.timetable.entries.count(), 1)

    def test_timetable_subject_api_uses_only_school_academic_catalogue(self):
        from django.test import RequestFactory
        from .views import api_subjects
        academic_subject = AcademicSubject.objects.create(
            school=self.school, name='English', code='ENG'
        )
        membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role='admin', is_active=True
        )
        request = RequestFactory().get('/timetable/api/subjects/')
        request.user = self.user
        request.school = self.school
        response = api_subjects(request)
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(len(payload), 1)
        synced = Subject.objects.get(academic_subject=academic_subject)
        self.assertEqual(payload[0]['id'], str(synced.pk))
        self.assertEqual(payload[0]['name'], 'English')


class TimetableCampusScopeTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Campus Timetable School", subdomain="campus-time", email="campus-time@example.test")
        self.east = Campus.objects.create(school=self.school, name="East Campus", code="EAST")
        self.west = Campus.objects.create(school=self.school, name="West Campus", code="WEST")
        self.user = User.objects.create_user(username="campus-teacher", password="test")
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="teacher", is_active=True
        )

    def test_campus_user_scope_contains_only_assigned_campus(self):
        from types import SimpleNamespace
        from .views import _campuses_for_request
        CampusUserAssignment.objects.create(
            school_user=self.membership, campus=self.east, role="teacher", is_active=True
        )
        campuses = _campuses_for_request(SimpleNamespace(user=self.user), self.school)
        self.assertEqual(list(campuses.values_list("pk", flat=True)), [self.east.pk])

    def test_unassigned_user_has_empty_campus_scope(self):
        from types import SimpleNamespace
        from .views import _campuses_for_request
        campuses = _campuses_for_request(SimpleNamespace(user=self.user), self.school)
        self.assertFalse(campuses.exists())

    def test_timetable_entry_cannot_use_classroom_from_another_campus(self):
        subject = Subject.objects.create(school=self.school, name="Science", code="SCI")
        teacher = Teacher.objects.create(school=self.school, name="Campus Teacher", email="campus-teacher@example.test")
        classroom = Classroom.objects.create(school=self.school, campus=self.west, room_name="West Lab")
        school_class = SchoolClass.objects.create(
            school=self.school, campus=self.east, class_name="Grade 5 East",
            grade_level=5, section="E", class_teacher=teacher
        )
        timetable = Timetable.objects.create(
            school=self.school, school_class=school_class,
            academic_year="2026", term="term1"
        )
        period = Period.objects.create(
            school=self.school, start_time="08:00", end_time="08:40",
            label="Period 1", order=1
        )
        with self.assertRaises(ValidationError):
            TimetableEntry.objects.create(
                school=self.school, timetable=timetable, day_of_week=1,
                period=period, subject=subject, teacher=teacher, classroom=classroom
            )


class WholeSchoolTimetableGenerationTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Whole School Solver", subdomain="whole-solver",
            email="whole-solver@example.test",
        )
        self.user = User.objects.create_user(username="whole-scheduler", password="test-pass-123")
        self.subject = Subject.objects.create(
            school=self.school, name="Mathematics", code="MATH", periods_per_week=4,
        )
        self.teacher = Teacher.objects.create(
            school=self.school, name="Shared Teacher", email="shared@example.test",
            max_periods_per_day=4,
        )
        self.teacher.subjects.add(self.subject)
        self.room_one = Classroom.objects.create(school=self.school, room_name="Room One", capacity=30)
        self.room_two = Classroom.objects.create(school=self.school, room_name="Room Two", capacity=30)
        self.classes = [
            SchoolClass.objects.create(
                school=self.school, class_name=f"Grade {grade} A",
                grade_level=grade, section="A", class_teacher=self.teacher,
            )
            for grade in (4, 5)
        ]
        for order, start, end in (
            (1, "08:00", "08:40"), (2, "08:45", "09:25"),
        ):
            Period.objects.create(
                school=self.school, start_time=start, end_time=end,
                label=f"Period {order}", order=order,
            )

    def test_generates_all_classes_together_without_shared_teacher_or_room_clashes(self):
        from .services.school_generator import generate_school_timetable

        outcome = generate_school_timetable(
            school=self.school, academic_year="2027", term="term1",
            created_by=self.user,
        )

        self.assertTrue(outcome.success, outcome.message)
        self.assertEqual(outcome.solver_backend, "google_ortools_cp_sat")
        self.assertEqual(outcome.classes_scheduled, 2)
        self.assertEqual(outcome.entries_created, 8)
        timetables = Timetable.objects.filter(
            school=self.school, academic_year="2027", term="term1",
        )
        self.assertEqual(timetables.count(), 2)
        self.assertEqual(TimetableEntry.objects.filter(timetable__in=timetables).count(), 8)

        entries = list(TimetableEntry.objects.filter(
            timetable__in=timetables
        ).select_related("period"))
        teacher_slots = [(e.day_of_week, e.period_id) for e in entries]
        self.assertEqual(len(teacher_slots), len(set(teacher_slots)))
        room_slots = [(e.classroom_id, e.day_of_week, e.period_id) for e in entries]
        self.assertEqual(len(room_slots), len(set(room_slots)))
        class_slots = [(e.timetable.school_class_id, e.day_of_week, e.period_id) for e in entries]
        self.assertEqual(len(class_slots), len(set(class_slots)))

    def test_unsatisfiable_school_schedule_preserves_existing_draft_records(self):
        from .services.school_generator import generate_school_timetable

        # One daily slot for one teacher cannot fit eight weekly lessons.
        Period.objects.filter(school=self.school).exclude(order=1).delete()
        existing = Timetable.objects.create(
            school=self.school, school_class=self.classes[0],
            academic_year="2027", term="term1", created_by=self.user,
        )
        old_entry = TimetableEntry.objects.create(
            school=self.school, timetable=existing, day_of_week=1,
            period=Period.objects.get(school=self.school, order=1),
            subject=self.subject, teacher=self.teacher, classroom=self.room_one,
        )

        outcome = generate_school_timetable(
            school=self.school, academic_year="2027", term="term1",
            created_by=self.user, max_search_nodes=5000,
        )

        self.assertFalse(outcome.success)
        self.assertTrue(TimetableEntry.objects.filter(pk=old_entry.pk).exists())
        self.assertFalse(Timetable.objects.filter(
            school=self.school, school_class=self.classes[1],
            academic_year="2027", term="term1",
        ).exists())


class WholeSchoolTimetableValidationAndScaleTests(WholeSchoolTimetableGenerationTests):
    def test_generator_reports_independent_validation_and_solver_metrics(self):
        from .services.school_generator import generate_school_timetable

        outcome = generate_school_timetable(
            school=self.school, academic_year="2027", term="term1",
            created_by=self.user,
        )
        self.assertTrue(outcome.success, outcome.message)
        self.assertTrue(outcome.validation_passed)
        self.assertEqual(outcome.lessons_requested, 8)
        self.assertGreater(outcome.candidate_variables, 0)
        self.assertGreaterEqual(outcome.solver_wall_time_seconds, 0)

    def test_independent_validator_detects_teacher_and_room_clashes(self):
        from types import SimpleNamespace
        from .services.validation import validate_school_assignments

        class_a, class_b = self.classes
        period = Period.objects.get(school=self.school, order=1)
        task_a = {"class": class_a, "subject": self.subject, "teachers": [self.teacher], "rooms": [self.room_one]}
        task_b = {"class": class_b, "subject": self.subject, "teachers": [self.teacher], "rooms": [self.room_one]}
        assignments = [
            (task_a, (0, 1, period, self.teacher, self.room_one)),
            (task_b, (0, 1, period, self.teacher, self.room_one)),
        ]
        conflicts = validate_school_assignments(
            tasks=[task_a, task_b], assignments=assignments,
        )
        types = {item["type"] for item in conflicts}
        self.assertIn("TEACHER_CLASH", types)
        self.assertIn("ROOM_CLASH", types)

    def test_medium_school_generation_exercises_many_candidate_variables(self):
        from .services.school_generator import generate_school_timetable

        extra_teachers = [
            Teacher.objects.create(
                school=self.school, name=f"Scale Teacher {index}",
                email=f"scale-{index}@example.test", max_periods_per_day=6,
            )
            for index in range(3)
        ]
        for teacher in extra_teachers:
            teacher.subjects.add(self.subject)
        for order in range(3, 7):
            Period.objects.create(
                school=self.school, start_time=f"{7 + order:02d}:00",
                end_time=f"{7 + order:02d}:40", label=f"Period {order}", order=order,
            )
        for grade in range(6, 14):
            SchoolClass.objects.create(
                school=self.school, class_name=f"Grade {grade} A",
                grade_level=grade, section="A", class_teacher=extra_teachers[grade % 3],
            )

        outcome = generate_school_timetable(
            school=self.school, academic_year="2027", term="term2",
            created_by=self.user, max_search_nodes=30000,
        )
        self.assertTrue(outcome.success, outcome.message)
        self.assertTrue(outcome.validation_passed)
        self.assertEqual(outcome.classes_scheduled, 10)
        self.assertEqual(outcome.entries_created, 40)
        self.assertGreater(outcome.candidate_variables, 1000)


class TimetableGenerationReviewWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Review Workflow School", subdomain="review-flow",
            email="review-flow@example.test",
        )
        self.user = User.objects.create_user(username="review-admin", password="test-pass-123")
        SchoolUser.objects.create(user=self.user, school=self.school, role="admin", is_active=True)
        from .models import TimetableGenerationRun
        self.run = TimetableGenerationRun.objects.create(
            school=self.school, academic_year="2027", term="term1",
            created_by=self.user, solver_backend="google_ortools_cp_sat",
            validation_passed=True, lessons_requested=12, entries_created=12,
            classes_scheduled=3, candidate_variables=900,
        )

    def _post_review(self, payload):
        import json
        from django.test import RequestFactory
        from .views import timetable_school_review
        request = RequestFactory().post(
            "/timetable/api/timetables/review-school/",
            data=json.dumps(payload), content_type="application/json",
        )
        request.user = self.user
        request.school = self.school
        return timetable_school_review(request)

    def test_skip_review_is_audited_and_marked_skipped(self):
        from .models import TimetableGenerationReview
        response = self._post_review({
            "generation_run_id": str(self.run.pk), "mode": "skip",
        })
        self.assertEqual(response.status_code, 200)
        self.run.refresh_from_db()
        self.assertEqual(self.run.review_status, "skipped")
        self.assertEqual(self.run.review_mode, "skip")
        self.assertEqual(
            TimetableGenerationReview.objects.filter(
                generation_run=self.run, mode="skip", status="skipped",
            ).count(), 1,
        )

    def test_manual_review_must_be_explicitly_completed(self):
        response = self._post_review({
            "generation_run_id": str(self.run.pk), "mode": "manual",
        })
        self.assertEqual(response.status_code, 200)
        self.run.refresh_from_db()
        self.assertEqual(self.run.review_status, "manual_pending")
        response = self._post_review({
            "generation_run_id": str(self.run.pk), "mode": "manual",
            "action": "complete_manual",
        })
        self.assertEqual(response.status_code, 200)
        self.run.refresh_from_db()
        self.assertEqual(self.run.review_status, "completed")
        self.assertIsNotNone(self.run.reviewed_at)

    def test_publish_is_blocked_until_review_is_completed_or_skipped(self):
        import json
        from django.test import RequestFactory
        from .views import timetable_school_publish
        request = RequestFactory().post(
            "/timetable/api/timetables/publish-school/",
            data=json.dumps({
                "academic_year": "2027", "term": "term1",
                "generation_run_id": str(self.run.pk),
            }), content_type="application/json",
        )
        request.user = self.user
        request.school = self.school
        response = timetable_school_publish(request)
        self.assertEqual(response.status_code, 400)
        self.assertIn("review step", response.content.decode().lower())


class WholeSchoolTimetableAlternativePreviewTests(WholeSchoolTimetableGenerationTests):
    def test_alternative_preview_is_validated_and_does_not_change_saved_drafts(self):
        from .services.school_generator import generate_school_timetable

        initial = generate_school_timetable(
            school=self.school, academic_year="2027", term="term1",
            created_by=self.user,
        )
        self.assertTrue(initial.success, initial.message)
        before = list(TimetableEntry.objects.filter(
            timetable__school=self.school,
            timetable__academic_year="2027",
            timetable__term="term1",
        ).values_list("pk", flat=True))
        preview = generate_school_timetable(
            school=self.school, academic_year="2027", term="term1",
            created_by=self.user, seed=29, persist=False, solver_max_seconds=8,
        )
        self.assertTrue(preview.success, preview.message)
        self.assertTrue(preview.validation_passed)
        self.assertEqual(len(preview.proposal), 8)
        after = list(TimetableEntry.objects.filter(
            timetable__school=self.school,
            timetable__academic_year="2027",
            timetable__term="term1",
        ).values_list("pk", flat=True))
        self.assertEqual(before, after)
