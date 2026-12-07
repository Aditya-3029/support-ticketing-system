# AI prompts

Prompts and corrections recorded from this assisted implementation. The supplied `response.txt` was the prior technical proposal; the user's latest message specified the Session 1 implementation scope and is the operative request.

## Session 1 foundation

### Prompt

The user asked to implement Session 1 only: Django and PostgreSQL environment setup; custom email-login user with roles; session login/logout; ticket and collaborator models; approved ticket-creation assignment rules; role-scoped queue; one supervisor and two agents in a seed command; auth/authorization tests; and initial Supabase/Render preparation. They required incremental commits, updates to all five docs, no Sessions 2–5 features, test results, local setup steps, and a stop for review.

### What you got

An existing scaffold was present before edits. It already contained Django settings, account/ticket models, login and queue views, forms, a seed command, tests, `.env.example`, and Render configuration. Inspection found that migrations were missing and PostgreSQL `citext` was not enabled by a migration. A first broad filesystem listing also traversed the generated `venv` and produced excessive output. `manage.py check`, Python compilation, and `makemigrations --check --dry-run` completed successfully; 21 tests were discovered, but the test database could not be created because no PostgreSQL server was reachable at `localhost:5432`, even after retrying with permission to access the local host.

### What you corrected

Scoped inspection to the assignment root and excluded generated dependencies. Generated initial migrations and added `CreateExtension("citext")` before the custom user table. Kept secrets in the ignored `.env`; did not provision cloud resources without account credentials. The failed test run is recorded as an environment limitation, not as a passing suite or a failing assertion.

## Earlier planning prompt

The user requested a technical proposal based on the README, including ten-goal analysis, stack comparison, architecture, schema, API, business logic, roadmap, documentation plan, and risks, and explicitly prohibited coding until approval. That proposal was supplied as `response.txt`; no claim is made that the proposal itself is an implementation decision.
