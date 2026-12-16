from decimal import Decimal
import uuid
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from core.permissions import has_school_permission
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import Campus,CampusUserAssignment,SchoolUser
from .forms import CartSaleForm, MenuItemForm, MealAccountTopUpForm, MealSaleRefundForm
from .models import MenuItem,MealSale,MealAccount,MealAccountTransaction,MealSaleRefund

def _scope(request):
 school=get_default_school()
 if not school or not user_can_access_module(user=request.user,school=school,module_key="canteen"): raise PermissionDenied("Canteen is not active for this school or your role cannot access it.")
 member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
 campuses=Campus.objects.filter(school=school,is_active=True)
 if not request.user.is_superuser:
  if member is None: raise PermissionDenied
  if member.role not in {"admin","headmaster","central_bursar"}:
   ids=CampusUserAssignment.objects.filter(school_user=member,is_active=True).values_list("campus_id",flat=True)
   campuses=campuses.filter(pk__in=ids)
 return school,campuses,member

def _can_manage_menu(request,member):
 return request.user.is_superuser or bool(member and (member.role in {"admin","headmaster"} or has_school_permission(request.user,"canteen","edit",member.school)))

def _can_handle_money(request,member):
 """Top-ups and refunds: administrators, bursars and roles with canteen approval."""
 if request.user.is_superuser: return True
 if not member: return False
 return (
  member.role in {"admin","headmaster","central_bursar"}
  or CampusUserAssignment.objects.filter(school_user=member,is_active=True,role="bursar").exists()
  or has_school_permission(request.user,"canteen","approve",member.school)
 )

def _require_admin(request,member):
 if not _can_manage_menu(request,member): raise PermissionDenied("Only school administrators can manage the canteen menu.")

def _new_token():
 return uuid.uuid4().hex[:12].upper()

@login_required
def dashboard(request):
 school,campuses,member=_scope(request)
 sales=MealSale.objects.filter(school=school,campus__in=campuses)
 today_sales=sales.filter(sold_at__date=timezone.localdate())
 return render(request,"canteen/dashboard.html",{
  "metrics":[("Menu items",MenuItem.objects.filter(school=school,campus__in=campuses).count()),("Sales today",today_sales.count()),("Sales value today, less refunds",(today_sales.aggregate(total=Sum("total"))["total"] or Decimal("0.00"))-(MealSaleRefund.objects.filter(sale__in=today_sales).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")))],
  "recent_sales":sales.select_related("menu_item","campus","student__user").order_by("-sold_at")[:10],
  "can_manage":_can_manage_menu(request,member),
 })

@login_required
def menu(request):
 school,campuses,member=_scope(request)
 items=MenuItem.objects.filter(school=school,campus__in=campuses)
 return render(request,"canteen/menu.html",{"items":items,"can_manage":_can_manage_menu(request,member)})

@login_required
def menu_add(request):
 school,campuses,member=_scope(request);_require_admin(request,member)
 form=MenuItemForm(request.POST or None,instance=MenuItem(school=school),campuses=campuses)
 if request.method=="POST" and form.is_valid():
  try:form.save()
  except ValidationError as exc:form.add_error(None,exc.messages)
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
 return render(request,"canteen/sales.html",{"sales":items[:300],"can_refund":_can_handle_money(request,member)})

@login_required
def sale_add(request):
 school,campuses,member=_scope(request)
 form=CartSaleForm(request.POST or None,school=school,campuses=campuses,initial={"token":_new_token(),"campus":campuses.first() if campuses.count()==1 else None})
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
    receipt_reference=form.cleaned_data["token"] or _new_token()
    if MealSale.objects.filter(school=school,receipt_reference=receipt_reference).exists():
     messages.warning(request,f"Receipt {receipt_reference} is already recorded, so it was not saved again. Use Record sale for another order.")
     return redirect("canteen:sales")
    try:
     with transaction.atomic():
      account = None
      cart_total = sum((item.price * quantity for item, quantity in cart), Decimal("0.00"))
      if payment == "student_account":
       if not student:
        raise ValidationError("Select a student when paying from a meal account.")
       account = MealAccount.objects.select_for_update().filter(
        school=school, student=student, campus=campus, is_active=True
       ).first()
       if not account:
        raise ValidationError("This student does not have an active meal account at the selected campus.")
       if account.balance < cart_total:
        raise ValidationError(f"Insufficient meal account funds. Available: {account.balance}; required: {cart_total}.")
      for item,quantity in cart:
       unit_price=item.price
       sale = MealSale.objects.create(
        school=school,campus=campus,menu_item=item,student=student,
        quantity=quantity,unit_price=unit_price,total=unit_price*quantity,
        payment_method=payment,notes=note,sold_by=request.user,
        receipt_reference=receipt_reference,
       )
       if account:
        MealAccountTransaction.objects.create(
         account=account, transaction_type="debit", amount=sale.total,
         description=f"Meal purchase: {item.name}", reference=receipt_reference,
         sale=sale, created_by=request.user,
        )
    except ValidationError as exc:
     form.add_error(None,exc)
    else:
     messages.success(request,f"Sale recorded. Receipt {receipt_reference} · {sum((item.price*quantity for item,quantity in cart),Decimal('0.00'))}.")
     return redirect("canteen:sales")
 cart_lines=list(zip(request.POST.getlist("menu_item"),request.POST.getlist("quantity"))) or [("","1")]
 return render(request,"canteen/pos.html",{"form":form,"menu_items":menu_items,"cart_lines":cart_lines,"can_manage":_can_manage_menu(request,member)})

@login_required
def meal_accounts(request):
 school,campuses,member=_scope(request)
 accounts=MealAccount.objects.filter(school=school,campus__in=campuses,is_active=True).select_related("student__user","campus").prefetch_related("transactions")
 return render(request,"canteen/accounts.html",{"accounts":accounts,"can_top_up":_can_handle_money(request,member)})

@login_required
def meal_account_top_up(request):
 school,campuses,member=_scope(request)
 if not _can_handle_money(request,member):
  raise PermissionDenied("Only authorised finance or school administrators can top up meal accounts.")
 form=MealAccountTopUpForm(request.POST or None,school=school,campuses=campuses,initial={"token":_new_token(),"campus":campuses.first() if campuses.count()==1 else None})
 if request.method=="POST" and form.is_valid():
  student=form.cleaned_data["student"];campus=form.cleaned_data["campus"]
  if student.current_class_id and student.current_class.campus_id!=campus.pk:
   form.add_error("campus","Selected campus does not match the student's current class.")
  else:
   reference=f"TOP-{form.cleaned_data['token'] or _new_token()}"
   try:
    with transaction.atomic():
     if MealAccountTransaction.objects.filter(reference=reference,account__school=school).exists():
      raise ValidationError("This top-up is already recorded, so it was not saved again. Open the top-up page afresh for another one.")
     account,created=MealAccount.objects.get_or_create(
      school=school,student=student,
      defaults={"campus":campus},
     )
     account=MealAccount.objects.select_for_update().get(pk=account.pk)
     if account.campus_id!=campus.pk:
      raise ValidationError("The existing meal account belongs to another campus. Resolve the student's campus transfer before topping up.")
     if not account.is_active:
      raise ValidationError("This meal account is inactive.")
     MealAccountTransaction.objects.create(
      account=account,transaction_type="credit",amount=form.cleaned_data["amount"],
      description=form.cleaned_data["description"],reference=reference,
      created_by=request.user,
     )
   except ValidationError as exc:
    form.add_error(None,exc.messages)
   else:
    messages.success(request,f"Meal account topped up. New balance: {account.balance}.")
    return redirect("canteen:meal_accounts")
 return render(request,"canteen/account_top_up.html",{"form":form})

@login_required
def meal_account_detail(request,pk):
 school,campuses,member=_scope(request)
 account=get_object_or_404(
  MealAccount.objects.select_related("student__user","campus").prefetch_related("transactions"),
  pk=pk,school=school,campus__in=campuses,
 )
 return render(request,"canteen/account_detail.html",{"account":account,"transactions":account.transactions.select_related("created_by","sale","refund")})

@login_required
def sale_refund(request,pk):
 school,campuses,member=_scope(request)
 if not _can_handle_money(request,member):
  raise PermissionDenied("Only authorised finance or school administrators can process refunds.")
 with transaction.atomic():
  sale=get_object_or_404(MealSale.objects.select_for_update().select_related("menu_item","campus"),pk=pk,school=school,campus__in=campuses)
  refunded=sale.refunds.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
  remaining=sale.total-refunded
  if remaining<=0:
   messages.info(request,"This sale has already been refunded in full.")
   return redirect("canteen:sales")
  form=MealSaleRefundForm(request.POST or None,instance=MealSaleRefund(sale=sale),initial={"amount":remaining,"refund_method":sale.payment_method})
  form.fields["amount"].widget.attrs.update({"max":str(remaining),"min":"0.01","step":"0.01"})
  if request.method=="POST" and form.is_valid():
   refund=form.save(commit=False);refund.processed_by=request.user
   try:refund.save()
   except ValidationError as exc:form.add_error(None,exc)
   else:
    if refund.refund_method=="student_account":
     if sale.payment_method!="student_account" or not sale.student_id:
      refund.delete()
      form.add_error("refund_method","Only purchases originally paid from a student meal account can be refunded to that account.")
     else:
      account=MealAccount.objects.select_for_update().filter(
       school=school,student=sale.student,campus=sale.campus,is_active=True
      ).first()
      if not account:
       refund.delete()
       form.add_error(None,"The student's active meal account could not be found.")
      else:
       MealAccountTransaction.objects.create(
        account=account,transaction_type="credit",amount=refund.amount,
        description=f"Refund: {refund.reason}",reference=f"REF-{refund.pk}",
        refund=refund,created_by=request.user,
       )
       messages.success(request,"Refund credited to the student's meal account. The original sale and refund remain auditable.")
       return redirect("canteen:sales")
    else:
     messages.success(request,"Refund recorded. The original sale has been retained for audit.")
     return redirect("canteen:sales")
 return render(request,"canteen/refund_form.html",{"form":form,"sale":sale,"remaining":remaining,"refunded":refunded})
