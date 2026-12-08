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
