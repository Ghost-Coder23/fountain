"""
Schools views - Public website and school management (single-tenancy mode)
"""
from datetime import date

from django.shortcuts import render, redirect, get_object_or_404
from django.views.generic import TemplateView, CreateView, ListView, UpdateView
from django.contrib.auth import login, authenticate
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.urls import reverse_lazy
from django import forms
from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.utils.crypto import get_random_string
from django.utils.decorators import method_decorator
from django.core.mail import send_mail
from django.core.exceptions import PermissionDenied
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST
from django.conf import settings
from django.views.decorators.csrf import ensure_csrf_cookie
import os

@ensure_csrf_cookie
def csrf_refresh(request):
    from django.http import JsonResponse
    from django.middleware.csrf import get_token
    return JsonResponse({'csrf_token': get_token(request)})

@require_GET
def service_worker(request):
    """Serves the Service Worker file"""
    sw_path = os.path.join(settings.BASE_DIR, 'sw.js')
    with open(sw_path, 'rb') as f:
        return HttpResponse(f.read(), content_type='application/javascript')

@require_GET
def manifest(request):
    """Serves the PWA Manifest file"""
    manifest_path = os.path.join(settings.BASE_DIR, 'manifest.json')
    with open(manifest_path, 'rb') as f:
        return HttpResponse(f.read(), content_type='application/json')

@require_GET
def offline_view(request):
    """Offline fallback page"""
    return render(request, 'offline.html')

@login_required
def offline_sync_page(request):
    """Page for managing offline sync operations"""
    return render(request, 'schools/offline_sync.html')

from core.utils import SchoolRoleMixin, password_setup_link, send_welcome_email, get_default_school
from .models import School, SchoolUser, SchoolRole, GalleryItem
from core.permissions import MODULES, ACTIONS, has_school_permission, school_permission_required
from audittrail.services import record_event
from .forms import SchoolRegistrationForm, SchoolBrandingForm, AddSchoolUserForm, ParentRegistrationForm, SchoolUserEditForm, SchoolUserSignatureForm

class HomeView(TemplateView):
    #Landing page for schools where theye register their schools and get the credential for their space
    template_name = 'schools/home.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['active_schools_count'] = School.objects.filter(status='active').count()
        context['features'] = [
            {
                'icon': 'bi-clipboard-check',
                'title': 'Academic Excellence',
                'description': 'Automated grading, custom report cards, and comprehensive student performance tracking.'
            },
            {
                'icon': 'bi-wallet2',
                'title': 'Financial Management',
                'description': 'Smart fee tracking, automated invoicing, and transparent financial reporting.'
            },
            {
                'icon': 'bi-person-badge',
                'title': 'Unified School Portal',
                'description': 'Single secure access point for staff, parents, and students with robust privacy.'
            },
            {
                'icon': 'bi-globe',
                'title': 'Private Workspace',
                'description': 'Your school operates on its own secure, professionally branded digital space.'
            },
            {
                'icon': 'bi-chat-left-text',
                'title': 'Seamless Communication',
                'description': 'Direct channels for announcements and real-time student progress updates.'
            },
            {
                'icon': 'bi-shield-lock',
                'title': 'Advanced Data Privacy',
                'description': 'State-of-the-art security protecting every aspect of your educational records.'
            },
            {
                'icon': 'bi-graph-up-arrow',
                'title': 'Intuitive Analytics',
                'description': 'Visualize enrollment trends and academic performance in one simple dashboard.'
            },
            {
                'icon': 'bi-hdd-stack',
                'title': 'Asset & Resource Control',
                'description': 'Efficiently manage school property, library resources, and inventory.'
            },
        ]
        return context


# class FeaturesView(TemplateView):
#     """Features page"""
#     template_name = 'schools/features.html'


# class PricingView(TemplateView):
#     """Pricing page"""
#     template_name = 'schools/pricing.html'


class ContactView(TemplateView):
    """Contact page"""
    template_name = 'schools/contact.html'

    def post(self, request, *args, **kwargs):
        full_name = request.POST.get('full_name', '').strip()
        email = request.POST.get('email', '').strip()
        message_text = request.POST.get('message', '').strip()

        if not full_name or not email or not message_text:
            messages.error(request, 'Please fill in all contact form fields.')
            return self.get(request, *args, **kwargs)

        recipient_list = ['bsoftdgital@gmail.com']
        subject = f'Contact message from {full_name}'
        body = (
            f'You have received a new contact form submission.\n\n'
            f'Name: {full_name}\n'
            f'Email: {email}\n\n'
            f'Message:\n{message_text}\n'
        )

        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=recipient_list,
                fail_silently=False,
            )
            messages.success(request, 'Your message has been sent. Thank you!')
        except Exception:
            messages.error(request, 'Your message could not be sent. Please try again later.')

        return self.get(request, *args, **kwargs)



class PrivacyPolicyView(TemplateView):
    """Privacy policy page"""
    template_name = 'schools/privacy_policy.html'


class TermsAndConditionsView(TemplateView):
    """Terms and conditions page"""
    template_name = 'schools/terms_and_conditions.html'


# class SchoolRegistrationView(CreateView):
#     """School self-registration view"""
#     model = School
#     form_class = SchoolRegistrationForm
#     template_name = 'schools/register_school.html'
#     success_url = reverse_lazy('registration_pending')

#     def form_valid(self, form):
#         try:
#             with transaction.atomic():
#                 # Create school
#                 school = form.save(commit=False)
#                 school.status = 'active'
#                 # Use headmaster email as the primary school contact during registration
#                 school.email = form.cleaned_data['headmaster_email']
#                 school.save()

#                 # Create headmaster user
#                 user = User.objects.create_user(
#                     username=form.cleaned_data['headmaster_email'],
#                     email=form.cleaned_data['headmaster_email'],
#                     password=form.cleaned_data['headmaster_password'],
#                     first_name=form.cleaned_data['headmaster_first_name'],
#                     last_name=form.cleaned_data['headmaster_last_name']
#                 )

#                 # Create SchoolUser link
#                 SchoolUser.objects.create(
#                     user=user,
#                     school=school,
#                     role='headmaster',
#                     is_active=True
#                 )

#                 messages.success(
#                     self.request, 
#                     f'Registration successful! Your school "{school.name}" is ready.'
#                 )

#                 # Auto-login the new headmaster
#                 auth_user = authenticate(
#                     self.request,
#                     username=user.username,
#                     password=form.cleaned_data['headmaster_password']
#                 )
#                 if auth_user:
#                     login(self.request, auth_user)

#                 return redirect('dashboard')

#         except Exception as e:
#             messages.error(self.request, f'Registration failed: {str(e)}')
#             return self.form_invalid(form)


# School Admin Views (require login and school membership)
@method_decorator(login_required, name='dispatch')
class DashboardView(TemplateView):
    """Legacy dashboard endpoint; forwards to unified analytics dashboard"""
    template_name = 'schools/dashboard.html'

    def get(self, request, *_, **__):
        # Single source of truth for role-based dashboards lives in analytics.views.dashboard
        return redirect('analytics:dashboard')


@method_decorator(login_required, name='dispatch')
class SchoolSettingsView(UpdateView):
    """School branding and settings (admin/headmaster only)"""
    model = School
    form_class = SchoolBrandingForm
    template_name = 'schools/school_settings.html'
    success_url = reverse_lazy('school_settings')

    def get_object(self):
        return get_default_school()

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if self.request.method in ("POST", "PUT"):
            kwargs["files"] = self.request.FILES
        return kwargs

    def dispatch(self, request, *args, **kwargs):
        school = get_default_school()
        if not school:
            raise PermissionDenied("No school workspace is configured.")
        if not has_school_permission(request.user, "settings", "edit", school):
            raise PermissionDenied("Your school role does not allow changing school settings.")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        old_values = {
            field: getattr(self.object, field, None)
            for field in form.changed_data
        }
        response = super().form_valid(form)
        from academics.education_setup import configure_school_education
        configure_school_education(self.object, form.cleaned_data["education_types"])
        changes = {
            field: {"before": old_values.get(field), "after": form.cleaned_data.get(field)}
            for field in form.changed_data
        }
        record_event(
            school=self.object, actor=self.request.user, action="update",
            module="settings", summary="Updated school and academic settings",
            obj=self.object, changes=changes, request=self.request,
        )
        messages.success(self.request, 'School settings updated successfully!')
        return response


def _is_school_admin(user, school):
    return bool(
        user.is_superuser or SchoolUser.objects.filter(
            user=user, school=school, is_active=True,
            role__in=['admin', 'headmaster']
        ).exists()
    )


@method_decorator(login_required, name='dispatch')
@method_decorator(school_permission_required('users', 'read'), name='dispatch')
class UserManagementView(ListView):
    """Manage school users"""
    model = SchoolUser
    template_name = 'schools/user_management.html'
    context_object_name = 'users'

    def get_queryset(self):
        school = get_default_school()
        return SchoolUser.objects.filter(
            school=school
        ).select_related('user').order_by('role', 'user__last_name')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['school'] = get_default_school()
        context['can_manage_roles'] = self.request.user.is_superuser or SchoolUser.objects.filter(user=self.request.user, school=context['school'], is_active=True, role__in=['admin', 'headmaster']).exists()
        context['can_add_users'] = has_school_permission(self.request.user, 'users', 'create', context['school'])
        context['can_edit_users'] = has_school_permission(self.request.user, 'users', 'edit', context['school'])
        context['add_user_form'] = AddSchoolUserForm(school=context['school'])
        return context


def _report_form_errors(request, form, prefix):
    """Explain a rejected form on pages that redirect back to a list."""
    details = " ".join(
        error if field == '__all__' else f"{form.fields[field].label or field.replace('_', ' ').capitalize()}: {error}"
        for field, errors in form.errors.items() for error in errors
    )
    messages.error(request, f"{prefix} {details}")


def _blocked_member_change(request, school, school_user, *, role=None, is_active=True):
    """Explain why an access change must be refused, or return an empty string."""
    admin_roles = {'admin', 'headmaster'}
    if not _is_school_admin(request.user, school) and (
        school_user.role in admin_roles or school_user.user.is_superuser
    ):
        raise PermissionDenied('Only a school administrator can change an administrator account.')
    keeps_admin = is_active and (role or school_user.role) in admin_roles
    if not (school_user.is_active and school_user.role in admin_roles) or keeps_admin:
        return ""
    if school_user.user_id == request.user.pk and not request.user.is_superuser:
        return "You cannot remove your own administrator access. Ask another administrator to do it."
    if not SchoolUser.objects.filter(
        school=school, is_active=True, user__is_active=True, role__in=admin_roles
    ).exclude(pk=school_user.pk).exists():
        return "This is the school's only active administrator. Appoint another administrator first."
    return ""


@login_required
@school_permission_required('users', 'create')
def add_school_user(request):
    """Add a new user to the school or link an existing one"""
    if request.method == 'POST':
        school = get_default_school()
        form = AddSchoolUserForm(request.POST, school=school)
        if form.is_valid():
            if form.cleaned_data['role'] in {'admin', 'headmaster'} and not _is_school_admin(request.user, school):
                raise PermissionDenied('Only a school administrator can assign administrator roles.')
            email = form.cleaned_data['email']
            role = form.cleaned_data['role']

            # Check if user already exists
            user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
            is_new_user = user is None
            if is_new_user:
                # Nobody learns this password: the person replaces it through the
                # link. It must exist because "forgot password" skips accounts
                # without one.
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=get_random_string(24),
                    first_name=form.cleaned_data['first_name'],
                    last_name=form.cleaned_data['last_name']
                )

            # Create SchoolUser membership
            school_user = SchoolUser.objects.create(
                user=user,
                school=school,
                role=role,
                is_active=True
            )
            record_event(
                school=school, actor=request.user, action="create",
                module="access-control",
                summary=f"Added {user.get_full_name() or user.username} to the school",
                obj=school_user,
                changes={
                    "role": {"before": None, "after": role},
                    "is_active": {"before": None, "after": True},
                    "custom_role_id": {"before": None, "after": None},
                },
                request=request,
            )

            # Send welcome/notification email
            emailed = send_welcome_email(request, user, school, is_new_user=is_new_user)

            messages.success(request, f"User {user.get_full_name()} added to {school.name}!")
            if is_new_user and not emailed:
                messages.warning(
                    request,
                    f"The welcome email could not be delivered. Give {user.get_full_name()} this "
                    f"one-time link to choose a password: {password_setup_link(request, user)}",
                )
            return redirect('user_management')
        _report_form_errors(request, form, "The user was not added.")

    return redirect('user_management')


@login_required
@school_permission_required('users', 'edit')
def school_user_edit(request, pk):
    """Edit school user details"""
    school = get_default_school()
    school_user = get_object_or_404(SchoolUser, pk=pk, school=school)
    
    class UserForm(forms.Form):
        first_name = forms.CharField()
        last_name = forms.CharField()
        email = forms.EmailField()

        def clean_email(self):
            email = self.cleaned_data['email'].strip()
            if User.objects.filter(email__iexact=email).exclude(pk=school_user.user_id).exists():
                raise forms.ValidationError("Another account already uses this email address.")
            return email

    # Validating the form writes the submitted values onto school_user, so the
    # values to audit and to check against have to be read first.
    stored_member = SchoolUser.objects.select_related('user').get(pk=school_user.pk)
    previous_values = {
        "role": stored_member.role,
        "custom_role_id": str(stored_member.custom_role_id) if stored_member.custom_role_id else None,
        "is_active": stored_member.is_active,
        "first_name": stored_member.user.first_name,
        "last_name": stored_member.user.last_name,
        "email": stored_member.user.email,
    }
    _blocked_member_change(request, school, stored_member)

    if request.method == 'POST':
        user_form = UserForm(request.POST)
        school_user_form = SchoolUserEditForm(request.POST, instance=school_user, school=school)
        
        if user_form.is_valid() and school_user_form.is_valid():
            blocked = _blocked_member_change(
                request, school, stored_member,
                role=school_user_form.cleaned_data['role'],
                is_active=school_user_form.cleaned_data['is_active'],
            )
            if blocked:
                messages.error(request, blocked)
                return redirect('user_edit', pk=school_user.pk)
            if not _is_school_admin(request.user, school):
                requested_role = school_user_form.cleaned_data['role']
                requested_custom_role = school_user_form.cleaned_data['custom_role']
                if requested_role in {'admin', 'headmaster'} or (requested_custom_role.pk if requested_custom_role else None) != stored_member.custom_role_id:
                    raise PermissionDenied('Only a school administrator can assign administrator or custom permission roles.')
            # Update user
            school_user.user.first_name = user_form.cleaned_data['first_name']
            school_user.user.last_name = user_form.cleaned_data['last_name']
            school_user.user.email = user_form.cleaned_data['email']
            school_user.user.save()
            
            school_user_form.save()
            current_values = {
                "role": school_user.role,
                "custom_role_id": str(school_user.custom_role_id) if school_user.custom_role_id else None,
                "is_active": school_user.is_active,
                "first_name": school_user.user.first_name,
                "last_name": school_user.user.last_name,
                "email": school_user.user.email,
            }
            changes = {
                key: {"before": previous_values[key], "after": current_values[key]}
                for key in previous_values
                if previous_values[key] != current_values[key]
            }
            if changes:
                access_changed = any(key in changes for key in ("role", "custom_role_id", "is_active"))
                record_event(
                    school=school, actor=request.user,
                    action="access" if access_changed else "update",
                    module="access-control",
                    summary=f"Updated school access for {school_user.user.get_full_name() or school_user.user.username}",
                    obj=school_user, changes=changes, request=request,
                )
            messages.success(request, f'User {school_user.user.get_full_name()} updated successfully!')
            return redirect('user_management')
    else:
        user_form = UserForm(initial={
            'first_name': school_user.user.first_name,
            'last_name': school_user.user.last_name,
            'email': school_user.user.email,
        })
        school_user_form = SchoolUserEditForm(instance=school_user, school=school)
    
    context = {
        'school_user': school_user,
        'user_form': user_form,
        'school_user_form': school_user_form,
        'school': school,
        'can_issue_password_link': _is_school_admin(request.user, school) and not stored_member.user.is_superuser,
    }
    return render(request, 'schools/user_edit.html', context)


@login_required
@require_POST
def school_user_password_link(request, pk):
    """Give an administrator a one-time link for a person who cannot sign in."""
    school = get_default_school()
    if not _is_school_admin(request.user, school):
        raise PermissionDenied('Only a school administrator can issue password links.')
    school_user = get_object_or_404(SchoolUser.objects.select_related('user'), pk=pk, school=school)
    person = school_user.user
    if person.is_superuser:
        raise PermissionDenied('Platform administrator passwords are not managed by the school.')
    if not (school_user.is_active and person.is_active):
        messages.error(request, "Reactivate this account before issuing a password link.")
        return redirect('user_edit', pk=school_user.pk)
    record_event(
        school=school, actor=request.user, action="access", module="access-control",
        summary=f"Issued a password link for {person.get_full_name() or person.username}",
        obj=school_user, request=request,
    )
    messages.success(
        request,
        f"One-time link for {person.get_full_name() or person.username} to choose a new password "
        f"(share it only with them): {password_setup_link(request, person)}",
    )
    return redirect('user_edit', pk=school_user.pk)


@login_required
@require_POST
@school_permission_required('users', 'delete')
def school_user_deactivate(request, pk):
    """Toggle school user active status"""
    school = get_default_school()
    school_user = get_object_or_404(SchoolUser, pk=pk, school=school)

    blocked = _blocked_member_change(request, school, school_user, is_active=not school_user.is_active)
    if blocked:
        messages.error(request, blocked)
        return redirect('user_management')
    previous_active = school_user.is_active
    school_user.is_active = not school_user.is_active
    action = 'deactivated' if not school_user.is_active else 'reactivated'
    school_user.save(update_fields=("is_active", "updated_at"))
    record_event(
        school=school, actor=request.user,
        action="deactivate" if previous_active else "activate",
        module="access-control",
        summary=f"{action.title()} school access for {school_user.user.get_full_name() or school_user.user.username}",
        obj=school_user,
        changes={"is_active": {"before": previous_active, "after": school_user.is_active}},
        request=request,
    )
    messages.success(request, f"User {school_user.user.get_full_name()} {action} successfully!")
    return redirect('user_management')



class ParentRegistrationView(CreateView):
    """Parent self-registration view"""
    form_class = ParentRegistrationForm
    template_name = 'schools/parent_register.html'
    success_url = reverse_lazy('home')

    def dispatch(self, request, *args, **kwargs):
        school = get_default_school()
        if not school:
            messages.error(request, "School not found.")
            return redirect('home')
        
        if not school.parent_registration_enabled:
            messages.error(request, "Parent self-registration is currently disabled for this school.")
            return redirect('home')

        # Check token if registration_token is set
        token = request.GET.get('token')
        if school.registration_token and token != school.registration_token:
            messages.error(request, "Invalid or expired registration link.")
            return redirect('home')

        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if 'instance' in kwargs:
            kwargs.pop('instance')
        kwargs['school'] = get_default_school()
        return kwargs



    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['school'] = get_default_school()
        return context

    def form_valid(self, form):
        school = get_default_school()
        email = form.cleaned_data['parent_email']
        from academics.models import Student, ParentStudentLink
        student = Student.objects.get(
            school=school,
            admission_number=form.cleaned_data['student_admission'],
            is_active=True, is_deleted=False,
        )

        with transaction.atomic():
            # Check if user already exists or is logged in
            if self.request.user.is_authenticated:
                user = self.request.user
                is_new_user = False
            else:
                user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
                is_new_user = False
                
                if not user:
                    is_new_user = True
                    # Create user
                    user = User.objects.create_user(
                        username=email,
                        email=email,
                        password=form.cleaned_data['password1'],
                        first_name=form.cleaned_data['parent_first_name'],
                        last_name=form.cleaned_data['parent_last_name']
                    )

            # Create or get SchoolUser membership
            parent_membership, created = SchoolUser.objects.get_or_create(
                user=user,
                school=school,
                defaults={'role': 'parent', 'is_active': True}
            )

            # Explicitly link parent to selected child.
            ParentStudentLink.objects.get_or_create(
                school=school,
                parent=parent_membership,
                student=student,
                defaults={'relationship': 'parent'},
            )

            # Auto-link additional children sharing the same parent email in this school.
            sibling_students = Student.objects.filter(
                school=school,
                parent_email__iexact=user.email,
                is_active=True,
            ).exclude(pk=student.pk)
            linked_count = 1
            for sibling in sibling_students:
                _, created_link = ParentStudentLink.objects.get_or_create(
                    school=school,
                    parent=parent_membership,
                    student=sibling,
                    defaults={'relationship': 'parent'},
                )
                if created_link:
                    linked_count += 1

        if is_new_user:
            send_welcome_email(self.request, user, school, is_new_user=True)

        messages.success(
            self.request,
            f'Welcome {user.get_full_name()}! Your account is linked to {linked_count} child record(s).'
        )

        # Auto-login the new parent if not already logged in
        if not self.request.user.is_authenticated and is_new_user:
            user = authenticate(self.request, username=user.username, password=form.cleaned_data['password1'])
            if user:
                login(self.request, user)
        
        return redirect('dashboard')


@login_required
def upload_signature(request):
    school = get_default_school()
    school_user = get_object_or_404(SchoolUser, user=request.user, school=school)
    if request.method == 'POST':
        form = SchoolUserSignatureForm(request.POST, request.FILES, instance=school_user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Signature uploaded successfully!')
            if has_school_permission(request.user, "settings", "edit", school):
                return redirect('school_settings')
            return redirect('workspace')
    else:
        form = SchoolUserSignatureForm(instance=school_user)
    return render(request, 'schools/upload_signature.html', {'form': form, 'school': school})


import qrcode
import io
from django.urls import reverse
from django.http import HttpResponse

@login_required
def registration_qr_code(request):
    """Generates a QR code for parent registration for authorised school admins."""
    school = get_default_school()
    if not school:
        return HttpResponse("School not found", status=404)
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if not request.user.is_superuser and (
        membership is None or membership.role not in {"admin", "headmaster"}
    ):
        raise PermissionDenied("Only school administrators can access the parent registration QR code.")
    
    # Construct the registration URL
    base_url = request.build_absolute_uri(reverse('parent_register'))
    registration_url = f"{base_url}?token={school.registration_token}"
    
    # Generate QR code
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_L,
        box_size=10,
        border=4,
    )
    qr.add_data(registration_url)
    qr.make(fit=True)

    img = qr.make_image(fill_color="black", back_color="white")
    
    # Save image to a bytes buffer
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return HttpResponse(buffer.getvalue(), content_type="image/png")


@login_required
@require_POST
def toggle_registration(request):
    """Toggles parent self-registration status"""
    school = get_default_school()
    # Only headmaster or admin can toggle
    if not _is_school_admin(request.user, school):
        messages.error(request, "You do not have permission to perform this action.")
        return redirect('school_settings')

    school.parent_registration_enabled = not school.parent_registration_enabled
    school.save()
    
    status = "enabled" if school.parent_registration_enabled else "disabled"
    messages.success(request, f"Parent registration has been {status}.")
    return redirect('school_settings')


@login_required
@require_POST
def regenerate_registration_token(request):
    """Regenerates the parent registration token (invalidates old QR codes)"""
    school = get_default_school()
    if not _is_school_admin(request.user, school):
        messages.error(request, "You do not have permission to perform this action.")
        return redirect('school_settings')

    school.regenerate_registration_token()
    messages.success(request, "Registration token has been regenerated. Old QR codes are now invalid.")
    return redirect('school_settings')


@require_GET
@cache_control(max_age=0, no_cache=True, no_store=True, must_revalidate=True)
def service_worker_cleanup(_request):
    """
    Legacy SW cleanup endpoint.
    Keeps /sw.js available so browsers with older PWA registrations can fetch
    this script, clear old caches, and unregister themselves.
    """
    content = """
self.addEventListener('install', event => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.map(key => caches.delete(key))))
      .then(() => self.registration.unregister())
      .then(() => self.clients.matchAll({ type: 'window' }))
      .then(clients => {
        clients.forEach(client => client.navigate(client.url));
      })
  );
});
"""
    return HttpResponse(content, content_type='application/javascript')


import subprocess
import tempfile
from datetime import datetime

@login_required
def data_backup(request):
    """
    Creates a database backup and allows users to download it.
    Only accessible to headmaster and admin.
    """
    school = get_default_school()
    membership = SchoolUser.objects.filter(user=request.user, school=school, is_active=True).first()
    
    if not membership or membership.role not in ['headmaster', 'admin']:
        messages.error(request, "You don't have permission to perform this action.")
        return redirect('dashboard')
    
    try:
        # Create a temporary file for the backup
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_filename = f'educore_backup_{timestamp}.sql'
        backup_path = os.path.join(tempfile.gettempdir(), backup_filename)
        
        # Get database settings
        db_settings = settings.DATABASES['default']
        
        if db_settings['ENGINE'] == 'django.db.backends.sqlite3':
            # SQLite backup: just copy the file
            import shutil
            shutil.copy(db_settings['NAME'], backup_path)
            backup_filename = f'educore_backup_{timestamp}.sqlite3'
        elif db_settings['ENGINE'] == 'django.db.backends.postgresql':
            # PostgreSQL backup using pg_dump
            pg_dump_cmd = [
                'pg_dump',
                '-h', db_settings.get('HOST', 'localhost'),
                '-p', str(db_settings.get('PORT', '5432')),
                '-U', db_settings['USER'],
                db_settings['NAME']
            ]
            env = os.environ.copy()
            env['PGPASSWORD'] = db_settings['PASSWORD']
            
            with open(backup_path, 'w') as f:
                subprocess.run(pg_dump_cmd, stdout=f, env=env, check=True)
        else:
            messages.error(request, "Backup not supported for current database engine.")
            return redirect('dashboard')
        
        # Serve the file as download
        with open(backup_path, 'rb') as f:
            response = HttpResponse(f.read(), content_type='application/octet-stream')
            response['Content-Disposition'] = f'attachment; filename="{backup_filename}"'
        
        # Clean up temporary file
        os.remove(backup_path)
        
        messages.success(request, "Backup created successfully!")
        return response
        
    except Exception as e:
        messages.error(request, f"Backup failed: {str(e)}")
        return redirect('dashboard')


# class GalleryListView(ListView):
#     """Gallery page showing global showcase items"""
#     model = GalleryItem
#     template_name = 'schools/gallery.html'
#     context_object_name = 'gallery_items'

#     def get_queryset(self):
#         # Show only global items (those not tied to any school)
#         return GalleryItem.objects.filter(school__isnull=True)

#     def get_context_data(self, **kwargs):
#         context = super().get_context_data(**kwargs)
#         context['school'] = get_default_school()
#         return context

def _school_admin_required(view_func):
    from functools import wraps
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        school = get_default_school()
        if not request.user.is_superuser and not SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True,
            role__in=['admin', 'headmaster']
        ).exists():
            raise PermissionDenied("Only school administrators can manage role definitions.")
        return view_func(request, *args, **kwargs)
    return wrapped


@login_required
def access_control(request):
    """Central school access-control workspace for administrators."""
    school = get_default_school()
    if not _is_school_admin(request.user, school):
        raise PermissionDenied("Only school administrators can manage access control.")

    from core.models import ModuleDefinition, SchoolModule
    from core.services import ensure_core_modules
    from schools.models import Campus

    ensure_core_modules(school)
    installations = {
        item.module_id: item
        for item in SchoolModule.objects.filter(
            school=school, is_installed=True
        ).select_related("module")
    }
    module_rows = []
    for module in ModuleDefinition.objects.filter(is_listed=True).order_by("sort_order", "name"):
        installation = installations.get(module.pk)
        if not installation:
            continue
        module_rows.append({
            "module": module,
            "installation": installation,
            "allowed_roles": installation.allowed_roles,
        })

    return render(request, "schools/access_control.html", {
        "school": school,
        "module_rows": module_rows,
        "role_choices": SchoolUser.ROLE_CHOICES,
        "roles": SchoolRole.objects.filter(school=school).prefetch_related("members"),
        "members": SchoolUser.objects.filter(school=school, is_active=True).select_related(
            "user", "custom_role"
        ).order_by("role", "user__last_name", "user__first_name"),
        "campuses": Campus.objects.filter(school=school, is_active=True),
        "active_user_count": SchoolUser.objects.filter(school=school, is_active=True).count(),
        "installed_app_count": len(installations),
    })


@login_required
@_school_admin_required
def school_roles(request):
    """List custom permission profiles for the active school."""
    school = get_default_school()
    roles = SchoolRole.objects.filter(school=school).prefetch_related('members')
    return render(request, 'schools/roles.html', {'school': school, 'roles': roles})

@login_required
@_school_admin_required
def school_role_edit(request, pk=None):
    """Create or update a role with application/action-level permissions."""
    school = get_default_school()
    role = get_object_or_404(SchoolRole, pk=pk, school=school) if pk else None
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        description = request.POST.get('description', '').strip()
        duplicate = SchoolRole.objects.filter(school=school, name__iexact=name)
        if role: duplicate = duplicate.exclude(pk=role.pk)
        if not name:
            messages.error(request, 'Give this role a name before saving.')
        elif duplicate.exists():
            messages.error(request, 'A role with that name already exists.')
        else:
            permissions = {}
            for module in MODULES:
                permissions[module['key']] = {action['key']: request.POST.get('perm__' + module['key'] + '__' + action['key']) == 'on' for action in ACTIONS}
            is_new_role = role is None
            previous_name = role.name if role else ""
            previous_permissions = role.permissions if role else {}
            changed_modules = sorted(
                module_key for module_key in set(previous_permissions) | set(permissions)
                if previous_permissions.get(module_key, {}) != permissions.get(module_key, {})
            )
            if role is None: role = SchoolRole(school=school, created_by=request.user)
            role.name, role.description, role.permissions = name, description, permissions
            role.save()
            record_event(
                school=school,
                actor=request.user,
                action="create" if is_new_role else "access",
                module="access-control",
                summary=("Created" if is_new_role else "Updated") + f" permission role: {role.name}",
                obj=role,
                changes={
                    "name": {"before": previous_name, "after": role.name},
                    "permission_modules_changed": changed_modules,
                },
                request=request,
            )
            messages.success(request, role.name + ' permissions saved.')
            return redirect('school_roles')
    selected = role.permissions if role else {}
    module_rows = []
    for module in MODULES:
        module_permissions = selected.get(module["key"], {})
        module_rows.append(dict(module, actions=[dict(action, checked=bool(module_permissions.get(action["key"], module_permissions.get("read", False) if action["key"] == "access" else False))) for action in ACTIONS]))
    return render(request, 'schools/role_edit.html', {'school': school, 'role': role, 'modules': module_rows})

@login_required
@_school_admin_required
def school_role_toggle(request, pk):
    if request.method != 'POST':
        raise PermissionDenied('Use the role action form to change role status.')
    school = get_default_school()
    role = get_object_or_404(SchoolRole, pk=pk, school=school)
    was_active = role.is_active
    role.is_active = not role.is_active
    role.save(update_fields=['is_active', 'updated_at'])
    record_event(
        school=school,
        actor=request.user,
        action="access",
        module="access-control",
        summary=f"{'Activated' if role.is_active else 'Deactivated'} permission role: {role.name}",
        obj=role,
        changes={"is_active": {"before": was_active, "after": role.is_active}},
        request=request,
    )
    messages.success(request, role.name + (' is now active.' if role.is_active else ' is now inactive.'))
    return redirect('school_roles')
