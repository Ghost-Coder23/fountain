# AcademiaLink Access Control Audit

**Branch:** `academialink`  
**Audit scope:** module entitlement, granular action permissions, parent/student visibility, campus-scoped student/fee data.  
**Status:** targeted code fixes committed; automated CI still running at the time of this document. This is not a penetration test or production security certification.

## Findings fixed in this pass

### 1. Student autocomplete returned school-wide student suggestions

The autocomplete endpoint queried all students in the active school, even though the student directory itself applied role and campus visibility rules. A teacher could therefore receive names and admission numbers for learners outside their assigned classes.

**Fix:** autocomplete now starts from the shared `_students_visible_to_request` queryset and excludes archived/deleted records. This applies the same scoping to administrators, teachers, students and linked parents.

**Regression tests:** teacher only sees assigned-class learners; parent only sees explicitly linked children; student only sees their own record.

### 2. Student profile exposed fee information to users with no fee permission

The student profile loaded and rendered invoices, payment totals and outstanding balances whenever a user could view the student profile. Teachers with student-read permission but no fee-read permission could therefore see financial information.

**Fix:** the profile checks the separate `fees.read` permission before querying or rendering fee summaries and invoices.

**Regression test:** a teacher can open an assigned learner's profile but cannot see fee invoice data without fee permission.

### 3. Module role allow-list did not constrain parent module access

The shared module access service applied the installed module's `allowed_roles` list after the parent-specific branch. A parent with a linked child could pass the parent branch even if the school had explicitly excluded the parent role from that app.

**Fix:** after preserving the administrator override, the app-level role allow-list is now enforced before parent-specific linked-child checks and custom-role checks.

**Regression tests:** parent denied when excluded by the app allow-list; parent permitted when explicitly included and a valid child link exists.

### 4. Fee dashboard aggregated student credit across the whole school

The fees dashboard correctly scoped invoices and payments to accessible students, but its student-credit total aggregated every credit record in the school. A student, parent or campus bursar could see a school-wide credit total.

**Fix:** the dashboard now aggregates credit only for the same accessible-student queryset used by the rest of the fee dashboard.

**Regression test:** a student sees their own credit balance, not another student's balance.

### 5. Route-name substring caused false approval classification

The action resolver searched for action words as arbitrary substrings. The read-only `student_autocomplete` route contains the substring `complete`, so it was incorrectly classified as an approval action and blocked for ordinary roles.

**Fix:** action inference now matches whole underscore-delimited route-name tokens. Parent autocomplete is explicitly permitted as a GET-only route; its results are still filtered by verified parent-child links.

**Regression test:** `student_autocomplete` resolves to the read action.

### 6. Module allow-list blocked campus bursars from their assigned finance apps

The module allow-list correctly acts as a hard gate for parent and custom roles, but campus bursars are a campus-assignment overlay rather than a `SchoolUser` role. The default finance allow-list therefore blocked a properly assigned campus bursar from Basic Accounting and Fees.

**Fix:** retain the hard allow-list for ordinary roles while explicitly recognising an active campus-bursar assignment for Fees and Basic Accounting only. This does not grant access to Full Accounting.

**Regression coverage:** existing campus-bursar cashbook and module-access tests exercise this assignment path.

## Existing controls reviewed

- Granular permissions cover app access, read, create, edit, delete, approve and export.
- Custom roles are school-scoped and inactive/cross-school custom roles are rejected by permission checks.
- Campus assignments validate that the member and campus belong to the same school.
- Campus-scoped student and fee query helpers exist and are used by the reviewed directory and billing paths.
- Parent routes have a middleware allow-list and verify the requested student against an explicit parent-child link.
- Full Accounting is restricted to school administrators and the central bursar; campus bursars use Basic Accounting.

## Remaining security work — not signed off

1. Audit every app route against the middleware prefix registry; verify all export, print, download, AJAX and API endpoints use the same scope and action policy.
2. Verify campus scoping for every financial report, payment correction, credit movement, journal and reconciliation endpoint, including direct object-ID requests.
3. Review all parent/student portal endpoints and document/media downloads for linked-record checks.
4. Review role assignment and permission changes for audit events, maker-checker where appropriate, and session/permission cache invalidation.
5. Review school resolution in a multi-school deployment. `get_default_school()` currently describes a single-school deployment and returns the first school record; do not treat this as safe tenant routing for a shared multi-school host without a separate, explicit tenant resolver.
6. Run browser UAT for each built-in role and custom role across multiple campuses.
7. Perform a security review of authentication, session settings, CSRF, upload/download handling, rate limiting and error responses.

## Release boundary

No changes were made to `main` or production. A green automated test run will be evidence for the covered regression suite only; it will not substitute for browser UAT, independent security testing or deployment verification.


## Additional findings and remediations — 14 December 2026

### Generic offline sync could edit school memberships

The sync API exposed `school_user` through a generic `ModelSerializer(fields="__all__")`. A user granted delegated user-edit permissions could potentially submit role, custom-role or active-state changes through the offline queue, bypassing the dedicated Access Control workflow.

**Change:** generic offline sync now rejects all `school_user` operations. Membership and role changes must go through the audited Access Control views.

### Offline sync could mutate confirmed payments

The fee payment serializer exposes all model fields. Generic update operations previously relied on the broad `fees.edit` permission, which was insufficient for a sensitive payment status transition and could allow alteration of a confirmed payment's amount or status.

**Changes:**
- Updating a missing payment ID is rejected rather than treated as an implicit create.
- Confirming a pending payment through sync requires `fees.approve` as well as the normal edit permission.
- A confirmed payment cannot be moved to another invoice or have its applied amount set directly.
- Changes to confirmed payment values require the separate `fees.approve` permission; the finance signal reverses the old journal entry and posts the corrected version.
- Reversing a confirmed payment through sync requires approval and a reason; direct creation of a reversed payment is rejected.
- Confirmed payment edits in the normal screen also require the Fees approval permission for financial-field changes.

### Contextual AI navigation interrupted module work

The module insight previously linked directly to the AI Assistant app.

**Change:** Ask AI now opens an in-page dialog with an embedded assistant. The module key is validated against the permission catalogue and passed as context. The system prompt tells the assistant not to claim access to the current screen or an individual record unless that information was explicitly supplied. The dedicated AI Assistant app remains available separately.

## Additional automated tests

- Contextual AI module key resolution, including legacy route aliases.
- Module insight opens a dialog rather than linking to the AI app.
- Offline sync cannot elevate a school membership to administrator.
- Offline sync cannot confirm a pending payment without approval.
- Offline sync cannot alter confirmed payment values.

## Remaining release gates

Access Control is **not security-certified**. Remaining work includes a complete route/API coverage matrix, full writable-field review for every sync serializer, campus isolation checks in every operational module, and browser UAT for direct URL and forged POST attempts. A green CI run is not a substitute for these checks.

All changes remain on `academialink`; do not merge to `main` or deploy production without explicit approval.


## Policy decisions requiring product-owner review

- The built-in `central_bursar` preset currently grants read/create/edit/approve/export across the combined `hr-payroll` module. Because HR and Payroll are bundled under one permission key, this may expose employee and contract information beyond what a bursar needs. A safer long-term design is to split HR personnel permissions from payroll operations/finance permissions, or require a deliberately assigned custom role. This audit does not silently change the preset.
- The in-module Ask AI insight remains visible only to school administrators/headteachers, matching the existing AI Assistant owner-only policy. The new dialog preserves that policy; extending contextual AI to teachers, bursars or other roles requires an explicit role/data-access decision.
- Route actions are partly inferred from URL-name tokens and HTTP methods. Sensitive workflows should keep explicit service/view-level authorization and receive route-by-route negative tests rather than relying solely on inference.


### Confirmed payment could also be changed through the normal edit screen

A follow-up review found that the normal fee payment edit form still allowed a confirmed payment's amount, currency, method or payment date to be changed. The view now requires the Fees approval permission before changing those fields. The existing finance signal preserves the accounting trail by reversing the prior journal posting and creating a corrected posting; the regression test verifies that a role with edit but no approval cannot make the change.

- Each new contextual AI dialog starts a separate conversation rather than silently continuing the user's latest general or other-module thread. The module context is retained across messages in that dialog.

- The fee-payment reversal signal now processes an explicit reversal before the generic amendment path, so the counter-entry records the supplied reversal reason instead of a misleading “corrected posting follows” reason. A regression test checks the balanced counter-entry and reason.
