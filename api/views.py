from core.utils import get_default_school
from core.services import ensure_core_modules, user_can_access_module
from core.permissions import has_school_permission
from schools.models import CampusUserAssignment
from academics.models import ParentStudentLink
"""
EduCore API Views — Fixed
FIXES:
  1. BatchSyncView: each operation now has its own transaction.atomic() so one
     failure (e.g. a bad fee payment) cannot roll back unrelated operations
     (e.g. attendance records) that were queued in the same flush.
  2. BatchSyncView: 'form_submission' added to model_map as a no-op passthrough
     so unrecognised queue items don't pile up forever with "Unknown model" errors.
  3. BatchSyncView: invoice extraction from _offline_origin replaced with a direct
     form field read — the fees payment template should include a hidden
     <input type="hidden" name="invoice" value="{{ invoice.pk }}"> field.
"""
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from django.db import transaction
from django.utils import timezone
from django.middleware.csrf import get_token

from schools.models import School, SchoolUser
from academics.models import AcademicYear, ClassLevel, Subject, ClassSection, Student
from attendance.models import AttendanceRecord, AttendanceSession
from results.models import Term, GradeScale, StudentResult
from results.services import PUBLISHED_STATUSES
from notifications.models import Announcement
from notifications.utils import active_announcements

from .serializers import (
    SchoolSerializer, AcademicYearSerializer, ClassLevelSerializer,
    SubjectSerializer, ClassSectionSerializer, StudentSerializer,
    AttendanceSessionSerializer,
    TermSerializer, GradeScaleSerializer, StudentResultSerializer,
    AnnouncementSerializer, SchoolUserSerializer,
    FeeStructureSerializer, FeeInvoiceSerializer, FeePaymentSerializer,
    ExpenseCategorySerializer, ExpenseSerializer
)

from fees.models import FeeStructure, FeeInvoice, FeePayment, Expense, ExpenseCategory



def _campus_ids_for_membership(membership):
    """Return the same campus scope used by the interactive school workspace."""
    if membership.role in {"admin", "headmaster", "central_bursar"}:
        return None
    from schools.campus_services import get_accessible_campuses
    return list(get_accessible_campuses(
        membership.user, membership.school
    ).values_list("id", flat=True))


def _related_object_school_id(value):
    if value is None:
        return None
    school_id = getattr(value, "school_id", None)
    if school_id is not None:
        return school_id
    for relation in ("invoice", "session", "student", "class_section",
                     "current_class", "academic_year", "school_user"):
        related = getattr(value, relation, None)
        if related is None:
            continue
        school_id = getattr(related, "school_id", None)
        if school_id is not None:
            return school_id
        academic_year = getattr(related, "academic_year", None)
        school_id = getattr(academic_year, "school_id", None) if academic_year else None
        if school_id is not None:
            return school_id
    return None


def _related_object_campus_id(value, depth=0):
    if value is None or depth > 4:
        return None
    campus_id = getattr(value, "campus_id", None)
    if campus_id is not None:
        return campus_id
    if hasattr(value, "campus_enrollments"):
        current_enrollment = value.campus_enrollments.filter(
            is_current=True
        ).values_list("campus_id", flat=True).first()
        if current_enrollment is not None:
            return current_enrollment
    for relation in ("class_section", "current_class", "session", "student",
                     "invoice", "attendance_session", "academic_year"):
        related = getattr(value, relation, None)
        if related is not None:
            campus_id = _related_object_campus_id(related, depth + 1)
            if campus_id is not None:
                return campus_id
    return None


def _scope_staff_queryset(queryset, campus_ids):
    """Restrict staff directory payloads to the caller's assigned campuses."""
    if campus_ids is None:
        return queryset
    if not campus_ids:
        return queryset.none()
    return queryset.filter(
        campus_assignments__is_active=True,
        campus_assignments__campus_id__in=campus_ids,
    ).distinct()

def _validated_relations_are_in_scope(validated_data, school, campus_ids):
    """Reject cross-school and cross-campus foreign-key references."""
    for value in validated_data.values():
        values = value if isinstance(value, (list, tuple, set)) else (value,)
        for item in values:
            if not hasattr(item, "_meta"):
                continue
            related_school_id = _related_object_school_id(item)
            if related_school_id is not None and related_school_id != school.pk:
                return False
            if campus_ids is not None:
                related_campus_id = _related_object_campus_id(item)
                if related_campus_id is not None and related_campus_id not in campus_ids:
                    return False
                if related_campus_id is None and (
                    isinstance(item, Student)
                    or any(hasattr(item, relation) for relation in (
                        "student", "invoice", "session", "class_section", "current_class"
                    ))
                ):
                    return False
    return True


def _instance_is_in_campus_scope(instance, campus_ids):
    if campus_ids is None:
        return True
    campus_id = _related_object_campus_id(instance)
    if campus_id is None and (
        isinstance(instance, Student)
        or any(hasattr(instance, relation) for relation in (
            "student", "invoice", "session", "class_section", "current_class"
        ))
    ):
        return False
    return campus_id is None or campus_id in campus_ids


class InitialSyncView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        school = get_default_school()
        if not school:
            return Response({"error": "School context not found"}, status=404)
        membership = SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).first()
        if not request.user.is_superuser and membership is None:
            return Response({"error": "You are not an active member of this school."}, status=403)
        ensure_core_modules(school)

        module_keys = ("students", "academics", "attendance", "examinations",
                       "fees", "basic-finance", "accounting", "communication", "notifications")
        access = {
            key: user_can_access_module(user=request.user, school=school, module_key=key)
                 and has_school_permission(request.user, key, "read", school)
            for key in module_keys
        }
        campus_ids = _campus_ids_for_membership(membership) if membership else None

        student_records = Student.objects.filter(school=school)
        if membership and membership.role == "parent":
            student_records = student_records.filter(parent_links__parent=membership).distinct()
        elif membership and membership.role == "student":
            student_records = student_records.filter(school_user=membership)
        elif campus_ids is not None:
            if campus_ids:
                from django.db.models import Q
                student_records = student_records.filter(
                    Q(campus_enrollments__is_current=True, campus_enrollments__campus_id__in=campus_ids)
                    | Q(current_class__campus_id__in=campus_ids)
                ).distinct()
            else:
                student_records = student_records.none()

        class_sections = ClassSection.objects.filter(school=school)
        attendance_sessions = AttendanceSession.objects.filter(school=school)
        if campus_ids is not None:
            class_sections = class_sections.filter(campus_id__in=campus_ids)
            attendance_sessions = attendance_sessions.filter(class_section__campus_id__in=campus_ids)

        if membership and membership.role in {"parent", "student"}:
            attendance_sessions = attendance_sessions.filter(
                records__student__in=student_records
            ).distinct()

        user_directory_allowed = has_school_permission(request.user, "users", "read", school)
        invoices = FeeInvoice.objects.filter(school=school, student__in=student_records)
        payments = FeePayment.objects.filter(invoice__school=school, invoice__student__in=student_records)
        results = StudentResult.objects.filter(student__in=student_records)
        if membership and membership.role in {"parent", "student"}:
            # Marks stay private to staff until they have been approved.
            results = results.filter(status__in=PUBLISHED_STATUSES)

        academic_years = AcademicYear.objects.filter(school=school)
        terms = Term.objects.filter(academic_year__school=school)
        fee_structures = FeeStructure.objects.filter(school=school)
        if campus_ids is not None:
            academic_years = academic_years.filter(campus_id__in=campus_ids)
            terms = terms.filter(academic_year__campus_id__in=campus_ids)
            fee_structures = fee_structures.filter(academic_year__campus_id__in=campus_ids)

        data = {
            "school": SchoolSerializer(school).data,
            "academic_years": AcademicYearSerializer(academic_years, many=True).data,
            "class_levels": ClassLevelSerializer(ClassLevel.objects.filter(school=school), many=True).data,
            "subjects": SubjectSerializer(Subject.objects.filter(school=school), many=True).data,
            "class_sections": ClassSectionSerializer(class_sections, many=True).data,
            "students": StudentSerializer(student_records, many=True).data,
            "terms": TermSerializer(terms, many=True).data,
            "grade_scales": GradeScaleSerializer(GradeScale.objects.filter(school=school), many=True).data,
            "announcements": AnnouncementSerializer(active_announcements(
                school,
                membership.role if membership and membership.role not in {"admin", "headmaster"} else None,
            ), many=True).data,
            "fee_structures": FeeStructureSerializer(fee_structures, many=True).data,
        }

        if user_directory_allowed:
            teachers = SchoolUser.objects.filter(school=school, role="teacher", is_active=True)
            school_users = SchoolUser.objects.filter(school=school, is_active=True)
            teachers = _scope_staff_queryset(teachers, campus_ids)
            school_users = _scope_staff_queryset(school_users, campus_ids)
            data["teachers"] = SchoolUserSerializer(teachers, many=True).data
            data["school_users"] = SchoolUserSerializer(school_users, many=True).data

        data["attendance_sessions"] = AttendanceSessionSerializer(
            attendance_sessions.order_by("-date")[:100], many=True
        ).data
        # Return only marks belonging to the already scoped sessions and student
        # queryset. Parent/student mobile portals must never see another learner's
        # attendance, and campus staff remain constrained by the session scope.
        if access["attendance"]:
            data["attendance_records"] = [{
                "id": str(record.pk),
                "session": str(record.session_id),
                "student": str(record.student_id),
                "status": record.status,
                "notes": record.notes,
            } for record in AttendanceRecord.objects.filter(
                session__in=attendance_sessions,
                student__in=student_records,
            ).select_related("session", "student").order_by("-session__date")[:1000]]

        data["fee_invoices"] = FeeInvoiceSerializer(
            invoices.order_by("-issued_date")[:100], many=True
        ).data
        data["fee_payments"] = FeePaymentSerializer(
            payments.order_by("-payment_date")[:100], many=True
        ).data
        if access["basic-finance"] or access["accounting"]:
            data["expense_categories"] = ExpenseCategorySerializer(
                ExpenseCategory.objects.filter(school=school), many=True
            ).data
            if campus_ids is None:
                data["expenses"] = ExpenseSerializer(
                    Expense.objects.filter(school=school).order_by("-date")[:100], many=True
                ).data
        data["results"] = StudentResultSerializer(
            results.order_by("-created_at")[:200], many=True
        ).data

        module_payloads = {
            "students": ("students",),
            "academics": ("academic_years", "class_levels", "subjects", "class_sections"),
            "attendance": ("attendance_sessions", "attendance_records"),
            "examinations": ("terms", "grade_scales", "results"),
            "fees": ("fee_structures", "fee_invoices", "fee_payments"),
            "basic-finance": ("expense_categories", "expenses"),
            "accounting": ("expense_categories", "expenses"),
            "notifications": ("announcements",),
        }
        for module_key, payload_keys in module_payloads.items():
            if not access[module_key]:
                for payload_key in payload_keys:
                    data.pop(payload_key, None)
        if not user_directory_allowed:
            data.pop("teachers", None)
            data.pop("school_users", None)

        return Response(data)


class CsrfRefreshView(APIView):
    permission_classes = []
    authentication_classes = []

    def get(self, request):
        csrf_token = get_token(request)
        return Response({"csrf_token": csrf_token})


class BatchSyncView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        school = get_default_school()
        if not school:
            return Response({"error": "School context not found"}, status=404)
        if not request.user.is_superuser and not SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).exists():
            return Response({"error": "You are not an active member of this school."}, status=403)
        ensure_core_modules(school)
        operations = request.data.get("operations", [])
        if not isinstance(operations, list) or len(operations) > 500:
            return Response({"error": "operations must be a list of at most 500 items."}, status=400)
        results = []
        membership = SchoolUser.objects.filter(
            user=request.user, school=school, is_active=True
        ).first()
        campus_ids = (
            _campus_ids_for_membership(membership)
            if membership and not request.user.is_superuser else None
        )

        model_map = {
            'student': (Student, StudentSerializer, "students", "school"),
            'student_result': (StudentResult, StudentResultSerializer, "examinations", "student__school"),
            'fee_invoice': (FeeInvoice, FeeInvoiceSerializer, "fees", "school"),
            'fee_payment': (FeePayment, FeePaymentSerializer, "fees", "invoice__school"),
            'fee_structure': (FeeStructure, FeeStructureSerializer, "fees", "school"),
            'expense_category': (ExpenseCategory, ExpenseCategorySerializer, "basic-finance", "school"),
            'expense': (Expense, ExpenseSerializer, "basic-finance", "school"),
            'announcement': (Announcement, AnnouncementSerializer, "notifications", "school"),
            'school_user': (SchoolUser, SchoolUserSerializer, "users", "school"),
        }

        for op in operations:
            if not isinstance(op, dict):
                results.append({"status": "error", "message": "Each operation must be an object."})
                continue
            model_name = op.get('model')
            op_type = op.get('type')  # create, update, delete
            data = op.get("data", {})
            if not isinstance(data, dict):
                results.append({"status": "error", "message": "Operation data must be an object."})
                continue
            client_id = data.get("id")

            # FIX: form_submission is the sync.js fallback model name for forms
            # that couldn't be identified. These are replayed directly to their
            # original URL by replayQueuedForm() and never reach BatchSyncView,
            # but if they do arrive here via syncLegacyQueueItem, acknowledge
            # them as success so they clear from the queue rather than piling up.
            if model_name == 'form_submission':
                results.append({
                    "id": client_id,
                    "status": "success",
                    "message": "form_submission acknowledged — replay handled by client"
                })
                continue

            # Membership and role changes must go through the audited Access
            # Control workflows, not an offline client payload. The generic
            # serializer exposes role/custom_role/is_active fields and would
            # otherwise allow a delegated editor to elevate another account.
            if model_name == "school_user":
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": "User and role changes must be performed through Access Control.",
                })
                continue

            # Marks must go through the result entry page, which enforces teaching
            # assignments, approval, grading and ranking. This generic endpoint
            # would let a client set scores, grades or an approved status directly.
            if model_name == "student_result":
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": "Marks must be submitted through the result entry page.",
                })
                continue

            # The register page checks the class, the date and whether the day is
            # locked. This generic endpoint would skip all of that.
            if model_name in {"attendance_session", "attendance_record"}:
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": "Attendance must be submitted through the register page.",
                })
                continue

            if model_name not in model_map:
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": f"Unknown model: {model_name}"
                })
                continue

            model_class, serializer_class, module_key, school_lookup = model_map[model_name]
            action = {"create": "create", "update": "edit", "delete": "delete"}.get(op_type)
            if action is None:
                results.append({"id": client_id, "status": "error", "message": "Unsupported sync operation."})
                continue
            if module_key != "users" and not user_can_access_module(
                user=request.user, school=school, module_key=module_key
            ):
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": "You do not have access to this application.",
                })
                continue
            if model_name in {"expense", "expense_category"} and campus_ids is not None:
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": "School-wide expense records are available only to central finance roles until campus-level expense ownership is enabled.",
                })
                continue
            if not has_school_permission(request.user, module_key, action, school):
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": f"Your role does not permit {action} in this application.",
                })
                continue

            # FIX: every lookup is tenant-scoped; never update another school's row by primary key.
            try:
                with transaction.atomic():
                    scoped_queryset = model_class.objects.filter(**{school_lookup: school})
                    if op_type in ["create", "update"]:
                        instance = scoped_queryset.filter(id=client_id).first() if client_id else None
                        if model_name == "fee_payment":
                            if op_type == "update" and instance is None:
                                results.append({
                                    "id": client_id, "status": "error",
                                    "message": "The payment record was not found. Use the payment recording workflow to create a new payment.",
                                })
                                continue
                            if op_type == "create" and data.get("status") == "reversed":
                                results.append({
                                    "id": client_id, "status": "error",
                                    "message": "A reversed payment cannot be created directly. Use the payment correction workflow.",
                                })
                                continue
                            if instance and instance.status == "confirmed":
                                if "invoice" in data or "applied_amount" in data:
                                    results.append({
                                        "id": client_id, "status": "error",
                                        "message": "A confirmed payment cannot be moved to another invoice or have its applied amount set directly.",
                                    })
                                    continue
                                requested_status = data.get("status", instance.status)
                                financial_fields = {"amount", "currency", "method", "reference", "payment_date"}
                                if requested_status == "reversed":
                                    if not has_school_permission(request.user, "fees", "approve", school):
                                        results.append({
                                            "id": client_id, "status": "error",
                                            "message": "Reversing a confirmed payment requires the Fees approval permission.",
                                        })
                                        continue
                                    if not str(data.get("notes", "")).strip():
                                        results.append({
                                            "id": client_id, "status": "error",
                                            "message": "Provide a reason in the payment notes before reversing a confirmed payment.",
                                        })
                                        continue
                                    if financial_fields.intersection(data):
                                        results.append({
                                            "id": client_id, "status": "error",
                                            "message": "Reverse the confirmed payment first; do not combine a reversal with payment-value edits.",
                                        })
                                        continue
                                elif requested_status != "confirmed":
                                    results.append({
                                        "id": client_id, "status": "error",
                                        "message": "A confirmed payment can only remain confirmed or be reversed through an authorised action.",
                                    })
                                    continue
                                elif financial_fields.intersection(data) and not has_school_permission(
                                    request.user, "fees", "approve", school
                                ):
                                    results.append({
                                        "id": client_id, "status": "error",
                                        "message": "Correcting confirmed payment values requires the Fees approval permission.",
                                    })
                                    continue
                            if instance and "status" in data and data.get("status") == "confirmed" and instance.status != "confirmed":
                                if not has_school_permission(request.user, "fees", "approve", school):
                                    results.append({
                                        "id": client_id, "status": "error",
                                        "message": "Your role does not permit confirming a pending payment.",
                                    })
                                    continue
                        if instance and not _instance_is_in_campus_scope(instance, campus_ids):
                            raise PermissionError("This record belongs to a campus outside your assignment.")

                        if instance:
                            # Conflict resolution: last-write-wins via updated_at
                            client_updated_at = data.get('updated_at')
                            if client_updated_at and hasattr(instance, 'updated_at'):
                                if instance.updated_at.isoformat() > client_updated_at:
                                    results.append({
                                        "id": client_id,
                                        "status": "conflict",
                                        "data": serializer_class(instance).data
                                    })
                                    continue
                            serializer = serializer_class(instance, data=data, partial=True)
                        else:
                            serializer = serializer_class(data=data)

                        if serializer.is_valid():
                            if not _validated_relations_are_in_scope(serializer.validated_data, school, campus_ids):
                                results.append({
                                    "id": client_id, "status": "error",
                                    "message": "A related record belongs to another school or an unauthorised campus.",
                                })
                                continue
                            if instance:
                                serializer.save()
                            else:
                                if hasattr(model_class, 'school'):
                                    serializer.save(id=client_id, school=school) if client_id else serializer.save(school=school)
                                else:
                                    serializer.save(id=client_id) if client_id else serializer.save()
                            results.append({
                                "id": client_id,
                                "status": "success",
                                "data": serializer.data
                            })
                        else:
                            results.append({
                                "id": client_id,
                                "status": "error",
                                "errors": serializer.errors
                            })

                    elif op_type == "delete":
                        instance = model_class.objects.filter(**{school_lookup: school}, id=client_id).first()
                        if instance and not _instance_is_in_campus_scope(instance, campus_ids):
                            raise PermissionError("This record belongs to a campus outside your assignment.")
                        if instance:
                            if hasattr(instance, "is_deleted"):
                                instance.is_deleted = True
                                instance.save(update_fields=["is_deleted"])
                            else:
                                instance.delete()
                            results.append({"id": client_id, "status": "success"})
                        else:
                            results.append({"id": client_id, "status": "not_found"})

            except Exception as e:
                # FIX: exception is caught per-operation, not for the whole batch
                results.append({
                    "id": client_id,
                    "status": "error",
                    "message": str(e)
                })

        return Response({"results": results})