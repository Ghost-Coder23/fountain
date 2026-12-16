from django.core.management.base import BaseCommand
from django.utils import timezone
from calendar import monthrange
from datetime import date
from django.db import transaction
from django.db.models import Q
from fees.models import FeeStructure, FeeInvoice, PaymentConfig
from academics.models import Student
from core.utils import get_default_school
from results.models import Term

class Command(BaseCommand):
    help = 'Generate monthly invoices for schools with auto generation enabled'

    def add_arguments(self, parser):
        parser.add_argument('--year', type=int, help='Year for invoices (defaults to current year)')
        parser.add_argument('--month', type=int, help='Month for invoices (1-12). Defaults to current month')
        parser.add_argument('--school', type=int, help='Specific school id to generate for')
        parser.add_argument('--now', action='store_true', help='Run even if automatic generation is off or today is not the configured day')

    def handle(self, *args, **options):
        today = timezone.now().date()
        year = options.get('year') or today.year
        month = options.get('month') or today.month
        school_id = options.get('school')
        run_now = options.get('now')
        month_start = date(year, month, 1)
        month_end = date(year, month, monthrange(year, month)[1])

        # Get fee structures for target month (monthly billing) and schools with auto enabled
        structs = FeeStructure.objects.filter(
            billing_cycle='monthly',
            academic_year__start_date__lte=month_end, academic_year__end_date__gte=month_start,
        ).filter(Q(month__isnull=True) | Q(month=month))
        if school_id:
            structs = structs.filter(school_id=school_id)

        processed = already_billed = fees = 0
        for s in structs.select_related('school', 'academic_year'):
            try:
                config = s.school.payment_config
            except PaymentConfig.DoesNotExist:
                continue
            if not config.auto_generate_invoices and not run_now:
                continue
            if not run_now and config.invoice_generation_day != today.day and (not options.get('month')):
                # If called without --month, only run on the configured day
                continue

            # Determine which students should receive this structure
            fees += 1
            campus_id = s.academic_year.campus_id
            students_qs = Student.objects.filter(school=s.school, is_active=True).filter(
                Q(current_class__campus=campus_id)
                | Q(current_class__isnull=True, campus_enrollments__campus=campus_id, campus_enrollments__is_current=True)
            ).distinct()
            if s.class_level:
                students_qs = students_qs.filter(current_class__class_level=s.class_level)

            for student in students_qs:
                # Avoid creating duplicate invoice for same student/structure/month
                # (the fee's own id keeps two monthly fees for one student apart).
                invoice_number = f"{year}{month:02d}{s.school.id}-{s.pk}-{student.admission_number}"[:50]
                if FeeInvoice.objects.filter(
                    school=s.school,
                    student=student,
                    fee_structure=s,
                    billing_month=month,
                    billing_year=year,
                ).exists() or FeeInvoice.objects.filter(invoice_number=invoice_number).exists():
                    already_billed += 1
                    continue
                billing_start = month_start
                term = s.term or Term.objects.filter(
                    academic_year=s.academic_year,
                    start_date__lte=billing_start,
                    end_date__gte=billing_start,
                ).first()
                with transaction.atomic():
                    inv = FeeInvoice.objects.create(
                        school=s.school,
                        student=student,
                        fee_structure=s,
                        academic_year=s.academic_year,
                        term=term,
                        billing_month=month,
                        billing_year=year,
                        invoice_number=invoice_number,
                        amount=s.amount,
                        currency=s.currency,
                        due_date=s.due_date or date(year, month, min(config.invoice_generation_day,28)),
                        issued_date=month_start,
                        created_by=None,
                    )
                    # Apply any available student credit to the newly created invoice
                    try:
                        inv.apply_student_credit()
                    except Exception as e:
                        self.stdout.write(self.style.WARNING(f"Failed to apply credit for student {student.id}: {e}"))
                    processed += 1
        self.stdout.write(self.style.SUCCESS(f'Processed {processed} invoices for {month_start:%B %Y}'))
        if already_billed:
            self.stdout.write(f'{already_billed} already billed for this month were skipped.')
        if not fees:
            self.stdout.write('No monthly fee structure applies to this month. Add one with the Monthly billing cycle under Fee Structures.')
