# Schema

This is the schema present after Session 1 migrations. PostgreSQL is the target database. The migrations first enable `citext`, used for case-insensitive unique staff email and requester email. Integer primary keys are Django `BigAutoField` unless stated otherwise. Timestamps use timezone-aware Django fields and are stored in UTC.

## Application tables

### `accounts_user`

- `id`: bigint primary key.
- `password`: Django password hash (`varchar(128)`).
- `last_login`: nullable timestamp with time zone.
- `is_superuser`: boolean.
- `email`: `citext`, unique, max 254 characters.
- `full_name`: varchar(200), required.
- `role`: varchar(20), required; choices `agent` and `supervisor`.
- `is_active`: boolean, defaults true.
- `is_staff`: boolean, defaults false.
- `created_at`: timestamp with time zone, set on insert.
- `groups`, `user_permissions`: Django auth many-to-many relations, included by `PermissionsMixin`.

Database check constraint restricts `role` to the two approved values. Email uniqueness is case-insensitive because the column is PostgreSQL `citext`.

### `tickets_ticket`

- `id`: bigint primary key.
- `subject`: varchar(200); `description`: text.
- `requester_name`: varchar(200); `requester_email`: `citext` (max 254).
- `priority`: varchar(20), checked to `low`, `normal`, `high`, or `urgent`.
- `category`: varchar(20), checked to `bug`, `billing`, `how_to`, or `other`.
- `status`: varchar(20), checked to `new`, `open`, `pending`, `resolved`, or `closed`; defaults to `new`.
- `assignee_id`: nullable FK to `accounts_user.id`, protected from user deletion.
- `created_by_id`: FK to `accounts_user.id`, protected from user deletion.
- `archived_at`, `closed_at`: nullable timestamps with time zone.
- `created_at`, `updated_at`: timestamps with time zone.
- `sla_cycle_number`, `sla_target_seconds`, `sla_elapsed_seconds`: positive integers; elapsed defaults to zero.
- `sla_running_since`: nullable timestamp with time zone.
- `sla_cycle_id`: nullable FK to `tickets_slacycle.id`, set null if the cycle row is deleted. It is nullable to allow insertion of the ticket and first cycle in a single transaction despite the two-way reference.

Indexes cover `assignee_id`, `updated_at`, `created_at`, and active-ticket status (`status` where `archived_at IS NULL`).

### `tickets_ticketcollaborator`

- Composite primary key: (`ticket_id`, `user_id`), both foreign keys.
- `added_by_id`: FK to `accounts_user.id`, protected from deletion.
- `added_at`: timestamp with time zone, set on insert.
- Additional index on (`user_id`, `ticket_id`) supports an agent's collaborative queue.

The application treats `ticket_id`/`user_id` as a many-to-many relationship through this explicit junction table. The primary assignee relationship is one user to many tickets. At creation, the assignee/collaborator overlap cannot occur because collaborators are not yet managed in Session 1.

### `tickets_slacycle`

- `id`: bigint primary key.
- `ticket_id`: FK to `tickets_ticket.id`.
- `cycle_number`: positive integer.
- `started_at`, nullable `ended_at`: timestamps with time zone.
- `target_seconds`: positive integer.
- nullable `final_elapsed_seconds`: positive integer.
- Unique constraint on (`ticket_id`, `cycle_number`).

One ticket has many SLA cycles. Session 1 creates the initial cycle and stores a small current-cycle cache on the ticket. Pause/resume and later cycle transitions are Session 4 work.

## Framework tables

Django migrations also create standard auth tables (`auth_group`, `auth_permission`, and their join table), `django_content_type`, `django_migrations`, and `django_session`. The custom user model's group and permission relations point to those auth tables.

## Constraint boundary

PostgreSQL enforces foreign keys, unique email, unique ticket/cycle number, enum-like `CHECK` constraints, and the composite collaborator key. Django forms and the ticket service enforce non-empty trimmed text, actor/role rules, and which assignee values a user may submit. The service is the only ticket creation path. Later lifecycle rules will stay in the service because they need actor and transition context.

## Denormalisation and scale

The ticket duplicates current SLA cycle number, target, elapsed seconds, running start, and cycle id. The cycle table retains each cycle; the ticket cache will make current alert checks inexpensive. The cache correctness depends on later transition code updating it transactionally.

At 100x volume, the current queue is still an unpaginated, unfiltered list, so HTML rendering and transfer size fail first. Once Session 3 adds search and pagination, substring `ILIKE` on long descriptions will likely be the next database bottleneck without a trigram index. Dashboard/event queries are not implemented yet.
