"""Catalogue, circulation, reservations and acquisitions through the pages."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from core.models import ModuleDefinition, SchoolModule
from results.test_results_access import ResultsAccessTestCase
from .models import (
    LibraryBook, LibraryCopy, LibraryLoan, LibraryPolicy, LibraryPurchaseOrder, LibraryReservation, LibrarySupplier,
)


class LibraryWorkflowTests(ResultsAccessTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        SchoolModule.objects.update_or_create(
            school=cls.school, module=ModuleDefinition.objects.get(key="library"),
            defaults={"is_installed": True, "is_enabled": True, "entitlement_status": "not_required", "allowed_roles": []},
        )
        cls.book = LibraryBook.objects.create(school=cls.school, title="Atlas", isbn="111")
        cls.today = timezone.localdate()

    def setUp(self):
        self.client.force_login(self.admin)

    def _post(self, name, data=None, *args):
        return self.client.post(reverse(f"library:{name}", args=args), data or {})

    def _copy(self, number="A1", **values):
        return LibraryCopy.objects.create(
            school=self.school, campus=self.campus, book=self.book, accession_number=number, **values,
        )

    def _issue(self, copy, student=None):
        self._post("loan_add", {
            "copy": copy.pk, "student": (student or self.student_a).pk, "due_at": self.today + timedelta(days=7),
        })
        return LibraryLoan.objects.get(copy=copy, status="issued")

    def _reserve(self, student):
        self._post("reservation_add", {"campus": self.campus.pk, "book": self.book.pk, "student": student.pk})
        return LibraryReservation.objects.filter(student=student).order_by("-pk").first()

    def test_copy_can_be_added_issued_and_returned(self):
        self._post("copy_add", {"campus": self.campus.pk, "accession_number": "A1", "condition": "good", "unit_cost": 5}, self.book.pk)
        copy = LibraryCopy.objects.get()
        loan = self._issue(copy)
        copy.refresh_from_db()
        self.assertEqual(copy.status, "issued")
        self._post("loan_return", {"condition": "fair"}, loan.pk)
        copy.refresh_from_db()
        self.assertEqual((copy.status, copy.condition), ("available", "fair"))

    def test_duplicates_are_form_errors(self):
        self._copy()
        LibrarySupplier.objects.create(school=self.school, name="Books Ltd")
        cases = (
            ("book_add", {"title": "Other", "isbn": "111"}, (), "isbn"),
            ("copy_add", {"campus": self.campus.pk, "accession_number": "A1", "condition": "good", "unit_cost": 0}, (self.book.pk,), "accession_number"),
            ("supplier_add", {"name": "Books Ltd"}, (), "name"),
        )
        for name, data, args, field in cases:
            with self.subTest(name):
                response = self._post(name, data, *args)
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)

    def test_issue_form_suggests_the_policy_due_date(self):
        LibraryPolicy.objects.create(school=self.school, loan_period_days=10)
        response = self.client.get(reverse("library:loan_add"))
        self.assertContains(response, (self.today + timedelta(days=10)).isoformat())

    def test_fine_is_still_known_after_a_late_return(self):
        LibraryPolicy.objects.create(school=self.school, fines_enabled=True, fine_per_day="0.50")
        loan = self._issue(self._copy())
        LibraryLoan.objects.filter(pk=loan.pk).update(
            issued_at=timezone.now() - timedelta(days=10), due_at=self.today - timedelta(days=4),
        )
        response = self.client.post(reverse("library:loan_return", args=[loan.pk]), follow=True)
        self.assertContains(response, "Fine due: 2.00")
        loan = LibraryLoan.objects.get(pk=loan.pk)
        self.assertEqual((loan.status, loan.overdue_days, float(loan.estimated_fine)), ("returned", 4, 2.0))

    def test_lost_and_damaged_copies_leave_circulation_until_corrected(self):
        lost, damaged = self._copy("A1"), self._copy("A2")
        self._post("loan_return", {"outcome": "lost"}, self._issue(lost).pk)
        self._post("loan_return", {"condition": "damaged"}, self._issue(damaged).pk)
        lost.refresh_from_db()
        damaged.refresh_from_db()
        self.assertEqual((lost.status, damaged.status), ("lost", "damaged"))
        self._post("copy_edit", {"accession_number": "A1", "condition": "good", "status": "available", "unit_cost": 0}, lost.pk)
        lost.refresh_from_db()
        self.assertEqual(lost.status, "available")

    def test_loan_can_be_returned_after_the_student_leaves(self):
        loan = self._issue(self._copy())
        self.student_a.is_active = False
        self.student_a.save()
        self._post("loan_return", {}, loan.pk)
        loan.refresh_from_db()
        self.assertEqual(loan.status, "returned")

    def test_reservation_queue_moves_to_the_next_student(self):
        copy = self._copy()
        loan = self._issue(copy, self.student_b)
        first, second = self._reserve(self.student_a), self._reserve(self.student_a2)
        self._post("loan_return", {}, loan.pk)
        first.refresh_from_db()
        self.assertEqual(first.status, "ready")
        self._post("reservation_cancel", {}, first.pk)
        second.refresh_from_db()
        self.assertEqual((second.status, second.copy), ("ready", copy))
        self._post("reservation_fulfill", {}, second.pk)
        self.assertTrue(LibraryLoan.objects.filter(student=self.student_a2, status="issued").exists())

    def test_uncollected_reservation_expires(self):
        copy = self._copy()
        reservation = self._reserve(self.student_a)
        self.assertEqual(reservation.status, "ready")
        LibraryReservation.objects.filter(pk=reservation.pk).update(expires_at=timezone.now() - timedelta(hours=1))
        self.client.get(reverse("library:reservations"))
        reservation.refresh_from_db()
        copy.refresh_from_db()
        self.assertEqual((reservation.status, copy.status), ("expired", "available"))

    def test_purchase_order_through_the_pages(self):
        supplier = LibrarySupplier.objects.create(school=self.school, name="Books Ltd")
        self._post("purchase_order_add", {
            "campus": self.campus.pk, "supplier": supplier.pk, "reference": "PO1", "order_date": self.today,
        })
        order = LibraryPurchaseOrder.objects.get()
        blank = self._post("purchase_order_line_add", {"book": self.book.pk, "quantity": "", "unit_cost": ""}, order.pk)
        self.assertEqual(blank.status_code, 200)
        self._post("purchase_order_line_add", {"book": self.book.pk, "quantity": 2, "unit_cost": 3}, order.pk)
        self._post("purchase_order_mark_ordered", {}, order.pk)
        line = order.lines.get()
        clash = self._copy(f"PO1-{line.pk}-2")
        self._post("purchase_order_receive", {f"received_{line.pk}": 2}, order.pk)
        self.assertEqual(LibraryCopy.objects.count(), 1, "A refused receipt must not leave copies behind.")
        clash.delete()
        self._post("purchase_order_receive", {f"received_{line.pk}": 2}, order.pk)
        order.refresh_from_db()
        self.assertEqual((order.status, LibraryCopy.objects.count()), ("received", 2))

    def test_library_is_closed_to_roles_without_permission(self):
        for user in (self.teacher, self.student_a_user, self.parent):
            self.client.force_login(user)
            self.assertEqual(self._post("book_add", {"title": "X"}).status_code, 403)
