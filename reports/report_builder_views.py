import io
import re
from datetime import date
from xml.sax.saxutils import escape

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q, Sum, DecimalField, Value
from django.db.models.functions import Coalesce
from decimal import Decimal
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.dateparse import parse_date
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER, legal, landscape, portrait
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from academics.models import Student
from attendance.models import AttendanceRecord
from core.utils import get_default_school
from core.permissions import has_school_permission
from fees.models import FeeInvoice, FeePayment
from hostel.models import BoardingAllocation, HostelRollCallEntry, HostelLeavePass, HostelVisitorLog, HostelInspection
from library.models import LibraryCopy, LibraryLoan, LibraryReservation
from canteen.models import MealSale
from inventory.models import AssetItem, AssetStocktakeLine
from transport.models import StudentTransportAllocation, TransportRun, VehicleMaintenance
from results.models import StudentResult
from lms.models import Submission, QuizAttempt
from discipline.models import DisciplineCase
from hr.models import Employee, EmploymentContract, StaffAttendance, LeaveRequest, OvertimeRequest, PayrollLine, EmployeeLoan
from schools.models import CampusUserAssignment, SchoolUser
from .access import attachment_header
from .models import ReportDefinition


REPORTS = {
    'students': {
        'label': 'Student Register',
        'fields': {
            'admission_number': ('Admission No.', lambda x: x.admission_number),
            'student_name': ('Student Name', lambda x: x.user.get_full_name()),
            'class': ('Class', lambda x: str(x.current_class or '')),
            'gender': ('Gender', lambda x: x.get_gender_display()),
            'phone': ('Student Phone', lambda x: x.phone),
            'parent_name': ('Parent/Guardian', lambda x: x.parent_name),
            'parent_phone': ('Parent Phone', lambda x: x.parent_phone),
            'date_joined': ('Date Joined', lambda x: x.date_joined),
            'status': ('Status', lambda x: 'Active' if x.is_active else 'Inactive'),
        },
    },
    'attendance': {
        'label': 'Attendance Register',
        'fields': {
            'date': ('Date', lambda x: x.session.date),
            'admission_number': ('Admission No.', lambda x: x.student.admission_number),
            'student_name': ('Student Name', lambda x: x.student.user.get_full_name()),
            'class': ('Class', lambda x: str(x.session.class_section)),
            'status': ('Attendance', lambda x: x.get_status_display()),
            'notes': ('Notes', lambda x: x.notes),
            'marked_by': ('Marked By', lambda x: x.session.marked_by.user.get_full_name() if x.session.marked_by else ''),
        },
    },
    'fee_invoices': {
        'label': 'Fee Invoice Register',
        'fields': {
            'invoice_number': ('Invoice No.', lambda x: x.invoice_number),
            'student_name': ('Student Name', lambda x: x.student.user.get_full_name()),
            'admission_number': ('Admission No.', lambda x: x.student.admission_number),
            'issued_date': ('Issued Date', lambda x: x.issued_date),
            'due_date': ('Due Date', lambda x: x.due_date),
            'amount': ('Amount', lambda x: x.amount),
            'amount_paid': ('Paid', lambda x: x.amount_paid),
            'balance': ('Balance', lambda x: x.balance),
            'currency': ('Currency', lambda x: x.currency),
            'status': ('Status', lambda x: x.get_status_display()),
        },
    },
    'results': {
        'label': 'Academic Results Register',
        'fields': {
            'admission_number': ('Admission No.', lambda x: x.student.admission_number),
            'student_name': ('Student Name', lambda x: x.student.user.get_full_name()),
            'class': ('Class', lambda x: str(x.class_section)),
            'term': ('Term', lambda x: x.term.name),
            'subject': ('Subject', lambda x: x.subject.name),
            'continuous_assessment': ('Continuous Assessment', lambda x: x.continuous_assessment),
            'exam_score': ('Exam Score', lambda x: x.exam_score),
            'total_score': ('Total Score', lambda x: x.total_score),
            'grade': ('Grade', lambda x: x.grade),
            'status': ('Approval Status', lambda x: x.get_status_display()),
        },
    },
    'transport_allocations': {
        'label': 'Transport Allocation Register',
        'fields': {
            'admission_number': ('Admission No.', lambda x: x.student.admission_number),
            'student_name': ('Student', lambda x: x.student.user.get_full_name()),
            'route': ('Route', lambda x: x.route.name),
            'vehicle': ('Vehicle', lambda x: x.route.vehicle.registration_number if x.route.vehicle else ''),
            'driver': ('Driver', lambda x: x.route.driver.name if x.route.driver else ''),
            'pickup': ('Pickup Stop', lambda x: x.pickup_stop.name),
            'dropoff': ('Drop-off Stop', lambda x: x.dropoff_stop.name),
            'start_date': ('Start Date', lambda x: x.start_date),
            'end_date': ('End Date', lambda x: x.end_date),
            'status': ('Status', lambda x: 'Active' if x.is_active else 'Ended'),
        },
    },
    'hostel_residents': {
        'label': 'Hostel Resident Register',
        'fields': {
            'admission_number': ('Admission No.', lambda x: x.student.admission_number),
            'student_name': ('Student', lambda x: x.student.user.get_full_name()),
            'building': ('Boarding House', lambda x: x.bed.room.building.name),
            'room': ('Room', lambda x: x.bed.room.name),
            'bed': ('Bed', lambda x: x.bed.bed_number),
            'start_date': ('Start Date', lambda x: x.start_date),
            'end_date': ('End Date', lambda x: x.end_date),
            'status': ('Status', lambda x: 'Resident' if x.is_active else 'Former resident'),
        },
    },
    'inventory_stocktakes': {
        'label': 'Physical Stocktake Variance Register',
        'fields': {
            'stocktake_date': ('Stocktake Date', lambda x: x.stocktake.stocktake_date),
            'campus': ('Campus', lambda x: x.stocktake.campus.name),
            'asset': ('Asset', lambda x: x.asset.name),
            'category': ('Category', lambda x: x.asset.category.name),
            'system_quantity': ('System Quantity', lambda x: x.system_quantity),
            'counted_quantity': ('Counted Quantity', lambda x: x.counted_quantity),
            'variance': ('Variance', lambda x: x.variance),
            'status': ('Stocktake Status', lambda x: x.stocktake.get_status_display()),
            'notes': ('Notes', lambda x: x.notes),
        },
    },
    'inventory_assets': {
        'label': 'Inventory & Assets Register',
        'fields': {
            'category': ('Category', lambda x: x.category.name),
            'name': ('Asset / Item', lambda x: x.name),
            'description': ('Description', lambda x: x.description),
            'quantity': ('Quantity on Hand', lambda x: x.quantity),
            'minimum_quantity': ('Reorder Level', lambda x: x.minimum_quantity),
            'unit_cost': ('Unit Cost', lambda x: x.unit_cost),
            'stock_value': ('Stock Value', lambda x: x.stock_value),
            'is_low_stock': ('Low Stock', lambda x: 'Yes' if x.is_low_stock else 'No'),
            'condition': ('Condition', lambda x: x.condition),
            'location': ('Recorded Location', lambda x: x.location),
            'date_added': ('Date Added', lambda x: x.date_added),
        },
    },
    'canteen_sales': {
        'label': 'Canteen Sales Register',
        'fields': {
            'date': ('Sale Date', lambda x: x.sold_at),
            'campus': ('Campus', lambda x: x.campus.name),
            'menu_item': ('Menu Item', lambda x: x.menu_item.name),
            'category': ('Category', lambda x: x.menu_item.category),
            'student': ('Student', lambda x: x.student.user.get_full_name() if x.student else 'Walk-in'),
            'admission_number': ('Admission No.', lambda x: x.student.admission_number if x.student else ''),
            'quantity': ('Quantity', lambda x: x.quantity),
            'unit_price': ('Unit Price', lambda x: x.unit_price),
            'total': ('Sale Total', lambda x: x.total),
            'payment_method': ('Payment Method', lambda x: x.get_payment_method_display()),
            'cashier': ('Cashier', lambda x: x.sold_by.get_full_name() if x.sold_by else ''),
        },
    },
    'transport_maintenance': {
        'label': 'Vehicle Maintenance Register',
        'fields': {
            'vehicle': ('Vehicle', lambda x: x.vehicle.registration_number),
            'campus': ('Campus', lambda x: x.campus.name),
            'service_type': ('Service Type', lambda x: x.service_type),
            'vendor': ('Vendor', lambda x: x.vendor),
            'scheduled_date': ('Scheduled Date', lambda x: x.scheduled_date),
            'completed_date': ('Completed Date', lambda x: x.completed_date),
            'odometer': ('Odometer', lambda x: x.odometer),
            'cost': ('Service Cost', lambda x: x.cost),
            'status': ('Status', lambda x: x.get_status_display()),
            'notes': ('Notes', lambda x: x.notes),
        },
    },
    'hostel_inspections': {
        'label': 'Hostel Inspection Register',
        'fields': {
            'date': ('Inspection Date', lambda x: x.inspection_date),
            'campus': ('Campus', lambda x: x.campus.name),
            'building': ('Building', lambda x: x.building.name),
            'room': ('Room', lambda x: x.room.name if x.room else 'All rooms'),
            'overall_status': ('Overall', lambda x: x.get_overall_status_display()),
            'cleanliness': ('Cleanliness', lambda x: x.get_cleanliness_display()),
            'safety': ('Safety', lambda x: x.get_safety_display()),
            'maintenance': ('Maintenance', lambda x: x.get_maintenance_display()),
            'follow_up_required': ('Follow-up', lambda x: 'Yes' if x.follow_up_required else 'No'),
            'follow_up_due': ('Follow-up Due', lambda x: x.follow_up_due),
            'notes': ('Notes', lambda x: x.notes),
        },
    },
    'library_copies': {
        'label': 'Library Copy Register',
        'fields': {
            'title': ('Book Title', lambda x: x.book.title),
            'author': ('Author', lambda x: x.book.authors),
            'accession_number': ('Accession No.', lambda x: x.accession_number),
            'barcode': ('Barcode', lambda x: x.barcode),
            'campus': ('Campus', lambda x: x.campus.name),
            'shelf_location': ('Shelf', lambda x: x.shelf_location),
            'condition': ('Condition', lambda x: x.get_condition_display()),
            'status': ('Availability', lambda x: x.get_status_display()),
            'unit_cost': ('Unit Cost', lambda x: x.unit_cost),
            'acquired_on': ('Acquired On', lambda x: x.acquired_on),
        },
    },
    'library_reservations': {
        'label': 'Library Reservations Register',
        'fields': {
            'requested_at': ('Requested', lambda x: x.requested_at),
            'book': ('Book', lambda x: x.book.title),
            'admission_number': ('Admission No.', lambda x: x.student.admission_number),
            'student': ('Student', lambda x: x.student.user.get_full_name()),
            'campus': ('Campus', lambda x: x.campus.name),
            'copy': ('Accession No.', lambda x: x.copy.accession_number if x.copy else ''),
            'status': ('Status', lambda x: x.get_status_display()),
            'expires_at': ('Collection Deadline', lambda x: x.expires_at),
        },
    },
    'library_loans': {
        'label': 'Library Circulation Register',
        'fields': {
            'title': ('Book Title', lambda x: x.copy.book.title),
            'accession_number': ('Accession No.', lambda x: x.copy.accession_number),
            'admission_number': ('Admission No.', lambda x: x.student.admission_number),
            'student': ('Student', lambda x: x.student.user.get_full_name()),
            'campus': ('Campus', lambda x: x.campus.name),
            'issued_at': ('Issued At', lambda x: x.issued_at),
            'due_at': ('Due Date', lambda x: x.due_at),
            'returned_at': ('Returned At', lambda x: x.returned_at),
            'status': ('Loan Status', lambda x: 'Overdue' if x.is_overdue else x.get_status_display()),
            'renewal_count': ('Renewals', lambda x: x.renewal_count),
            'overdue_days': ('Overdue Days', lambda x: x.overdue_days),
            'estimated_fine': ('Estimated Fine', lambda x: x.estimated_fine),
        },
    },
    'transport_runs': {
        'label': 'Daily Transport Run Register',
        'fields': {
            'date': ('Service Date', lambda x: x.service_date),
            'route': ('Route', lambda x: x.route.name),
            'direction': ('Direction', lambda x: x.get_direction_display()),
            'vehicle': ('Vehicle', lambda x: x.route.vehicle.registration_number if x.route.vehicle else ''),
            'driver': ('Driver', lambda x: x.route.driver.name if x.route.driver else ''),
            'status': ('Trip Status', lambda x: x.get_status_display()),
            'started_at': ('Departure', lambda x: x.started_at),
            'completed_at': ('Arrival', lambda x: x.completed_at),
        },
    },
    'hostel_roll_calls': {
        'label': 'Hostel Roll Call Register',
        'fields': {
            'date': ('Date', lambda x: x.roll_call.date),
            'campus': ('Campus', lambda x: x.roll_call.campus.name),
            'session': ('Session', lambda x: x.roll_call.get_session_display()),
            'admission_number': ('Admission No.', lambda x: x.allocation.student.admission_number),
            'student_name': ('Resident', lambda x: x.allocation.student.user.get_full_name()),
            'building': ('Building', lambda x: x.allocation.bed.room.building.name),
            'room': ('Room', lambda x: x.allocation.bed.room.name),
            'bed': ('Bed', lambda x: x.allocation.bed.bed_number),
            'status': ('Attendance', lambda x: x.get_status_display()),
            'notes': ('Notes', lambda x: x.notes),
        },
    },
    'hostel_leave_passes': {
        'label': 'Hostel Leave Pass Register',
        'fields': {
            'requested_at': ('Requested', lambda x: x.requested_at),
            'admission_number': ('Admission No.', lambda x: x.allocation.student.admission_number),
            'student_name': ('Resident', lambda x: x.allocation.student.user.get_full_name()),
            'destination': ('Destination', lambda x: x.destination),
            'reason': ('Reason', lambda x: x.reason),
            'expected_return_at': ('Expected Return', lambda x: x.expected_return_at),
            'actual_return_at': ('Actual Return', lambda x: x.actual_return_at),
            'status': ('Pass Status', lambda x: x.get_status_display()),
        },
    },
    'hostel_visitors': {
        'label': 'Hostel Visitor Register',
        'fields': {
            'visitor_name': ('Visitor', lambda x: x.visitor_name),
            'phone': ('Phone', lambda x: x.phone),
            'campus': ('Campus', lambda x: x.campus.name),
            'visiting_student': ('Visiting Resident', lambda x: x.visiting_student.user.get_full_name() if x.visiting_student else ''),
            'purpose': ('Purpose', lambda x: x.purpose),
            'checked_in_at': ('Check-in', lambda x: x.checked_in_at),
            'checked_out_at': ('Check-out', lambda x: x.checked_out_at),
        },
    },
    'fee_payments': {
        'label': 'Fee Payments Register',
        'fields': {
            'payment_date': ('Payment Date', lambda x: x.payment_date),
            'invoice_number': ('Invoice No.', lambda x: x.invoice.invoice_number),
            'admission_number': ('Admission No.', lambda x: x.invoice.student.admission_number),
            'student_name': ('Student Name', lambda x: x.invoice.student.user.get_full_name()),
            'amount': ('Amount Received', lambda x: x.amount),
            'applied_amount': ('Applied to Invoice', lambda x: x.applied_amount),
            'currency': ('Currency', lambda x: x.currency),
            'method': ('Payment Method', lambda x: x.get_method_display()),
            'reference': ('Reference', lambda x: x.reference),
            'status': ('Payment Status', lambda x: x.get_status_display()),
        },
    },
    'lms_submissions': {
        'label': 'LMS Assignment Submissions',
        'fields': {
            'course': ('Course', lambda x: x.assignment.course.title),
            'class': ('Class', lambda x: str(x.assignment.course.class_section)),
            'subject': ('Subject', lambda x: x.assignment.course.subject.name),
            'assignment': ('Assignment', lambda x: x.assignment.title),
            'submitted_at': ('Submitted At', lambda x: x.submitted_at),
            'status': ('Submission Status', lambda x: x.get_status_display()),
            'score': ('Score', lambda x: x.score),
            'maximum_score': ('Maximum Score', lambda x: x.assignment.max_score),
        },
    },
    'lms_quiz_attempts': {
        'label': 'LMS Quiz Attempts',
        'fields': {
            'course': ('Course', lambda x: x.quiz.course.title),
            'class': ('Class', lambda x: str(x.quiz.course.class_section)),
            'subject': ('Subject', lambda x: x.quiz.course.subject.name),
            'quiz': ('Quiz', lambda x: x.quiz.title),
            'started_at': ('Started At', lambda x: x.started_at),
            'submitted_at': ('Submitted At', lambda x: x.submitted_at),
            'status': ('Attempt Status', lambda x: x.get_status_display() if hasattr(x, 'get_status_display') else x.status.replace('_', ' ').title()),
            'mcq_score': ('Multiple Choice Score', lambda x: x.mcq_score),
            'written_score': ('Written Score', lambda x: x.written_score),
        },
    },
    'discipline_cases': {
        'label': 'Restricted Discipline Case Register',
        'fields': {
            'incident_date': ('Incident Date', lambda x: x.incident_date),
            'campus': ('Campus', lambda x: x.campus.name),
            'category': ('Category', lambda x: x.get_category_display()),
            'severity': ('Severity', lambda x: x.get_severity_display()),
            'status': ('Case Status', lambda x: x.get_status_display()),
            'guardian_notified': ('Guardian Contact Recorded', lambda x: 'Yes' if x.guardian_notified else 'No'),
        },
    },
    'hr_employees': {
        'label': 'Restricted HR Employee Register',
        'fields': {
            'employee_number': ('Employee No.', lambda x: x.employee_number),
            'employee_name': ('Employee', lambda x: x.display_name),
            'department': ('Department', lambda x: x.department.name if x.department else ''),
            'position': ('Position', lambda x: x.position.title if x.position else ''),
            'campus': ('Campus', lambda x: x.primary_campus.name if x.primary_campus else ''),
            'hire_date': ('Hire Date', lambda x: x.hire_date),
            'status': ('Employment Status', lambda x: x.get_status_display()),
        },
    },
    'hr_contracts': {
        'label': 'Restricted HR Contract Register',
        'fields': {
            'contract_number': ('Contract No.', lambda x: x.contract_number),
            'employee_number': ('Employee No.', lambda x: x.employee.employee_number),
            'employee_name': ('Employee', lambda x: x.employee.display_name),
            'contract_type': ('Contract Type', lambda x: x.get_contract_type_display()),
            'pay_frequency': ('Pay Frequency', lambda x: x.get_pay_frequency_display()),
            'base_salary': ('Contractual Base Salary', lambda x: x.base_salary),
            'currency': ('Currency', lambda x: x.currency),
            'start_date': ('Start Date', lambda x: x.start_date),
            'end_date': ('End Date', lambda x: x.end_date),
            'status': ('Contract Status', lambda x: x.get_status_display()),
        },
    },
    'hr_attendance': {
        'label': 'Restricted Staff Attendance Register',
        'fields': {
            'employee_number': ('Employee No.', lambda x: x.employee.employee_number),
            'employee_name': ('Employee', lambda x: x.employee.display_name),
            'date': ('Date', lambda x: x.attendance_date),
            'campus': ('Campus', lambda x: x.campus.name if x.campus else ''),
            'status': ('Attendance', lambda x: x.get_status_display()),
            'hours': ('Hours Worked', lambda x: x.hours_worked),
        },
    },
    'hr_leave': {
        'label': 'Restricted Staff Leave Register',
        'fields': {
            'employee_number': ('Employee No.', lambda x: x.employee.employee_number),
            'employee_name': ('Employee', lambda x: x.employee.display_name),
            'leave_type': ('Leave Type', lambda x: x.leave_type.name),
            'start_date': ('Start Date', lambda x: x.start_date),
            'end_date': ('End Date', lambda x: x.end_date),
            'days': ('Requested Days', lambda x: x.requested_days),
            'paid': ('Paid Leave', lambda x: 'Yes' if x.leave_type.paid else 'No'),
            'status': ('Status', lambda x: x.get_status_display()),
        },
    },
    'hr_overtime': {
        'label': 'Restricted Staff Overtime Register',
        'fields': {
            'employee_number': ('Employee No.', lambda x: x.employee.employee_number),
            'employee_name': ('Employee', lambda x: x.employee.display_name),
            'work_date': ('Work Date', lambda x: x.work_date),
            'overtime_type': ('Overtime Type', lambda x: x.get_overtime_type_display()),
            'hours': ('Hours', lambda x: x.hours),
            'status': ('Status', lambda x: x.get_status_display()),
        },
    },
    'hr_payroll': {
        'label': 'Restricted Payroll Component Register',
        'fields': {
            'run': ('Payroll Run', lambda x: x.run.run_number),
            'employee_number': ('Employee No.', lambda x: x.employee.employee_number),
            'employee_name': ('Employee', lambda x: x.employee.display_name),
            'component': ('Component', lambda x: x.component_label),
            'category': ('Category', lambda x: x.category.title()),
            'currency': ('Currency', lambda x: x.currency),
            'amount': ('Amount', lambda x: x.amount),
            'run_status': ('Run Status', lambda x: x.run.get_status_display()),
        },
    },
    'hr_loans': {
        'label': 'Restricted Employee Loan & Advance Register',
        'fields': {
            'reference': ('Loan Reference', lambda x: x.reference),
            'employee_number': ('Employee No.', lambda x: x.employee.employee_number),
            'employee_name': ('Employee', lambda x: x.employee.display_name),
            'description': ('Description', lambda x: x.description),
            'principal': ('Principal', lambda x: x.principal_amount),
            'installment': ('Installment', lambda x: x.installment_amount),
            'outstanding': ('Outstanding Balance', lambda x: x.principal_amount - x.repaid_total),
            'currency': ('Currency', lambda x: x.currency),
            'status': ('Status', lambda x: x.get_status_display()),
        },
    },
}


def _school_for_user(request):
    school = get_default_school()
    if school is None:
        raise PermissionDenied("No school is selected.")
    if not request.user.is_superuser and not SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).exists():
        raise PermissionDenied("You do not have access to this school's reports.")
    return school


def _accessible_campus_ids(request, school):
    if request.user.is_superuser:
        return None
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None:
        raise PermissionDenied("You do not have access to this school's reports.")
    if membership.role in {"admin", "headmaster", "central_bursar"}:
        return None
    return list(CampusUserAssignment.objects.filter(
        school_user=membership, is_active=True
    ).values_list("campus_id", flat=True))


HR_REPORT_TYPES = {
    "hr_employees", "hr_contracts", "hr_attendance",
    "hr_leave", "hr_overtime", "hr_payroll", "hr_loans",
}


# The module whose records each register contains. Reading the register needs
# the same right as reading the records themselves.
REPORT_MODULES = {
    "students": "students", "attendance": "attendance", "results": "examinations",
    "fee_invoices": "fees", "fee_payments": "fees",
    "transport_allocations": "transport", "transport_maintenance": "transport", "transport_runs": "transport",
    "hostel_residents": "hostel", "hostel_inspections": "hostel", "hostel_roll_calls": "hostel",
    "hostel_leave_passes": "hostel", "hostel_visitors": "hostel",
    "library_reservations": "library", "library_copies": "library", "library_loans": "library",
    "canteen_sales": "canteen", "inventory_stocktakes": "inventory", "inventory_assets": "inventory",
    "lms_submissions": "lms", "lms_quiz_attempts": "lms",
}


def _can_open_report(request, report_type, school):
    try:
        _require_sensitive_report_access(request, report_type, school)
    except PermissionDenied:
        return False
    return True


def _require_sensitive_report_access(request, report_type, school):
    if request.user.is_superuser:
        return
    membership = SchoolUser.objects.filter(
        user=request.user, school=school, is_active=True
    ).first()
    if membership is None or membership.role in {"student", "parent"}:
        raise PermissionDenied("School registers are available to staff only.")
    module = REPORT_MODULES.get(report_type)
    if module and not has_school_permission(request.user, module, "read", school):
        raise PermissionDenied("Your role does not include the records in this report.")
    if report_type == "discipline_cases":
        if membership is None or membership.role not in {"admin", "headmaster"}:
            raise PermissionDenied("Restricted discipline reports are available only to the school administrator or headteacher.")
    if report_type in HR_REPORT_TYPES:
        if membership is None or not has_school_permission(
            request.user, "hr-payroll", "read", school
        ):
            raise PermissionDenied("Restricted HR reports require HR & Payroll read permission.")


def _queryset(report_type, school, filters, campus_ids=None):
    date_from = parse_date(filters.get('date_from', '') or '')
    date_to = parse_date(filters.get('date_to', '') or '')
    if report_type == 'students':
        qs = Student.objects.filter(school=school).select_related('user', 'current_class')
        if date_from:
            qs = qs.filter(date_joined__gte=date_from)
        if date_to:
            qs = qs.filter(date_joined__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(
                Q(current_class__campus_id__in=campus_ids)
                | Q(campus_enrollments__is_current=True, campus_enrollments__campus_id__in=campus_ids)
            ).distinct()
        return qs.order_by('admission_number')
    if report_type == 'attendance':
        qs = AttendanceRecord.objects.filter(session__school=school).select_related(
            'student__user', 'session__class_section', 'session__marked_by__user'
        )
        if date_from:
            qs = qs.filter(session__date__gte=date_from)
        if date_to:
            qs = qs.filter(session__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(session__class_section__campus_id__in=campus_ids)
        return qs.order_by('session__date', 'student__user__last_name')
    if report_type == 'fee_invoices':
        qs = FeeInvoice.objects.filter(school=school, is_void=False).select_related(
            'student__user'
        )
        if str(filters.get('outstanding_only', '')).lower() in {'1', 'true', 'yes'}:
            qs = qs.filter(balance__gt=0)
        if date_from:
            qs = qs.filter(issued_date__gte=date_from)
        if date_to:
            qs = qs.filter(issued_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(
                Q(student__current_class__campus_id__in=campus_ids)
                | Q(student__campus_enrollments__is_current=True, student__campus_enrollments__campus_id__in=campus_ids)
            ).distinct()
        return qs.order_by('-issued_date', 'invoice_number')
    if report_type == 'results':
        qs = StudentResult.objects.filter(
            class_section__school=school, status__in=('approved', 'locked')
        ).select_related(
            'student__user', 'class_section', 'term', 'subject'
        )
        if date_from:
            qs = qs.filter(updated_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(updated_at__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(class_section__campus_id__in=campus_ids)
        return qs.order_by('-term__start_date', 'student__admission_number', 'subject__name')
    if report_type == 'fee_payments':
        qs = FeePayment.objects.filter(
            invoice__school=school, status='confirmed'
        ).select_related('invoice__student__user')
        if date_from:
            qs = qs.filter(payment_date__date__gte=date_from)
        if date_to:
            qs = qs.filter(payment_date__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(
                Q(invoice__student__current_class__campus_id__in=campus_ids)
                | Q(invoice__student__campus_enrollments__is_current=True, invoice__student__campus_enrollments__campus_id__in=campus_ids)
            ).distinct()
        return qs.order_by('-payment_date', 'invoice__invoice_number')
    if report_type == 'transport_allocations':
        qs = StudentTransportAllocation.objects.filter(school=school).select_related(
            'student__user', 'route__vehicle', 'route__driver', 'pickup_stop', 'dropoff_stop'
        )
        if date_from:
            qs = qs.filter(start_date__gte=date_from)
        if date_to:
            qs = qs.filter(start_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-start_date', 'student__admission_number')
    if report_type == 'hostel_residents':
        qs = BoardingAllocation.objects.filter(school=school).select_related(
            'student__user', 'bed__room__building'
        )
        if date_from:
            qs = qs.filter(start_date__gte=date_from)
        if date_to:
            qs = qs.filter(start_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-start_date', 'student__admission_number')
    if report_type == 'hostel_inspections':
        qs = HostelInspection.objects.filter(school=school).select_related('campus', 'building', 'room')
        if date_from:
            qs = qs.filter(inspection_date__gte=date_from)
        if date_to:
            qs = qs.filter(inspection_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-inspection_date', 'campus__name', 'building__name')
    if report_type == 'library_reservations':
        qs = LibraryReservation.objects.filter(school=school).select_related(
            'book', 'student__user', 'campus', 'copy'
        )
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        if date_from:
            qs = qs.filter(requested_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(requested_at__date__lte=date_to)
        return qs.order_by('-requested_at')
    if report_type == 'library_copies':
        qs = LibraryCopy.objects.filter(school=school).select_related('book', 'campus')
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        if date_from:
            qs = qs.filter(acquired_on__gte=date_from)
        if date_to:
            qs = qs.filter(acquired_on__lte=date_to)
        return qs.order_by('campus__name', 'book__title', 'accession_number')
    if report_type == 'library_loans':
        qs = LibraryLoan.objects.filter(school=school).select_related(
            'copy__book', 'student__user', 'campus'
        )
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        if date_from:
            qs = qs.filter(issued_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(issued_at__date__lte=date_to)
        return qs.order_by('-issued_at', 'student__admission_number')
    if report_type == 'canteen_sales':
        qs = MealSale.objects.filter(school=school).select_related(
            'campus', 'menu_item', 'student__user', 'sold_by'
        )
        if date_from:
            qs = qs.filter(sold_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(sold_at__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-sold_at')
    if report_type == 'transport_maintenance':
        qs = VehicleMaintenance.objects.filter(school=school).select_related('campus', 'vehicle')
        if date_from:
            qs = qs.filter(scheduled_date__gte=date_from)
        if date_to:
            qs = qs.filter(scheduled_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-scheduled_date', 'vehicle__registration_number')
    if report_type == 'transport_runs':
        qs = TransportRun.objects.filter(school=school).select_related('route__vehicle', 'route__driver', 'campus')
        if date_from:
            qs = qs.filter(service_date__gte=date_from)
        if date_to:
            qs = qs.filter(service_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-service_date', 'route__name')
    if report_type == 'hostel_roll_calls':
        qs = HostelRollCallEntry.objects.filter(roll_call__school=school).select_related(
            'roll_call__campus', 'allocation__student__user', 'allocation__bed__room__building'
        )
        if date_from:
            qs = qs.filter(roll_call__date__gte=date_from)
        if date_to:
            qs = qs.filter(roll_call__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(roll_call__campus_id__in=campus_ids)
        return qs.order_by('-roll_call__date', 'allocation__student__admission_number')
    if report_type == 'hostel_leave_passes':
        qs = HostelLeavePass.objects.filter(school=school).select_related(
            'campus', 'allocation__student__user', 'approved_by'
        )
        if date_from:
            qs = qs.filter(requested_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(requested_at__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-requested_at')
    if report_type == 'hostel_visitors':
        qs = HostelVisitorLog.objects.filter(school=school).select_related('campus', 'visiting_student__user')
        if date_from:
            qs = qs.filter(checked_in_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(checked_in_at__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-checked_in_at')
    if report_type == 'inventory_stocktakes':
        qs = AssetStocktakeLine.objects.filter(stocktake__school=school).select_related(
            'stocktake__campus', 'asset__category'
        )
        if campus_ids is not None:
            qs = qs.filter(stocktake__campus_id__in=campus_ids)
        if date_from:
            qs = qs.filter(stocktake__stocktake_date__gte=date_from)
        if date_to:
            qs = qs.filter(stocktake__stocktake_date__lte=date_to)
        return qs.order_by('-stocktake__stocktake_date', 'asset__name')
    if report_type == 'inventory_assets':
        qs = AssetItem.objects.filter(school=school, is_active=True).select_related('category', 'campus')
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        if date_from:
            qs = qs.filter(date_added__gte=date_from)
        if date_to:
            qs = qs.filter(date_added__lte=date_to)
        return qs.order_by('category__name', 'name')
    if report_type == 'lms_submissions':
        qs = Submission.objects.filter(assignment__course__school=school).select_related(
            'assignment__course__class_section', 'assignment__course__subject', 'assignment__course'
        )
        if date_from:
            qs = qs.filter(submitted_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(submitted_at__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(assignment__course__campus_id__in=campus_ids)
        return qs.order_by('-submitted_at', 'assignment__title')
    if report_type == 'lms_quiz_attempts':
        qs = QuizAttempt.objects.filter(quiz__course__school=school).select_related(
            'quiz__course__class_section', 'quiz__course__subject', 'quiz__course'
        )
        if date_from:
            qs = qs.filter(started_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(started_at__date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(quiz__course__campus_id__in=campus_ids)
        return qs.order_by('-started_at', 'quiz__title')
    if report_type == 'discipline_cases':
        qs = DisciplineCase.objects.filter(school=school).select_related('campus')
        if date_from:
            qs = qs.filter(incident_date__gte=date_from)
        if date_to:
            qs = qs.filter(incident_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(campus_id__in=campus_ids)
        return qs.order_by('-incident_date', '-created_at')
    if report_type == "hr_employees":
        qs = Employee.objects.filter(school=school).select_related("department", "position", "primary_campus")
        if date_from:
            qs = qs.filter(hire_date__gte=date_from)
        if date_to:
            qs = qs.filter(hire_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(Q(primary_campus_id__in=campus_ids) | Q(campus_assignments__campus_id__in=campus_ids, campus_assignments__is_active=True)).distinct()
        return qs.order_by("employee_number")
    if report_type == "hr_contracts":
        qs = EmploymentContract.objects.filter(employee__school=school).select_related("employee", "employee__department", "employee__primary_campus")
        if date_from:
            qs = qs.filter(start_date__gte=date_from)
        if date_to:
            qs = qs.filter(start_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(Q(employee__primary_campus_id__in=campus_ids) | Q(employee__campus_assignments__campus_id__in=campus_ids, employee__campus_assignments__is_active=True)).distinct()
        return qs.order_by("-start_date", "employee__employee_number")
    if report_type == "hr_attendance":
        qs = StaffAttendance.objects.filter(employee__school=school).select_related("employee", "campus")
        if date_from:
            qs = qs.filter(attendance_date__gte=date_from)
        if date_to:
            qs = qs.filter(attendance_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(Q(campus_id__in=campus_ids) | Q(employee__campus_assignments__campus_id__in=campus_ids, employee__campus_assignments__is_active=True)).distinct()
        return qs.order_by("-attendance_date", "employee__employee_number")
    if report_type == "hr_leave":
        qs = LeaveRequest.objects.filter(employee__school=school).select_related("employee", "leave_type")
        if date_from:
            qs = qs.filter(start_date__gte=date_from)
        if date_to:
            qs = qs.filter(start_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(employee__primary_campus_id__in=campus_ids)
        return qs.order_by("-start_date", "employee__employee_number")
    if report_type == "hr_overtime":
        qs = OvertimeRequest.objects.filter(employee__school=school).select_related("employee")
        if date_from:
            qs = qs.filter(work_date__gte=date_from)
        if date_to:
            qs = qs.filter(work_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(employee__primary_campus_id__in=campus_ids)
        return qs.order_by("-work_date", "employee__employee_number")
    if report_type == "hr_loans":
        qs = EmployeeLoan.objects.filter(employee__school=school).select_related("employee").annotate(
            repaid_total=Coalesce(
                Sum("repayments__amount"), Value(Decimal("0.00")),
                output_field=DecimalField(max_digits=16, decimal_places=2),
            )
        )
        if date_from:
            qs = qs.filter(start_date__gte=date_from)
        if date_to:
            qs = qs.filter(start_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(Q(employee__primary_campus_id__in=campus_ids) | Q(employee__campus_assignments__campus_id__in=campus_ids, employee__campus_assignments__is_active=True)).distinct()
        return qs.order_by("-created_at", "employee__employee_number")
    if report_type == "hr_payroll":
        qs = PayrollLine.objects.filter(
            run__school=school, run__status__in=("approved", "posted", "paid"),
        ).select_related("run", "employee")
        if date_from:
            qs = qs.filter(run__period__end_date__gte=date_from)
        if date_to:
            qs = qs.filter(run__period__end_date__lte=date_to)
        if campus_ids is not None:
            qs = qs.filter(employee__primary_campus_id__in=campus_ids)
        return qs.order_by("-run__period__end_date", "employee__employee_number", "component_code")
    raise PermissionDenied("Unsupported report type.")


def _rows(definition, school, campus_ids=None):
    spec = REPORTS.get(definition.report_type)
    if not spec:
        raise PermissionDenied("Unsupported report type.")
    selected = [key for key in definition.columns if key in spec['fields']]
    if not selected:
        selected = list(spec['fields'])
    labels = [spec['fields'][key][0] for key in selected]
    rows = []
    for obj in _queryset(definition.report_type, school, definition.filters, campus_ids=campus_ids)[:10000]:
        rows.append([spec['fields'][key][1](obj) for key in selected])
    return labels, rows


@login_required
def report_builder(request):
    school = _school_for_user(request)
    saved = ReportDefinition.objects.filter(school=school).order_by('name')
    saved = [item for item in saved if _can_open_report(request, item.report_type, school)]
    allowed_types = [key for key in REPORTS if _can_open_report(request, key, school)]
    if not allowed_types:
        raise PermissionDenied("Your role does not include any school registers.")
    can_save = has_school_permission(request.user, 'reports', 'edit', school)
    selected_definition = None
    # Previews may also arrive as GET: read-only roles cannot submit changes.
    if request.method == 'POST' or 'report_type' in request.GET:
        params = request.POST if request.method == 'POST' else request.GET
        report_type = params.get('report_type', 'students')
        _require_sensitive_report_access(request, report_type, school)
        spec = REPORTS.get(report_type)
        if not spec:
            raise PermissionDenied("Unsupported report type.")
        columns = [key for key in params.getlist('columns') if key in spec['fields']]
        name = (params.get('name') or '').strip()
        if not columns or params.get('change_type'):
            # A different register starts with all of its own columns.
            columns = list(spec['fields'])
        if params.get('change_type') and name in {item['label'] for item in REPORTS.values()}:
            name = spec['label']
        filters = {
            'date_from': params.get('date_from', ''),
            'date_to': params.get('date_to', ''),
        }
        page_size = params.get('page_size', 'A4')
        if page_size not in {'A4', 'LETTER', 'LEGAL'}:
            page_size = 'A4'
        orientation = params.get('orientation', 'landscape')
        if orientation not in {'portrait', 'landscape'}:
            orientation = 'landscape'
        accent_color = params.get('accent_color', '#2563EB')
        if not re.fullmatch(r'#[0-9A-Fa-f]{6}', accent_color):
            accent_color = '#2563EB'
        if request.POST.get('save_report') == '1':
            if not name:
                name = f"{spec['label']} {date.today().isoformat()}"
            selected_definition, created = ReportDefinition.objects.update_or_create(
                school=school, name=name,
                defaults={
                    'report_type': report_type, 'columns': columns,
                    'filters': filters, 'page_size': page_size,
                    'orientation': orientation, 'accent_color': accent_color,
                    'created_by': request.user,
                },
            )
            return redirect(f"{reverse('reports:builder')}?report={selected_definition.pk}")
        selected_definition = ReportDefinition(
            school=school, name=name or spec['label'],
            report_type=report_type, columns=columns, filters=filters,
            page_size=page_size, orientation=orientation, accent_color=accent_color,
        )
    else:
        report_id = request.GET.get('report')
        if report_id:
            selected_definition = get_object_or_404(ReportDefinition, pk=report_id, school=school)
        elif saved:
            selected_definition = saved[0]
        else:
            report_type = allowed_types[0]
            selected_definition = ReportDefinition(
                school=school, name=REPORTS[report_type]['label'], report_type=report_type,
                columns=list(REPORTS[report_type]['fields']), filters={},
            )

    _require_sensitive_report_access(request, selected_definition.report_type, school)
    labels, rows = _rows(selected_definition, school, campus_ids=_accessible_campus_ids(request, school))
    spec = REPORTS[selected_definition.report_type]
    field_choices = [
        {'key': key, 'label': value[0], 'checked': key in selected_definition.columns}
        for key, value in spec['fields'].items()
    ]
    return render(request, 'reports/builder.html', {
        'saved_reports': saved, 'definition': selected_definition,
        'report_types': [{'key': key, 'label': value['label']} for key, value in REPORTS.items() if key in allowed_types],
        'can_save': can_save,
        'can_export': has_school_permission(request.user, 'reports', 'export', school),
        'field_choices': field_choices, 'headers': labels, 'rows': rows[:100],
        'total_rows': len(rows), 'filters': selected_definition.filters,
    })


def _get_saved_report(request, pk):
    school = _school_for_user(request)
    definition = get_object_or_404(ReportDefinition, pk=pk, school=school)
    _require_sensitive_report_access(request, definition.report_type, school)
    headers, rows = _rows(definition, school, campus_ids=_accessible_campus_ids(request, school))
    return school, definition, headers, rows


@login_required
def report_builder_excel(request, pk):
    school, definition, headers, rows = _get_saved_report(request, pk)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = re.sub(r'[\[\]:*?/\\]', '-', definition.name)[:31] or 'Report'
    sheet.append([school.name])
    sheet.append([definition.name])
    sheet.append(headers)
    color = (definition.accent_color or school.theme_color or '#2563EB').lstrip('#')
    for cell in sheet[3]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor=color)
        cell.alignment = Alignment(horizontal='center')
    for row in rows:
        # Numbers stay numbers so that totals can be calculated in Excel.
        sheet.append([
            value if isinstance(value, (int, float, Decimal)) else '' if value is None else str(value)
            for value in row
        ])
        for cell in sheet[sheet.max_row]:
            if cell.data_type == 'f':
                cell.data_type = 's'
    for column in sheet.columns:
        letter = get_column_letter(column[0].column)
        width = min(max(max(len(str(cell.value or '')) for cell in column) + 2, 12), 42)
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = 'A4'
    sheet.auto_filter.ref = f'A3:{get_column_letter(len(headers))}{sheet.max_row}'
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    response = HttpResponse(output.read(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = attachment_header(f"{definition.name.replace(' ', '_')}.xlsx")
    return response


@login_required
def report_builder_pdf(request, pk):
    school, definition, headers, rows = _get_saved_report(request, pk)
    buffer = io.BytesIO()
    page_sizes = {'A4': A4, 'LETTER': LETTER, 'LEGAL': legal}
    base_size = page_sizes.get(definition.page_size, A4)
    page_size = landscape(base_size) if definition.orientation == 'landscape' else portrait(base_size)
    doc = SimpleDocTemplate(buffer, pagesize=page_size, rightMargin=24, leftMargin=24, topMargin=28, bottomMargin=28)
    styles = getSampleStyleSheet()
    header_style = ParagraphStyle('ReportHeader', parent=styles['BodyText'], textColor=colors.white)
    story = [Paragraph(escape(school.name), styles['Title']), Paragraph(escape(definition.name), styles['Heading2']), Spacer(1, 12)]
    table_data = [[Paragraph(f'<b>{escape(value)}</b>', header_style) for value in headers]]
    table_data.extend([[Paragraph(escape(str(value if value is not None else '')), styles['BodyText']) for value in row] for row in rows])
    table = Table(table_data, repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(definition.accent_color or school.theme_color or '#2563EB')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#D1D5DB')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
    ]))
    story.append(table)
    doc.build(story)
    buffer.seek(0)
    response = HttpResponse(buffer.read(), content_type='application/pdf')
    response['Content-Disposition'] = attachment_header(f"{definition.name.replace(' ', '_')}.pdf")
    return response
