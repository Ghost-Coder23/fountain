from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from academics.models import AcademicYear, ClassLevel, ClassSection, Student, Subject
from schools.models import Campus, School, SchoolUser
from . import views
from .models import AssessmentComponent, StudentResult, StudentResultComponent, Term
from core.module_access_middleware import permission_action_for_request
from core.permissions import has_school_permission


class ResultApprovalMethodTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="result-approval-method-user", password="test"
        )
        self.factory = RequestFactory()

    def test_bulk_result_approval_rejects_get_requests(self):
        request = self.factory.get("/results/approve-all/")
        request.user = self.user
        response = views.approve_all_results(request)
        self.assertEqual(response.status_code, 405)


class ResultEntryWorkflowTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Result Entry School", subdomain="result-entry-school",
            email="results@example.test", status="active",
        )
        self.campus = Campus.objects.get(school=self.school, code="MAIN")
        self.admin = User.objects.create_superuser(
            username="result-entry-admin", email="result-admin@example.test",
            password="test-password",
        )
        SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True,
        )
        self.academic_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2026",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.level = ClassLevel.objects.create(
            school=self.school, name="Grade 5", education_stage="primary",
        )
        self.class_section = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="A",
            academic_year=self.academic_year, campus=self.campus,
        )
        self.subject = Subject.objects.create(
            school=self.school, name="Mathematics", code="MATH",
        )
        self.term = Term.objects.create(
            academic_year=self.academic_year, term_number=1, name="Term 1",
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30),
        )
        self.student_user = User.objects.create_user(
            username="result-entry-student", email="learner@example.test",
            password="test-password", first_name="Tariro", last_name="Moyo",
        )
        self.student_membership = SchoolUser.objects.create(
            user=self.student_user, school=self.school, role="student", is_active=True,
        )
        self.student = Student.objects.create(
            user=self.student_user, school=self.school,
            school_user=self.student_membership, admission_number="RE-001",
            gender="F", address="Harare", current_class=self.class_section,
        )
        self.client.force_login(self.admin)

    def _workspace_patches(self):
        return (
            patch("results.views.get_default_school", return_value=self.school),
            patch(
                "results.views.get_accessible_campuses",
                return_value=Campus.objects.filter(pk=self.campus.pk),
            ),
        )

    def _entry_url(self):
        return reverse("results:result_entry")

    def _selection(self):
        return {
            "class": str(self.class_section.pk),
            "subject": str(self.subject.pk),
            "term": str(self.term.pk),
        }

    def test_result_entry_displays_students_without_existing_result_records(self):
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch:
            response = self.client.get(self._entry_url(), self._selection())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tariro Moyo")
        self.assertContains(response, f'name="ca_{self.student.pk}"')
        self.assertContains(response, "Not entered")
        self.assertFalse(StudentResult.objects.filter(
            student=self.student, subject=self.subject, term=self.term
        ).exists())

    def test_result_entry_creates_result_for_student_on_first_submission(self):
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch, patch(
            "configcenter.services.get_effective_setting",
            return_value=(True, "Test policy", False),
        ), patch("results.views.log_activity"):
            response = self.client.post(self._entry_url(), {
                **self._selection(),
                f"ca_{self.student.pk}": "80",
                f"exam_{self.student.pk}": "90",
                f"comment_{self.student.pk}": "Good progress",
            })

        self.assertEqual(response.status_code, 302)
        result = StudentResult.objects.get(
            student=self.student, subject=self.subject, term=self.term
        )
        self.assertEqual(result.class_section, self.class_section)
        self.assertEqual(result.continuous_assessment, 80)
        self.assertEqual(result.exam_score, 90)
        self.assertEqual(result.total_score, 87)
        self.assertEqual(result.status, "submitted")
        self.assertEqual(result.teacher_comment, "Good progress")

    def test_result_entry_rejects_scores_outside_the_valid_range_without_writing(self):
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch:
            response = self.client.post(self._entry_url(), {
                **self._selection(),
                f"ca_{self.student.pk}": "120",
                f"exam_{self.student.pk}": "80",
            })

        self.assertEqual(response.status_code, 302)
        self.assertFalse(StudentResult.objects.filter(
            student=self.student, subject=self.subject, term=self.term
        ).exists())

    def test_component_grading_saves_component_scores_and_weighted_total(self):
        self.school.grading_system = "multiple_components"
        self.school.save(update_fields=["grading_system"])
        coursework = AssessmentComponent.objects.create(
            school=self.school, subject=self.subject, name="Coursework",
            weight=40, order=1,
        )
        examination = AssessmentComponent.objects.create(
            school=self.school, subject=self.subject, name="Examination",
            weight=60, order=2,
        )
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch, patch(
            "configcenter.services.get_effective_setting",
            return_value=(True, "Test policy", False),
        ), patch("results.views.log_activity"):
            response = self.client.post(self._entry_url(), {
                **self._selection(),
                f"component_{self.student.pk}_{coursework.pk}": "90",
                f"component_{self.student.pk}_{examination.pk}": "70",
            })

        self.assertEqual(response.status_code, 302)
        result = StudentResult.objects.get(
            student=self.student, subject=self.subject, term=self.term
        )
        self.assertAlmostEqual(result.total_score, 78)
        self.assertEqual(
            StudentResultComponent.objects.get(
                student_result=result, component=coursework
            ).score,
            90,
        )
        self.assertEqual(
            StudentResultComponent.objects.get(
                student_result=result, component=examination
            ).score,
            70,
        )


    def test_ajax_result_entry_returns_saved_results_without_redirect(self):
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch, patch(
            "configcenter.services.get_effective_setting",
            return_value=(True, "Test policy", False),
        ), patch("results.views.log_activity"):
            response = self.client.post(
                self._entry_url(),
                {
                    **self._selection(),
                    f"ca_{self.student.pk}": "80",
                    f"exam_{self.student.pk}": "90",
                    f"comment_{self.student.pk}": "Good progress",
                },
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["submitted_count"], 1)
        self.assertEqual(payload["status"], "submitted")
        self.assertEqual(payload["results"][0]["student_id"], str(self.student.pk))
        self.assertEqual(payload["results"][0]["total"], 87.0)

    def test_ajax_result_entry_rejects_invalid_marks_without_writing(self):
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch:
            response = self.client.post(
                self._entry_url(),
                {
                    **self._selection(),
                    f"ca_{self.student.pk}": "120",
                    f"exam_{self.student.pk}": "80",
                },
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertFalse(payload["ok"])
        self.assertIn("0 to 100", payload["message"])
        self.assertFalse(StudentResult.objects.filter(
            student=self.student, subject=self.subject, term=self.term
        ).exists())


    def test_promotion_rejects_students_outside_the_selected_source_class(self):
        other_level = ClassLevel.objects.create(
            school=self.school, name="Grade 6", education_stage="primary",
        )
        other_class = ClassSection.objects.create(
            school=self.school, class_level=other_level, section_name="A",
            academic_year=self.academic_year, campus=self.campus,
        )
        self.student.current_class = other_class
        self.student.save(update_fields=["current_class", "updated_at"])
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch:
            response = self.client.post(reverse("results:student_proceed"), {
                "source_class": str(self.class_section.pk),
                "target_class": str(other_class.pk),
                "student_ids": [str(self.student.pk)],
                "action": "proceed",
            })
        self.assertEqual(response.status_code, 302)
        self.student.refresh_from_db()
        self.assertEqual(self.student.current_class, other_class)

    def test_equal_scores_share_class_position_and_next_rank_is_skipped(self):
        second_user = get_user_model().objects.create_user(
            username="result-entry-student-2", password="test-password",
            first_name="Tawanda", last_name="Ncube",
        )
        second_membership = SchoolUser.objects.create(
            user=second_user, school=self.school, role="student", is_active=True,
        )
        second_student = Student.objects.create(
            user=second_user, school=self.school, school_user=second_membership,
            admission_number="RE-002", gender="M", address="Harare",
            current_class=self.class_section,
        )
        third_user = get_user_model().objects.create_user(
            username="result-entry-student-3", password="test-password",
            first_name="Rudo", last_name="Dube",
        )
        third_membership = SchoolUser.objects.create(
            user=third_user, school=self.school, role="student", is_active=True,
        )
        third_student = Student.objects.create(
            user=third_user, school=self.school, school_user=third_membership,
            admission_number="RE-003", gender="F", address="Harare",
            current_class=self.class_section,
        )
        school_patch, campus_patch = self._workspace_patches()
        payload = {
            **self._selection(),
            f"ca_{self.student.pk}": "80", f"exam_{self.student.pk}": "90",
            f"ca_{second_student.pk}": "80", f"exam_{second_student.pk}": "90",
            f"ca_{third_student.pk}": "70", f"exam_{third_student.pk}": "80",
        }
        with school_patch, campus_patch, patch(
            "configcenter.services.get_effective_setting",
            return_value=(True, "Test policy", False),
        ), patch("results.views.log_activity"):
            response = self.client.post(self._entry_url(), payload)

        self.assertEqual(response.status_code, 302)
        results = {
            result.student_id: result.position
            for result in StudentResult.objects.filter(
                subject=self.subject, term=self.term
            )
        }
        self.assertEqual(results[self.student.pk], 1)
        self.assertEqual(results[second_student.pk], 1)
        self.assertEqual(results[third_student.pk], 3)

    def test_component_based_report_card_generates_a_pdf(self):
        from reports import views as report_views

        self.school.grading_system = "multiple_components"
        self.school.save(update_fields=["grading_system"])
        coursework = AssessmentComponent.objects.create(
            school=self.school, subject=self.subject, name="Coursework",
            weight=40, order=1,
        )
        examination = AssessmentComponent.objects.create(
            school=self.school, subject=self.subject, name="Final Examination",
            weight=60, order=2,
        )
        result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=self.term,
            class_section=self.class_section, total_score=82, grade="A",
            status="approved",
        )
        StudentResultComponent.objects.create(
            student_result=result, component=coursework, score=90,
        )
        StudentResultComponent.objects.create(
            student_result=result, component=examination, score=76.67,
        )
        request = RequestFactory().get(
            f"/reports/student/{self.student.pk}/{self.term.pk}/"
        )
        request.user = self.admin
        with patch("reports.views.get_default_school", return_value=self.school):
            response = report_views.generate_report_card(
                request, student_id=self.student.pk, term_id=self.term.pk,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_component_based_excel_export_includes_assessment_components(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from reports import export_views

        self.school.grading_system = "multiple_components"
        self.school.save(update_fields=["grading_system"])
        component = AssessmentComponent.objects.create(
            school=self.school, subject=self.subject, name="Coursework",
            weight=100, order=1,
        )
        result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=self.term,
            class_section=self.class_section, total_score=88, grade="A",
            status="approved",
        )
        StudentResultComponent.objects.create(
            student_result=result, component=component, score=88,
        )
        request = RequestFactory().get(
            f"/reports/student/{self.student.pk}/{self.term.pk}/excel/"
        )
        request.user = self.admin
        with patch("reports.export_views.get_default_school", return_value=self.school):
            response = export_views.export_student_results_excel(
                request, student_id=self.student.pk, term_id=self.term.pk,
            )

        workbook = load_workbook(BytesIO(response.content), read_only=True)
        sheet = workbook.active
        self.assertEqual(sheet["A6"].value, "Subject")
        self.assertEqual(sheet["B6"].value, "Assessment Components")
        self.assertIn("Coursework: 88 (100%)", sheet["B7"].value)

    def test_result_entry_template_submits_inline_and_preserves_workspace(self):
        school_patch, campus_patch = self._workspace_patches()
        with school_patch, campus_patch:
            response = self.client.get(self._entry_url(), self._selection())

        self.assertContains(response, 'id="result-entry-form"')
        self.assertContains(response, 'id="results-feedback"')
        self.assertContains(response, "X-Requested-With")
        self.assertContains(response, "result-entry-form")


class ResultApprovalAccessTests(TestCase):
    def setUp(self):
        ResultEntryWorkflowTests.setUp(self)

    def test_pending_approval_post_is_classified_as_approve_permission(self):
        request = RequestFactory().post("/results/pending-approvals/")
        request.resolver_match = type("Match", (), {
            "url_name": "pending_approvals",
            "app_names": ["results"],
            "kwargs": {},
        })()
        teacher = get_user_model().objects.create_user(
            username="result-approval-teacher", password="test-password",
        )
        SchoolUser.objects.create(
            user=teacher, school=self.school, role="teacher", is_active=True,
        )

        self.assertEqual(permission_action_for_request(request), "approve")
        self.assertTrue(has_school_permission(teacher, "examinations", "edit", self.school))
        self.assertFalse(has_school_permission(teacher, "examinations", "approve", self.school))

    def test_pending_approval_queue_is_limited_to_accessible_campus(self):
        north_campus = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH",
        )
        north_year = AcademicYear.objects.create(
            school=self.school, campus=north_campus, name="2026 North",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        north_class = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="A",
            academic_year=north_year, campus=north_campus,
        )
        north_user = get_user_model().objects.create_user(
            username="north-campus-student", password="test-password",
        )
        north_membership = SchoolUser.objects.create(
            user=north_user, school=self.school, role="student", is_active=True,
        )
        north_student = Student.objects.create(
            user=north_user, school=self.school, school_user=north_membership,
            admission_number="NORTH-RESULT-001", gender="M", address="Harare",
            current_class=north_class,
        )
        main_result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=self.term,
            class_section=self.class_section, status="submitted",
        )
        north_term = Term.objects.create(
            academic_year=north_year, term_number=1, name="North Term 1",
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30),
        )
        north_result = StudentResult.objects.create(
            student=north_student, subject=self.subject, term=north_term,
            class_section=north_class, status="submitted",
        )
        request = RequestFactory().get("/results/pending-approvals/")
        request.user = self.admin
        view = views.PendingApprovalsView()
        view.request = request
        with patch("results.views.get_default_school", return_value=self.school), patch(
            "results.views.get_accessible_campuses",
            return_value=Campus.objects.filter(pk=self.campus.pk),
        ):
            visible_ids = set(view.get_queryset().values_list("pk", flat=True))

        self.assertIn(main_result.pk, visible_ids)
        self.assertNotIn(north_result.pk, visible_ids)

    def test_teacher_cannot_post_result_approval_even_with_result_edit_permission(self):
        teacher = get_user_model().objects.create_user(
            username="result-approval-blocked-teacher", password="test-password",
        )
        SchoolUser.objects.create(
            user=teacher, school=self.school, role="teacher", is_active=True,
        )
        result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=self.term,
            class_section=self.class_section, status="submitted",
        )
        self.client.force_login(teacher)
        with patch("core.module_access_middleware.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.user_can_access_module", return_value=True,
        ):
            response = self.client.post(
                reverse("results:pending_approvals"),
                {"action": "approve", "result_ids": [str(result.pk)]},
            )

        self.assertEqual(response.status_code, 403)
        result.refresh_from_db()
        self.assertEqual(result.status, "submitted")


    def test_ajax_selected_result_approval_returns_ids_without_redirect(self):
        result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=self.term,
            class_section=self.class_section, status="submitted",
        )
        with patch("core.module_access_middleware.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.user_can_access_module", return_value=True,
        ), patch("results.views.get_default_school", return_value=self.school), patch(
            "results.views.get_accessible_campuses",
            return_value=Campus.objects.filter(pk=self.campus.pk),
        ), patch("results.views.log_activity"):
            response = self.client.post(
                reverse("results:pending_approvals"),
                {"action": "approve", "result_ids": [str(result.pk)]},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["result_ids"], [str(result.pk)])
        result.refresh_from_db()
        self.assertEqual(result.status, "approved")

    def test_ajax_approve_all_returns_updated_result_ids_without_redirect(self):
        result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=self.term,
            class_section=self.class_section, status="submitted",
        )
        with patch("core.module_access_middleware.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.user_can_access_module", return_value=True,
        ), patch("results.views.get_default_school", return_value=self.school), patch(
            "results.views.get_accessible_campuses",
            return_value=Campus.objects.filter(pk=self.campus.pk),
        ), patch("results.views.log_activity"):
            response = self.client.post(
                reverse("results:approve_all"), {},
                HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(response.json()["result_ids"], [str(result.pk)])
        result.refresh_from_db()
        self.assertEqual(result.status, "approved")

    def test_student_cannot_open_staff_result_entry_or_approval_screens(self):
        self.client.force_login(self.student_user)
        with patch("core.utils.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.get_default_school", return_value=self.school,
        ), patch(
            "core.module_access_middleware.user_can_access_module", return_value=True,
        ):
            entry_response = self.client.get(
                reverse("results:result_entry"), {
                    "class": str(self.class_section.pk),
                    "subject": str(self.subject.pk),
                    "term": str(self.term.pk),
                }
            )
            approval_response = self.client.get(
                reverse("results:pending_approvals")
            )

        self.assertEqual(entry_response.status_code, 403)
        self.assertEqual(approval_response.status_code, 403)

    def test_student_can_only_open_their_own_results_page(self):
        other_user = get_user_model().objects.create_user(
            username="other-results-student", password="test-password",
        )
        other_membership = SchoolUser.objects.create(
            user=other_user, school=self.school, role="student", is_active=True,
        )
        other_student = Student.objects.create(
            user=other_user, school=self.school, school_user=other_membership,
            admission_number="RE-002", gender="M", address="Harare",
            current_class=self.class_section,
        )
        self.client.force_login(self.student_user)
        with patch("results.views.get_default_school", return_value=self.school), patch(
            "core.module_access_middleware.get_default_school", return_value=self.school,
        ), patch(
            "core.module_access_middleware.user_can_access_module", return_value=True,
        ):
            own_response = self.client.get(
                reverse("results:student_results", args=[self.student.pk])
            )
            other_response = self.client.get(
                reverse("results:student_results", args=[other_student.pk])
            )

        self.assertEqual(own_response.status_code, 200)
        self.assertEqual(other_response.status_code, 404)
