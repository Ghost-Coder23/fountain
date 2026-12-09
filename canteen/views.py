from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied,ValidationError
from django.db.models import Sum
from django.shortcuts import get_object_or_404,redirect,render
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import Campus,CampusUserAssignment,SchoolUser
from .forms import MenuItemForm,MealSaleForm
from .models import MenuItem,MealSale

def _scope(request):
 school=get_default_school()
 if not school or not user_can_access_module(user=request.user,school=school,module_key="canteen"): raise PermissionDenied("Canteen is not active for this school or your role cannot access it.")
 member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
 campuses=Campus.objects.filter(school=school,is_active=True)
 if not request.user.is_superuser:
  if member is None: raise PermissionDenied
  if member.role not in {"admin","headmaster"}:
   ids=CampusUserAssignment.objects.filter(school_user=member,is_active=True).values_list("campus_id",flat=True)
   campuses=campuses.filter(pk__in=ids)
 return school,campuses,member

def _require_admin(request,member):
 if not request.user.is_superuser and (not member or member.role not in {"admin","headmaster"}): raise PermissionDenied("Only school administrators can manage the canteen menu.")

@login_required
def dashboard(request):
 school,campuses,member=_scope(request)
 sales=MealSale.objects.filter(school=school,campus__in=campuses)
 today_sales=sales.filter(sold_at__date=__import__("django.utils.timezone",fromlist=["localdate"]).localdate())
 return render(request,"canteen/dashboard.html",{
  "metrics":[("Menu items",MenuItem.objects.filter(school=school,campus__in=campuses).count()),("Sales today",today_sales.count()),("Sales value today",today_sales.aggregate(total=Sum("total"))["total"] or Decimal("0.00"))],
  "recent_sales":sales.select_related("menu_item","campus","student__user").order_by("-sold_at")[:10],
  "can_manage":request.user.is_superuser or bool(member and member.role in {"admin","headmaster"}),
 })

@login_required
def menu(request):
 school,campuses,member=_scope(request)
 items=MenuItem.objects.filter(school=school,campus__in=campuses)
 return render(request,"canteen/menu.html",{"items":items,"can_manage":request.user.is_superuser or bool(member and member.role in {"admin","headmaster"})})

@login_required
def menu_add(request):
 school,campuses,member=_scope(request);_require_admin(request,member)
 form=MenuItemForm(request.POST or None,campuses=campuses)
 if request.method=="POST" and form.is_valid():
  item=form.save(commit=False);item.school=school
  try:item.save()
  except ValidationError as exc:form.add_error(None,exc)
  else:
   messages.success(request,"Menu item saved.")
   return redirect("canteen:menu")
 return render(request,"canteen/form.html",{"form":form,"title":"Add menu item","back_url":"canteen:menu"})

@login_required
def menu_edit(request,pk):
 school,campuses,member=_scope(request);_require_admin(request,member)
 item=get_object_or_404(MenuItem,pk=pk,school=school,campus__in=campuses)
 form=MenuItemForm(request.POST or None,instance=item,campuses=campuses)
 if request.method=="POST" and form.is_valid():
  try:form.save()
  except ValidationError as exc:form.add_error(None,exc)
  else:
   messages.success(request,"Menu item updated.")
   return redirect("canteen:menu")
 return render(request,"canteen/form.html",{"form":form,"title":"Edit menu item","back_url":"canteen:menu"})

@login_required
def sales(request):
 school,campuses,member=_scope(request)
 items=MealSale.objects.filter(school=school,campus__in=campuses).select_related("menu_item","campus","student__user","sold_by")
 return render(request,"canteen/sales.html",{"sales":items[:300]})

@login_required
def sale_add(request):
 school,campuses,member=_scope(request)
 form=MealSaleForm(request.POST or None,school=school,campuses=campuses)
 if request.method=="POST" and form.is_valid():
  sale=form.save(commit=False);sale.school=school;sale.menu_item=form.cleaned_data["menu_item"];sale.campus=sale.menu_item.campus
  sale.unit_price=sale.menu_item.price;sale.total=sale.unit_price*sale.quantity;sale.sold_by=request.user
  try:sale.save()
  except ValidationError as exc:form.add_error(None,exc)
  else:
   messages.success(request,f"Sale recorded: {sale.total}.")
   return redirect("canteen:sales")
 return render(request,"canteen/form.html",{"form":form,"title":"Record meal sale","back_url":"canteen:sales"})
