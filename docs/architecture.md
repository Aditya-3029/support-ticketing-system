# Architecture

## Session 1 implementation

The browser uses Django-rendered pages and same-origin forms. Bootstrap is loaded from its public CDN. Django handles login sessions, CSRF protection, form validation, authorization, and rendering. PostgreSQL stores application data. `DATABASE_URL`, `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS` are read from the environment; local development can load them from an ignored `.env` file.

For deployment, `render.yaml` describes one Render web service running Gunicorn. The service connects to a separately created Supabase PostgreSQL database. Neither a Supabase project nor a Render service has been created from this workspace; the deploy config and environment-variable contract are prepared, and credentials must be entered in the provider dashboards.

## Ticket creation request path

1. A signed-in user opens the ticket form. Anonymous users are redirected to the session login page.
2. The browser posts the form with Django's CSRF token.
3. `TicketCreateForm` validates required text, requester email, priority, category, and (for a supervisor) an active assignee.
4. `create_ticket` applies the assignment rule on the server: an agent becomes the primary assignee even if an assignee was forged into the POST; a supervisor may leave the ticket unassigned or select an active user.
5. Inside one transaction, the service inserts the New ticket and its initial SLA cycle. The ticket row and cycle row are linked before commit.
6. Django redirects to the created ticket page. Queue and detail reads apply role scope in the server-side queryset/permission helper.

## Where things run

- **Local:** Python 3.11+ virtual environment, Django development server, and a PostgreSQL database selected by `DATABASE_URL`.
- **Hosted (prepared, not provisioned):** Django/Gunicorn on Render; PostgreSQL on Supabase; static CSS framework assets from Bootstrap CDN.

## Deliberately not implemented in Session 1

Replies, edits, status transitions, pause/resume SLA behavior, immutable event history, alert acknowledgement, dashboard analytics, bulk actions, CSV export, search/filter/sort/pagination, and a public deployment are later work or require provider credentials. No customer login or self-registration is planned. The assignment's stretch goals are excluded.

The existing scaffold includes a read-only ticket detail view; Session 1 work did not add ticket lifecycle or reply controls.

## Existing extension points for later sessions

- `tickets.views.ticket_detail` and the existing `ticket-detail` URL already load the ticket, assignee, creator, and collaborator names. They call `can_view_ticket` and return the same 404 for an unrelated agent. Session 2 should extend this view and template with replies, edit/archive controls, and the timeline instead of adding a second detail route or duplicating access checks.
- `tickets.services.create_ticket` currently inserts a New ticket and its first `SlaCycle` in one transaction. It sets `sla_cycle_number`, the priority-derived target from `tickets.constants.SLA_TARGET_SECONDS`, zero elapsed seconds, `sla_running_since`, and the `sla_cycle` link. Session 4 should build pause/resume/end/reopen handling around this active cycle and these cache fields; it should not create a second initial cycle path. Session 2 status changes will need to leave the clock fields alone until the SLA service is implemented.
