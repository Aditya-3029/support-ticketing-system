# Decisions

## Decision 1 — One Django application

- **Chose:** Django-rendered pages with the ticket service and session auth in one application.
- **Rejected:** A separate React client and JSON API.
- **Why:** The assignment needs a small number of forms and tables, while server-side role scope is a core requirement. One origin avoids a second auth/CORS layer and keeps the 12-hour budget on product rules.

## Decision 2 — PostgreSQL and `citext` email columns

- **Chose:** PostgreSQL with a `citext` custom email field and a migration that enables the extension.
- **Rejected:** Case-sensitive text comparison or adding a separate normalized-email column.
- **Why:** Login identifiers and requester emails should compare case-insensitively, and PostgreSQL is the approved relational database. The unique constraint then also treats differently cased addresses as duplicates.

## Decision 3 — Django session authentication

- **Chose:** Django's session login/logout views, password hashing, CSRF middleware, and active-user check.
- **Rejected:** JWTs stored by a browser SPA.
- **Why:** The UI and backend are same-origin and server-rendered. Django sessions fit that deployment and avoid token storage/refresh logic.

## Decision 4 — Explicit collaborator junction

- **Chose:** A `TicketCollaborator` table with a composite (`ticket`, `user`) primary key and `added_by`/`added_at` metadata.
- **Rejected:** An implicit many-to-many table with no relationship metadata.
- **Why:** The pair must be unique, and the approved schema calls for who added a collaborator and when.

## Decision 5 — Ticket creation rules in a service

- **Chose:** A `create_ticket` service applies the agent/supervisor assignment rules inside the transactional write; views only validate input and call it.
- **Rejected:** Assigning directly in the view based on form fields.
- **Why:** An agent-supplied assignee must be ignored even when a request is forged. A service is reusable from the seed command and keeps the rule out of presentation code.

## Decision 6 — Environment-driven deployment configuration

- **Chose:** `DATABASE_URL` and other secrets/configuration come from environment variables; Render config is checked in with unsynced secrets.
- **Rejected:** Provider credentials in settings or a committed local `.env`.
- **Why:** Supabase and Render can share the same settings interface, and the repository must remain free of secrets. No remote resources were provisioned during this session.

## Reversals

No implementation decision has been reversed in Session 1. The README requires documenting an actual reversal; one will be recorded if a later session changes a prior choice. No reversal is being invented to fill the template.

## Session 2 implementation notes

- Kept the single existing Django-rendered ticket detail endpoint and extended its view/template; separate POST routes handle edit, reply, transition, archive, and restore actions.
- Kept the approved seven-day closed-ticket reopen window configurable with `TICKET_REOPEN_WINDOW`; the exact deadline is inclusive.
- Mutations lock the ticket row and use one database transaction for ticket/SLA state and corresponding reply/event history.
- PostgreSQL row triggers reject UPDATE/DELETE on replies and ticket events. This enforces append-only history below the Django ORM as approved.
- Session 2 adds event fields for reassignment history, while the reassignment action itself remains in Session 3 as the roadmap specifies.
- No approved architectural or business decision was changed. No new policy values were inferred beyond the already approved/configured seven-day window and status rules.

## Session 3 approved implementation decisions

- Collaborator management and reassignment are supervisor-only in both forms/views and services. Collaborators must be active agents.
- Reassigning to a current collaborator removes that collaborator row in the same transaction, then sets them as primary assignee and inserts a reassignment event. A same-assignee request is rejected without an event.
- Collaborator additions/removals do not create timeline events in this session, per the user's explicit approval. Existing assigned-or-collaborator visibility remains unchanged.
- Queue query parameters are GET-based. `visible_tickets()` is the base queryset; supported search fields and filters only narrow it. Sort values are allow-listed, with priority descending as urgent/high/normal/low, and stable primary-key tie-breaking.
- Page size is fixed at 25. Pagination is server-side and preserves search/filter/sort parameters.
- Existing models and event fields met the requirements; no migration or dependency was needed.

## Session 4 approved implementation decisions

- SLA alerts are derived on request from the current ticket cache and cycle. PostgreSQL computes elapsed time for query filtering; no alert rows, worker, scheduler, Celery, or Redis are introduced.
- Breach means elapsed >= target and takes precedence; warning means positive remaining time <= 3,600 seconds. Active alerts include only non-archived New/Open tickets with an active cycle. Pending is excluded, and elapsed time remains banked while paused.
- A one-to-one `SlaAcknowledgement` row records actor and timestamp for one cycle. Supervisors may acknowledge any visible alert; agents may acknowledge alerts for assigned or collaborating tickets. Acknowledgement hides the alert and badge entry, but never affects breach counts.
- The dashboard is available to both roles and uses the existing role scope. Current status, workload, headline, and breach metrics exclude archived tickets. Open is New + Open; workload is New/Open/Pending and includes Unassigned.
- Resolved this week counts distinct non-archived tickets with a transition into Resolved in the current Monday-to-Monday UTC week, even if now Closed. The eight-week chart counts distinct tickets per UTC week with a transition into Resolved, includes zero-value weeks, and can include archived tickets still visible under the viewer's assignment/collaboration scope.
- Chart.js is loaded from the CDN in the dashboard template; no package dependency was added. Session 5 bulk actions and CSV remain out of scope.

## Session 5 implementation decisions

- **Independent transactions for bulk operations.** Each selected ticket is handled separately through the existing reassignment or lifecycle service. A refusal or rollback for one row does not discard successful actions on other tickets, and each result reports its own outcome.
- **Reuse queue semantics for export.** CSV export starts from the same role-scoped queryset and validated filtering/sorting helper as the HTML queue. It does not apply pagination, so the download covers the entire current filtered result. Rows are streamed with queryset iteration to avoid materializing the full result set.
- **Escape spreadsheet formulas at cell boundaries.** CSV cells whose first meaningful character is `=`, `+`, `-`, or `@` are prefixed with an apostrophe after ignoring whitespace and Unicode control/format characters. CSV quoting remains the standard library writer's responsibility.
- **Use explicit seed ownership keys.** A nullable unique `Ticket.seed_key` identifies only command-owned examples. Subject matching was rejected because a normal user's ticket could collide. Existing unkeyed/legacy tickets remain untouched; an existing keyed ticket is preserved on rerun.
- **Treat demo identities as shared local data.** Missing demo accounts are created with documented local defaults. Existing compatible accounts are reused unchanged; inactive or wrong-role accounts stop the command before seed writes. This avoids resetting a real user's credentials or profile.
- **Build representative examples through domain services.** Ticket transitions, replies, assignment, collaboration, archive/restore, and SLA acknowledgement use the application services so history and clock invariants remain aligned. The entire seed run is transaction-wrapped.

## Reversals and corrections

No genuine architecture or business-rule reversal has been verified in the project history, so none is invented here. There have been implementation corrections, including fixing the bulk-action URL name after a runtime `NoReverseMatch` and correcting a CSV test assertion after it checked a URL name instead of the rendered URL. These were defect/test corrections, not decisions to replace an earlier design.
