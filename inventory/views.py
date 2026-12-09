from core.utils import get_default_school
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from .models import AssetCategory, AssetItem
from .forms import AssetCategoryForm, AssetItemForm
from schools.models import SchoolUser, CampusUserAssignment


def _inventory_scope(request):
    school = get_default_school()
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first() if school else None
    if not school or (membership is None and not request.user.is_superuser):
        raise PermissionDenied("You do not have access to this school's inventory.")

    campuses = school.campuses.filter(is_active=True).order_by("name")
    if not request.user.is_superuser and membership.role not in {"admin", "headmaster"}:
        assigned_ids = list(CampusUserAssignment.objects.filter(
            school_user=membership, is_active=True
        ).values_list("campus_id", flat=True))
        campuses = campuses.filter(pk__in=assigned_ids)

    requested = request.GET.get("campus", "").strip()
    selected = campuses.filter(pk=requested).first() if requested else None
    if requested and selected is None:
        raise PermissionDenied("You do not have access to the selected campus.")
    return school, membership, campuses, selected


@login_required
def inventory_dashboard(request):
    school, membership, campuses, campus = _inventory_scope(request)
    categories = AssetCategory.objects.filter(school=school)
    assets = AssetItem.objects.filter(school=school, campus__in=campuses).select_related(
        "category", "campus"
    )
    if campus:
        assets = assets.filter(campus=campus)
    return render(request, 'inventory/dashboard.html', {
        'categories': categories,
        'assets': assets,
        'school': school,
        'campuses': campuses,
        'selected_campus': campus,
    })


@login_required
def add_asset_category(request):
    school, membership, campuses, selected = _inventory_scope(request)
    if request.method == 'POST':
        form = AssetCategoryForm(request.POST)
        if form.is_valid():
            category = form.save(commit=False)
            category.school = school
            category.save()
            messages.success(request, 'Asset category added!')
            return redirect('inventory:dashboard')
    else:
        form = AssetCategoryForm()
    return render(request, 'inventory/add_category.html', {'form': form, 'school': school})


@login_required
def add_asset_item(request):
    school, membership, campuses, selected = _inventory_scope(request)
    if request.method == 'POST':
        form = AssetItemForm(request.POST)
    else:
        form = AssetItemForm(initial={'campus': selected.pk if selected else None})
    form.fields['campus'].queryset = campuses
    form.fields['category'].queryset = AssetCategory.objects.filter(school=school)

    if request.method == 'POST' and form.is_valid():
        from configcenter.services import get_effective_setting
        require_location = bool(get_effective_setting(
            key="inventory.require_asset_location", school=school
        )[0])
        require_condition = bool(get_effective_setting(
            key="inventory.require_asset_condition", school=school
        )[0])
        if require_location and not form.cleaned_data.get("location", "").strip():
            form.add_error("location", "A location is required by the Inventory settings.")
        if require_condition and not form.cleaned_data.get("condition", "").strip():
            form.add_error("condition", "An asset condition is required by the Inventory settings.")
        if not form.errors:
            asset = form.save(commit=False)
            asset.school = school
            asset.save()
            messages.success(request, 'Asset item added!')
            return redirect('inventory:dashboard')
    return render(request, 'inventory/add_item.html', {
        'form': form, 'school': school, 'campuses': campuses,
    })
