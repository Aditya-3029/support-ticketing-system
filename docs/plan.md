# Plan

The work follows the approved five-session plan. Session 1 is the only session in progress in this checkout.

| Session | Estimate | Scope | Status |
|---|---:|---|---|
| 1 | 2.5 h | Django setup, PostgreSQL environment config, custom user, sessions, ticket/collaborator schema, create ticket, scoped queue, seed command, auth/scope tests, deployment preparation | Implemented; static checks pass; database-backed tests blocked by unavailable local PostgreSQL |
| 2 | 2.5 h | Ticket page/edit/archive, replies, transition service, history and immutability | Not started |
| 3 | 2.5 h | Collaborators, server-side search/filters/sort/pagination, supervisor reassignment | Not started |
| 4 | 2.5 h | SLA pause/resume, alerts/acknowledgement, dashboard and chart | Not started |
| 5 | 2 h | Bulk actions, CSV, representative seed data, docs, hosted deployment and submission | Not started |

The order follows dependencies: accounts and the app/database foundation come before tickets; ticket ownership comes before queue scope; the lifecycle and its writes must exist before history/SLA alerts; those inputs must exist before dashboard reporting. Deployment preparation is present in the foundation, while actual provider setup waits for database credentials.

## Session 1 actuals

- **Estimated:** 2.5 hours.
- **Actual:** not reliably measured by the execution environment. The user's review and any provider account setup are excluded. The estimate is not presented as actual time.
- **Cut:** nothing from Session 1. Work for Sessions 2–5 remains outside this session. Tests were attempted twice; the configured local PostgreSQL host (`localhost:5432`) is unavailable, so test assertions could not run.
- **Baseline note:** a Django scaffold was already present in the assignment folder when this session began, including forms, views, tests, seed data and Render config. The session is validating and completing that scaffold, not claiming those pre-existing files were newly authored here.

## Commit order

Use the roadmap's milestones: project/custom user, ticket models and migrations, login plus scoped queue, then seed/deployment/docs. The assignment folder had no local Git repository at the start, so the history begins with these session milestones. The root-level `.env` is ignored and is not staged.
