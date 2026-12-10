# Architecture

## Runtime structure

The application is a same-origin Django site with server-rendered pages, CSRF-protected forms, Django sessions, and PostgreSQL. Views authenticate and validate input, permission helpers apply ticket scope, service functions own transactional business rules, and models/migrations define persistent state and constraints. The existing `ticket-detail` view and template remain the single ticket detail route.

```mermaid
flowchart TD
    Browser[Staff browser]
    Views[Django views and forms]
    Auth[Session authentication and role checks]
    Services[Transactional ticket services]
    Lifecycle[State machine and SLA clock helpers]
    Alerts[Request-time SLA alert evaluation]
    Dashboard[Role-scoped dashboard aggregates]
    History[Append-only event and timeline helpers]
    Queue[Role-scoped queue query]
    Bulk[Supervisor bulk action service]
    Export[Supervisor CSV stream]
    Seed[Atomic demo seed command]
    DB[(PostgreSQL)]
    Triggers[Reply and event immutability triggers]

    Browser -->|CSRF-protected request| Views
    Views --> Auth
    Views --> Services
    Services --> Lifecycle
    Services --> History
    Services -->|atomic writes and row lock| DB
    Views -->|scoped reads| DB
    DB --> Triggers
    Triggers -->|reject UPDATE or DELETE| DB
    DB -->|ticket, replies, events, SLA cycles, acknowledgements| Views
    Views -->|render unified timeline| Browser
    Views --> Alerts
    Views --> Dashboard
    Views --> Queue
    Views --> Bulk
    Views --> Export
    Bulk --> Services
    Seed --> Services
    Export -->|filtered queryset iterator| DB
    Seed -->|seed_key-owned rows| DB
    Alerts -->|annotated elapsed-time query| DB
    Dashboard -->|SQL aggregates and weekly event groups| DB
    Views -->|transactional acknowledgement| Services
```

## Request and authorization flow

1. Anonymous requests to ticket pages redirect to session login. Django's authentication backend verifies the email/password and active status; CSRF middleware protects state-changing forms. Logout is POST-only.
2. The view loads the requested ticket. `can_view_ticket` hides unrelated tickets from agents using the same 404 response as a missing ticket. Supervisors can view every ticket; agents can view assigned or collaborating tickets. `can_act_on_ticket` currently uses the same allowed scope.
3. Forms validate input shape. The service rechecks scope and locks the ticket with `select_for_update()`, so concurrent state changes serialize.
4. A single `transaction.atomic()` encloses the ticket mutation, SLA cycle/cache update, reply insert, and audit event insert. Database constraints reject invalid stored values; database triggers reject reply/event updates and deletes.
5. The detail page loads events in `created_at, pk` order and renders reply content from the linked immutable reply row. Internal notes are staff-only because this app has no customer-facing authentication or route.

## Queue actions, export, and demo data

The queue starts with `visible_tickets(user)` and passes that queryset to the shared database-side filter/sort helper. Pagination is applied only for the HTML queue. Supervisors can submit selected ticket IDs to a POST-only, CSRF-protected bulk endpoint; the endpoint rechecks the role and the service processes each ticket in its own transaction, using the existing reassignment or lifecycle service. Results identify success/refusal for each selection. The queue's export link carries validated search/filter/sort parameters. A supervisor-only GET endpoint applies the same visibility and filter helper and streams all matching rows with `iterator()`, independent of queue pagination. CSV cells are escaped when a formula character follows whitespace or control characters.

The `seed` management command runs within one outer transaction. It checks all existing demo accounts for inactive/wrong-role conflicts before creating data, reuses compatible accounts unchanged, and creates missing users with a local demo password. It identifies its twelve tickets only with nullable unique `Ticket.seed_key` values. Existing keyed tickets are preserved as-is; unkeyed legacy or user-created tickets are not adopted. New scenarios call ticket, lifecycle, reply, reassignment, collaborator, archive, restore, and acknowledgement services so SLA and history invariants are maintained.

## Representative request: supervisor bulk reassignment

The browser posts selected IDs and a target agent with a CSRF token. The view verifies an active supervisor and validates the form. The bulk service rejects oversized input, parses each identifier, obtains a visible active-queue row under a per-ticket transaction and row lock, then calls `reassign_ticket()`. That service validates the active agent, promotes an existing collaborator when applicable, updates the assignee, and records an immutable event atomically. One ticket's refusal does not roll back other ticket transactions. The result page displays per-ticket outcomes and returns to the queue with canonical filters.

## Ticket lifecycle and response clock

The service transition allow-list is New→Open; Open→Pending/Resolved; Pending→Open/Resolved; Resolved→Open/Closed; and Closed→Open within the configured seven-day `TICKET_REOPEN_WINDOW`. Repeated and all unlisted transitions fail. Only supervisors may close. The reopen deadline is inclusive at the boundary.

The response clock runs in New/Open. Moving to Pending banks seconds and pauses. Resolving banks time and ends the cycle. Resolved→Open reactivates the same cycle. Closed→Open within the window starts a fresh cycle. Archiving pauses a running clock; restoring resumes it only when the ticket is New/Open and its cycle is active. A `from_customer` reply must be customer-visible; if added to a Pending ticket, the reply, automatic Pending→Open transition, SLA resume, and both history events are committed atomically.

Priority edits change the ticket's target and the target on an active cycle without resetting elapsed time. Completed SLA cycles retain their historical target.

## SLA alerts and acknowledgement

Alerts are calculated on each request from the current ticket SLA cache and active cycle; there are no workers or stored alert rows. PostgreSQL annotates elapsed seconds for running clocks, while paused clocks use the stored elapsed value. A breach is elapsed >= target and takes precedence over a warning; a warning requires positive remaining time <= 60 minutes. Only non-archived New/Open tickets with an active cycle qualify. Pending tickets are excluded even if their accumulated time would otherwise qualify; resuming the same cycle retains elapsed time and may make the alert appear immediately.

`SlaAcknowledgement` is a one-to-one row for an SLA cycle, so repeated submissions cannot create multiple acknowledgement records for that cycle. Resolved→Open reuses the cycle and its acknowledgement; a legal Closed→Open creates a new cycle and can be acknowledged independently. Acknowledged alerts are omitted from the alert list and navigation badge but remain included in the dashboard breach count.

The alert list and acknowledgement service use the ticket visibility rules: supervisors can acknowledge any visible alert, and agents can acknowledge assigned or collaborating tickets. The acknowledgement POST rechecks access, locks the ticket and cycle, and revalidates current alert eligibility before writing.

## Dashboard

The dashboard is available to both roles. Supervisors see global non-archived aggregates; agents see aggregates over their assigned-or-collaborating non-archived tickets. New and Open contribute to the open headline; Pending is separate. Status breakdown includes all five statuses. Agent workload groups non-archived New/Open/Pending tickets by primary assignee and includes Unassigned. The breach headline counts non-archived New/Open tickets with an active cycle and elapsed >= target, regardless of acknowledgement.

Resolved this week counts distinct non-archived tickets with a status transition into Resolved during the current Monday-to-Monday UTC week, including tickets now Closed. The eight-week Chart.js series counts distinct tickets with a Resolved transition per UTC week, including zero-value weeks; one ticket can count again in a later week if resolved again after reopening. Historical chart data includes archived tickets that remain in the viewer's ticket scope. Dashboard values are grouped and counted in PostgreSQL; weekly buckets are completed with zeroes in the view layer.

## History and immutability

`TicketEvent` stores status transitions, field edits, replies, archive/restore, and reassignment. Reply events link to one reply. Each event stores its actor and timestamp. The detail page renders the event stream chronologically. PostgreSQL triggers reject every row-level UPDATE or DELETE on `tickets_reply` and `tickets_ticketevent`; the admin registrations are read-only too.

## Collaborators, reassignment, and queue query

Only supervisors can add/remove collaborators or reassign tickets; the restriction is checked in both the UI and service layer. Collaborators must be active agents. The service rejects duplicate membership and prevents the primary assignee from also appearing as a collaborator. Removing a collaborator deletes only the collaborator relationship; primary-assignee access continues through the independent assignee check.

Reassignment locks the ticket row, validates an active agent target, removes that target's collaborator row if present, changes the assignee, and inserts an immutable reassignment event with old assignee, new assignee, and actor in one transaction. A failure rolls back all three changes. Reassignment is recorded in the existing timeline.

The queue query begins with `visible_tickets(user)` and then applies validated GET search and filters. Search uses case-insensitive matching on subject, description, requester name, and requester email. Status, priority, category, and assignee filters are applied in SQL. Sort values come from a fixed allow-list; priority uses urgent/high/normal/low ordering and ties use the ticket key. Django's paginator slices the queryset in PostgreSQL at 25 rows per page. Pagination links retain the other query parameters. No JavaScript or additional dependency is needed.

## Deployment and scope

The application is configured as one same-origin Django service with WhiteNoise static-file handling; PostgreSQL is configured from `DATABASE_URL`, while secrets and hosts/origins come from the environment. Local settings load a private `.env`. `render.yaml` prepares a Render/Gunicorn service and expects a Supabase PostgreSQL URL. No remote database or Render service has been provisioned, and no live URL is available. Bootstrap and Chart.js are CDN-loaded.

Sessions 1–4 cover the foundation, lifecycle/history, collaborator and reassignment controls, server-side queue search/filter/sort/pagination, SLA alerts, and dashboard. Session 5 implementation adds bulk actions, CSV, and expanded demo data; docs and deployment/submission readiness are being completed. There is no customer login, email delivery, or public reply portal in this scope.
