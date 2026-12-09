from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from academics.models import Student
from schools.models import School,SchoolUser
from .models import MenuItem,MealSale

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
