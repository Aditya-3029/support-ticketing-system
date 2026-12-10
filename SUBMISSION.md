# Submission

## Links and deployment

- **Public GitHub repository:** [Aditya-3029/support-ticketing-system](https://github.com/Aditya-3029/support-ticketing-system)
- **Live application:** [https://support-ticketing-system-lkd1.onrender.com](https://support-ticketing-system-lkd1.onrender.com)
- **Deployment status:** Successfully deployed on **10 December 2026**: Django web service on Render with a Supabase PostgreSQL database. The production application is available at the live URL above.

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
| Database | PostgreSQL 16 locally; Supabase PostgreSQL in production | Relational constraints, transactions, case-insensitive email fields, SQL aggregation, and immutable-history triggers. |
| Hosting | Render Django web service | Production deployment completed on 10 December 2026. |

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

All ten application goals are implemented and have automated coverage. The production deployment is complete; reviewer access details and any observed host sleep/wake behavior should be confirmed before final submission.

## Verification

The latest full local PostgreSQL run passed **110 tests**. `manage.py check`, `makemigrations --check --dry-run`, and `git diff --check` passed. The seed command was run twice; the second run did not add duplicate seed-owned records, and five legacy tickets remained unchanged.

## Deployment and final submission checklist

- [x] Create a Supabase PostgreSQL project and provision its production connection.
- [x] Create the Render web service from `render.yaml` and configure production environment settings without storing secrets in the repository.
- [x] Deploy successfully and make the application available over HTTPS; production migrations and static assets are part of the configured deployment.
- [ ] Run or verify the seed command in the deployed environment without resetting existing account passwords.
- [ ] Confirm actual production demo credentials securely, then document only the intended reviewer credentials here.
- [x] Add the verified live URL above. Confirm any observed free-tier sleep/wake behavior before describing it to reviewers.
- [ ] Commit this deployment update before sending the final submission details.

## Time and reflection

- **Time spent:** Not reliably measured. The approved plan allocated approximately 12 hours across five sessions.
- **Next work with another 12 hours:** Complete deployment and production credential verification first; then conduct a hosted end-to-end pass and address any issues found.
- **Least satisfactory area:** The application has not yet been exercised in its intended hosted environment. Production connectivity, HTTPS/CSRF configuration, static assets, and first-request behavior remain unverified until deployment.
