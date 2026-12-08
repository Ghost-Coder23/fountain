from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from academics.models import (
    AcademicYear, ClassLevel, ClassSection, ClassSubjectOffering,
    Student, StudentAcademicHistory, Subject, SubjectCombination,
)
from academics.management_views import StudentPromotionForm
from results.models import AssessmentComponent, GradeScale, StudentResult, Term
from schools.models import Campus, School, SchoolUser


class AcademicManagementTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Academic Test School", subdomain="academic-test",
            email="academic@example.test", status="active",
        )
        self.campus = Campus.objects.get(school=self.school, code="MAIN")
        self.admin = User.objects.create_superuser(username="academic-admin", email="admin@academic.test", password="test")
        self.membership = SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True,
        )
        self.primary = ClassLevel.objects.create(
            school=self.school, name="Grade 7", order=7, education_stage="primary",
        )
        self.secondary = ClassLevel.objects.create(
            school=self.school, name="Form 1", order=8, education_stage="secondary",
        )
        self.old_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2025",
            start_date=date(2025, 1, 1), end_date=date(2025, 12, 31),
        )
        self.new_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2026",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
            is_current=True,
        )
        self.old_class = ClassSection.objects.create(
            school=self.school, campus=self.campus, class_level=self.primary,
            section_name="A", academic_year=self.old_year,
        )
        self.new_class = ClassSection.objects.create(
            school=self.school, campus=self.campus, class_level=self.secondary,
            section_name="A", academic_year=self.new_year,
        )
        self.student_user = User.objects.create_user(
            username="academic-student", password="test",
            first_name="Test", last_name="Learner",
        )
        self.student_membership = SchoolUser.objects.create(
            user=self.student_user, school=self.school, role="student",
        )
        self.student = Student.objects.create(
            user=self.student_user, school=self.school,
            school_user=self.student_membership, admission_number="ACAD001",
            gender="M", address="", current_class=self.old_class,
        )
        self.subject = Subject.objects.create(
            school=self.school, name="Mathematics", code="MATH",
        )

    def test_class_level_supports_primary_and_secondary(self):
        self.assertEqual(self.primary.get_education_stage_display(), "Primary")
        self.assertEqual(self.secondary.get_education_stage_display(), "Secondary")

    def test_class_subject_offering_requires_matching_school_year_and_class(self):
        offering = ClassSubjectOffering(
            school=self.school, class_section=self.old_class,
            subject=self.subject, academic_year=self.old_year,
        )
        offering.full_clean()
        offering.save()
        self.assertEqual(ClassSubjectOffering.objects.filter(school=self.school).count(), 1)

    def test_progression_form_accepts_later_year_same_campus(self):
        form = StudentPromotionForm(
            school=self.school,
            campuses=Campus.objects.filter(pk=self.campus.pk),
            data={
                "source_class": str(self.old_class.pk),
                "destination_class": str(self.new_class.pk),
                "students": [str(self.student.pk)],
                "outcome": "promoted",
                "effective_date": "2025-12-31",
                "notes": "",
            },
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_history_rejects_class_from_another_academic_year(self):
        history = StudentAcademicHistory(
            school=self.school, student=self.student,
            academic_year=self.new_year, class_section=self.old_class,
            outcome="promoted",
        )
        with self.assertRaises(ValidationError):
            history.full_clean()

    def test_academic_management_pages_render_for_school_admin(self):
        self.client.force_login(self.admin)
        for route in [
            "academics:management_dashboard",
            "academics:class_subject_offerings",
            "academics:subject_combinations",
            "academics:academic_calendar",
            "academics:student_progression",
        ]:
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200, route)

    def test_progression_page_loads_students_after_source_class_selection(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("academics:student_progression"),
            {"source_class": str(self.old_class.pk)},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Test Learner")

    def test_primary_and_secondary_can_have_separate_current_years(self):
        primary_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2026 Primary",
            education_stage="primary",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
            is_current=True,
        )
        secondary_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2026 Secondary",
            education_stage="secondary",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
            is_current=True,
        )
        self.assertTrue(primary_year.is_current)
        self.assertTrue(secondary_year.is_current)
        self.assertEqual(
            AcademicYear.objects.filter(campus=self.campus, is_current=True).count(),
            3,
        )

    def test_class_cannot_use_academic_year_from_another_stage(self):
        secondary_year = AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="2027 Secondary",
            education_stage="secondary",
            start_date=date(2027, 1, 1), end_date=date(2027, 12, 31),
        )
        with self.assertRaises(ValidationError):
            ClassSection.objects.create(
                school=self.school, campus=self.campus,
                class_level=self.primary, section_name="B",
                academic_year=secondary_year,
            )

    def test_grading_scales_can_be_configured_per_stage(self):
        primary_scale = GradeScale.objects.create(
            school=self.school, education_stage="primary",
            grade="A", min_score=80, max_score=100, description="Excellent",
        )
        secondary_scale = GradeScale.objects.create(
            school=self.school, education_stage="secondary",
            grade="1", min_score=80, max_score=100, description="Distinction",
        )
        self.assertEqual(primary_scale.education_stage, "primary")
        self.assertEqual(secondary_scale.education_stage, "secondary")
    def test_grading_ranges_are_independent_between_primary_and_secondary(self):
        GradeScale.objects.create(
            school=self.school, education_stage="primary",
            grade="A", min_score=80, max_score=100, description="Excellent",
        )
        secondary = GradeScale.objects.create(
            school=self.school, education_stage="secondary",
            grade="A", min_score=80, max_score=100, description="Distinction",
        )
        self.assertEqual(secondary.education_stage, "secondary")

    def test_grading_ranges_cannot_overlap_within_one_stage(self):
        GradeScale.objects.create(
            school=self.school, education_stage="primary",
            grade="A", min_score=80, max_score=100, description="Excellent",
        )
        overlapping = GradeScale(
            school=self.school, education_stage="primary",
            grade="B", min_score=70, max_score=85, description="Good",
        )
        with self.assertRaises(ValidationError):
            overlapping.full_clean()

    def test_grading_scale_rejects_scores_outside_zero_to_one_hundred(self):
        invalid = GradeScale(
            school=self.school, education_stage="primary",
            grade="X", min_score=101, max_score=110, description="Invalid",
        )
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_progression_form_rejects_students_already_processed_for_source_year(self):
        StudentAcademicHistory.objects.create(
            school=self.school, student=self.student,
            academic_year=self.old_year, class_section=self.old_class,
            outcome="promoted",
        )
        form = StudentPromotionForm(
            school=self.school,
            campuses=Campus.objects.filter(pk=self.campus.pk),
            data={
                "source_class": str(self.old_class.pk),
                "destination_class": str(self.new_class.pk),
                "students": [str(self.student.pk)],
                "outcome": "promoted",
                "effective_date": "2025-12-31",
                "notes": "",
            },
        )
        self.assertFalse(form.is_valid())
        self.assertIn("already have a progression record", str(form.errors))
    def test_academic_year_rejects_overlapping_dates_for_same_stage(self):
        AcademicYear.objects.create(
            school=self.school, campus=self.campus, name="Primary 2026",
            education_stage="primary",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        overlapping = AcademicYear(
            school=self.school, campus=self.campus, name="Primary 2026/27",
            education_stage="primary",
            start_date=date(2026, 9, 1), end_date=date(2027, 8, 31),
        )
        with self.assertRaises(ValidationError):
            overlapping.full_clean()


    def test_component_scheme_requires_weights_to_total_one_hundred(self):
        self.school.grading_system = "multiple_components"
        self.school.save()
        AssessmentComponent.objects.create(
            school=self.school, name="Coursework", weight=30, order=1,
        )
        AssessmentComponent.objects.create(
            school=self.school, name="Final examination", weight=60, order=2,
        )
        term = Term.objects.create(
            academic_year=self.old_year, term_number=1, name="Term 1",
            start_date=date(2025, 1, 1), end_date=date(2025, 4, 30),
        )
        result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=term,
            class_section=self.old_class,
        )
        with self.assertRaisesMessage(ValidationError, "must total 100%"):
            result.calculate_total()

    def test_subject_assessment_component_cannot_belong_to_another_school(self):
        other_school = School.objects.create(
            name="Other Assessment School", subdomain="other-assessment",
            email="other@example.test", status="active",
        )
        other_subject = Subject.objects.create(
            school=other_school, name="Physics", code="PHY",
        )
        component = AssessmentComponent(
            school=self.school, subject=other_subject,
            name="Practical", weight=100,
        )
        with self.assertRaises(ValidationError):
            component.full_clean()

    def test_custom_ca_exam_weights_must_total_one_hundred(self):
        self.school.grading_system = "custom_weights"
        self.school.ca_weight = 40
        self.school.exam_weight = 40
        self.school.save()
        term = Term.objects.create(
            academic_year=self.old_year, term_number=1, name="Term 1",
            start_date=date(2025, 1, 1), end_date=date(2025, 4, 30),
        )
        result = StudentResult.objects.create(
            student=self.student, subject=self.subject, term=term,
            class_section=self.old_class, continuous_assessment=80, exam_score=90,
        )
        with self.assertRaisesMessage(ValidationError, "must total 100%"):
            result.calculate_total()
