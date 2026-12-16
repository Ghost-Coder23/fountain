from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from academics.models import Student
from schools.models import Campus,School,SchoolUser
from .models import MenuItem,MealSale,MealAccount,MealAccountTransaction

class CanteenIntegrityTests(TestCase):
 def setUp(self):
  self.school=School.objects.create(name="Meals School",subdomain="meals-school",email="meals@example.com")
  self.campus=self.school.campuses.get(code="MAIN")
  user=get_user_model().objects.create_user(username="meal-student")
  member=SchoolUser.objects.create(user=user,school=self.school,role="student")
  self.student=Student.objects.create(user=user,school=self.school,school_user=member,admission_number="MEAL-1",gender="F",address="")
  self.item=MenuItem.objects.create(school=self.school,campus=self.campus,name="Lunch",price=Decimal("3.50"))
 def test_menu_item_cannot_use_foreign_campus(self):
  other=School.objects.create(name="Other Meals",subdomain="other-meals",email="other-meals@example.com")
  with self.assertRaises(ValidationError):
   MenuItem(school=self.school,campus=other.campuses.get(code="MAIN"),name="Invalid",price=Decimal("1.00")).save()
 def test_sale_total_must_match_quantity_and_unit_price(self):
  sale=MealSale(school=self.school,campus=self.campus,menu_item=self.item,student=self.student,quantity=2,unit_price=Decimal("3.50"),total=Decimal("6.00"))
  with self.assertRaises(ValidationError):
   sale.save()
 def test_sale_cannot_reference_student_from_another_school(self):
  other=School.objects.create(name="Other Student Meals",subdomain="other-student-meals",email="other-student-meals@example.com")
  user=get_user_model().objects.create_user(username="other-meal-student")
  member=SchoolUser.objects.create(user=user,school=other,role="student")
  student=Student.objects.create(user=user,school=other,school_user=member,admission_number="OTHER-MEAL",gender="M",address="")
  sale=MealSale(school=self.school,campus=self.campus,menu_item=self.item,student=student,quantity=1,unit_price=Decimal("3.50"),total=Decimal("3.50"))
  with self.assertRaises(ValidationError):
   sale.save()


class CanteenPointOfSaleTests(TestCase):
 def setUp(self):
  from unittest.mock import patch
  self.school=School.objects.create(name="POS School",subdomain="pos-school",email="pos@example.test")
  self.campus=self.school.campuses.get(code="MAIN")
  self.cashier=get_user_model().objects.create_user(username="pos-cashier",password="test-password")
  self.first=MenuItem.objects.create(school=self.school,campus=self.campus,name="Rice",price=Decimal("2.50"))
  self.second=MenuItem.objects.create(school=self.school,campus=self.campus,name="Juice",price=Decimal("1.25"))
  self.client.force_login(self.cashier)
  self.scope_patch=patch("canteen.views._scope",return_value=(self.school,Campus.objects.filter(pk=self.campus.pk),None))
  self.scope_patch.start()
  self.addCleanup(self.scope_patch.stop)
  self.module_access_patch=patch("core.module_access_middleware.user_can_access_module",return_value=True)
  self.module_access_patch.start()
  self.addCleanup(self.module_access_patch.stop)

 def test_multi_item_cart_creates_one_grouped_receipt(self):
  from django.urls import reverse
  response=self.client.post(reverse("canteen:sale_add"),{
   "campus":self.campus.pk,"student":"","payment_method":"cash","notes":"",
   "menu_item":[self.first.pk,self.second.pk],"quantity":["2","3"],
  })
  self.assertRedirects(response,reverse("canteen:sales"))
  sales=list(MealSale.objects.order_by("pk"))
  self.assertEqual(len(sales),2)
  self.assertTrue(sales[0].receipt_reference)
  self.assertEqual(sales[0].receipt_reference,sales[1].receipt_reference)
  self.assertEqual(sum((sale.total for sale in sales),Decimal("0.00")),Decimal("8.75"))

 def test_cart_rejects_menu_item_outside_selected_campus(self):
  from django.urls import reverse
  other=School.objects.create(name="POS Other",subdomain="pos-other",email="other-pos@example.test")
  foreign=MenuItem.objects.create(school=other,campus=other.campuses.get(code="MAIN"),name="Foreign",price=Decimal("4.00"))
  response=self.client.post(reverse("canteen:sale_add"),{
   "campus":self.campus.pk,"student":"","payment_method":"cash","notes":"",
   "menu_item":[foreign.pk],"quantity":["1"],
  })
  self.assertEqual(response.status_code,200)
  self.assertEqual(MealSale.objects.count(),0)

 def _create_meal_account(self, balance):
  account=MealAccount.objects.create(school=self.school,campus=self.campus,student=Student.objects.create(
   user=get_user_model().objects.create_user(username="account-student"),
   school=self.school,
   school_user=SchoolUser.objects.create(user=get_user_model().objects.get(username="account-student"),school=self.school,role="student"),
   admission_number="ACCOUNT-1",gender="F",address="",
  ))
  MealAccountTransaction.objects.create(account=account,transaction_type="credit",amount=balance,description="Opening top-up")
  return account

 def test_student_account_pos_debits_once_per_cart_line_and_checks_balance(self):
  from django.urls import reverse
  account=self._create_meal_account(Decimal("10.00"))
  response=self.client.post(reverse("canteen:sale_add"),{
   "campus":self.campus.pk,"student":account.student.pk,"payment_method":"student_account","notes":"",
   "menu_item":[self.first.pk,self.second.pk],"quantity":["2","1"],
  })
  self.assertRedirects(response,reverse("canteen:sales"))
  self.assertEqual(account.balance,Decimal("3.75"))
  debits=list(account.transactions.filter(transaction_type="debit").order_by("sale_id").values_list("amount",flat=True))
  self.assertEqual(debits,[Decimal("5.00"),Decimal("1.25")])
  self.assertEqual(account.transactions.filter(transaction_type="debit").count(),2)

 def test_student_account_pos_rejects_insufficient_balance_without_sale(self):
  from django.urls import reverse
  account=self._create_meal_account(Decimal("2.00"))
  response=self.client.post(reverse("canteen:sale_add"),{
   "campus":self.campus.pk,"student":account.student.pk,"payment_method":"student_account","notes":"",
   "menu_item":[self.first.pk],"quantity":["1"],
  })
  self.assertEqual(response.status_code,200)
  self.assertEqual(MealSale.objects.count(),0)
  self.assertEqual(account.balance,Decimal("2.00"))

from .models import MealSaleRefund

class CanteenRefundTests(CanteenIntegrityTests):
 def setUp(self):
  super().setUp()
  self.sale=MealSale.objects.create(school=self.school,campus=self.campus,menu_item=self.item,student=self.student,quantity=2,unit_price=Decimal("3.50"),total=Decimal("7.00"))
 def test_refunds_cannot_exceed_original_sale_total(self):
  MealSaleRefund.objects.create(sale=self.sale,amount=Decimal("4.00"),reason="Incorrect item")
  with self.assertRaises(ValidationError):
   MealSaleRefund.objects.create(sale=self.sale,amount=Decimal("3.01"),reason="Second refund")
 def test_partial_refunds_are_supported_and_auditable(self):
  refund=MealSaleRefund.objects.create(sale=self.sale,amount=Decimal("2.50"),reason="Item returned",refund_method="cash")
  self.assertEqual(refund.sale_id,self.sale.pk)
  self.assertEqual(self.sale.refunds.count(),1)
  self.assertEqual(self.sale.refunds.aggregate(total=__import__("django.db.models",fromlist=["Sum"]).Sum("amount"))["total"],Decimal("2.50"))


class CanteenRefundViewTests(CanteenIntegrityTests):
 def setUp(self):
  super().setUp()
  self.sale=MealSale.objects.create(
   school=self.school,campus=self.campus,menu_item=self.item,student=self.student,
   quantity=2,unit_price=Decimal("3.50"),total=Decimal("7.00"),
  )
  self.admin=get_user_model().objects.create_user(username="canteen-refund-admin",password="test")
  self.admin_member=SchoolUser.objects.create(user=self.admin,school=self.school,role="admin",is_active=True)
  self.client.force_login(self.admin)

 def test_admin_can_record_a_cash_refund_without_deleting_original_sale(self):
  from unittest.mock import patch
  from django.urls import reverse
  with patch(
   "canteen.views._scope",
   return_value=(self.school,Campus.objects.filter(pk=self.campus.pk),self.admin_member),
  ), patch("core.module_access_middleware.user_can_access_module",return_value=True):
   response=self.client.post(reverse("canteen:sale_refund",args=[self.sale.pk]),{
    "amount":"2.50","reason":"Meal returned","refund_method":"cash",
   })
   self.assertRedirects(response,reverse("canteen:sales"))
  self.assertTrue(MealSale.objects.filter(pk=self.sale.pk).exists())
  refund=MealSaleRefund.objects.get(sale=self.sale)
  self.assertEqual(refund.amount,Decimal("2.50"))
  self.assertEqual(refund.processed_by,self.admin)

 def test_student_account_refund_credits_the_original_meal_account(self):
  from unittest.mock import patch
  from django.urls import reverse
  account=MealAccount.objects.create(school=self.school,campus=self.campus,student=self.student)
  MealAccountTransaction.objects.create(
   account=account,transaction_type="credit",amount=Decimal("10.00"),
   description="Opening top-up",
  )
  MealAccountTransaction.objects.create(
   account=account,transaction_type="debit",amount=Decimal("7.00"),
   description="Original meal purchase",
  )
  self.sale.payment_method="student_account"
  self.sale.save()
  with patch(
   "canteen.views._scope",
   return_value=(self.school,Campus.objects.filter(pk=self.campus.pk),self.admin_member),
  ), patch("core.module_access_middleware.user_can_access_module",return_value=True):
   response=self.client.post(reverse("canteen:sale_refund",args=[self.sale.pk]),{
    "amount":"3.00","reason":"Returned meal","refund_method":"student_account",
   })
   self.assertRedirects(response,reverse("canteen:sales"))
  refund=MealSaleRefund.objects.get(sale=self.sale)
  transaction=MealAccountTransaction.objects.get(refund=refund)
  self.assertEqual(transaction.transaction_type,"credit")
  self.assertEqual(transaction.amount,Decimal("3.00"))
  self.assertEqual(account.balance,Decimal("6.00"))

 def test_teacher_cannot_process_canteen_refunds(self):
  from unittest.mock import patch
  from django.core.exceptions import PermissionDenied
  from django.test import RequestFactory
  from . import views
  teacher=get_user_model().objects.create_user(username="canteen-refund-teacher")
  teacher_member=SchoolUser.objects.create(user=teacher,school=self.school,role="teacher",is_active=True)
  request=RequestFactory().get(f"/canteen/sales/{self.sale.pk}/refund/")
  request.user=teacher
  with patch("canteen.views._scope",return_value=(self.school,Campus.objects.filter(pk=self.campus.pk),teacher_member)):
   with self.assertRaises(PermissionDenied):
    views.sale_refund(request,self.sale.pk)


class CanteenScreenTests(CanteenIntegrityTests):
 """The menu, till, top-up and refund screens as canteen staff use them."""
 def setUp(self):
  super().setUp()
  from django.core.cache import cache
  from core.models import ModuleDefinition,SchoolModule
  cache.clear()
  module,_=ModuleDefinition.objects.get_or_create(key="canteen",defaults={"name":"Canteen"})
  SchoolModule.objects.update_or_create(school=self.school,module=module,defaults={"is_installed":True,"is_enabled":True})
  self.admin=self._staff("canteen-admin","admin")
  self.client.force_login(self.admin)
 def _staff(self,username,role,**values):
  user=get_user_model().objects.create_user(username=username,password="test")
  SchoolUser.objects.create(user=user,school=self.school,role=role,**values)
  return user
 def _sale(self,**values):
  data={"campus":self.campus.pk,"student":"","payment_method":"cash","menu_item":[self.item.pk],"quantity":["2"]}
  data.update(values)
  return self.client.post(reverse("canteen:sale_add"),data)
 def _top_up(self,**values):
  data={"student":self.student.pk,"campus":self.campus.pk,"amount":"10","description":"Top-up"}
  data.update(values)
  return self.client.post(reverse("canteen:meal_account_top_up"),data)
 def test_menu_item_can_be_added_and_duplicates_are_explained(self):
  data={"campus":self.campus.pk,"name":"Sadza","price":"2","is_available":"on"}
  self.assertRedirects(self.client.post(reverse("canteen:menu_add"),data),reverse("canteen:menu"))
  self.assertContains(self.client.post(reverse("canteen:menu_add"),data),"already exists")
 def test_sale_sent_twice_is_recorded_once(self):
  self._sale(token="ABCDEF123456")
  self._sale(token="ABCDEF123456")
  self.assertEqual(MealSale.objects.count(),1)
 def test_order_lines_survive_an_error(self):
  response=self._sale(payment_method="student_account",quantity=["7"])
  self.assertContains(response,"Select a student")
  self.assertContains(response,f'<option value="{self.item.pk}" selected')
  self.assertContains(response,'value="7"')
 def test_top_up_sent_twice_is_credited_once(self):
  self._top_up(token="ABCDEF123456")
  self.assertContains(self._top_up(token="ABCDEF123456"),"already recorded")
  self.assertEqual(MealAccount.objects.get().balance,Decimal("10"))
 def test_refund_defaults_to_the_way_the_sale_was_paid(self):
  self._top_up()
  self._sale(student=self.student.pk,payment_method="student_account")
  url=reverse("canteen:sale_refund",args=[MealSale.objects.get().pk])
  self.assertContains(self.client.get(url),'<option value="student_account" selected')
  self.client.post(url,{"amount":"7.00","reason":"Cold","refund_method":"student_account"})
  self.assertEqual(MealAccount.objects.get().balance,Decimal("10"))
  self.assertRedirects(self.client.get(url),reverse("canteen:sales"))
  self.assertEqual(self.client.get(reverse("canteen:dashboard")).context["metrics"][2][1],Decimal("0.00"))
 def test_bursar_with_canteen_access_can_top_up_but_a_cashier_cannot(self):
  from schools.models import SchoolRole
  role=SchoolRole.objects.create(school=self.school,name="Canteen",permissions={"canteen":{"access":True,"read":True,"create":True,"edit":True}})
  self.client.force_login(self._staff("canteen-bursar","central_bursar",custom_role=role))
  self._top_up()
  self.assertEqual(MealAccount.objects.get().balance,Decimal("10"))
  self.client.force_login(self._staff("canteen-cashier","teacher",custom_role=role))
  self.assertEqual(self._top_up().status_code,403)
 def test_empty_menu_offers_a_way_forward(self):
  self.item.delete()
  self.assertContains(self.client.get(reverse("canteen:sale_add")),reverse("canteen:menu_add"))
