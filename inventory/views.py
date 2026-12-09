from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Sum, F, DecimalField, ExpressionWrapper
from django.shortcuts import get_object_or_404, redirect, render
from core.utils import get_default_school
from schools.models import SchoolUser, CampusUserAssignment
from .forms import AssetCategoryForm, AssetItemForm, AssetDetailsForm, AssetMovementForm
from .models import AssetCategory, AssetItem, AssetMovement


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
    selected = campuses.filter(pk=requested).first() if requested else None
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
    form = AssetCategoryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        category = form.save(commit=False)
        category.school = school
        category.save()
        messages.success(request, 'Asset category added.')
        return redirect('inventory:dashboard')
    return render(request, 'inventory/add_category.html', {'form': form, 'school': school})


@login_required
def add_asset_item(request):
    school, membership, campuses, selected = _inventory_scope(request)
    form = AssetItemForm(request.POST or None, initial={'campus': selected.pk if selected else None})
    form.fields['campus'].queryset = campuses
    form.fields['category'].queryset = AssetCategory.objects.filter(school=school)
    if request.method == 'POST' and form.is_valid():
        from configcenter.services import get_effective_setting
        require_location = bool(get_effective_setting(key="inventory.require_asset_location", school=school)[0])
        require_condition = bool(get_effective_setting(key="inventory.require_asset_condition", school=school)[0])
        if require_location and not form.cleaned_data.get("location", "").strip():
            form.add_error("location", "A location is required by the Inventory settings.")
        if require_condition and not form.cleaned_data.get("condition", "").strip():
            form.add_error("condition", "An asset condition is required by the Inventory settings.")
        if not form.errors:
            with transaction.atomic():
                asset = form.save(commit=False)
                opening_quantity = asset.quantity
                asset.quantity = 0
                asset.school = school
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
    if request.method == 'POST' and form.is_valid():
        updated = form.save(commit=False)
        updated.school = school
        updated.save()
        messages.success(request, "Asset details updated. Quantity changes must be recorded as stock movements.")
        return redirect('inventory:dashboard')
    return render(request, 'inventory/edit_item.html', {'form': form, 'asset': asset})


@login_required
def record_asset_movement(request, pk):
    school, membership, campuses, selected = _inventory_scope(request)
    asset = _scoped_asset(request, pk, campuses)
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
