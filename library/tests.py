from datetime import date,timedelta
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from academics.models import Student
from schools.models import School,SchoolUser
from .models import LibraryBook,LibraryCopy,LibraryLoan,LibraryPolicy,LibraryReservation

class LibraryIntegrityTests(TestCase):
 def setUp(self):
  self.school=School.objects.create(name="Library School",subdomain="library-school",email="library@example.com")
  self.campus=self.school.campuses.get(code="MAIN")
  self.user=get_user_model().objects.create_user(username="library-student")
  self.membership=SchoolUser.objects.create(user=self.user,school=self.school,role="student")
  self.student=Student.objects.create(user=self.user,school=self.school,school_user=self.membership,admission_number="LIB-001",gender="F",address="")
  self.book=LibraryBook.objects.create(school=self.school,title="Mathematics",isbn="9780000000001")
  self.copy=LibraryCopy.objects.create(school=self.school,campus=self.campus,book=self.book,accession_number="LIB-0001")
 def test_copy_cannot_cross_school(self):
  other=School.objects.create(name="Other",subdomain="other-library",email="other@example.com")
  with self.assertRaises(ValidationError):
   LibraryCopy(school=other,campus=other.campuses.get(code="MAIN"),book=self.book,accession_number="X-1").save()
 def test_loan_cannot_reference_student_from_other_school(self):
  other=School.objects.create(name="Other Student",subdomain="other-student",email="student@example.com")
  user=get_user_model().objects.create_user(username="other-student")
  member=SchoolUser.objects.create(user=user,school=other,role="student")
  student=Student.objects.create(user=user,school=other,school_user=member,admission_number="OTHER-1",gender="M",address="")
  with self.assertRaises(ValidationError):
   LibraryLoan(school=self.school,campus=self.campus,copy=self.copy,student=student,due_at=date.today()+timedelta(days=5)).save()
 def test_only_one_active_loan_per_copy(self):
  LibraryLoan.objects.create(school=self.school,campus=self.campus,copy=self.copy,student=self.student,due_at=date.today()+timedelta(days=5))
  with self.assertRaises(ValidationError):
   LibraryLoan(school=self.school,campus=self.campus,copy=self.copy,student=self.student,due_at=date.today()+timedelta(days=6)).save()
 def test_overdue_state_changes_when_returned(self):
  loan=LibraryLoan.objects.create(school=self.school,campus=self.campus,copy=self.copy,student=self.student,issued_at=timezone.now()-timedelta(days=3),due_at=date.today()-timedelta(days=1))
  self.assertTrue(loan.is_overdue)
  loan.status="returned"; loan.returned_at=timezone.now(); loan.save()
  self.assertFalse(loan.is_overdue)

class LibraryPolicyTests(LibraryIntegrityTests):
 def test_renewal_policy_controls_overdue_fine_calculation(self):
  policy=LibraryPolicy.objects.create(school=self.school,fines_enabled=True,fine_per_day="1.50",max_renewals=2,renewal_extension_days=7)
  loan=LibraryLoan.objects.create(school=self.school,campus=self.campus,copy=self.copy,student=self.student,issued_at=timezone.now()-timedelta(days=4),due_at=date.today()-timedelta(days=2))
  self.assertEqual(loan.overdue_days,2)
  self.assertEqual(loan.estimated_fine,policy.fine_per_day*2)
 def test_negative_daily_fine_is_rejected(self):
  with self.assertRaises(ValidationError):
   LibraryPolicy(school=self.school,fines_enabled=True,fine_per_day="-0.10").save()

class LibraryReservationTests(LibraryIntegrityTests):
 def test_student_cannot_hold_duplicate_active_reservation_for_same_book(self):
  LibraryReservation.objects.create(school=self.school,campus=self.campus,book=self.book,student=self.student)
  with self.assertRaises(ValidationError):
   LibraryReservation.objects.create(school=self.school,campus=self.campus,book=self.book,student=self.student)
 def test_ready_reservation_requires_a_physical_copy(self):
  reservation=LibraryReservation(school=self.school,campus=self.campus,book=self.book,student=self.student,status="ready")
  with self.assertRaises(ValidationError):
   reservation.save()

from .models import LibrarySupplier,LibraryPurchaseOrder,LibraryPurchaseOrderLine

class LibraryAcquisitionTests(LibraryIntegrityTests):
 def setUp(self):
  super().setUp()
  self.supplier=LibrarySupplier.objects.create(school=self.school,name="Learning Supplies Ltd")
  self.order=LibraryPurchaseOrder.objects.create(school=self.school,campus=self.campus,supplier=self.supplier,reference="PO-LIB-001")
  self.line=LibraryPurchaseOrderLine.objects.create(purchase_order=self.order,book=self.book,quantity=3,unit_cost="4.50")
 def test_supplier_cannot_be_used_across_schools(self):
  other=School.objects.create(name="Supplier Other",subdomain="supplier-other",email="supplier-other@example.com")
  with self.assertRaises(ValidationError):
   LibraryPurchaseOrder(school=other,campus=other.campuses.get(code="MAIN"),supplier=self.supplier,reference="PO-X").save()
 def test_receiving_purchase_order_creates_accessioned_copies_and_updates_quantity(self):
  from django.test import Client
  from django.urls import reverse
  from unittest.mock import patch
  user=get_user_model().objects.create_user(username="library-admin")
  SchoolUser.objects.create(user=user,school=self.school,role="admin")
  client=Client();client.force_login(user)
  from schools.models import Campus
  self.order.status="ordered";self.order.save()
  client=Client();client.force_login(user)
  with patch("library.views._scope",return_value=(self.school,Campus.objects.filter(pk=self.campus.pk))), patch(
   "core.module_access_middleware.get_default_school",return_value=self.school
  ), patch("core.module_access_middleware.user_can_access_module",return_value=True):
   response=client.post(reverse("library:purchase_order_receive",args=[self.order.pk]),{f"received_{self.line.pk}":"2"})
  self.assertEqual(response.status_code,302)
  self.line.refresh_from_db();self.order.refresh_from_db()
  self.assertEqual(self.line.received_quantity,2)
  self.assertEqual(self.order.status,"partial")
  self.assertEqual(LibraryCopy.objects.filter(book=self.book,accession_number__startswith="PO-LIB-001").count(),2)
  self.assertEqual(self.line.remaining_quantity,1)
 def test_order_line_rejects_book_from_another_school(self):
  other=School.objects.create(name="Book Other",subdomain="book-other",email="book-other@example.com")
  foreign=LibraryBook.objects.create(school=other,title="Foreign title")
  with self.assertRaises(ValidationError):
   LibraryPurchaseOrderLine(purchase_order=self.order,book=foreign,quantity=1,unit_cost="1.00").save()
 def test_received_quantity_cannot_exceed_order_quantity(self):
  with self.assertRaises(ValidationError):
   LibraryPurchaseOrderLine(purchase_order=self.order,book=self.book,quantity=2,received_quantity=3,unit_cost="1.00").save()


import json
from django.http import Http404
from django.test import RequestFactory
from unittest.mock import patch


class LibraryBarcodeLookupTests(LibraryIntegrityTests):
 def setUp(self):
  super().setUp()
  self.admin=get_user_model().objects.create_user(username="library-barcode-admin")
  SchoolUser.objects.create(user=self.admin,school=self.school,role="admin",is_active=True)
  self.copy.barcode="LIB-BAR-001"
  self.copy.save()
  self.factory=RequestFactory()

 def _lookup(self,code):
  request=self.factory.get("/library/copies/lookup/",{"code":code})
  request.user=self.admin
  from . import views
  with patch("library.views.get_default_school",return_value=self.school), patch(
   "library.views.user_can_access_module",return_value=True
  ):
   return views.copy_lookup(request)

 def test_barcode_lookup_returns_available_copy_for_issue_form(self):
  response=self._lookup("LIB-BAR-001")
  data=json.loads(response.content)
  self.assertEqual(response.status_code,200)
  self.assertTrue(data["ok"])
  self.assertEqual(data["id"],self.copy.pk)
  self.assertEqual(data["book_title"],self.book.title)

 def test_barcode_lookup_accepts_accession_number(self):
  response=self._lookup(self.copy.accession_number)
  self.assertEqual(response.status_code,200)
  self.assertEqual(json.loads(response.content)["id"],self.copy.pk)

 def test_barcode_lookup_does_not_return_unavailable_copy(self):
  self.copy.status="issued"
  self.copy.save()
  response=self._lookup("LIB-BAR-001")
  self.assertEqual(response.status_code,409)
  self.assertFalse(json.loads(response.content)["ok"])

 def test_barcode_lookup_requires_a_scan_value(self):
  response=self._lookup("")
  self.assertEqual(response.status_code,400)

 def test_barcode_lookup_hides_other_school_copies(self):
  other=School.objects.create(
   name="Foreign Library",subdomain="foreign-library-barcode",
   email="foreign-library@example.test",
  )
  foreign_book=LibraryBook.objects.create(school=other,title="Foreign title")
  LibraryCopy.objects.create(
   school=other,campus=other.campuses.get(code="MAIN"),book=foreign_book,
   accession_number="FOREIGN-001",barcode="FOREIGN-BAR-001",
  )
  response=self._lookup("FOREIGN-BAR-001")
  self.assertEqual(response.status_code,404)


 def test_issue_form_renders_barcode_scanner_controls(self):
  from . import views
  request=self.factory.get("/library/loans/issue/")
  request.user=self.admin
  with patch("library.views.get_default_school",return_value=self.school), patch(
   "library.views.user_can_access_module",return_value=True
  ):
   response=views.loan_add(request)
  self.assertEqual(response.status_code,200)
  self.assertContains(response,"Scan a copy barcode or accession number")
  self.assertContains(response,"library-barcode-lookup")
