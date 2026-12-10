# Submission

## Links and deployment

- **Public GitHub repository:** [Aditya-3029/support-ticketing-system](https://github.com/Aditya-3029/support-ticketing-system)
- **Live application:** Not deployed yet. A public application URL is still required before final submission.
- **Hosting status:** `render.yaml` prepares a Render/Gunicorn service. The Supabase database and Render service still need provisioning and configuration. See the deployment checklist below; no host sleep behavior has been verified.

## Local demo accounts

On a fresh local database, `python manage.py seed` creates these accounts and prints the local demo password for accounts it creates:

| Role | Email | Local password |
|---|---|---|
| Supervisor | `supervisor@example.com` | `demo-pass-123`* |
| Agent | `agent.one@example.com` | `demo-pass-123`* |
| Agent | `agent.two@example.com` | `demo-pass-123`* |

`*` Local development only. If an account already exists, the command reuses it and does not reset or disclose its password; therefore the listed password applies only when the seed command created that account. Do not use these credentials in production. Production credentials must be independently provisioned and kept out of the repository.

## Stack

| Layer | Implementation | Reason |
|---|---|---|
| Frontend | Django templates, HTML/CSS, vanilla JavaScript; Bootstrap and Chart.js loaded from CDNs | Same-origin forms and server-rendered pages fit the role-based workflow without a separate client application. |
| Backend | Django 5.2, Python, Gunicorn for the configured production server | Authentication, permissions, forms, services, and HTML responses stay in one application. |
| Database | PostgreSQL 16 locally; production PostgreSQL provider not yet provisioned | Relational constraints, transactions, case-insensitive email fields, SQL aggregation, and immutable-history triggers. |
| Hosting | Render configuration present; Supabase/Render deployment not completed | The checked-in service config is prepared for environment-based deployment; no live host is claimed. |

## Assignment goal checklist

| # | Goal | Status | Notes |
|---|---|---|---|
| 1 | Accounts and roles | Done | Email/password sessions; supervisor/agent authorization enforced server-side. |
| 2 | Tickets | Done | Create, edit, archive, restore, assignment and collaborator workflows. |
| 3 | Replies inside tickets | Done | Internal/customer-visible replies, inbound customer flag, chronological timeline. |
| 4 | Ticket lifecycle | Done | Transition allow-list, Pending clock pause, automatic reopen on inbound customer reply, configurable seven-day Closed reopen window. |
| 5 | Collaborators | Done | Supervisor-managed active-agent collaborators with assignment access rules. |
| 6 | Finding tickets | Done | Server-side search, filters, safe sorting and pagination, preserving role scope. |
| 7 | Acting on many tickets / CSV | Done | Supervisor bulk reassignment/close with per-ticket outcomes; filtered CSV export. |
| 8 | Dashboard | Done | Role-scoped metrics, workload/status breakdown, resolved-this-week and eight-week Chart.js chart. |
| 9 | Immutable history | Done | Ticket events/replies are append-only at the PostgreSQL trigger level. |
| 10 | SLA alerts | Done | Request-time warning/breach alerts, acknowledgement, navigation count and cycle semantics. |

All ten application goals are implemented and have automated coverage. The required live deployment is still outstanding, so this is not yet a complete hosted submission.

## Verification

The latest full local PostgreSQL run passed **110 tests**. `manage.py check`, `makemigrations --check --dry-run`, and `git diff --check` passed. The seed command was run twice; the second run did not add duplicate seed-owned records, and five legacy tickets remained unchanged.

## Remaining deployment checklist

- Create a Supabase PostgreSQL project and provision database credentials.
- Create the Render web service from `render.yaml` and set `DATABASE_URL`, `ALLOWED_HOSTS`, and `CSRF_TRUSTED_ORIGINS`; use a generated production `SECRET_KEY` and `DEBUG=false`.
- Confirm Supabase network/SSL settings, Render connectivity, allowed host and HTTPS origin values, and production migrations/static-file collection.
- Run the seed command in the deployed environment and verify the demo records without resetting existing account passwords.
- Confirm actual production demo credentials securely, then document only the intended reviewer credentials here.
- Add the verified live URL and any observed free-tier sleep/wake behavior above.
- Commit this completed submission and the reviewed Session 5 changes before sending the repository and live URLs.

## Time and reflection

- **Time spent:** Not reliably measured. The approved plan allocated approximately 12 hours across five sessions.
- **Next work with another 12 hours:** Complete deployment and production credential verification first; then conduct a hosted end-to-end pass and address any issues found.
- **Least satisfactory area:** The application has not yet been exercised in its intended hosted environment. Production connectivity, HTTPS/CSRF configuration, static assets, and first-request behavior remain unverified until deployment.
