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
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.views.generic import ListView, CreateView, UpdateView, DeleteView, DetailView, TemplateView
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.db import transaction
import math

from core.utils import SchoolRoleMixin, school_role_required, get_default_school
from core.permissions import has_school_permission, school_permission_required
from core.services import user_can_access_module
from django.core.exceptions import PermissionDenied, ValidationError
from .models import Term, GradeScale, StudentResult, StudentResultComponent, TermSummary, AssessmentComponent
from .access import can_enter_marks, get_marks_assignments
from .services import (
    PUBLISHED_STATUSES, get_term_summary, grade_scales_for, refresh_after_status_change,
    refresh_subject_positions, refresh_term_summaries,
)
from .forms import TermForm, GradeScaleForm, StudentResultForm, BulkResultEntryForm, TermApprovalForm, AssessmentComponentForm
from academics.academic_extensions import StudentAcademicHistory
from academics.models import Student, Subject, ClassSection, AcademicYear
from academics.progression import (
    LEAVING_OUTCOMES, progression_error, record_progression, students_owing_fees,
)
from academics.views import GuardedDeleteMixin
from schools.campus_services import get_accessible_campuses
from notifications.utils import log_activity, notify_user
from reports.access import has_learner_report_access


def pending_results_for(user):
    """Submitted marks at the campuses this user can reach."""
    school = get_default_school()
    return StudentResult.objects.filter(
        class_section__school=school,
        class_section__campus__in=get_accessible_campuses(user, school),
        status='submitted',
    )


def filter_pending_results(queryset, params):
    """Narrow pending marks by the class, subject and term chosen on the page."""
    for param, field in (('class', 'class_section'), ('subject', 'subject'), ('term_id', 'term')):
        if params.get(param):
            try:
                queryset = queryset.filter(**{field: params[param]})
            except (ValidationError, ValueError):
                return queryset.none()
    return queryset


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
        with transaction.atomic():
            form.release_current_term()
            response = super().form_valid(form)
        messages.success(self.request, 'Term created successfully!')
        return response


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
        with transaction.atomic():
            form.release_current_term()
            response = super().form_valid(form)
        messages.success(self.request, 'Term updated successfully!')
        return response


@method_decorator(login_required, name='dispatch')
class TermDeleteView(GuardedDeleteMixin, SchoolRoleMixin, DeleteView):
    model = Term
    template_name = 'results/term_confirm_delete.html'
    dependent_relations = ('student_results', 'summaries')
    blocked_message = "This term already contains marks or report summaries. Keep it to preserve academic history."
    success_message = 'Term deleted successfully!'
    success_url = reverse_lazy('results:term_list')
    required_roles = ['headmaster', 'admin', 'senior']

    def get_queryset(self):
        campuses = get_accessible_campuses(self.request.user, get_default_school())
        return Term.objects.filter(
            academic_year__school=get_default_school(),
            academic_year__campus__in=campuses,
        )


@method_decorator(login_required, name='dispatch')
class GradeScaleListView(ListView):
    model = GradeScale
    template_name = 'results/grade_scale_list.html'
    context_object_name = 'grade_scales'

    def get_queryset(self):
        return GradeScale.objects.filter(school=get_default_school())


@method_decorator(login_required, name='dispatch')
class GradeScaleCreateView(SchoolRoleMixin, CreateView):
    model = GradeScale
    form_class = GradeScaleForm
    template_name = 'results/grade_scale_form.html'
    success_url = reverse_lazy('results:grade_scale_list')
    required_roles = ['headmaster', 'admin', 'senior']

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['school'] = get_default_school()
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'Grade scale added successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class GradeScaleUpdateView(SchoolRoleMixin, UpdateView):
    model = GradeScale
    form_class = GradeScaleForm
    template_name = 'results/grade_scale_form.html'
    success_url = reverse_lazy('results:grade_scale_list')
    required_roles = ['headmaster', 'admin', 'senior']

    def get_queryset(self):
        return GradeScale.objects.filter(school=get_default_school())

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['school'] = get_default_school()
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'Grade scale updated successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class GradeScaleDeleteView(GuardedDeleteMixin, SchoolRoleMixin, DeleteView):
    model = GradeScale
    template_name = 'results/grade_scale_confirm_delete.html'
    success_url = reverse_lazy('results:grade_scale_list')
    required_roles = ['headmaster', 'admin', 'senior']
    success_message = 'Grade scale deleted successfully!'

    def get_queryset(self):
        return GradeScale.objects.filter(school=get_default_school())


@method_decorator(login_required, name='dispatch')
class AssessmentComponentListView(ListView):
    model = AssessmentComponent
    template_name = 'results/assessment_component_list.html'
    context_object_name = 'components'

    def get_queryset(self):
        return AssessmentComponent.objects.filter(school=get_default_school()).select_related('subject')


@method_decorator(login_required, name='dispatch')
class AssessmentComponentCreateView(SchoolRoleMixin, CreateView):
    model = AssessmentComponent
    form_class = AssessmentComponentForm
    template_name = 'results/assessment_component_form.html'
    success_url = reverse_lazy('results:assessment_component_list')
    required_roles = ['headmaster', 'admin', 'senior']

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['school'] = get_default_school()
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, 'Assessment component added successfully!')
        return super().form_valid(form)


@method_decorator(login_required, name='dispatch')
class AssessmentComponentUpdateView(SchoolRoleMixin, UpdateView):
    model = AssessmentComponent
    form_class = AssessmentComponentForm
    template_name = 'results/assessment_component_form.html'
    success_url = reverse_lazy('results:assessment_component_list')
    required_roles = ['headmaster', 'admin', 'senior']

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
class AssessmentComponentDeleteView(GuardedDeleteMixin, SchoolRoleMixin, DeleteView):
    model = AssessmentComponent
    template_name = 'results/assessment_component_confirm_delete.html'
    success_url = reverse_lazy('results:assessment_component_list')
    required_roles = ['headmaster', 'admin', 'senior']
    success_message = 'Assessment component deleted successfully!'
    dependent_relations = ('student_scores',)
    blocked_message = "Marks have already been entered for this component, so it cannot be deleted."

    def get_queryset(self):
        return AssessmentComponent.objects.filter(school=get_default_school())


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
        grade_scales = grade_scales_for(context['class_section']) if context['class_section'] else []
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

        grade_scales = grade_scales_for(class_section)

        def unchanged(current, values):
            if component_grading:
                saved = {item.component_id: item.score for item in current.components.all()}
                return saved == values
            return (
                current.continuous_assessment == values['ca']
                and current.exam_score == values['exam']
                and current.teacher_comment == values['comment']
            )

        with transaction.atomic():
            for student, current, values in validated_rows:
                # The page posts the whole class. Marks that were already approved
                # and have not been edited stay published.
                if current and current.status == 'approved' and unchanged(current, values):
                    continue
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
                result.assign_grade(grade_scales)
                result.status = final_status
                result.approved_by = None if require_approval else school_user
                result.save()

            refresh_subject_positions(class_section, subject, term)
            refresh_term_summaries(class_section, term)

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
    paginate_by = 200

    def get_queryset(self):
        return filter_pending_results(
            pending_results_for(self.request.user), self.request.GET
        ).select_related(
            'student__user', 'subject', 'term', 'class_section__campus',
            'class_section__class_level', 'class_section__academic_year',
        ).order_by(
            'class_section__class_level__order', 'class_section__section_name',
            'subject__name', 'student__user__last_name', 'student__user__first_name',
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['can_approve_results'] = has_school_permission(
            self.request.user, 'examinations', 'approve', get_default_school()
        )
        pending = pending_results_for(self.request.user)
        context['pending_classes'] = ClassSection.objects.filter(
            pk__in=pending.values('class_section')
        ).select_related('class_level', 'academic_year')
        context['pending_subjects'] = Subject.objects.filter(pk__in=pending.values('subject'))
        context['pending_terms'] = Term.objects.filter(
            pk__in=pending.values('term')
        ).select_related('academic_year')
        context['component_grading'] = get_default_school().grading_system in {
            'multiple_components', 'subject_specific'
        }
        return context

    def post(self, request, *args, **kwargs):
        school = get_default_school()
        if not has_school_permission(request.user, 'examinations', 'approve', school):
            raise PermissionDenied("Your role cannot approve or lock examination results.")

        wants_json = request.headers.get("x-requested-with") == "XMLHttpRequest"
        action = request.POST.get('action')
        if action not in {'approve', 'lock', 'return'}:
            error = "Choose a valid result approval action."
            if wants_json:
                return JsonResponse({"ok": False, "message": error}, status=400)
            messages.error(request, error)
            return redirect('results:pending_approvals')

        results = pending_results_for(request.user).filter(
            id__in=request.POST.getlist('result_ids')
        )
        result_ids = list(results.values_list("id", flat=True))
        count = len(result_ids)
        membership = request.user.school_memberships.filter(
            school=school, is_active=True
        ).first()
        to_notify = list(results.select_related(
            'entered_by__user', 'subject', 'class_section__class_level',
            'class_section__academic_year',
        )) if action == 'return' else []
        with transaction.atomic():
            if action == 'approve':
                results.update(status='approved', approved_by=membership)
                message = f'{count} results approved!'
                log_activity(school, request.user, 'approved results', 'StudentResult', '', f"Approved {count} results")
            elif action == 'lock':
                results.update(status='locked', approved_by=membership)
                message = f'{count} results locked!'
                log_activity(school, request.user, 'locked results', 'StudentResult', '', f"Locked {count} results")
            else:
                results.update(status='draft', approved_by=None)
                message = f'{count} results returned for correction.'
                log_activity(school, request.user, 'returned results', 'StudentResult', '', f"Returned {count} results for correction")
            refresh_after_status_change(result_ids)

        returned = {
            (item.entered_by.user, item.subject, item.class_section)
            for item in to_notify if item.entered_by_id
        }
        reason = request.POST.get('reason', '').strip()[:500]
        for user, subject, class_section in returned:
            notify_user(
                school, user, "Marks returned for correction",
                f"{subject.name} marks for {class_section} were returned."
                + (f" Reason: {reason}" if reason else " Check them and submit again."),
                notification_type='warning', link=reverse('results:result_entry'),
            )

        if wants_json:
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
        for result in StudentResult.objects.filter(
            student=student, status__in=PUBLISHED_STATUSES,
        ).exclude(term__in=TermSummary.objects.filter(student=student).values('term')).select_related('term'):
            get_term_summary(student, result.term)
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
    school = get_default_school()
    school_user = request.user.school_memberships.filter(
        school=school, is_active=True
    ).first()
    qs = filter_pending_results(pending_results_for(request.user), request.POST)
    result_ids = list(qs.values_list("id", flat=True))
    with transaction.atomic():
        count = qs.update(status='approved', approved_by=school_user)
        refresh_after_status_change(result_ids)
    message = f'{count} results approved successfully!'
    log_activity(school, request.user, 'approved all results', 'StudentResult', '', f"Approved all {count} pending results")
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({
            "ok": True, "message": message, "count": count,
            "result_ids": result_ids, "action": "approve",
        })
    messages.success(request, message)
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

        outcome = {
            'proceed': 'promoted', 'repeat': 'repeated',
            'withdraw': 'withdrawn', 'complete': 'completed',
        }.get(action)
        if outcome is None:
            messages.error(request, "Choose what should happen to the selected students.")
            return redirect('results:student_proceed')
        leaving = outcome in LEAVING_OUTCOMES
        if not student_ids or not source_class_id or not (target_class_id or leaving):
            messages.error(request, "Select a source class, students and a target class.")
            return redirect('results:student_proceed')

        campuses = get_accessible_campuses(request.user, school)
        source_class = get_object_or_404(
            ClassSection, id=source_class_id, school=school, campus__in=campuses
        )
        back = f"{reverse('results:student_proceed')}?class={source_class.pk}"
        target_class = None
        if not leaving:
            target_class = get_object_or_404(
                ClassSection, id=target_class_id, school=school, campus__in=campuses
            )
            if source_class.campus_id != target_class.campus_id:
                messages.error(request, "Promotion must stay within the source campus. Use the campus transfer process for cross-campus moves.")
                return redirect(back)
            error = progression_error(source_class, target_class, outcome)
            if error:
                messages.error(request, error)
                return redirect(back)

        students = list(Student.objects.filter(
            id__in=set(student_ids), school=school, current_class=source_class,
            is_active=True,
        ).select_related('school_user', 'user'))
        if len(students) != len(set(student_ids)):
            messages.error(request, "The selected students no longer belong to the chosen source class. Reload the class and try again.")
            return redirect(back)
        if StudentAcademicHistory.objects.filter(
            student__in=students, academic_year=source_class.academic_year
        ).exists():
            messages.error(request, "One or more selected students already have a progression record for this academic year.")
            return redirect(back)

        owing = students_owing_fees(school, students) if outcome == 'promoted' else set()
        students = [student for student in students if student.pk not in owing]
        record_progression(
            students=students, source=source_class, destination=target_class,
            outcome=outcome, actor=request.user,
        )
        log_activity(
            school, request.user, f'recorded progression ({outcome})', 'ClassSection',
            source_class.pk, f"{len(students)} student(s) from {source_class}",
        )
        if students:
            messages.success(request, {
                'promoted': f"Successfully proceeded {len(students)} students to {target_class}.",
                'repeated': f"Successfully set {len(students)} students to repeat in {target_class}.",
                'withdrawn': f"Successfully withdrew {len(students)} students from the school. Their records are kept.",
                'completed': f"{len(students)} students recorded as having completed school. Their records are kept.",
            }[outcome])
        if owing:
            messages.warning(request, f"{len(owing)} student(s) were not promoted because they have outstanding fee balances. Resolve their balances or change the fee-clearance policy in Academics settings.")
        return redirect('results:student_proceed')


@method_decorator(login_required, name='dispatch')
@method_decorator(school_permission_required('examinations', 'read'), name='dispatch')
class ClassResultsView(TemplateView):
    """Class positions, averages and the headmaster's comments for one term."""
    template_name = 'results/class_results.html'

    def dispatch(self, request, *args, **kwargs):
        self.school = get_default_school()
        self.membership = request.user.school_memberships.filter(
            school=self.school, is_active=True
        ).first()
        if not request.user.is_superuser and (
            self.membership is None or self.membership.role in {'parent', 'student'}
        ):
            raise PermissionDenied("Class results are available to school staff only.")
        return super().dispatch(request, *args, **kwargs)

    def available_classes(self):
        classes = ClassSection.objects.filter(
            school=self.school,
            campus__in=get_accessible_campuses(self.request.user, self.school),
        ).select_related('class_level', 'academic_year', 'campus')
        if self.membership and self.membership.role == 'teacher' and not self.request.user.is_superuser:
            classes = classes.filter(
                Q(class_teacher=self.membership)
                | Q(teacher_subjects__teacher=self.membership, teacher_subjects__is_deleted=False)
            ).distinct()
        return classes

    def selected(self, params):
        if not params.get('class') or not params.get('term'):
            return None, None
        try:
            class_section = get_object_or_404(self.available_classes(), pk=params['class'])
            term = get_object_or_404(
                Term, pk=params['term'], academic_year__campus=class_section.campus
            )
        except ValidationError:
            raise Http404("No such class or term.")
        return class_section, term

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        class_section, term = self.selected(self.request.GET)
        context.update({
            'classes': self.available_classes(),
            'terms': Term.objects.filter(
                academic_year__school=self.school,
                academic_year__campus__in=get_accessible_campuses(self.request.user, self.school),
            ).select_related('academic_year__campus'),
            'class_section': class_section, 'term': term,
        })
        if class_section is None:
            return context
        published = StudentResult.objects.filter(
            class_section=class_section, term=term, status__in=PUBLISHED_STATUSES
        )
        summaries = TermSummary.objects.filter(class_section=class_section, term=term)
        if published.exclude(
            student__in=summaries.filter(class_position__isnull=False).values('student')
        ).exists():
            refresh_term_summaries(class_section, term)
        counts = dict(
            published.order_by().values_list('student').annotate(total=Count('id'))
        )
        rows = list(summaries.filter(class_position__isnull=False).select_related(
            'student__user'
        ).order_by('class_position', 'student__user__last_name'))
        for row in rows:
            row.subject_count = counts.get(row.student_id, 0)
        user, school = self.request.user, self.school
        reports = user_can_access_module(user=user, school=school, module_key='reports')
        context.update({
            'summaries': rows,
            'awaiting_approval': StudentResult.objects.filter(
                class_section=class_section, term=term, status='submitted'
            ).count(),
            'unlocked_count': published.filter(status='approved').count(),
            'can_approve_results': has_school_permission(user, 'examinations', 'approve', school),
            'can_download_reports': reports and has_school_permission(user, 'reports', 'create', school),
            'can_export_results': reports and has_school_permission(user, 'reports', 'export', school),
        })
        return context

    def post(self, request, *args, **kwargs):
        if not has_school_permission(request.user, 'examinations', 'approve', self.school):
            raise PermissionDenied("Your role cannot comment on or lock class results.")
        class_section, term = self.selected(request.POST)
        if class_section is None:
            messages.error(request, "Choose a class and a term first.")
            return redirect('results:class_results')
        if request.POST.get('action') == 'lock':
            results = StudentResult.objects.filter(
                class_section=class_section, term=term, status='approved'
            )
            count = results.update(status='locked')
            log_activity(self.school, request.user, 'locked results', 'ClassSection', class_section.pk, f"Locked {count} results for {class_section} - {term}")
            messages.success(request, f"{count} results locked. They can no longer be changed.")
        else:
            changed = 0
            for summary in TermSummary.objects.filter(class_section=class_section, term=term):
                field = f'comment_{summary.student_id}'
                if field not in request.POST:
                    continue
                comment = request.POST[field].strip()[:2000]
                if comment != summary.headmaster_comment:
                    summary.headmaster_comment = comment
                    summary.save(update_fields=['headmaster_comment', 'updated_at'])
                    changed += 1
            messages.success(request, f"Comments saved for {changed} student{'' if changed == 1 else 's'}.")
        return redirect(f"{reverse('results:class_results')}?class={class_section.pk}&term={term.pk}")
