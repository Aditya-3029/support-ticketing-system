# Database schema

The application uses PostgreSQL. Django's `BigAutoField` is the primary key unless noted. Timestamps are timezone-aware and stored in UTC. Ticket migrations `0002` and `0003` add reply/history data and database immutability triggers; `0004` adds per-cycle SLA acknowledgements; `0005` adds the nullable unique seed ownership key.

## Application tables

### `accounts_user`

- `id` bigint primary key; `password` Django password hash; nullable `last_login`.
- `email` unique PostgreSQL `citext`; `full_name` varchar(200); `role` varchar(20), constrained to `agent` or `supervisor`.
- `is_active`, `is_staff`, `is_superuser` booleans; `created_at` timestamp.
- `groups` and `user_permissions` are Django auth many-to-many relations.
- Ticket creator, assignee, collaborator, reply author, and event actor references protect users from deletion while records depend on them.

### `tickets_ticket`

- `id` bigint primary key; `subject` varchar(200); nullable `seed_key` varchar(64), unique when present; `description` text.
- Requester: `requester_name` varchar(200), `requester_email` `citext`.
- `priority` constrained to low/normal/high/urgent; `category` to bug/billing/how_to/other; `status` to new/open/pending/resolved/closed.
- Nullable `assignee_id` and required `created_by_id` reference `accounts_user` with `PROTECT`.
- Nullable `archived_at`, `closed_at`; `created_at`, `updated_at` timestamps.
- Current SLA cache: `sla_cycle_number`, `sla_target_seconds`, `sla_elapsed_seconds`, nullable `sla_running_since`, and nullable `sla_cycle_id` to `tickets_slacycle`. The nullable cycle link permits the ticket and first cycle to be created in one transaction.
- Indexes: assignee, updated time, created time, and partial active status (`archived_at IS NULL`).
- `seed_key` is null for ordinary and legacy tickets. The seed command only reuses records carrying one of its explicit keys; it never claims a ticket by matching a subject. PostgreSQL's unique constraint prevents two keyed tickets from sharing a seed identifier.

### `tickets_ticketcollaborator`

- Composite primary key (`ticket_id`, `user_id`) forms the explicit many-to-many link between tickets and users.
- `added_by_id` references the user who added the relation (`PROTECT`); `added_at` timestamp.
- Reverse index (`user_id`, `ticket_id`) supports agent ticket scope.

### `tickets_slacycle`

- `id` primary key; `ticket_id` FK; `cycle_number`; `started_at`; nullable `ended_at`; `target_seconds`; nullable `final_elapsed_seconds`.
- Unique (`ticket_id`, `cycle_number`). One ticket has many SLA cycles. The ticket's current-cycle FK points to the active or most recent cycle.

### `tickets_slaacknowledgement`

- `id` bigint primary key; `cycle_id` unique FK to `tickets_slacycle`; `acknowledged_by_id` FK to `accounts_user` (`PROTECT`); `acknowledged_at` timestamp with timezone, set on insert.
- The one-to-one cycle constraint permits at most one acknowledgement per SLA cycle. A Resolved→Open transition keeps the cycle and its acknowledgement; a legal Closed→Open creates a new cycle and a new acknowledgement opportunity.
- Acknowledgements do not change SLA elapsed time or breach calculations. Alert rows are derived at request time and are not persisted.

### `tickets_reply`

- `id` primary key; `ticket_id` FK; `author_id` FK to staff; `body` text; `visibility` (`internal` or `customer_visible`); `from_customer` boolean; `created_at` timestamp.
- Check constraints restrict visibility, require non-whitespace body text, and require inbound customer messages to be customer-visible.
- Index on (`ticket_id`, `created_at`). A ticket has many replies; each reply has one author.
- PostgreSQL `BEFORE UPDATE OR DELETE` trigger raises an exception. The app has no edit/delete operation for replies.

### `tickets_ticketevent`

- `id` primary key; `ticket_id` FK; `event_type`; `actor_id` FK; `created_at` timestamp.
- Optional status before/after; optional old/new assignee FKs; optional one-to-one `reply_id`; optional `field_name`, `old_value`, `new_value`.
- Event types are constrained to status_change, reassignment, reply_added, archive, restore, and field_change.
- Index on (`ticket_id`, `created_at`); timeline tie-breaks by primary key. A ticket has many events. Each event has one actor and at most one reply link.
- PostgreSQL `BEFORE UPDATE OR DELETE` trigger raises an exception. Event rows are append-only; changes to ticket data create a new event instead of rewriting history.

## Relationships

- User 1-to-many Tickets as creator and (optionally) assignee.
- Ticket many-to-many Users as collaborators through `tickets_ticketcollaborator`.
- Ticket 1-to-many Replies, Events, and SLA cycles.
- SLA cycle 1-to-0/1 acknowledgement; user 1-to-many SLA acknowledgements as actor.
- User 1-to-many Replies and Events as author/actor.
- Reply 1-to-0/1 TicketEvent through the event's unique reply FK.
- Ticket 0/1-to-1 current SLA cycle through its nullable current-cycle FK, and 1-to-many historical cycles.

## Framework tables and enforcement

Django also creates the standard auth, content-type, migration, and session tables. PostgreSQL enforces foreign keys, case-insensitive email uniqueness, allowed-value checks, collaborator/cycle/acknowledgement uniqueness, and immutable reply/event triggers. Forms and service methods enforce trimmed input, actor scope, and transition rules. Mutating services use `transaction.atomic()` and lock the ticket and current SLA cycle when acknowledging; ticket state, SLA changes, replies, and related events commit together.

## Denormalized state and scale considerations

The ticket keeps a current-cycle pointer, cycle number, target, accumulated elapsed seconds, and optional running timestamp as a cache for efficient queue, alert, and dashboard queries. `SlaCycle` retains cycle history and the ticket cache is updated by lifecycle services in the same transaction. The alert list is derived at request time rather than stored as alert rows. The seed key is operational ownership metadata and is nullable for all non-seed records.

At 100x the current data volume, broad substring search across subject/description/requester fields and large streamed exports are likely to need query-plan review and possibly PostgreSQL full-text/trigram indexing, export limits, or asynchronous delivery. Dashboard event aggregation and collaborator-scoped distinct queries should also be measured. Those optimizations are not currently added.

## Scope boundary

Session 3 uses the existing collaborator junction and reassignment event fields; no schema migration was required. Session 4 adds `tickets_slaacknowledgement`; alert data is derived at request time. Session 5 adds the nullable unique `tickets_ticket.seed_key` in migration `0005`, without assigning keys to existing tickets. Bulk operations and CSV export add no further schema tables. Collaborator membership changes are not separate timeline events.
