"""
Results views - Marks entry, approval, and management
FIXED:
  - ResultEntryView.get_context_data no longer calls StudentResult.objects.create()
    during a GET request. Creating DB records on GET breaks offline because the
    GET is served from SW cache — so when the offline POST is replayed, the result
    IDs don't exist and every student is silently skipped.
  - ResultEntryView.post now uses get_or_create so it works whether the GET
    was served live or from cache.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, DetailView, TemplateView
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.db import transaction
import math

from core.utils import SchoolRoleMixin, school_role_required, get_default_school
from core.permissions import has_school_permission, school_permission_required
from core.services import user_can_access_module
from django.core.exceptions import PermissionDenied
from .models import Term, GradeScale, StudentResult, StudentResultComponent, TermSummary, AssessmentComponent
from .access import can_enter_marks, get_marks_assignments
from .forms import TermForm, GradeScaleForm, StudentResultForm, BulkResultEntryForm, TermApprovalForm, AssessmentComponentForm
from academics.models import Student, Subject, ClassSection, AcademicYear
from schools.campus_services import get_accessible_campuses
from notifications.utils import log_activity
from reports.access import has_learner_report_access

MARKS_ASSIGNMENT_ERROR = (
    "You can only enter marks for classes and subjects assigned to you. "
    "Ask an administrator to update your teaching assignments."
)


@method_decorator(login_required, name='dispatch')
class TermListView(SchoolRoleMixin, ListView):
    model = Term
    template_name = 'results/term_list.html'
    context_object_name = 'terms'
    required_roles = ['headmaster', 'admin', 'senior']

    def get_queryset(self):
        campuses = get_accessible_campuses(self.request.user, get_default_school())
        queryset = Term.objects.filter(
            academic_year__school=get_default_school(),
            academic_year__campus__in=campuses,
        ).select_related('academic_year', 'academic_year__campus')
        requested_campus = self.request.GET.get('campus')
        if requested_campus:
            selected = next(
                (campus for campus in campuses if str(campus.pk) == str(requested_campus)),
                None,
            )
            queryset = queryset.filter(academic_year__campus=selected) if selected else queryset.none()
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['campuses'] = get_accessible_campuses(
            self.request.user, get_default_school()
        )
        context['selected_campus'] = self.request.GET.get('campus', '')
        return context


@method_decorator(login_required, name='dispatch')
class TermCreateView(SchoolRoleMixin, CreateView):
    model = Term
    form_class = TermForm
    template_name = 'results/term_form.html'
    success_url = reverse_lazy('results:term_list')
    required_roles = ['headmaster', 'admin', 'senior']

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if hasattr(form, 'fields') and 'academic_year' in form.fields:
            campuses = get_accessible_campuses(self.request.user, get_default_school())
            form.fields['academic_year'].queryset = AcademicYear.objects.filter(
                school=get_default_school(), campus__in=campuses
            )
        return form

    def form_valid(self, form):
        # If this term is set as current, unset all other terms in the academic year
        if form.cleaned_data.get('is_current'):
            Term.objects.filter(
                academic_year=form.cleaned_data['academic_year'],
                is_current=True
            ).exclude(pk=self.object.pk if self.object else None).update(is_current=False)
        messages.success(self.request, 'Term created successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class TermUpdateView(SchoolRoleMixin, UpdateView):
    model = Term
    form_class = TermForm
    template_name = 'results/term_form.html'
    success_url = reverse_lazy('results:term_list')
    required_roles = ['headmaster', 'admin', 'senior']

    def get_queryset(self):
        campuses = get_accessible_campuses(self.request.user, get_default_school())
        return Term.objects.filter(
            academic_year__school=get_default_school(),
            academic_year__campus__in=campuses,
        ).select_related('academic_year', 'academic_year__campus')

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        if hasattr(form, 'fields') and 'academic_year' in form.fields:
            campuses = get_accessible_campuses(self.request.user, get_default_school())
            form.fields['academic_year'].queryset = AcademicYear.objects.filter(
                school=get_default_school(), campus__in=campuses
            )
        return form

    def form_valid(self, form):
        # If this term is set as current, unset all other terms in the academic year
        if form.cleaned_data.get('is_current'):
            Term.objects.filter(
                academic_year=form.cleaned_data['academic_year'],
                is_current=True
            ).exclude(pk=self.object.pk).update(is_current=False)
        messages.success(self.request, 'Term updated successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class TermDeleteView(SchoolRoleMixin, DeleteView):
    model = Term
    template_name = 'results/term_confirm_delete.html'
    success_url = reverse_lazy('results:term_list')
    required_roles = ['headmaster', 'admin', 'senior']

    def get_queryset(self):
        campuses = get_accessible_campuses(self.request.user, get_default_school())
        return Term.objects.filter(
            academic_year__school=get_default_school(),
            academic_year__campus__in=campuses,
        )

    def delete(self, request, *args, **kwargs):
        term = self.get_object()
        if term.student_results.exists() or term.summaries.exists():
            messages.error(request, "This term already contains marks or report summaries. Keep it to preserve academic history.")
            return redirect(self.success_url)
        messages.success(request, 'Term deleted successfully!')
        return super().delete(request, *args, **kwargs)


@method_decorator(login_required, name='dispatch')
class GradeScaleListView(ListView):
    model = GradeScale
    template_name = 'results/grade_scale_list.html'
    context_object_name = 'grade_scales'

    def get_queryset(self):
        return GradeScale.objects.filter(school=get_default_school())


@method_decorator(login_required, name='dispatch')
class GradeScaleCreateView(CreateView):
    model = GradeScale
    form_class = GradeScaleForm
    template_name = 'results/grade_scale_form.html'
    success_url = reverse_lazy('results:grade_scale_list')

    def form_valid(self, form):
        form.instance.school = get_default_school()
        messages.success(self.request, 'Grade scale added successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class GradeScaleUpdateView(UpdateView):
    model = GradeScale
    form_class = GradeScaleForm
    template_name = 'results/grade_scale_form.html'
    success_url = reverse_lazy('results:grade_scale_list')

    def get_queryset(self):
        return GradeScale.objects.filter(school=get_default_school())

    def form_valid(self, form):
        messages.success(self.request, 'Grade scale updated successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class GradeScaleDeleteView(DeleteView):
    model = GradeScale
    template_name = 'results/grade_scale_confirm_delete.html'
    success_url = reverse_lazy('results:grade_scale_list')

    def get_queryset(self):
        return GradeScale.objects.filter(school=get_default_school())

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, 'Grade scale deleted successfully!')
        return super().delete(request, *args, **kwargs)


@method_decorator(login_required, name='dispatch')
class AssessmentComponentListView(ListView):
    model = AssessmentComponent
    template_name = 'results/assessment_component_list.html'
    context_object_name = 'components'

    def get_queryset(self):
        return AssessmentComponent.objects.filter(school=get_default_school()).select_related('subject')


@method_decorator(login_required, name='dispatch')
class AssessmentComponentCreateView(CreateView):
    model = AssessmentComponent
    form_class = AssessmentComponentForm
    template_name = 'results/assessment_component_form.html'
    success_url = reverse_lazy('results:assessment_component_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['school'] = get_default_school()
        return kwargs

    def form_valid(self, form):
        form.instance.school = get_default_school()
        messages.success(self.request, 'Assessment component added successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class AssessmentComponentUpdateView(UpdateView):
    model = AssessmentComponent
    form_class = AssessmentComponentForm
    template_name = 'results/assessment_component_form.html'
    success_url = reverse_lazy('results:assessment_component_list')

    def get_queryset(self):
        return AssessmentComponent.objects.filter(school=get_default_school())

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['school'] = get_default_school()
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'Assessment component updated successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class AssessmentComponentDeleteView(DeleteView):
    model = AssessmentComponent
    template_name = 'results/assessment_component_confirm_delete.html'
    success_url = reverse_lazy('results:assessment_component_list')

    def get_queryset(self):
        return AssessmentComponent.objects.filter(school=get_default_school())

    def delete(self, request, *args, **kwargs):
        messages.success(self.request, 'Assessment component deleted successfully!')
        return super().delete(request, *args, **kwargs)


@method_decorator(login_required, name='dispatch')
@method_decorator(school_permission_required('examinations', 'create'), name='dispatch')
class ResultEntryView(TemplateView):
    template_name = 'results/result_entry.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        school = get_default_school()
        class_section_id = self.request.GET.get('class')
        subject_id = self.request.GET.get('subject')
        term_id = self.request.GET.get('term')

        context.update({
            'class_section': None, 'subject': None, 'term': None,
            'result_rows': [], 'results': [],
            'assessment_components': [], 'component_grading': False,
        })
        campuses = get_accessible_campuses(self.request.user, school)
        assignments = get_marks_assignments(self.request.user, school)
        selection_complete = bool(class_section_id and subject_id and term_id)
        if selection_complete and not can_enter_marks(assignments, class_section_id, subject_id):
            context['selection_error'] = MARKS_ASSIGNMENT_ERROR
            selection_complete = False
        if selection_complete:
            class_section = get_object_or_404(
                ClassSection, id=class_section_id, school=school, campus__in=campuses
            )
            subject = get_object_or_404(Subject, id=subject_id, school=school)
            term = get_object_or_404(
                Term, id=term_id, academic_year__school=school,
                academic_year__campus=class_section.campus,
            )
            students = Student.objects.filter(
                current_class=class_section, school=school, is_active=True
            ).select_related('user').order_by('user__last_name', 'user__first_name')
            existing_results = StudentResult.objects.filter(
                student__in=students, subject=subject, term=term
            ).select_related('student', 'student__user').prefetch_related('components__component')
            results_map = {result.student_id: result for result in existing_results}

            component_grading = school.grading_system in {'multiple_components', 'subject_specific'}
            components = []
            if component_grading:
                components = list(AssessmentComponent.objects.filter(
                    school=school, subject=subject
                ).order_by('order', 'name'))
                if not components:
                    components = list(AssessmentComponent.objects.filter(
                        school=school, subject__isnull=True
                    ).order_by('order', 'name'))

            result_rows = []
            for student in students:
                result = results_map.get(student.pk)
                component_scores = {
                    item.component_id: item.score
                    for item in result.components.all()
                } if result else {}
                result_rows.append({
                    'student': student,
                    'result': result,
                    'component_scores': [
                        {'component': component, 'score': component_scores.get(component.pk, '')}
                        for component in components
                    ],
                })

            context.update({
                'class_section': class_section, 'subject': subject, 'term': term,
                'result_rows': result_rows,
                'results': [row['result'] for row in result_rows if row['result']],
                'assessment_components': components,
                'component_grading': component_grading,
            })

        context['ca_weight'] = float(school.ca_weight) if school.grading_system == 'custom_weights' else 30.0
        context['exam_weight'] = float(school.exam_weight) if school.grading_system == 'custom_weights' else 70.0
        grade_scales = GradeScale.objects.filter(
            school=school, education_stage=class_section.class_level.education_stage
        ).order_by('-min_score') if context.get('class_section') else GradeScale.objects.none()
        if context.get('class_section') and not grade_scales.exists() and class_section.class_level.education_stage != "other":
            grade_scales = GradeScale.objects.filter(
                school=school, education_stage="other"
            ).order_by('-min_score')
        context['grade_scale_rules'] = [
            {"min": float(scale.min_score), "max": float(scale.max_score), "grade": scale.grade}
            for scale in grade_scales
        ]

        classes = ClassSection.objects.filter(
            school=school, campus__in=campuses
        ).select_related('class_level', 'campus')
        subjects = Subject.objects.filter(school=school)
        if assignments is not None:
            classes = classes.filter(pk__in=assignments.values('class_section'))
            subjects = subjects.filter(pk__in=assignments.values('subject'))
            context['no_teaching_assignments'] = not assignments.exists()
        context['classes'] = classes
        context['subjects'] = subjects
        context['terms'] = Term.objects.filter(
            academic_year__school=school, academic_year__campus__in=campuses
        ).select_related('academic_year', 'academic_year__campus')
        return context

    def post(self, request, *args, **kwargs):
        # Offline marks are replayed by sync.js, which treats a redirect as success.
        # It must receive a real error status or rejected marks would be lost.
        wants_json = request.headers.get("x-requested-with") in {"XMLHttpRequest", "OfflineSync"}
        school = get_default_school()
        school_user = request.user.school_memberships.filter(
            school=school, is_active=True
        ).first() if school else None
        class_id = request.POST.get('class')
        subject_id = request.POST.get('subject')
        term_id = request.POST.get('term')
        result_url = f"{request.path}?class={class_id}&subject={subject_id}&term={term_id}"
        def submission_error(message, status=400):
            if wants_json:
                return JsonResponse({"ok": False, "message": message}, status=status)
            messages.error(request, message)
            return redirect(result_url if all((class_id, subject_id, term_id)) else 'results:result_entry')

        if not school or not all((class_id, subject_id, term_id)):
            return submission_error("Select a class, subject and term before submitting results.")

        campuses = get_accessible_campuses(request.user, school)
        class_section = get_object_or_404(
            ClassSection, id=class_id, school=school, campus__in=campuses
        )
        subject = get_object_or_404(Subject, id=subject_id, school=school)
        if not can_enter_marks(
            get_marks_assignments(request.user, school), class_section, subject
        ):
            if wants_json:
                return submission_error(MARKS_ASSIGNMENT_ERROR, status=403)
            raise PermissionDenied(MARKS_ASSIGNMENT_ERROR)
        term = get_object_or_404(
            Term, id=term_id, academic_year__school=school,
            academic_year__campus=class_section.campus,
        )
        students = list(Student.objects.filter(
            current_class=class_section, school=school, is_active=True
        ).select_related('user'))
        existing = {
            result.student_id: result
            for result in StudentResult.objects.filter(
                student__in=students, subject=subject, term=term
            )
        }

        component_grading = school.grading_system in {'multiple_components', 'subject_specific'}
        components = []
        if component_grading:
            components = list(AssessmentComponent.objects.filter(
                school=school, subject=subject
            ).order_by('order', 'name'))
            if not components:
                components = list(AssessmentComponent.objects.filter(
                    school=school, subject__isnull=True
                ).order_by('order', 'name'))
            weight_total = sum(item.weight for item in components)
            if not components or abs(weight_total - 100.0) > 0.01:
                return submission_error("Configure assessment components whose weights total 100% before entering results.")

        validated_rows = []
        unmarked_count = 0
        for student in students:
            current = existing.get(student.pk)
            if current and current.status == 'locked':
                continue
            if current and current.class_section_id != class_section.pk:
                return submission_error(f"{student.user.get_full_name()} already has a result recorded against another class for this term.")
            # A blank mark means "not assessed", never zero. Students with no marks
            # at all are left out; a half-completed row must be finished first.
            if component_grading:
                score_fields = [f"component_{student.pk}_{component.pk}" for component in components]
            else:
                score_fields = [f"ca_{student.pk}", f"exam_{student.pk}"]
            blank_fields = [
                name for name in score_fields
                if name in request.POST and not request.POST[name].strip()
            ]
            if blank_fields:
                name = student.user.get_full_name()
                if len(blank_fields) < len(score_fields):
                    return submission_error(
                        f"Enter every mark for {name}, or leave them all blank if the student "
                        "was not assessed. Type 0 only for an actual score of zero."
                    )
                if current:
                    return submission_error(
                        f"{name} already has saved marks, which cannot be cleared here. "
                        "Enter the correct marks instead."
                    )
                unmarked_count += 1
                continue
            try:
                if component_grading:
                    scores = {}
                    for component in components:
                        field_name = f"component_{student.pk}_{component.pk}"
                        if field_name not in request.POST:
                            raise ValueError
                        score = float(request.POST[field_name])
                        if not math.isfinite(score) or not 0 <= score <= 100:
                            raise ValueError
                        scores[component.pk] = score
                    validated_rows.append((student, current, scores))
                else:
                    ca_key = f"ca_{student.pk}"
                    exam_key = f"exam_{student.pk}"
                    if ca_key not in request.POST or exam_key not in request.POST:
                        raise ValueError
                    ca = float(request.POST[ca_key])
                    exam = float(request.POST[exam_key])
                    if not math.isfinite(ca) or not math.isfinite(exam) or not 0 <= ca <= 100 or not 0 <= exam <= 100:
                        raise ValueError
                    comment = request.POST.get(f"comment_{student.pk}", "").strip()[:2000]
                    validated_rows.append((student, current, {'ca': ca, 'exam': exam, 'comment': comment}))
            except (TypeError, ValueError):
                return submission_error(f"Enter valid scores from 0 to 100 for {student.user.get_full_name()}.")

        if not validated_rows:
            return submission_error(
                "Enter marks for at least one student before submitting." if unmarked_count
                else "There are no editable student results to submit."
            )

        from configcenter.services import get_effective_setting
        require_approval = bool(get_effective_setting(
            key="examinations.require_result_approval", school=school
        )[0])
        final_status = "submitted" if require_approval else "approved"

        with transaction.atomic():
            for student, current, values in validated_rows:
                result, _created = StudentResult.objects.get_or_create(
                    student=student, subject=subject, term=term,
                    defaults={
                        'class_section': class_section,
                        'entered_by': school_user,
                        'status': 'draft',
                    },
                )
                if component_grading:
                    for component in components:
                        StudentResultComponent.objects.update_or_create(
                            student_result=result,
                            component=component,
                            defaults={'score': values[component.pk]},
                        )
                else:
                    result.continuous_assessment = values['ca']
                    result.exam_score = values['exam']
                    result.teacher_comment = values['comment']
                result.entered_by = school_user
                result.calculate_total()
                stage = class_section.class_level.education_stage
                grade_scales = GradeScale.objects.filter(
                    school=school, education_stage=stage
                ).order_by('-min_score')
                if not grade_scales.exists() and stage != "other":
                    grade_scales = GradeScale.objects.filter(
                        school=school, education_stage="other"
                    ).order_by('-min_score')
                result.assign_grade(grade_scales)
                result.status = final_status
                result.approved_by = None if require_approval else school_user
                result.save()

            sub_results = StudentResult.objects.filter(
                class_section=class_section, subject=subject, term=term,
                status__in=['submitted', 'approved', 'locked'],
            ).order_by('-total_score', 'student__admission_number')
            previous_score = None
            competition_position = None
            for index, result in enumerate(sub_results, 1):
                # Competition ranking: equal scores share a position and the
                # next distinct score skips the occupied rank (1, 1, 3).
                if previous_score is None or result.total_score != previous_score:
                    competition_position = index
                result.position = competition_position
                result.save(update_fields=['position'])
                previous_score = result.total_score

        success_message = (
            "Results submitted for headmaster approval." if require_approval
            else "Results submitted and approved automatically under the school policy."
        )
        if unmarked_count:
            success_message += (
                f" {unmarked_count} student{'s' if unmarked_count != 1 else ''} without marks "
                "left as not entered."
            )
        log_activity(
            school, request.user, 'submitted results', 'StudentResult', '',
            f"Submitted results for {subject.name} - {class_section}"
        )
        if wants_json:
            saved_results = StudentResult.objects.filter(
                student__in=students, subject=subject, term=term
            ).select_related("student__user").order_by("student__user__last_name", "student__user__first_name")
            return JsonResponse({
                "ok": True,
                "message": success_message,
                "submitted_count": len(validated_rows),
                "status": final_status,
                "results": [{
                    "student_id": result.student_id,
                    "total": float(result.total_score or 0),
                    "grade": result.grade or "-",
                    "position": result.position,
                    "status": result.get_status_display(),
                } for result in saved_results],
            })
        messages.success(request, success_message)
        return redirect(result_url)


@method_decorator(login_required, name='dispatch')
@method_decorator(school_permission_required('examinations', 'approve'), name='dispatch')
class PendingApprovalsView(ListView):
    model = StudentResult
    template_name = 'results/pending_approvals.html'
    context_object_name = 'pending_results'

    def get_queryset(self):
        school = get_default_school()
        campuses = get_accessible_campuses(self.request.user, school)
        return StudentResult.objects.filter(
            class_section__school=school,
            class_section__campus__in=campuses,
            status='submitted',
        ).select_related(
            'student__user', 'subject', 'term', 'class_section__campus'
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_approve_results'] = has_school_permission(
            self.request.user, 'examinations', 'approve', get_default_school()
        )
        return context

    def post(self, request, *args, **kwargs):
        school = get_default_school()
        if not has_school_permission(request.user, 'examinations', 'approve', school):
            raise PermissionDenied("Your role cannot approve or lock examination results.")

        action = request.POST.get('action')
        if action not in {'approve', 'lock'}:
            error = "Choose a valid result approval action."
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse({"ok": False, "message": error}, status=400)
            messages.error(request, error)
            return redirect('results:pending_approvals')

        campuses = get_accessible_campuses(request.user, school)
        results = StudentResult.objects.filter(
            id__in=request.POST.getlist('result_ids'),
            class_section__school=school,
            class_section__campus__in=campuses,
            status='submitted',
        )
        count = results.count()
        result_ids = list(results.values_list("id", flat=True))
        if action == 'approve':
            membership = request.user.school_memberships.filter(
                school=school, is_active=True
            ).first()
            results.update(status='approved', approved_by=membership)
            message = f'{count} results approved!'
            log_activity(school, request.user, 'approved results', 'StudentResult', '', f"Approved {count} results")
        else:
            results.update(status='locked')
            message = f'{count} results locked!'
            log_activity(school, request.user, 'locked results', 'StudentResult', '', f"Locked {count} results")

        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({
                "ok": True, "message": message, "count": count,
                "result_ids": result_ids,
                "action": action,
            })
        messages.success(request, message)
        return redirect('results:pending_approvals')


@method_decorator(login_required, name='dispatch')
class StudentResultsView(DetailView):
    model = Student
    template_name = 'results/student_results.html'
    context_object_name = 'student'

    def get_queryset(self):
        school = get_default_school()
        membership = self.request.user.school_memberships.filter(
            school=school, is_active=True
        ).first()
        queryset = Student.objects.filter(school=school)
        if membership and membership.role == "parent":
            return queryset.filter(
                parent_links__parent=membership, school=school,
            ).distinct()
        if membership and membership.role == "student":
            return queryset.filter(school_user=membership)
        if membership and membership.role not in {"admin", "headmaster", "central_bursar"}:
            campuses = get_accessible_campuses(self.request.user, school)
            return queryset.filter(current_class__campus__in=campuses)
        if not membership and not self.request.user.is_superuser:
            return queryset.none()
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        student = self.object
        school = get_default_school()
        context['component_grading'] = school.grading_system in {'multiple_components', 'subject_specific'}
        context['ca_weight'] = float(school.ca_weight) if school.grading_system == 'custom_weights' else 30.0
        context['exam_weight'] = float(school.exam_weight) if school.grading_system == 'custom_weights' else 70.0
        context['term_summaries'] = TermSummary.objects.filter(
            student=student
        ).select_related('term', 'term__academic_year').order_by(
            'term__academic_year', 'term__term_number'
        )

        campus_id = (
            student.current_class.campus_id if student.current_class_id
            else student.campus_enrollments.filter(is_current=True)
                .values_list('campus_id', flat=True).first()
        )
        current_term = Term.objects.filter(
            academic_year__school=school,
            academic_year__campus_id=campus_id,
            is_current=True,
        ).select_related('academic_year', 'academic_year__campus').first() if campus_id else None

        # Published marks stay visible after the term ends, newest term first.
        published_results = StudentResult.objects.filter(
            student=student,
            term__academic_year__school=school,
            status__in=['approved', 'locked'],
        ).select_related(
            'subject', 'term__academic_year', 'class_section__class_level'
        ).prefetch_related('components__component').order_by(
            '-term__start_date', 'term_id', 'subject__name'
        )
        result_terms = []
        for result in published_results:
            if not result_terms or result_terms[-1]['term'].pk != result.term_id:
                result_terms.append({
                    'term': result.term,
                    'class_section': result.class_section,
                    'is_current': bool(current_term and result.term_id == current_term.pk),
                    'results': [],
                })
            result_terms[-1]['results'].append(result)
        context['current_term'] = current_term
        context['result_terms'] = result_terms
        context['current_term_pending'] = bool(
            current_term and result_terms and not any(item['is_current'] for item in result_terms)
        )

        membership = self.request.user.school_memberships.filter(
            school=school, is_active=True
        ).first()
        context['is_portal_user'] = bool(membership and membership.role in {'parent', 'student'})
        # Only offer downloads the user is able to open. People linked to the
        # learner always can; other staff need the Reports app and permission.
        linked_to_learner = has_learner_report_access(membership, student)
        staff_reports = user_can_access_module(
            user=self.request.user, school=school, module_key='reports'
        )
        context['can_download_pdf'] = linked_to_learner or (
            staff_reports and has_school_permission(self.request.user, 'reports', 'create', school)
        )
        context['can_download_excel'] = linked_to_learner or (
            staff_reports and has_school_permission(self.request.user, 'reports', 'export', school)
        )
        return context


@login_required
@require_POST
@school_permission_required('examinations', 'approve')
def approve_all_results(request):
    if request.method == 'POST':
        term_id = request.POST.get('term_id')
        school = get_default_school()
        school_user = request.user.school_memberships.filter(
            school=school, is_active=True
        ).first()
        campuses = get_accessible_campuses(request.user, school)

        qs = StudentResult.objects.filter(
            class_section__school=school,
            class_section__campus__in=campuses,
            status='submitted',
        )
        if term_id:
            qs = qs.filter(term_id=term_id)

        result_ids = list(qs.values_list("id", flat=True))
        count = qs.update(status='approved', approved_by=school_user)
        message = f'{count} results approved successfully!'
        log_activity(school, request.user, 'approved all results', 'StudentResult', '', f"Approved all {count} pending results")
        if request.headers.get("x-requested-with") == "XMLHttpRequest":
            return JsonResponse({
                "ok": True, "message": message, "count": count,
                "result_ids": result_ids, "action": "approve",
            })

    return redirect('results:pending_approvals')


@method_decorator(login_required, name='dispatch')
@method_decorator(school_role_required(['headmaster', 'admin', 'secretary']), name='dispatch')
class StudentProceedView(TemplateView):
    template_name = 'results/student_proceed.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        school = get_default_school()

        from academics.models import ClassSection, AcademicYear

        class_id = self.request.GET.get('class')

        if class_id:
            campuses = get_accessible_campuses(self.request.user, school)
            source_class = get_object_or_404(
                ClassSection, id=class_id, school=school, campus__in=campuses
            )
            students = Student.objects.filter(
                current_class=source_class,
                is_active=True
            ).select_related('user')
            context['source_class'] = source_class
            context['students'] = students

        campuses = get_accessible_campuses(self.request.user, school)
        context['classes'] = ClassSection.objects.filter(
            school=school, campus__in=campuses
        ).select_related('class_level', 'academic_year', 'campus')
        context['target_classes'] = (
            context['classes'].filter(campus_id=source_class.campus_id)
            if class_id else context['classes']
        )
        context['academic_years'] = AcademicYear.objects.filter(
            school=school, campus__in=campuses
        )
        return context

    def post(self, request, *args, **kwargs):
        school = get_default_school()
        student_ids = request.POST.getlist('student_ids')
        source_class_id = request.POST.get('source_class')
        target_class_id = request.POST.get('target_class')
        action = request.POST.get('action')

        if not student_ids or not source_class_id or not target_class_id:
            messages.error(request, "Select a source class, students and a target class.")
            return redirect('results:student_proceed')

        campuses = get_accessible_campuses(request.user, school)
        source_class = get_object_or_404(
            ClassSection, id=source_class_id, school=school, campus__in=campuses
        )
        target_class = get_object_or_404(
            ClassSection, id=target_class_id, school=school, campus__in=campuses
        )
        if source_class.campus_id != target_class.campus_id:
            messages.error(request, "Promotion must stay within the source campus. Use the campus transfer process for cross-campus moves.")
            return redirect('results:student_proceed')

        eligible_students = Student.objects.filter(
            id__in=set(student_ids), school=school, current_class=source_class,
            is_active=True,
        )
        if eligible_students.count() != len(set(student_ids)):
            messages.error(request, "The selected students no longer belong to the chosen source class. Reload the class and try again.")
            return redirect('results:student_proceed')

        from configcenter.services import get_effective_setting
        require_fee_clearance = (
            action == "proceed" and bool(get_effective_setting(
                key="academics.promote_requires_fee_clearance", school=school
            )[0])
        )
        from fees.models import FeeInvoice
        with transaction.atomic():
            students = eligible_students.select_related('current_class')
            moved = 0
            skipped = 0
            fee_blocked = 0

            if action in {'proceed', 'repeat'}:
                for student in students:
                    if require_fee_clearance and FeeInvoice.objects.filter(
                        school=school, student=student, is_void=False, balance__gt=0
                    ).exists():
                        fee_blocked += 1
                        continue
                    current_enrollment = student.campus_enrollments.filter(is_current=True).first()
                    current_campus_id = (
                        current_enrollment.campus_id if current_enrollment
                        else student.current_class.campus_id if student.current_class_id
                        else target_class.campus_id
                    )
                    if current_campus_id != target_class.campus_id:
                        skipped += 1
                        continue
                    student.current_class = target_class
                    student.save(update_fields=['current_class', 'updated_at'])
                    moved += 1
                if action == 'proceed':
                    messages.success(request, f"Successfully proceeded {moved} students to {target_class}.")
                else:
                    messages.success(request, f"Successfully set {moved} students to repeat in {target_class}.")
                if skipped:
                    messages.warning(request, f"{skipped} student(s) were not moved because their current campus differs. Use the campus transfer process for cross-campus moves.")
                if fee_blocked:
                    messages.warning(request, f"{fee_blocked} student(s) were not promoted because they have outstanding fee balances. Resolve their balances or change the fee-clearance policy in Academics settings.")
            elif action == 'withdraw':
                count = students.update(is_active=False)
                messages.success(request, f"Successfully withdrew {count} students from the school.")

        return redirect('results:student_proceed')