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
    History[Append-only event and timeline helpers]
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
    DB -->|ticket, replies, events, SLA cycles| Views
    Views -->|render unified timeline| Browser
```

## Request and authorization flow

1. Anonymous requests to ticket pages redirect to session login. Django's authentication backend verifies the email/password and active status; CSRF middleware protects state-changing forms. Logout is POST-only.
2. The view loads the requested ticket. `can_view_ticket` hides unrelated tickets from agents using the same 404 response as a missing ticket. Supervisors can view every ticket; agents can view assigned or collaborating tickets. `can_act_on_ticket` currently uses the same allowed scope.
3. Forms validate input shape. The service rechecks scope and locks the ticket with `select_for_update()`, so concurrent state changes serialize.
4. A single `transaction.atomic()` encloses the ticket mutation, SLA cycle/cache update, reply insert, and audit event insert. Database constraints reject invalid stored values; database triggers reject reply/event updates and deletes.
5. The detail page loads events in `created_at, pk` order and renders reply content from the linked immutable reply row. Internal notes are staff-only because this app has no customer-facing authentication or route.

## Ticket lifecycle and response clock

The service transition allow-list is New→Open; Open→Pending/Resolved; Pending→Open/Resolved; Resolved→Open/Closed; and Closed→Open within the configured seven-day `TICKET_REOPEN_WINDOW`. Repeated and all unlisted transitions fail. Only supervisors may close. The reopen deadline is inclusive at the boundary.

The response clock runs in New/Open. Moving to Pending banks seconds and pauses. Resolving banks time and ends the cycle. Resolved→Open reactivates the same cycle. Closed→Open within the window starts a fresh cycle. Archiving pauses a running clock; restoring resumes it only when the ticket is New/Open and its cycle is active. A `from_customer` reply must be customer-visible; if added to a Pending ticket, the reply, automatic Pending→Open transition, SLA resume, and both history events are committed atomically.

Priority edits change the ticket's target and the target on an active cycle without resetting elapsed time. Completed SLA cycles retain their historical target.

## History and immutability

`TicketEvent` stores status transitions, field edits, replies, archive/restore, and the fields required to record reassignment. Reply events link to one reply. Each event stores its actor and timestamp. The detail page renders the event stream chronologically. PostgreSQL triggers reject every row-level UPDATE or DELETE on `tickets_reply` and `tickets_ticketevent`; the admin registrations are read-only too. The Session 3 reassignment action will use the existing event shape.

## Deployment and scope

Local settings load PostgreSQL credentials and Django settings from environment variables (locally through ignored `.env`). `render.yaml` prepares a Render/Gunicorn service; Supabase PostgreSQL and Render have not been provisioned from the workspace. Bootstrap remains CDN-loaded.

Session 2 adds detail editing, replies, lifecycle operations, SLA pause/resume, and immutable history. Search/filter/sort/pagination, collaborator changes and reassignment, alerts/dashboard, bulk actions, and CSV remain later sessions. There is no customer login, email delivery, or public reply portal in this scope.
