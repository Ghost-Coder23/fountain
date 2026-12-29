"""Synchronise, generate, publish and view timetables."""
import json

from django.urls import reverse

from academics.models import TeacherSubjectAssignment
from core.models import ModuleDefinition, SchoolModule
from results.test_results_access import ResultsAccessTestCase
from .models import Classroom, Period, SchoolClass, Subject, Timetable, TimetableEntry


class TimetableWorkflowTests(ResultsAccessTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        SchoolModule.objects.update_or_create(
            school=cls.school, module=ModuleDefinition.objects.get(key="timetable"),
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": []},
        )
        TeacherSubjectAssignment.objects.create(
            school=cls.school, teacher=cls.teacher_membership, subject=cls.maths,
            class_section=cls.class_b, academic_year=cls.year,
        )

    def setUp(self):
        self.client.force_login(self.admin)

    def _call(self, name, data=None, *, method="post", args=()):
        return getattr(self.client, method)(
            reverse(f"timetable:{name}", args=args), json.dumps(data or {}), content_type="application/json",
        )

    def _prepare(self):
        self.assertEqual(self._call("import-from-academics").status_code, 200)
        for order, (start, end) in enumerate([("08:00", "08:40"), ("08:40", "09:20")]):
            self._call("period-create", {"label": f"P{order}", "start_time": start, "end_time": end, "order": order})
        for name in ("Room 1", "Room 2"):
            self._call("classroom-create", {"room_name": name, "capacity": 40})
        Subject.objects.update(periods_per_week=2)
        timetables = []
        for school_class in SchoolClass.objects.order_by("class_name"):
            response = self._call("timetable-create", {
                "school_class_id": str(school_class.pk), "academic_year": "2026", "term": "term2",
            })
            timetables.append(Timetable.objects.get(pk=response.json()["id"]))
        return timetables

    def test_sync_generate_and_publish_without_double_booking_the_teacher(self):
        timetables = self._prepare()
        self.assertEqual(len(timetables), 2)
        for timetable in timetables:
            self.assertEqual(self._call("timetable-generate", args=[timetable.pk]).status_code, 200)
            self.assertTrue(timetable.entries.exists())
            self.assertEqual(self._call("timetable-publish", args=[timetable.pk]).status_code, 200)
        slots = list(TimetableEntry.objects.values_list("teacher", "day_of_week", "period"))
        self.assertEqual(len(slots), len(set(slots)))

    def test_empty_timetable_cannot_be_published(self):
        timetable = self._prepare()[0]
        self.assertEqual(self._call("timetable-publish", args=[timetable.pk]).status_code, 400)
        timetable.refresh_from_db()
        self.assertFalse(timetable.published)

    def test_teacher_cannot_be_booked_in_two_classes_at_once(self):
        first, second = self._prepare()
        self._call("timetable-generate", args=[first.pk])
        taken = first.entries.first()
        response = self._call("entry-create", {
            "timetable_id": str(second.pk), "day_of_week": taken.day_of_week,
            "period_id": str(taken.period_id), "subject_id": str(taken.subject_id),
            "teacher_id": str(taken.teacher_id),
            "classroom_id": str(Classroom.objects.exclude(pk=taken.classroom_id).first().pk),
        })
        self.assertGreaterEqual(response.status_code, 400)
        self.assertFalse(second.entries.exists())

    def test_published_timetable_is_not_changed_underneath_the_students(self):
        timetable = self._prepare()[0]
        self._call("timetable-generate", args=[timetable.pk])
        self._call("timetable-publish", args=[timetable.pk])
        entry = timetable.entries.first()
        self.assertGreaterEqual(self._call("entry-delete", method="delete", args=[entry.pk]).status_code, 400)
        self.assertTrue(TimetableEntry.objects.filter(pk=entry.pk).exists())

    def test_bad_input_gets_a_message_instead_of_a_server_error(self):
        for data in ({"label": "Bad"}, {"label": "Bad", "start_time": "10:00", "end_time": "09:00"}):
            response = self._call("period-create", data)
            self.assertEqual(response.status_code, 400)
            self.assertTrue(response.json())
        self.assertFalse(Period.objects.exists())

    def test_teacher_and_student_see_the_published_timetable(self):
        timetables = self._prepare()
        for timetable in timetables:
            self._call("timetable-generate", args=[timetable.pk])
            self._call("timetable-publish", args=[timetable.pk])
        self.client.force_login(self.teacher)
        self.assertContains(self.client.get(reverse("timetable:my_timetable")), "Mathematics")
        self.client.force_login(self.student_a_user)
        self.assertContains(self.client.get(reverse("timetable:student_timetable")), "Mathematics")
        self.assertRedirects(
            self.client.get(reverse("timetable:dashboard")), reverse("timetable:student_timetable"),
        )
        self.assertEqual(self.client.get(reverse("timetable:timetables")).status_code, 403)

    def test_edit_buttons_quote_their_identifiers(self):
        timetable = self._prepare()[0]
        self._call("timetable-generate", args=[timetable.pk])
        body = self.client.get(reverse("timetable:timetable-view", args=[timetable.pk])).content.decode()
        self.assertRegex(body, r"openEditEntry\(\s*(&#x27;|&quot;|['\"])")

    def test_parent_can_view_only_an_explicitly_linked_child_timetable(self):
        timetables = self._prepare()
        for timetable in timetables:
            self._call("timetable-generate", args=[timetable.pk])
            self._call("timetable-publish", args=[timetable.pk])
        self.client.force_login(self.parent)
        linked = self.client.get(
            reverse("timetable:parent_timetable", args=[self.student_a.pk])
        )
        unlinked = self.client.get(
            reverse("timetable:parent_timetable", args=[self.student_b.pk])
        )
        self.assertEqual(linked.status_code, 200)
        self.assertContains(linked, "Mathematics")
        self.assertEqual(unlinked.status_code, 403)

