from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied,ValidationError
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_POST
from core.services import user_can_access_module
from core.utils import get_default_school
from schools.models import Campus,SchoolUser
from .forms import DisciplineCaseForm,InterventionForm
from .models import DisciplineCase,DisciplineIntervention

def _scope(request):
 school=get_default_school()
 if not school or not user_can_access_module(user=request.user,school=school,module_key="discipline"):
  raise PermissionDenied("Discipline & Safeguarding is not active or you do not have access.")
 member=SchoolUser.objects.filter(user=request.user,school=school,is_active=True).first()
 if not request.user.is_superuser and (not member or member.role not in {"admin","headmaster"}):
  raise PermissionDenied("Discipline records are restricted to authorised school administrators.")
 return school,Campus.objects.filter(school=school,is_active=True)

@login_required
def dashboard(request):
 school,campuses=_scope(request)
 cases=DisciplineCase.objects.filter(school=school,campus__in=campuses).select_related("student__user","campus","reported_by")
 return render(request,"discipline/dashboard.html",{"open_count":cases.exclude(status="resolved").count(),"critical_count":cases.filter(severity="critical").exclude(status="resolved").count(),"recent_cases":cases[:20]})

@login_required
def case_add(request):
 school,campuses=_scope(request)
 form=DisciplineCaseForm(request.POST or None,school=school,campuses=campuses)
 if request.method=="POST" and form.is_valid():
  case=form.save(commit=False);case.school=school;case.reported_by=request.user;case.restricted=True
  try:case.save()
  except ValidationError as exc:form.add_error(None,exc)
  else:
   messages.success(request,"Restricted discipline case recorded.")
   return redirect("discipline:case_detail",pk=case.pk)
 return render(request,"discipline/form.html",{"form":form,"title":"Record discipline case","back_url":"discipline:dashboard"})

@login_required
def case_detail(request,pk):
 school,campuses=_scope(request)
 case=get_object_or_404(DisciplineCase.objects.select_related("student__user","campus","reported_by").prefetch_related("interventions__assigned_to"),pk=pk,school=school,campus__in=campuses)
 form=InterventionForm()
 form.fields["assigned_to"].queryset=get_user_model().objects.filter(pk__in=SchoolUser.objects.filter(school=school,is_active=True).values_list("user_id",flat=True))
 return render(request,"discipline/detail.html",{"case":case,"intervention_form":form})

@login_required
def intervention_add(request,pk):
 school,campuses=_scope(request)
 case=get_object_or_404(DisciplineCase,pk=pk,school=school,campus__in=campuses)
 form=InterventionForm(request.POST or None)
 form.fields["assigned_to"].queryset=get_user_model().objects.filter(pk__in=SchoolUser.objects.filter(school=school,is_active=True).values_list("user_id",flat=True))
 if request.method=="POST" and form.is_valid():
  item=form.save(commit=False);item.case=case
  try:item.save()
  except ValidationError as exc:form.add_error(None,exc)
  else:
   messages.success(request,"Intervention added.")
   return redirect("discipline:case_detail",pk=case.pk)
 return render(request,"discipline/detail.html",{"case":case,"intervention_form":form})

@login_required
@require_POST
def case_resolve(request,pk):
 school,campuses=_scope(request)
 case=get_object_or_404(DisciplineCase,pk=pk,school=school,campus__in=campuses)
 case.status="resolved";case.resolved_at=timezone.now();case.resolution_notes=request.POST.get("resolution_notes","").strip()
 try:case.save()
 except ValidationError as exc:messages.error(request," ".join(exc.messages))
 else:messages.success(request,"Case marked as resolved.")
 return redirect("discipline:case_detail",pk=case.pk)

@login_required
@require_POST
def guardian_contact_record(request,pk):
 school,campuses=_scope(request)
 case=get_object_or_404(DisciplineCase,pk=pk,school=school,campus__in=campuses)
 case.guardian_notified=True
 case.guardian_notified_at=timezone.now()
 case.save()
 messages.success(request,"Guardian contact recorded. This records contact only; it does not send a message.")
 return redirect("discipline:case_detail",pk=case.pk)
