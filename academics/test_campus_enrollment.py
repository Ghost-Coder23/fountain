from django.utils import timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from schools.models import Campus, School, SchoolUser
from academics.models import (Student, StudentCampusEnrollment, AcademicYear, ClassLevel, ClassSection, ParentStudentLink)
from fees.models import FeeInvoice, FeePayment, StudentCredit
from academics.campus_services import ensure_student_campus_enrollment, transfer_student
from schools.campus_services import get_accessible_campuses


class StudentCampusEnrollmentTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Enrollment Test School", subdomain="enrol-test",
            email="enrol@example.test", status="active",
        )
        self.other_school = School.objects.create(
            name="Other Enrollment School", subdomain="other-enrol-test",
            email="other-enrol@example.test", status="active",
        )
        self.main = Campus.objects.get(school=self.school, code="MAIN")
        self.north = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH"
        )
        self.other_campus = Campus.objects.get(school=self.other_school, code="MAIN")
        User = get_user_model()
        self.user = User.objects.create_user(username="enrol-student", password="test")
        self.membership = SchoolUser.objects.create(
            user=self.user, school=self.school, role="student"
        )
        self.student = Student.objects.create(
            user=self.user, school=self.school, school_user=self.membership,
            admission_number="ENR001", gender="M", address="",
        )


    def test_student_without_legacy_enrollment_falls_back_to_current_class_campus(self):
        academic_year = AcademicYear.objects.create(
            school=self.school, campus=self.main, name="2026 Main",
            education_stage="primary",
            start_date=timezone.datetime(2026, 1, 1).date(),
            end_date=timezone.datetime(2026, 12, 31).date(),
        )
        level = ClassLevel.objects.create(
            school=self.school, name="Grade 2", education_stage="primary",
        )
        section = ClassSection.objects.create(
            school=self.school, campus=self.main, class_level=level,
            academic_year=academic_year, section_name="A",
        )
        self.student.current_class = section
        self.student.save(update_fields=["current_class", "updated_at"])

        self.assertEqual(
            list(get_accessible_campuses(self.user, self.school)),
            [self.main],
        )

    def test_parent_without_child_enrollment_gets_child_current_class_campus(self):
        academic_year = AcademicYear.objects.create(
            school=self.school, campus=self.north, name="2026 North",
            education_stage="primary",
            start_date=timezone.datetime(2026, 1, 1).date(),
            end_date=timezone.datetime(2026, 12, 31).date(),
        )
        level = ClassLevel.objects.create(
            school=self.school, name="Grade 2", education_stage="primary",
        )
        section = ClassSection.objects.create(
            school=self.school, campus=self.north, class_level=level,
            academic_year=academic_year, section_name="A",
        )
        self.student.current_class = section
        self.student.save(update_fields=["current_class", "updated_at"])
        parent_user = get_user_model().objects.create_user(
            username="enrol-parent", password="test",
        )
        parent_membership = SchoolUser.objects.create(
            user=parent_user, school=self.school, role="parent",
        )
        ParentStudentLink.objects.create(
            school=self.school, parent=parent_membership, student=self.student,
        )

        self.assertEqual(
            list(get_accessible_campuses(parent_user, self.school)),
            [self.north],
        )

    def test_first_enrollment_uses_default_campus(self):
        enrollment = ensure_student_campus_enrollment(student=self.student)
        self.assertEqual(enrollment.campus, self.main)
        self.assertTrue(enrollment.is_current)
        self.assertEqual(
            StudentCampusEnrollment.objects.filter(student=self.student, is_current=True).count(),
            1,
        )

    def test_transfer_preserves_history_and_changes_current_campus(self):
        first = ensure_student_campus_enrollment(student=self.student)
        second = transfer_student(
            student=self.student,
            destination_campus=self.north,
            transfer_date=timezone.localdate(),
            reason="Family relocation",
            actor=self.user,
        )
        first.refresh_from_db()
        self.assertFalse(first.is_current)
        self.assertEqual(first.end_date, timezone.localdate())
        self.assertEqual(first.transfer_reason, "Family relocation")
        self.assertEqual(second.campus, self.north)
        self.assertTrue(second.is_current)
        self.assertEqual(
            StudentCampusEnrollment.objects.filter(student=self.student).count(), 2
        )
        self.assertEqual(
            StudentCampusEnrollment.objects.filter(student=self.student, is_current=True).count(),
            1,
        )

    def test_cross_school_transfer_is_rejected(self):
        ensure_student_campus_enrollment(student=self.student)
        with self.assertRaises(ValidationError):
            transfer_student(
                student=self.student, destination_campus=self.other_campus,
                transfer_date=timezone.localdate(),
            )
        self.assertEqual(
            StudentCampusEnrollment.objects.filter(student=self.student, is_current=True).count(),
            1,
        )

    def test_same_campus_transfer_does_not_duplicate_history(self):
        ensure_student_campus_enrollment(student=self.student)
        transfer_student(student=self.student, destination_campus=self.main)
        self.assertEqual(
            StudentCampusEnrollment.objects.filter(student=self.student).count(), 1
        )

    def test_transfer_preserves_outstanding_fee_invoices_and_balances(self):
        invoice = FeeInvoice.objects.create(
            school=self.school,
            student=self.student,
            invoice_number="TRANSFER-OWING-001",
            amount=Decimal("250.00"),
            amount_paid=Decimal("75.00"),
            balance=Decimal("175.00"),
            currency="USD",
        )
        ensure_student_campus_enrollment(student=self.student)

        transfer_student(
            student=self.student,
            destination_campus=self.north,
            transfer_date=timezone.localdate(),
            reason="Family relocation",
            actor=self.user,
        )

        invoice.refresh_from_db()
        self.assertEqual(invoice.student_id, self.student.pk)
        self.assertEqual(str(invoice.balance), "175.00")
        self.assertEqual(str(invoice.amount_paid), "75.00")
        self.assertFalse(invoice.is_void)

    def test_reversing_overpayment_is_blocked_after_credit_was_used(self):
        original = FeeInvoice.objects.create(
            school=self.school, student=self.student,
            invoice_number="CREDIT-SOURCE-001", amount=Decimal("100.00"),
            currency="USD",
        )
        FeePayment.objects.create(
            invoice=original, amount=Decimal("250.00"),
            currency="USD", status="confirmed",
        )
        credit = StudentCredit.objects.get(school=self.school, student=self.student)
        self.assertEqual(credit.balance, Decimal("150.00"))

        next_invoice = FeeInvoice.objects.create(
            school=self.school, student=self.student,
            invoice_number="CREDIT-USE-001", amount=Decimal("100.00"),
            currency="USD",
        )
        next_invoice.apply_student_credit()
        credit.refresh_from_db()
        self.assertEqual(credit.balance, Decimal("50.00"))

        payment = original.payments.get()
        payment.status = "reversed"
        with self.assertRaises(ValidationError):
            payment.save()

        payment.refresh_from_db()
        credit.refresh_from_db()
        self.assertEqual(payment.status, "confirmed")
        self.assertEqual(credit.balance, Decimal("50.00"))

    def test_deleting_overpayment_is_blocked_after_credit_was_used(self):
        original = FeeInvoice.objects.create(
            school=self.school, student=self.student,
            invoice_number="CREDIT-DELETE-001", amount=Decimal("100.00"),
            currency="USD",
        )
        FeePayment.objects.create(
            invoice=original, amount=Decimal("250.00"),
            currency="USD", status="confirmed",
        )
        next_invoice = FeeInvoice.objects.create(
            school=self.school, student=self.student,
            invoice_number="CREDIT-DELETE-USE-001", amount=Decimal("100.00"),
            currency="USD",
        )
        next_invoice.apply_student_credit()

        payment = original.payments.get()
        with self.assertRaises(ValidationError):
            payment.delete()

        self.assertTrue(FeePayment.objects.filter(pk=payment.pk).exists())
        credit = StudentCredit.objects.get(school=self.school, student=self.student)
        self.assertEqual(credit.balance, Decimal("50.00"))
