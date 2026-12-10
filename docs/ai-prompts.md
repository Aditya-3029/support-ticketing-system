# AI prompts

Prompts from this assisted implementation, in chronological order. Passwords and full connection URLs are intentionally excluded. The supplied `response.txt` was the prior technical proposal; the user's later implementation requests set the active scope.

## Planning

### Prompt

The user asked for a technical proposal based on `README.md`, `SUBMISSION.md`, and the five `docs/` templates: analyze all ten goals; compare stacks; design architecture, schema, APIs and business rules; plan five sessions; explain documentation and risks; and list decisions needing approval. They explicitly prohibited coding before approval.

### What you got

A proposal covering the ten mandatory goals, architecture and implementation choices, followed by twelve configurable decisions for approval.

### What you corrected

No application code was written in the planning phase. The user approved the twelve decisions before implementation.

## Session 1 foundation

### Prompt

The user approved the decisions and requested Session 1 only: set up Django/PostgreSQL environment configuration, custom email-login user and roles, session login/logout, ticket/collaborator models, approved ticket creation and queue scoping, a three-user seed command, auth/authorization tests, deployment preparation, incremental Git milestones, and updates to the five docs. They asked to stop before Session 2.

### What you got

An existing scaffold was already in the assignment directory, including application source, tests, seed command, `.env.example`, and Render configuration. Initial migrations were missing. The first broad recursive file listing also traversed the generated virtual environment and produced excessive output.

### What you corrected

Scoped later inspection to the assignment root and excluded the virtual environment. Generated initial migrations and added the PostgreSQL `citext` extension operation. Kept local credentials in the ignored `.env` and did not provision cloud services.

## Local PostgreSQL setup and test execution

### Prompts

1. The user reported PostgreSQL 16 was installed and running and asked to verify `.env`, migrate, and run the Session 1 tests.
2. The user then clarified that the database was `support_ticketing` and asked to update the local URL without exposing its password.
3. After the role password was reset and `.env` updated, the user asked to retry the connection first, then migrate, check models and run all tests.
4. The user confirmed `test_support_ticketing` existed and requested the full suite with `--keepdb`, without changing permissions or Git history.

### What you got

The existing `.env` initially named `support_tickets`, and its saved password did not authenticate as `support`. After the user corrected the local credentials, PostgreSQL 16.16 accepted the connection to `support_ticketing` as `support`. All migrations applied. Django's test database initially failed to create because the role lacked `CREATEDB`; the user created a dedicated test database and `--keepdb` reused it.

The original 21 tests ran, with 20 passing and one failure: whitespace-only subject input displayed Django's generic required message instead of the expected custom message.

### What you corrected

Updated only the local `DATABASE_URL` endpoint while preserving the password without printing it. Added field-level required messages so Django's whitespace trimming produces the expected message. A subsequent 21-test run passed. No database permissions or Git history were changed.

## Session 1 review and cleanup

### Prompt

The user asked whether the missing local `staticfiles` directory needed immediate attention, requested a Session 1 requirements review, then asked to refresh stale docs, align `.env.example` with `support_ticketing`, add unknown-email and seed-command tests where simple, and rerun all tests/checks. They explicitly prohibited starting Session 2 or changing Git history.

### What you got

The warning came from the absent local `STATIC_ROOT`; templates use Bootstrap from a CDN and Render runs `collectstatic`. The review found stale test-history documentation and a database-name mismatch in `.env.example`, plus missing direct coverage for unknown-email login and seed idempotency.

### What you corrected

This cleanup updates `docs/plan.md` and this prompt history with the successful PostgreSQL 16.16 connection, migrations, checks, and test results; changes the example database to `support_ticketing`; and adds tests for unknown-email rejection and repeatable seed data. The final suite has 23 passing tests. The earlier 21-test failure and its correction are retained above. The staticfiles warning is left as a harmless local-development warning; Render creates the directory during its configured build step.

## Inspection correction

The initial recursive inspection did not exclude `venv`, so it emitted a very large listing of installed packages rather than useful project files. The inspection was narrowed to the assignment root and excluded generated dependency directories afterward.

## Session 2 — Ticket detail, replies, lifecycle and immutable history

### Actual user prompt

> Session 1 is approved and pushed to GitHub. Begin Session 2 — Ticket Detail, Replies, Lifecycle and Immutable History — according to the approved roadmap and original assignment requirements.
>
> Implement the following:
>
> 1. Ticket detail page with existing functionality extended, not duplicated.
> 2. Ticket editing with proper validation and permission checks.
> 3. Internal and customer-visible replies.
> 4. Staff logging of inbound customer replies using the from_customer flag.
> 5. Legal ticket status transitions using the approved transition allow-list.
> 6. Archive and restore functionality.
> 7. SLA pause/resume and lifecycle integration where required by the approved Session 2 scope.
> 8. Immutable ticket history for status changes, reassignments, replies, archive/restore and field edits.
> 9. Database-level triggers preventing UPDATE or DELETE of replies and ticket events.
> 10. A unified chronological timeline on the ticket detail page.
>
> Important rules:
>
> - Follow the approved business rules and schema.
> - Agents must not gain supervisor-only permissions.
> - Keep all related state changes and history writes transactionally consistent.
> - Do not allow users to edit or delete historical replies or events.
> - Reuse existing models, services and views wherever appropriate.
> - Do not implement Session 3, 4 or 5 features yet.
> - Do not silently change approved architectural decisions. Ask if a contradiction arises.
>
> Testing:
>
> - Test all legal and illegal status transitions.
> - Test the Closed reopen window.
> - Test reply visibility and inbound customer replies.
> - Test archive and restore.
> - Test history creation and chronological ordering.
> - Test database-level UPDATE/DELETE protection.
> - Run the complete test suite, not just new tests.
>
> Update documentation and preserve actual AI prompt history.
>
> Do not commit, push, pull, or modify Git history. Leave all changes uncommitted for my review.
>
> At completion, report modified files, implementation details, test results, any known gaps, and manual verification instructions.
>
> Stop after Session 2 and wait for my explicit approval before Session 3.

### Work performed

Extended the existing detail route and created transactional services for edits, replies, status transitions, archive/restore, and SLA pause/resume. Added Reply and TicketEvent models, database immutability triggers, chronological timeline rendering, and tests. Session 3 reassignment UI and Sessions 3–5 features were left out. The changes were initially left uncommitted as requested, then committed and pushed as `06a057cdcf877be8aca508ef15506bf69dada806` after a separate approval.

## Session 3 — Collaborators, reassignment, and queue

### Actual user prompt

> The Session 3 plan is approved with these final decisions:
>
> 1. **Collaborator management is supervisor-only.** Agents cannot add or remove collaborators, even on tickets they can access.
> 2. If a supervisor reassigns a ticket to someone who is already a collaborator, automatically remove that user's collaborator membership in the same transaction. They become the primary assignee.
> 3. Collaborator additions/removals do not need separate immutable timeline events in this session. Reassignment must still generate the existing immutable reassignment event.
>
> ## Implement Session 3
>
> Implement the approved plan:
>
> ### A. Collaborators
>
> - Supervisors can add and remove active agents as collaborators.
> - Prevent duplicate collaborators.
> - Prevent the primary assignee from also being a collaborator.
> - Preserve existing ticket visibility rules.
> - Agents cannot manage collaborators through either UI or forged requests.
>
> ### B. Reassignment
>
> - Supervisors only.
> - Allow assigning to active agents, including unassigned tickets.
> - Reject invalid users, inactive users, supervisors and no-op reassignment.
> - If the new assignee is already a collaborator, remove that membership atomically.
> - Record old assignee, new assignee and actor in immutable ticket history.
> - Ticket update, collaborator removal and history event must be in one transaction.
>
> ### C. Queue
>
> Implement server-side:
>
> - Search subject, description, requester name and requester email.
> - Filters: status, priority, category and assignee.
> - Sorting: created date, updated date, priority and status.
> - Explicit priority ordering: urgent, high, normal, low.
> - Safe sort allow-list and stable tie-breaking.
> - Pagination.
> - Preserve search, filter and sort parameters in pagination links.
>
> Always apply `visible_tickets(request.user)` before filtering, sorting and pagination. Never allow search or filter parameters to expand access.
>
> ### D. Tests
>
> Implement the tests from the approved plan, including:
>
> - Supervisor/agent permissions.
> - Collaborator invariants.
> - Reassignment history and transaction rollback.
> - Reassignment to an existing collaborator.
> - Combined search and filters.
> - Role-scoped query results.
> - Sort validation and priority ordering.
> - Pagination and parameter preservation.
> - Regression tests for Sessions 1 and 2.
>
> ### E. Documentation
>
> Update the existing documentation with actual implemented behavior and test results. Record the actual implementation prompt in `docs/ai-prompts.md`.
>
> ## Constraints
>
> - Do not implement Session 4 or Session 5 features.
> - Do not introduce new dependencies without a strong reason.
> - Prefer existing architecture and conventions.
> - Add migrations only if genuinely required.
> - Do not commit, push, pull, or modify Git history.
>
> ## Verification
>
> Run:
>
> - Full Django test suite against PostgreSQL.
> - `python manage.py check`
> - `python manage.py makemigrations --check --dry-run`
> - `git diff --check`
>
> Report modified files, migration details, test results, and any remaining issues.
>
> Stop after implementation and verification. Do not commit or push; wait for my review.

### Work performed

Implemented supervisor-only collaborator controls, transactional reassignment with collaborator promotion and immutable event logging, plus server-side role-scoped queue search, filters, sorting, and pagination. No migration or dependency was needed. Session 4/5 features and Git operations were left out of scope.

### Actual follow-up prompt — assignee filter correction

> We need to fix one functional issue found during the Session 3 review.
>
> ## Problem
>
> The assignee filter in `tickets/forms.py` currently lists only active agents.
>
> However:
>
> - Session 1 ticket creation allows supervisors to assign tickets to any active user, including supervisors.
> - Existing tickets may remain assigned to users who later become inactive.
>
> ## Required changes
>
> 1. Include all active staff members (agents and supervisors) in the assignee filter.
> 2. Also include inactive users who currently have at least one assigned ticket.
> 3. Do not include inactive users who have no assigned tickets.
> 4. Preserve the existing unassigned-ticket filtering behavior, if supported.
> 5. Keep filtering server-side and database-backed.
> 6. Do not change ticket creation, reassignment, collaborator management or role permissions.
> 7. Do not change the base `visible_tickets(request.user)` scope.
>
> ## Tests to add
>
> - A supervisor can filter tickets assigned to another supervisor.
> - A supervisor can filter tickets assigned to an inactive user.
> - Active agents remain available in the filter.
> - Inactive users without assigned tickets are not unnecessarily listed.
> - An agent cannot discover another agent's tickets by using an assignee filter.
> - Existing unassigned filtering continues to work, if supported.
>
> ## Constraints
>
> - Fix only this issue.
> - Do not implement Session 4 or Session 5.
> - Do not introduce dependencies.
> - Do not create a migration unless genuinely necessary.
> - Do not commit, push, pull or modify Git history.
>
> ## Verification
>
> Run the full Django test suite against PostgreSQL, followed by:
>
> - `python manage.py check`
> - `python manage.py makemigrations --check --dry-run`
> - `git diff --check`
>
> Report the changed files, test results and any remaining concerns. Stop and wait for review.

## Session 4 — SLA alerts and dashboard

### Actual user implementation prompt

> ## Session 4 — Implementation Approval: SLA Alerts & Dashboard
>
> The revised Session 4 plan is approved. Implement it now, following the confirmed plan and these requirements exactly.
>
> ### 1. SLA alerts
>
> - Evaluate alerts at request time; do not add background workers, Celery, Redis, or scheduled jobs.
> - Use the existing SLA cycle/cache and lifecycle logic. Do not duplicate or rewrite it unnecessarily.
> - Warning qualifies when remaining time is positive and <= 60 minutes.
> - Breach qualifies when elapsed time is >= target; breach takes precedence over warning.
> - Exclude Pending and archived tickets from active alerts.
> - Preserve elapsed time when a ticket resumes. It may immediately qualify as breached.
> - Acknowledgement is once per SLA cycle. Acknowledged alerts disappear from the alert list and navigation badge.
> - Acknowledgement must not reduce the dashboard breach count.
> - Supervisors can acknowledge any visible alert. Agents can acknowledge alerts on tickets they can access as primary assignee or collaborator.
> - A legal Closed → Open reopen creates a new cycle and allows a new acknowledgement.
>
> ### 2. Dashboard
>
> - Keep data role-scoped: supervisors see all relevant non-archived tickets; agents see tickets assigned to them or shared with them.
> - Open headline = New + Open.
> - Show Pending separately.
> - Breach headline = non-archived New/Open tickets with an active cycle and elapsed >= target, regardless of acknowledgement.
> - Status breakdown includes all five statuses, excluding archived tickets.
> - Agent workload includes non-archived New/Open/Pending tickets, grouped by primary assignee, including Unassigned.
> - Resolved this week counts tickets with a transition into Resolved during the current UTC week, even if they are now Closed.
> - Use Chart.js for the eight-week chart. Count distinct tickets transitioned into Resolved in each of the last eight Monday-to-Monday UTC weeks, including zero-value weeks.
>
> ### 3. Implementation constraints
>
> - Preserve all existing Session 1–3 functionality and permission boundaries.
> - Reuse existing models, services, query helpers, and UI patterns where appropriate.
> - Use database-side aggregation for dashboard data where practical.
> - Use timezone-aware UTC calculations and deterministic tests with a mocked clock.
> - Add only the migration(s) genuinely required for acknowledgement storage.
> - Keep the implementation simple and consistent with the existing Django architecture.
>
> ### 4. Tests and documentation
>
> Add tests covering:
>
> - Warning and breach thresholds, including exact boundaries.
> - Breach precedence over warning.
> - Pending and archived exclusion; immediate qualification after resume.
> - Acknowledgement permissions for supervisors, assignees, and collaborators.
> - Acknowledgement hidden from alerts/badge but not breach headline.
> - A new cycle after legal Closed → Open reopening.
> - Dashboard role scoping, all five statuses, unassigned workload, resolved-this-week semantics, and eight UTC weeks including zero-value weeks.
>
> Update the relevant documentation: architecture, schema, plan, decisions, and AI prompt history.
>
> ### 5. Verification and reporting
>
> Run:
>
> - Full Django test suite against PostgreSQL.
> - `manage.py check`.
> - `makemigrations --check --dry-run`.
> - `git diff --check`.
>
> Report the migration, files changed, test results, and any known limitations. Do not weaken or delete existing tests to make the suite pass.
>
> **Important Git instruction:** Do not commit, push, pull, amend, or modify Git history. Leave all Session 4 changes uncommitted for review.
>
> Do not start Session 5 or add unrelated features.

### Work performed

Added `SlaAcknowledgement` with a one-to-one cycle constraint in migration `tickets.0004_slaacknowledgement`. Request-time PostgreSQL annotations compute active warning/breach state; the alert page, acknowledgement POST, and navigation badge use the existing ticket scope. The dashboard aggregates role-scoped headline/status/workload data in PostgreSQL and groups immutable resolution events into eight UTC weeks rendered with Chart.js. Pending and archived tickets are excluded from active alerts; archived historical resolution events can remain in the chart for tickets in the viewer's assignment/collaboration scope. No worker or new Python dependency was added.

Verification: full PostgreSQL suite passed (84 tests); `manage.py check` passed; `makemigrations --check --dry-run` reported no changes; `git diff --check` passed. Session 4 remains uncommitted and Session 5 has not started.

## Session 5 — Bulk actions, CSV, seed data, and submission readiness

The following records the actual Session 5 requests and follow-ups in chronological order. These summaries preserve the requirements and restrictions without presenting paraphrases as verbatim prompts.

### Step 1 — Bulk actions

The user requested supervisor-only bulk reassignment and bulk close, per-ticket success/refusal outcomes, independent atomic processing, lifecycle and reassignment service reuse, safe handling of duplicate/malformed/archived/inaccessible/stale IDs, immutable history, POST/CSRF protection, and full PostgreSQL verification. CSV, seed changes, deployment, documentation changes, and Git operations were out of scope for that step.

Follow-ups requested (a) refusing selections over 25 without per-ticket lookups while preserving a result for each input and safely carrying allow-listed queue parameters; (b) diagnosis and correction of the `ticket-bulk-action` URL reverse mismatch with URL-resolution and rendering tests; and (c) a read-only review of the implementation and its fixes.

### Step 2 — CSV export

The user requested a supervisor-only GET export that reuses `filter_ticket_queue`, includes every filtered record irrespective of pagination, preserves role visibility, exports the specified ticket fields, safely handles CSV formula injection even after whitespace/control prefixes, and preserves validated filters in the export URL. Tests were requested for permissions, filtering, pagination independence, values/columns, injection, and HTTP method behavior.

A follow-up requested a direct queue/export parity test using the same search, filter, and sort parameters and confirming rows beyond the current page are included.

### Step 3 — Safe seed data

The user requested safe reuse of existing demo accounts without resetting their fields, preflight conflict validation, nullable unique stable `seed_key` ownership, no subject-based adoption, representative data created through existing services, atomic reruns, no duplicate related records, and rollback/invariant tests. Legacy unkeyed tickets were to remain untouched.

A subsequent read-only review called out partial pre-existing seed records and conflicting keys as edge cases. Manual verification was then requested against local PostgreSQL, including two seed runs, before/after counts, legacy-ticket preservation, the full test suite, and Django checks. The verified run reported five legacy unkeyed tickets unchanged.

### Step 4 — Documentation and submission readiness

The user requested accurate README and required-doc updates, real repository URL inclusion, a submission checklist, honest local demo credential wording, and explicit outstanding Render/Supabase deployment details. The user prohibited invented deployment URLs or credentials and requested no deployment, application-code edits, or Git operations during that documentation step.

### Frontend integration and dashboard queue links

The user later requested a separate light-theme frontend integration from `Updated-Project.zip`, in staged steps: static CSS/JavaScript and badge components, then the base layout, then the login page. Each request limited files and preserved backend URL names and authentication behavior. The user subsequently requested clickable dashboard KPI cards whose links apply matching server-side, role-scoped queue filters without changing dashboard metric calculations. The Streamlit prototype request was explicitly cancelled and its directory removed before this integration.

### Latest verification state

The latest complete PostgreSQL suite passed 110 tests. `manage.py check`, `makemigrations --check --dry-run`, and `git diff --check` passed. The seed command was run twice without duplicate seed-owned records; deployment has not been performed. The current implementation and documentation are uncommitted pending review.
