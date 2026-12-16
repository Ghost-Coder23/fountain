# HR & Payroll staging test guide

This is a controlled workflow test, not a payroll compliance certification.

## Load sample data from the HR dashboard

No server shell is needed. Open **HR & Payroll → Human Resources** as a school administrator and select **Load sample payroll data**. Confirm the prompt. AcademiaLink creates two clearly labelled synthetic employees, one paid in USD and one in ZWG, a current-month payroll period, attendance/work entries, and synthetic-only approved calculation rules. The action is school-scoped and can be repeated safely while the demo run remains in draft/calculated state.

## Test workflow

1. Install and activate **Full Accounting** first if you want to test journal posting; payroll calculation and payslips can be tested without posting. Then install and activate HR & Payroll.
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
