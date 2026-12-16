# HR & Payroll staging test guide

This is a controlled workflow test, not a payroll compliance certification.

## Prepare the isolated staging school

If the staging demo school/admin has not yet been created, run this from the staging service shell. It uses the staging-only bootstrap flag and test-admin environment variables; it refuses to use a school that is not already marked as a demo school:

```bash
python manage.py bootstrap_academialink
```

## Seed synthetic test records

Run this only against an isolated school marked `is_demo=True`:

```bash
python manage.py seed_hr_payroll_demo
# If more than one demo school exists, specify its subdomain:
python manage.py seed_hr_payroll_demo --school-subdomain <demo-school-subdomain>
```

The command refuses ordinary schools. It creates two synthetic employees and monthly contracts (one USD, one ZWG), a payroll period, a dated attendance/work entry for each employee, payroll profiles, and approved **synthetic-only** rule versions.

The demo percentages are intentionally invented so that the calculation and approval screens can be exercised:
- PAYE: 10%
- AIDS Levy: 3%
- NSSA: 4.5% employee and 4.5% employer
- Education NEC: 2% employee and 2% employer
- APWCS: 1% employer, 0% employee

These are not statements of Zimbabwe law, not accountant-approved values, and must never be copied to a real school. The rule source register identifies them as synthetic. The seeder never modifies existing approved rule sets.

## Test workflow

1. If HR & Payroll is installed but inactive, activate **Full Accounting** first; payroll posting depends on it. Then activate HR & Payroll.
2. Open **HR & Payroll → Employees** and inspect the two demo employee records.
3. Open each employee payroll profile and contract; confirm the currencies remain separate.
4. Open **Payroll → Periods** and inspect the current-month demo period.
5. Open **Payroll → Runs** and open the `DEMO-PAY-YYYYMM` run.
6. Select **Calculate**. The run should show one employee in USD and one in ZWG, with separate gross, deduction and employer-cost totals.
7. Have a different authorised user mark the run reviewed and approve it. The reviewer and approver must be different accounts.
8. Inspect the immutable payslips and payment batches. Use only synthetic demo records for exports and reconciliation testing.

## Important limitations

- This seeder is for staging/demo schools only. Do not run it against a client or production school.
- Demo calculations are not valid for paying staff, tax filing, NSSA/NEC remittances, or accounting close.
- Real payroll requires current, independently verified, effective-dated statutory rules, mixed-currency treatment and accountant/practitioner sign-off.
- Off-cycle/correction runs, employee-scoped corrections, duplicate-payment reconciliation, loan-repayment correction handling and corrected payslip versioning remain work in progress until implemented and covered by tests.
- Do not change HR & Payroll to **Available** merely because the demo workflow calculates successfully.
