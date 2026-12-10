from decimal import Decimal
import uuid
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import Campus,CampusUserAssignment,SchoolUser
from .forms import CartSaleForm, MenuItemForm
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
 today_sales=sales.filter(sold_at__date=timezone.localdate())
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
 items=MealSale.objects.filter(school=school,campus__in=campuses).select_related("menu_item","campus","student__user","sold_by").annotate(refunded_amount=Sum("refunds__amount"))
 return render(request,"canteen/sales.html",{"sales":items[:300]})

@login_required
def sale_add(request):
 school,campuses,member=_scope(request)
 form=CartSaleForm(request.POST or None,school=school,campuses=campuses)
 menu_items=MenuItem.objects.filter(school=school,campus__in=campuses,is_available=True).order_by("campus__name","name")
 if request.method=="POST" and form.is_valid():
  item_ids=request.POST.getlist("menu_item")
  quantities=request.POST.getlist("quantity")
  if not item_ids or len(item_ids)!=len(quantities):
   form.add_error(None,"Add at least one menu item and a quantity.")
  else:
   campus=form.cleaned_data["campus"]
   allowed={str(item.pk):item for item in menu_items.filter(campus=campus)}
   cart=[]; invalid=False
   for item_id,raw_quantity in zip(item_ids,quantities):
    try:
     item=allowed[item_id]
     quantity=int(raw_quantity)
     if quantity<1 or quantity>999: raise ValueError
    except (KeyError,TypeError,ValueError):
     form.add_error(None,"One or more cart items are invalid for the selected campus.")
     invalid=True
     break
    cart.append((item,quantity))
   if not invalid:
    student=form.cleaned_data["student"]
    payment=form.cleaned_data["payment_method"]
    note=form.cleaned_data["notes"]
    receipt_reference=uuid.uuid4().hex[:12].upper()
    try:
     with transaction.atomic():
      for item,quantity in cart:
       unit_price=item.price
       MealSale.objects.create(
        school=school,campus=campus,menu_item=item,student=student,
        quantity=quantity,unit_price=unit_price,total=unit_price*quantity,
        payment_method=payment,notes=note,sold_by=request.user,
        receipt_reference=receipt_reference,
       )
    except ValidationError as exc:
     form.add_error(None,exc)
    else:
     messages.success(request,f"Sale recorded. Receipt {receipt_reference} · {sum((item.price*quantity for item,quantity in cart),Decimal('0.00'))}.")
     return redirect("canteen:sales")
 return render(request,"canteen/pos.html",{"form":form,"menu_items":menu_items})

from .forms import MealSaleRefundForm
from .models import MealSaleRefund

@login_required
def sale_refund(request,pk):
 school,campuses,member=_scope(request)
 if not request.user.is_superuser and (not member or member.role not in {"admin","headmaster","bursar"}):
  raise PermissionDenied("Only authorised finance or school administrators can process refunds.")
 with transaction.atomic():
  sale=get_object_or_404(MealSale.objects.select_for_update().select_related("menu_item","campus"),pk=pk,school=school,campus__in=campuses)
  refunded=sale.refunds.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
  remaining=sale.total-refunded
  form=MealSaleRefundForm(request.POST or None)
  form.fields["amount"].widget.attrs.update({"max":str(remaining),"min":"0.01","step":"0.01"})
  if request.method=="POST" and form.is_valid():
   refund=form.save(commit=False);refund.sale=sale;refund.processed_by=request.user
   try:refund.save()
   except ValidationError as exc:form.add_error(None,exc)
   else:
    messages.success(request,"Refund recorded. The original sale has been retained for audit.")
    return redirect("canteen:sales")
 return render(request,"canteen/refund_form.html",{"form":form,"sale":sale,"remaining":remaining,"refunded":refunded})
