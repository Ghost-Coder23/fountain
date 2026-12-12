from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Q

from .models import EmployeePayItem, SalaryStructureLine, StatutoryRuleSet


def effective_rule_set(*, school, authority, code, currency_scope, on_date):
    """Return the approved rule version applicable on a payroll date."""
    matches = StatutoryRuleSet.objects.filter(
        school=school,
        authority=authority,
        code=code,
        currency_scope=currency_scope,
        status="approved",
        effective_from__lte=on_date,
    ).filter(
        models_q_effective_to(on_date)
    ).order_by("-effective_from", "-id")
    return matches.first()


def models_q_effective_to(on_date):
    from django.db.models import Q
    return Q(effective_to__isnull=True) | Q(effective_to__gte=on_date)


def build_employee_pay_lines(*, contract, on_date):
    """Build deterministic, currency-separated structure and employee pay lines.

    This is a pre-statutory calculation stage. PAYE and statutory deductions
    are deliberately not calculated here; they require approved rule sets and
    verified jurisdiction-specific calculation methods.
    """
    if contract.status != "active":
        raise ValidationError("Only an active employment contract can be used for payroll.")
    if contract.start_date > on_date or (contract.end_date and contract.end_date < on_date):
        raise ValidationError("The employment contract is not effective on the payroll date.")
    if not contract.salary_structure_id:
        raise ValidationError("Assign a salary structure before calculating employee pay lines.")

    lines = [{
        "code": "BASIC",
        "label": "Basic salary",
        "category": "earning",
        "amount": Decimal(contract.base_salary),
        "currency": contract.currency,
        "taxable": True,
        "pensionable": True,
        "source": "contract",
    }]
    structure_lines = SalaryStructureLine.objects.filter(
        structure=contract.salary_structure,
        active=True,
        effective_from__lte=on_date,
    ).filter(models_q_effective_to(on_date)).select_related("component").order_by("sequence", "id")

    for item in structure_lines:
        amount = item.amount
        if item.amount_type == "percent_basic":
            amount = (Decimal(contract.base_salary) * amount) / Decimal("100")
        lines.append({
            "code": item.component.code,
            "label": item.component.name,
            "category": item.component.category,
            "amount": amount.quantize(Decimal("0.01")),
            "currency": item.currency,
            "taxable": item.component.taxable,
            "pensionable": item.component.pensionable,
            "source": "salary_structure",
        })

    pay_items = EmployeePayItem.objects.filter(
        employee=contract.employee,
        active=True,
        start_date__lte=on_date,
        end_date__isnull=True,
    ).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=on_date)
    ).select_related("component").order_by("component__code", "id")
    for item in pay_items:
        lines.append({
            "code": item.component.code,
            "label": item.component.name,
            "category": item.component.category,
            "amount": Decimal(item.amount).quantize(Decimal("0.01")),
            "currency": item.currency,
            "taxable": item.component.taxable,
            "pensionable": item.component.pensionable,
            "source": "employee_pay_item",
            "reference": item.reference,
        })
    return lines
