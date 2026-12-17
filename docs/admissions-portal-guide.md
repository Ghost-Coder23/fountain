# Admissions portal and document screening — operational guide

## Public portal publication

The public application page is available only while the school's Online Admission Portal setting is enabled. An authorised school administrator or headteacher controls this from the Admissions workspace. Closing the portal prevents new applications but does not delete existing applications or invalidate their private tracking links.

The portal URL is school-specific and should be checked in a private browser session after publication. The application page uses the school's branding and accepts applicant, guardian, campus, academic year and requested class-level details.

## Communication Centre publication

When an administrator publishes the portal, AcademiaLink prepares a launch campaign for each enabled Communication Centre channel (email, SMS and WhatsApp) that has recorded recipient consent. The message includes the school-specific public application URL.

Preparing a campaign does not send it. Campaigns remain blocked until an authorised communication administrator reviews them, checks provider readiness and explicitly confirms dispatch. This prevents a portal toggle from unexpectedly broadcasting to people who did not opt in. Recipients without recorded channel consent are excluded. A channel that is disabled, incomplete or unable to include the portal URL is reported as not prepared.

For WhatsApp, Meta requires a pre-approved message template. The template must contain one body variable intended for the portal URL, and the Communication Centre channel setting admissions_portal_body_url_parameter must be enabled only after that template is approved with the matching placeholder. If this is not configured, AcademiaLink deliberately skips WhatsApp campaign preparation rather than sending a template that omits the link.

The Communication Centre records campaign recipients and per-recipient delivery outcomes. Provider acceptance is not the same as confirmed delivery; delivery receipts require the provider's webhook integration.

## Supporting documents

Applicants may upload up to 10 supporting documents in one application. Supported formats are PDF, JPG, JPEG and PNG. Each file is limited to 5 MB. The interface supports selecting multiple files together, adding more files in later selections, drag-and-drop and removing a selected file before submission.

Each uploaded file is stored as its own AdmissionDocument linked to the application. Staff with authorised admissions access can download documents from the application detail page. Public tracking pages never expose uploaded documents or internal review notes.

## AI document screening

After a public application is submitted with supporting documents, AcademiaLink attempts an advisory AI screening using the school's configured AI provider and its token allowance. PDF text is extracted; scanned PDF pages and image uploads are OCR-processed. The extracted text—not a public document URL—is sent to the configured AI provider.

The AI checks likely document type, readability, expected information and apparent inconsistencies against the applicant details supplied in the application. Results are delivered to the authorised admissions team's in-app notifications and shown on the application's detail page. If the provider is not configured, the token allowance is exhausted or text cannot be extracted, the system reports that automated review did not run and requires manual inspection.

AI screening is not identity verification, document authentication, fraud detection or an admission decision. OCR may misread names, dates and numbers. Staff must inspect original files and make every admission decision. AI cannot accept, reject or enrol an applicant.

## Notification recipients

Every in-app notification is created for an individual user account. The recipient can see their own inbox. Administrators and headteachers can use the Notification Delivery History to see the exact recipient, their school role, the notification content, creation time and whether it has been read. This is an in-app delivery log; external email, SMS and WhatsApp delivery outcomes are tracked separately in Communication Centre campaign history.

Fee reminders and published-result alerts are also placed in the inboxes of explicitly linked parent accounts. Older records may use the parent's email as a fallback when no explicit parent-child account link exists. SMS helper calls that are still marked as stubs must not be described as successfully delivered SMS messages.
