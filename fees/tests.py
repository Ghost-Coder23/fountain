import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from academics.models import AcademicYear, ClassLevel, ClassSection, Student
from results.models import Term
from schools.models import Campus, School, SchoolUser
from . import views
from .models import FeeInvoice, FeePayment, FeeStructure, StudentCredit
from .periods import get_selected_billing_period


class FeeMutationPermissionTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Fee Permission School", subdomain="fee-permission",
            email="fee-permission@example.test", status="active",
        )
        self.user = get_user_model().objects.create_user(
            username="fee-permission-student", password="test-password"
        )
        SchoolUser.objects.create(
            user=self.user, school=self.school, role="student", is_active=True,
        )

    def _request(self, method, path, data=None):
        from django.test import RequestFactory
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.middleware import SessionMiddleware
        factory = RequestFactory()
        request = getattr(factory, method.lower())(path, data or {})
        request.user = self.user
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        return request

    def test_student_cannot_open_invoice_creation(self):
        from unittest.mock import patch
        request = self._request("get", "/fees/invoices/create/")
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.create_invoice(request)
        self.assertEqual(response.status_code, 302)

    def test_student_cannot_post_a_fee_payment(self):
        from unittest.mock import patch
        request = self._request("post", "/fees/invoices/1/pay/")
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.record_payment(request, invoice_pk=1)
        self.assertEqual(response.status_code, 302)

    def test_student_cannot_edit_a_fee_payment(self):
        from unittest.mock import patch
        request = self._request("get", "/fees/payments/1/edit/")
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.edit_payment(request, payment_pk=1)
        self.assertEqual(response.status_code, 302)

    def test_student_cannot_generate_bulk_invoices(self):
        from unittest.mock import patch
        request = self._request("post", "/fees/invoices/bulk/", {"fee_structure": "1"})
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.bulk_invoice(request)
        self.assertEqual(response.status_code, 302)



class FeePaymentMethodTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="fee-payment-method-user", password="test"
        )
        self.factory = RequestFactory()

    def test_record_payment_rejects_get_requests(self):
        request = self.factory.get("/fees/invoice/00000000/payment/")
        request.user = self.user
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.middleware import SessionMiddleware
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        response = views.record_payment(request, invoice_pk="00000000")
        self.assertEqual(response.status_code, 405)

    def test_fee_structure_delete_rejects_get_requests(self):
        request = self.factory.get("/fees/structures/00000000/delete/")
        request.user = self.user
        response = views.fee_structure_delete(request, pk="00000000")
        self.assertEqual(response.status_code, 405)


class CampusBulkBillingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.school = School.objects.create(
            name="Bulk Billing School", subdomain="bulk-billing-school",
            email="billing@example.test", status="active",
        )
        self.main_campus = Campus.objects.get(school=self.school, code="MAIN")
        self.north_campus = Campus.objects.create(
            school=self.school, name="North Campus", code="NORTH",
        )
        self.admin = User.objects.create_superuser(
            username="bulk-billing-admin", email="billing-admin@example.test",
            password="test-password",
        )
        SchoolUser.objects.create(
            user=self.admin, school=self.school, role="admin", is_active=True,
        )
        self.main_year = AcademicYear.objects.create(
            school=self.school, campus=self.main_campus, name="2026 Main",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.north_year = AcademicYear.objects.create(
            school=self.school, campus=self.north_campus, name="2026 North",
            education_stage="primary", start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
        self.level = ClassLevel.objects.create(
            school=self.school, name="Grade 1", education_stage="primary",
        )
        self.main_class = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="A",
            academic_year=self.main_year, campus=self.main_campus,
        )
        self.north_class = ClassSection.objects.create(
            school=self.school, class_level=self.level, section_name="A",
            academic_year=self.north_year, campus=self.north_campus,
        )
        self.main_term = Term.objects.create(
            academic_year=self.main_year, term_number=1, name="Term 1",
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30),
        )
        self.north_term = Term.objects.create(
            academic_year=self.north_year, term_number=1, name="Term 1",
            start_date=date(2026, 1, 1), end_date=date(2026, 4, 30),
        )
        self.main_student = self._create_student(
            User, "main-campus-student", "MAIN-001", self.main_class
        )
        self.north_student = self._create_student(
            User, "north-campus-student", "NORTH-001", self.north_class
        )
        self.structure = FeeStructure.objects.create(
            school=self.school, name="Grade 1 Tuition", class_level=self.level,
            academic_year=self.main_year, billing_cycle="termly",
            term=self.main_term, amount=Decimal("100.00"), currency="USD",
        )
        self.client.force_login(self.admin)

    def _create_student(self, User, username, admission_number, class_section):
        user = User.objects.create_user(
            username=username, email=f"{username}@example.test",
            password="test-password", first_name=username, last_name="Learner",
        )
        membership = SchoolUser.objects.create(
            user=user, school=self.school, role="student", is_active=True,
        )
        return Student.objects.create(
            user=user, school=self.school, school_user=membership,
            admission_number=admission_number, gender="F", address="Harare",
            current_class=class_section,
        )

    def _run_bulk_billing(self, class_id=""):
        period = {
            "scope": "term", "month": None, "year": None,
            "term": self.main_term, "academic_year": self.main_year,
            "key": "term-1", "label": "Term 1",
        }
        with patch("fees.views.get_default_school", return_value=self.school), patch(
            "fees.views.get_selected_billing_period", return_value=period
        ), patch(
            "fees.views.get_accessible_campuses",
            return_value=Campus.objects.filter(school=self.school),
        ):
            return self.client.post(reverse("fees:bulk_invoice"), {
                "fee_structure": str(self.structure.pk),
                "class_section": str(class_id),
            })


    def test_billing_period_uses_the_selected_campus_calendar(self):
        self.main_year.is_current = True
        self.main_year.save(update_fields=["is_current", "updated_at"])
        self.north_year.is_current = True
        self.north_year.save(update_fields=["is_current", "updated_at"])
        self.main_term.is_current = True
        self.main_term.save(update_fields=["is_current", "updated_at"])
        self.north_term.is_current = True
        self.north_term.save(update_fields=["is_current", "updated_at"])

        request = RequestFactory().get("/fees/invoices/", {"period": "term"})
        period = get_selected_billing_period(
            request, self.school, campus=self.north_campus
        )

        self.assertEqual(period["academic_year"], self.north_year)
        self.assertEqual(period["term"], self.north_term)

    def test_whole_campus_bulk_billing_does_not_invoice_other_campuses(self):
        response = self._run_bulk_billing()

        self.assertEqual(response.status_code, 302)
        self.assertTrue(FeeInvoice.objects.filter(
            school=self.school, student=self.main_student,
            fee_structure=self.structure, is_void=False,
        ).exists())
        self.assertFalse(FeeInvoice.objects.filter(
            school=self.school, student=self.north_student,
            fee_structure=self.structure, is_void=False,
        ).exists())


    def test_campus_bulk_billing_includes_enrolled_students_without_a_class(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="unassigned-campus-student", password="test-password",
        )
        membership = SchoolUser.objects.create(
            user=user, school=self.school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=user, school=self.school, school_user=membership,
            admission_number="MAIN-UNASSIGNED", gender="F", address="Harare",
        )
        from academics.campus_services import ensure_student_campus_enrollment
        ensure_student_campus_enrollment(student=student, campus=self.main_campus)
        self.structure.class_level = None
        self.structure.save(update_fields=["class_level"])

        response = self._run_bulk_billing()

        self.assertEqual(response.status_code, 302)
        self.assertTrue(FeeInvoice.objects.filter(
            school=self.school, student=student,
            fee_structure=self.structure, is_void=False,
        ).exists())

    def test_bulk_billing_rejects_class_from_another_campus(self):
        response = self._run_bulk_billing(self.north_class.pk)

        self.assertEqual(response.status_code, 302)
        self.assertFalse(FeeInvoice.objects.filter(
            school=self.school, fee_structure=self.structure,
        ).exists())



class FeeDashboardStudentCreditScopeTests(TestCase):
    def test_student_sees_only_their_own_credit_total(self):
        school = School.objects.create(
            name="Credit Scope School", subdomain="credit-scope-school",
            email="credit-scope@example.test", status="active",
        )
        student_user = get_user_model().objects.create_user(
            username="credit-scope-student", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=school, school_user=student_membership,
            admission_number="CREDIT-001", gender="F", address="Harare",
        )
        other_user = get_user_model().objects.create_user(
            username="credit-scope-other", password="test-password",
        )
        other_membership = SchoolUser.objects.create(
            user=other_user, school=school, role="student", is_active=True,
        )
        other_student = Student.objects.create(
            user=other_user, school=school, school_user=other_membership,
            admission_number="CREDIT-002", gender="M", address="Harare",
        )
        StudentCredit.objects.create(school=school, student=student, balance="12.50")
        StudentCredit.objects.create(school=school, student=other_student, balance="900.00")

        self.client.force_login(student_user)
        with patch("fees.views.get_default_school", return_value=school), patch(
            "core.module_access_middleware.get_default_school", return_value=school,
        ), patch(
            "core.module_access_middleware.user_can_access_module", return_value=True,
        ):
            response = self.client.get(reverse("fees:home"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_credit"], Decimal("12.50"))



class ConfirmedPaymentEditGuardTests(TestCase):
    def test_interactive_edit_cannot_change_confirmed_payment_amount(self):
        from django.contrib.auth import get_user_model
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.backends.db import SessionStore
        from django.test import RequestFactory
        from copy import copy
        from unittest.mock import Mock
        from academics.models import Student
        from fees.models import FeeInvoice, FeePayment
        from fees import views
        from schools.models import School, SchoolRole, SchoolUser

        school = School.objects.create(
            name="Confirmed Payment Guard School",
            subdomain="confirmed-payment-guard",
            email="confirmed-payment-guard@example.test",
            status="active",
        )
        user = get_user_model().objects.create_user(
            username="confirmed-payment-guard-user", password="test-password",
        )
        role = SchoolRole.objects.create(
            school=school, name="Fee editor without approval",
            permissions={"fees": {"access": True, "edit": True, "approve": False}},
        )
        membership = SchoolUser.objects.create(
            user=user, school=school, role="secretary", custom_role=role, is_active=True,
        )
        student_user = get_user_model().objects.create_user(
            username="confirmed-payment-guard-student", password="test-password",
        )
        student_membership = SchoolUser.objects.create(
            user=student_user, school=school, role="student", is_active=True,
        )
        student = Student.objects.create(
            user=student_user, school=school, school_user=student_membership,
            admission_number="CPG-001", gender="F", address="Harare",
        )
        invoice = FeeInvoice.objects.create(
            school=school, student=student, invoice_number="CPG-INV-001",
            amount=Decimal("100.00"), currency="USD",
        )
        payment = FeePayment.objects.create(
            invoice=invoice, amount=Decimal("25.00"), currency="USD",
            method="cash", status="confirmed",
        )
        candidate = copy(payment)
        candidate.amount = Decimal("75.00")
        form = Mock()
        form.is_valid.return_value = True
        form.save.return_value = candidate
        request = RequestFactory().post(f"/fees/payments/{payment.pk}/edit/", {})
        request.user = user
        request.session = SessionStore()
        request._messages = FallbackStorage(request)

        with patch("fees.views.get_default_school", return_value=school), patch(
            "fees.views._accessible_payments",
            return_value=FeePayment.objects.filter(invoice__school=school),
        ), patch("fees.views.FeePaymentForm", return_value=form):
            response = views.edit_payment(request, payment.pk)

        payment.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(payment.amount, Decimal("25.00"))


class FeePaymentReversalAndInvoiceVoidTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name="Payment Reversal School", subdomain="payment-reversal-school",
            email="payment-reversal@example.test", status="active",
        )
        User = get_user_model()
        self.admin_user = User.objects.create_user(
            username="payment-reversal-admin", password="test-password",
        )
        self.admin_membership = SchoolUser.objects.create(
            user=self.admin_user, school=self.school, role="admin", is_active=True,
        )
        self.student_user = User.objects.create_user(
            username="payment-reversal-student", password="test-password",
        )
        self.student_membership = SchoolUser.objects.create(
            user=self.student_user, school=self.school, role="student", is_active=True,
        )
        self.student = Student.objects.create(
            user=self.student_user, school=self.school, school_user=self.student_membership,
            admission_number="REV-001", gender="F", address="Harare",
        )
        self.invoice = FeeInvoice.objects.create(
            school=self.school, student=self.student, invoice_number="REV-INV-001",
            amount=Decimal("100.00"), currency="USD",
        )

    def _request(self, user, data):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.middleware import SessionMiddleware
        request = RequestFactory().post(
            f"/fees/payments/{getattr(self, 'payment', None).pk if getattr(self, 'payment', None) else 1}/reverse/",
            data,
        )
        request.user = user
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        return request

    def test_reversal_retains_payment_and_restores_invoice_and_credit_balances(self):
        self.payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("120.00"), currency="USD",
            method="cash", status="confirmed",
        )
        credit = StudentCredit.objects.get(school=self.school, student=self.student)
        self.assertEqual(credit.balance, Decimal("20.00"))
        request = self._request(self.admin_user, {"reason": "Duplicate payment entry"})
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.reverse_payment(request, payment_pk=self.payment.pk)

        self.payment.refresh_from_db()
        self.invoice.refresh_from_db()
        credit.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.payment.status, "reversed")
        self.assertEqual(self.payment.reversed_by, self.admin_membership)
        self.assertEqual(self.payment.reversal_reason, "Duplicate payment entry")
        self.assertIsNotNone(self.payment.reversed_at)
        self.assertEqual(self.invoice.amount_paid, Decimal("0.00"))
        self.assertEqual(self.invoice.balance, Decimal("100.00"))
        self.assertEqual(credit.balance, Decimal("0.00"))

    def test_student_cannot_reverse_a_payment(self):
        self.payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("25.00"), currency="USD",
            method="cash", status="confirmed",
        )
        request = self._request(self.student_user, {"reason": "Not authorised"})
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.reverse_payment(request, payment_pk=self.payment.pk)
        self.payment.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.payment.status, "confirmed")

    def test_invoice_with_confirmed_payment_cannot_be_voided_or_replaced(self):
        FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("25.00"), currency="USD",
            method="cash", status="confirmed",
        )
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.invoice.void_and_replace(self.admin_membership, reason="Incorrect invoice")
        self.invoice.refresh_from_db()
        self.assertFalse(self.invoice.is_void)
        self.assertFalse(self.invoice.replacements.exists())


    def test_reversed_payment_cannot_be_edited(self):
        self.payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("25.00"), currency="USD",
            method="cash", status="confirmed",
        )
        request = RequestFactory().get(f"/fees/payments/{self.payment.pk}/edit/")
        request.user = self.admin_user
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.middleware import SessionMiddleware
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        self.payment.status = "reversed"
        self.payment.reversal_reason = "Duplicate"
        self.payment.reversed_by = self.admin_membership
        self.payment.save()
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.edit_payment(request, payment_pk=self.payment.pk)
        self.assertEqual(response.status_code, 302)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, "reversed")
        self.assertEqual(self.payment.amount, Decimal("25.00"))


    def test_secretary_without_fees_approval_cannot_reverse_payment(self):
        secretary_user = get_user_model().objects.create_user(
            username="payment-reversal-secretary", password="test-password",
        )
        SchoolUser.objects.create(
            user=secretary_user, school=self.school, role="secretary", is_active=True,
        )
        self.payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("25.00"), currency="USD",
            method="cash", status="confirmed",
        )
        request = self._request(secretary_user, {"reason": "Duplicate payment entry"})
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.reverse_payment(request, payment_pk=self.payment.pk)
        self.payment.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.payment.status, "confirmed")


    def test_reversed_payment_cannot_be_modified_or_deleted_at_model_level(self):
        from django.core.exceptions import ValidationError
        self.payment = FeePayment.objects.create(
            invoice=self.invoice, amount=Decimal("25.00"), currency="USD",
            method="cash", status="confirmed",
        )
        self.payment.status = "reversed"
        self.payment.reversal_reason = "Duplicate"
        self.payment.reversed_by = self.admin_membership
        self.payment.save()
        self.payment.amount = Decimal("30.00")
        with self.assertRaises(ValidationError):
            self.payment.save()
        with self.assertRaises(ValidationError):
            self.payment.delete()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.amount, Decimal("25.00"))
        self.assertEqual(self.payment.status, "reversed")


    def test_unpaid_invoice_void_creates_linked_replacement_and_preserves_original(self):
        replacement = self.invoice.void_and_replace(
            self.admin_membership, reason="Wrong fee amount entered",
        )
        self.invoice.refresh_from_db()
        replacement.refresh_from_db()
        self.assertTrue(self.invoice.is_void)
        self.assertEqual(self.invoice.status, "waived")
        self.assertEqual(self.invoice.void_reason, "Wrong fee amount entered")
        self.assertEqual(replacement.replaced_invoice_id, self.invoice.pk)
        self.assertEqual(replacement.student_id, self.invoice.student_id)
        self.assertEqual(replacement.amount, self.invoice.amount)
        self.assertFalse(replacement.is_void)
        self.assertEqual(replacement.balance, self.invoice.amount)

    def test_invoice_void_requires_a_reason(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.invoice.void_and_replace(self.admin_membership, reason=" ")
        self.invoice.refresh_from_db()
        self.assertFalse(self.invoice.is_void)
        self.assertFalse(self.invoice.replacements.exists())


    def test_voided_invoice_rejects_new_payment_records(self):
        from django.core.exceptions import ValidationError
        self.invoice.void_and_replace(
            self.admin_membership, reason="Wrong fee amount entered",
        )
        with self.assertRaises(ValidationError):
            FeePayment.objects.create(
                invoice=self.invoice, amount=Decimal("25.00"), currency="USD",
                method="cash", status="confirmed",
            )

    def _payment_ajax_request(self, data):
        from django.contrib.messages.storage.fallback import FallbackStorage
        from django.contrib.sessions.middleware import SessionMiddleware
        request = RequestFactory().post(
            f"/fees/invoices/{self.invoice.pk}/payment/", data,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        request.user = self.admin_user
        SessionMiddleware(lambda req: None).process_request(request)
        request.session.save()
        request._messages = FallbackStorage(request)
        return request

    def test_ajax_payment_returns_updated_invoice_totals_without_redirect(self):
        request = self._payment_ajax_request({
            "amount": "40.00", "currency": "USD", "method": "cash",
            "reference": "RCT-100", "payment_date": "2026-12-15", "notes": "",
        })
        with patch("fees.views.get_default_school", return_value=self.school), patch(
            "configcenter.services.get_effective_setting", return_value=(True, None)
        ), patch("fees.views.record_event"), patch("fees.views.log_activity"):
            response = views.record_payment(request, invoice_pk=self.invoice.pk)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["amount_paid"], "40.00")
        self.assertEqual(payload["balance"], "60.00")
        self.assertEqual(payload["invoice_status_code"], "partial")
        self.assertEqual(FeePayment.objects.filter(invoice=self.invoice).count(), 1)

    def test_ajax_invalid_payment_returns_field_errors_without_redirect(self):
        request = self._payment_ajax_request({
            "amount": "0", "currency": "USD", "method": "cash",
            "reference": "", "payment_date": "", "notes": "",
        })
        with patch("fees.views.get_default_school", return_value=self.school):
            response = views.record_payment(request, invoice_pk=self.invoice.pk)

        self.assertEqual(response.status_code, 400)
        self.assertFalse(json.loads(response.content)["ok"])
        self.assertIn("amount", json.loads(response.content)["message"])
        self.assertFalse(FeePayment.objects.filter(invoice=self.invoice).exists())

    def test_ajax_payment_respects_disabled_partial_payment_setting(self):
        request = self._payment_ajax_request({
            "amount": "40.00", "currency": "USD", "method": "cash",
            "reference": "", "payment_date": "", "notes": "",
        })
        with patch("fees.views.get_default_school", return_value=self.school), patch(
            "configcenter.services.get_effective_setting", return_value=(False, None)
        ):
            response = views.record_payment(request, invoice_pk=self.invoice.pk)

        self.assertEqual(response.status_code, 400)
        self.assertIn("Partial fee payments are disabled", json.loads(response.content)["message"])
        self.assertFalse(FeePayment.objects.filter(invoice=self.invoice).exists())
