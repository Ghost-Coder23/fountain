from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.core.exceptions import PermissionDenied, ValidationError
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from django.db.models import Sum, F, DecimalField, ExpressionWrapper
from django.shortcuts import get_object_or_404, redirect, render
from core.utils import get_default_school
from schools.models import SchoolUser, CampusUserAssignment
from .forms import AssetCategoryForm, AssetItemForm, AssetDetailsForm, AssetMovementForm, AssetStocktakeForm
from .models import AssetCategory, AssetItem, AssetMovement, AssetStocktake, AssetStocktakeLine


def _inventory_scope(request):
    school = get_default_school()
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first() if school else None
    if not school or (membership is None and not request.user.is_superuser):
        raise PermissionDenied("You do not have access to this school's inventory.")
    campuses = school.campuses.filter(is_active=True).order_by("name")
    if not request.user.is_superuser and membership.role not in {"admin", "headmaster"}:
        assigned_ids = CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True
        ).values_list("campus_id", flat=True)
        campuses = campuses.filter(pk__in=assigned_ids)
    requested = request.GET.get("campus", request.POST.get("campus", "")).strip()
    selected = campuses.filter(pk=requested).first() if requested.isdigit() else None
    if requested and selected is None:
        raise PermissionDenied("You do not have access to the selected campus.")
    return school, membership, campuses, selected


def _scoped_asset(request, pk, campuses):
    return get_object_or_404(
        AssetItem.objects.select_related("category", "campus"),
        pk=pk, campus__in=campuses, school=get_default_school()
    )


@login_required
def inventory_dashboard(request):
    school, membership, campuses, campus = _inventory_scope(request)
    categories = AssetCategory.objects.filter(school=school)
    assets = AssetItem.objects.filter(school=school, campus__in=campuses).select_related("category", "campus")
    movements = AssetMovement.objects.filter(school=school, campus__in=campuses).select_related("asset", "created_by")
    if campus:
        assets, movements = assets.filter(campus=campus), movements.filter(campus=campus)
    active_assets = assets.filter(is_active=True)
    summary = active_assets.aggregate(
        units=Sum("quantity"),
        value=Sum(ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=DecimalField(max_digits=16, decimal_places=2)))
    )
    low_stock = active_assets.filter(minimum_quantity__gt=0, quantity__lte=F("minimum_quantity"))
    return render(request, 'inventory/dashboard.html', {
        'categories': categories, 'assets': assets, 'school': school,
        'campuses': campuses, 'selected_campus': campus, 'movements': movements[:12],
        'asset_count': active_assets.count(), 'total_units': summary['units'] or 0,
        'stock_value': summary['value'] or 0, 'low_stock': low_stock,
    })


@login_required
def add_asset_category(request):
    school, membership, campuses, selected = _inventory_scope(request)
    form = AssetCategoryForm(request.POST or None, instance=AssetCategory(school=school))
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Asset category added.')
        return redirect('inventory:dashboard')
    return render(request, 'inventory/add_category.html', {'form': form, 'school': school})


@login_required
def add_asset_item(request):
    school, membership, campuses, selected = _inventory_scope(request)
    form = AssetItemForm(
        request.POST or None, instance=AssetItem(school=school),
        initial={'campus': selected.pk if selected else None},
    )
    form.fields['campus'].queryset = campuses
    form.fields['category'].queryset = AssetCategory.objects.filter(school=school)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            asset = form.save(commit=False)
            opening_quantity = asset.quantity
            asset.quantity = 0
            asset.save()
            if opening_quantity:
                AssetMovement.objects.create(
                    school=school, campus=asset.campus, asset=asset,
                    movement_type=AssetMovement.MovementType.OPENING,
                    quantity=opening_quantity, created_by=request.user,
                    notes="Opening quantity recorded when asset was created."
                )
                AssetItem.objects.filter(pk=asset.pk).update(quantity=opening_quantity)
        messages.success(request, 'Asset item added with an opening stock record.')
        return redirect('inventory:dashboard')
    return render(request, 'inventory/add_item.html', {'form': form, 'school': school, 'campuses': campuses})


@login_required
def edit_asset_item(request, pk):
    school, membership, campuses, selected = _inventory_scope(request)
    asset = _scoped_asset(request, pk, campuses)
    form = AssetDetailsForm(request.POST or None, instance=asset)
    form.fields['campus'].queryset = campuses
    form.fields['category'].queryset = AssetCategory.objects.filter(school=school)
    old_campus_id = asset.campus_id
    if request.method == 'POST' and form.is_valid():
        moving = form.cleaned_data['campus'].pk != old_campus_id
        with transaction.atomic():
            # Everything but the quantity comes from the form.
            current = AssetItem.objects.select_for_update().get(pk=asset.pk)
            if moving and AssetStocktakeLine.objects.filter(asset=current, stocktake__status="draft").exists():
                form.add_error("campus", "This asset is on an open stocktake. Post or cancel the stocktake before moving it.")
            else:
                movement = {
                    "school": school, "asset": current, "quantity": current.quantity,
                    "reference": "Campus transfer", "created_by": request.user,
                }
                if moving and current.quantity:
                    AssetMovement.objects.create(
                        campus=current.campus, movement_type=AssetMovement.MovementType.ADJUSTMENT_OUT,
                        notes=f"Moved to {form.cleaned_data['campus'].name}.", **movement,
                    )
                updated = form.save(commit=False)
                updated.quantity = current.quantity
                updated.save()
                if moving and current.quantity:
                    movement["asset"] = updated
                    AssetMovement.objects.create(
                        campus=updated.campus, movement_type=AssetMovement.MovementType.ADJUSTMENT_IN,
                        notes=f"Moved from {current.campus.name}.", **movement,
                    )
                messages.success(request, "Asset details updated. Quantity changes must be recorded as stock movements.")
                return redirect('inventory:dashboard')
    return render(request, 'inventory/edit_item.html', {'form': form, 'asset': asset})


@login_required
def record_asset_movement(request, pk):
    school, membership, campuses, selected = _inventory_scope(request)
    asset = _scoped_asset(request, pk, campuses)
    if not asset.is_active:
        messages.error(request, f"{asset.name} is archived. Mark it active again before moving stock.")
        return redirect('inventory:dashboard')
    form = AssetMovementForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        movement_type = form.cleaned_data['movement_type']
        quantity = form.cleaned_data['quantity']
        inbound = movement_type in {
            AssetMovement.MovementType.RECEIPT,
            AssetMovement.MovementType.RETURN,
            AssetMovement.MovementType.ADJUSTMENT_IN,
        }
        with transaction.atomic():
            locked = AssetItem.objects.select_for_update().get(pk=asset.pk)
            if not inbound and quantity > locked.quantity:
                form.add_error('quantity', f"Only {locked.quantity} unit(s) are currently available.")
            elif locked.movements.filter(
                movement_type=movement_type, quantity=quantity, created_by=request.user,
                reference=form.cleaned_data['reference'], notes=form.cleaned_data['notes'],
                created_at__gte=timezone.now() - timedelta(seconds=15),
            ).exists():
                form.add_error(None, "An identical movement was recorded a few seconds ago, so this one was not saved again. Give it its own reference if it is separate.")
            else:
                movement = form.save(commit=False)
                movement.school, movement.campus, movement.asset = school, locked.campus, locked
                movement.created_by = request.user
                movement.save()
                locked.quantity = locked.quantity + quantity if inbound else locked.quantity - quantity
                locked.save(update_fields=['quantity'])
                messages.success(request, "Stock movement recorded and quantity updated.")
                return redirect('inventory:dashboard')
    return render(request, 'inventory/movement_form.html', {'form': form, 'asset': asset})


@login_required
def asset_movement_history(request, pk):
    school, membership, campuses, selected = _inventory_scope(request)
    asset = _scoped_asset(request, pk, campuses)
    movements = asset.movements.select_related('created_by')
    return render(request, 'inventory/movement_history.html', {'asset': asset, 'movements': movements})

@login_required
def stocktakes(request):
    school, membership, campuses, selected = _inventory_scope(request)
    items=AssetStocktake.objects.filter(school=school,campus__in=campuses).select_related("campus","created_by")
    if selected:
        items=items.filter(campus=selected)
    return render(request,"inventory/stocktakes.html",{"stocktakes":items[:100]})


@login_required
def stocktake_start(request):
    school,membership,campuses,selected=_inventory_scope(request)
    form=AssetStocktakeForm(request.POST or None,instance=AssetStocktake(school=school,created_by=request.user),campuses=campuses,initial={"campus":selected.pk if selected else None,"stocktake_date":timezone.localdate()})
    if request.method=="POST" and form.is_valid():
        with transaction.atomic():
            stocktake=form.save()
            assets=AssetItem.objects.filter(school=school,campus=stocktake.campus,is_active=True)
            AssetStocktakeLine.objects.bulk_create([
                AssetStocktakeLine(stocktake=stocktake,asset=asset,system_quantity=asset.quantity,counted_quantity=asset.quantity)
                for asset in assets
            ])
        messages.success(request,"Physical stocktake created with current system quantities prefilled.")
        return redirect("inventory:stocktake_detail",pk=stocktake.pk)
    return render(request,"inventory/stocktake_form.html",{"form":form})


def _save_counts(request,lines):
    """Store the submitted physical counts; returns the problems found."""
    errors=[]
    for line in lines:
        raw=request.POST.get(f"counted_{line.pk}","").strip()
        try:
            counted=int(raw)
            if counted<0: raise ValueError
        except (TypeError,ValueError):
            errors.append(f"Enter a valid non-negative count for {line.asset.name}.")
            continue
        line.counted_quantity=counted
        line.notes=request.POST.get(f"notes_{line.pk}","").strip()[:240]
        try: line.save()
        except ValidationError as exc: errors.extend(exc.messages)
    return errors


@login_required
def stocktake_detail(request,pk):
    school,membership,campuses,selected=_inventory_scope(request)
    stocktake=get_object_or_404(AssetStocktake.objects.select_related("campus"),pk=pk,school=school,campus__in=campuses)
    lines=stocktake.lines.select_related("asset","asset__category")
    if request.method=="POST" and stocktake.status=="draft":
        errors=_save_counts(request,lines)
        if errors:
            for error in errors: messages.error(request,error)
        else:
            messages.success(request,"Physical counts saved. Review variances before posting.")
            return redirect("inventory:stocktake_detail",pk=stocktake.pk)
    return render(request,"inventory/stocktake_detail.html",{"stocktake":stocktake,"lines":lines})


@login_required
@require_POST
def stocktake_post(request,pk):
    school,membership,campuses,selected=_inventory_scope(request)
    with transaction.atomic():
        stocktake=get_object_or_404(AssetStocktake.objects.select_for_update(),pk=pk,school=school,campus__in=campuses,status="draft")
        lines=list(stocktake.lines.select_related("asset").select_for_update())
        # The page sends the counts on screen with the Post button, so typed
        # figures are never lost because Save was not pressed first.
        if any(key.startswith("counted_") for key in request.POST):
            errors=_save_counts(request,lines)
            if errors:
                for error in errors: messages.error(request,error)
                return redirect("inventory:stocktake_detail",pk=stocktake.pk)
        if not lines or any(line.counted_quantity is None for line in lines):
            messages.error(request,"Complete every physical count before posting this stocktake.")
            return redirect("inventory:stocktake_detail",pk=stocktake.pk)
        adjustments=[]
        for line in lines:
            asset=AssetItem.objects.select_for_update().get(pk=line.asset_id)
            variance=line.counted_quantity-line.system_quantity
            adjusted_quantity=asset.quantity+variance
            if adjusted_quantity<0:
                messages.error(request,f"Stocktake variance would make {asset.name} quantity negative.")
                return redirect("inventory:stocktake_detail",pk=stocktake.pk)
            adjustments.append((line,asset,variance,adjusted_quantity))
        for line,asset,variance,adjusted_quantity in adjustments:
            if variance:
                movement_type=AssetMovement.MovementType.ADJUSTMENT_IN if variance>0 else AssetMovement.MovementType.ADJUSTMENT_OUT
                AssetMovement.objects.create(
                    school=school,campus=asset.campus,asset=asset,movement_type=movement_type,
                    quantity=abs(variance),reference=f"ST-{stocktake.pk}",
                    notes=f"Physical count variance: snapshot {line.system_quantity}, counted {line.counted_quantity}.",
                    created_by=request.user,
                )
                asset.quantity=adjusted_quantity
                asset.save(update_fields=["quantity"])
        stocktake.status="posted"
        stocktake.posted_at=timezone.now()
        stocktake.save()
    messages.success(request,"Stocktake posted. Variances have been written to the movement ledger.")
    return redirect("inventory:stocktake_detail",pk=stocktake.pk)


@login_required
@require_POST
def stocktake_cancel(request,pk):
    """Discard a draft count. Nothing has reached the stock ledger yet."""
    school,membership,campuses,selected=_inventory_scope(request)
    stocktake=get_object_or_404(AssetStocktake,pk=pk,school=school,campus__in=campuses,status="draft")
    stocktake.delete()
    messages.success(request,"Draft stocktake cancelled. Stock quantities were not changed.")
    return redirect("inventory:stocktakes")
