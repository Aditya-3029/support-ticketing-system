# AI prompts

Prompts from this assisted implementation, in chronological order. Passwords and full connection URLs are intentionally excluded. The supplied `response.txt` was the prior technical proposal; the user's later implementation requests set the active scope.

## Planning

### Prompt

The user asked for a technical proposal based on `README.md`, `SUBMISSION.md`, and the five `docs/` templates: analyze all ten goals; compare stacks; design architecture, schema, APIs and business rules; plan five sessions; explain documentation and risks; and list decisions needing approval. They explicitly prohibited coding before approval.

### What you got

A proposal covering the ten mandatory goals, architecture and implementation choices, followed by twelve configurable decisions for approval.

### What you corrected

No application code was written in the planning phase. The user approved the twelve decisions before implementation.

## Session 1 foundation

### Prompt

The user approved the decisions and requested Session 1 only: set up Django/PostgreSQL environment configuration, custom email-login user and roles, session login/logout, ticket/collaborator models, approved ticket creation and queue scoping, a three-user seed command, auth/authorization tests, deployment preparation, incremental Git milestones, and updates to the five docs. They asked to stop before Session 2.

### What you got

An existing scaffold was already in the assignment directory, including application source, tests, seed command, `.env.example`, and Render configuration. Initial migrations were missing. The first broad recursive file listing also traversed the generated virtual environment and produced excessive output.

### What you corrected

Scoped later inspection to the assignment root and excluded the virtual environment. Generated initial migrations and added the PostgreSQL `citext` extension operation. Kept local credentials in the ignored `.env` and did not provision cloud services.

## Local PostgreSQL setup and test execution

### Prompts

1. The user reported PostgreSQL 16 was installed and running and asked to verify `.env`, migrate, and run the Session 1 tests.
2. The user then clarified that the database was `support_ticketing` and asked to update the local URL without exposing its password.
3. After the role password was reset and `.env` updated, the user asked to retry the connection first, then migrate, check models and run all tests.
4. The user confirmed `test_support_ticketing` existed and requested the full suite with `--keepdb`, without changing permissions or Git history.

### What you got

The existing `.env` initially named `support_tickets`, and its saved password did not authenticate as `support`. After the user corrected the local credentials, PostgreSQL 16.16 accepted the connection to `support_ticketing` as `support`. All migrations applied. Django's test database initially failed to create because the role lacked `CREATEDB`; the user created a dedicated test database and `--keepdb` reused it.

The original 21 tests ran, with 20 passing and one failure: whitespace-only subject input displayed Django's generic required message instead of the expected custom message.

### What you corrected

Updated only the local `DATABASE_URL` endpoint while preserving the password without printing it. Added field-level required messages so Django's whitespace trimming produces the expected message. A subsequent 21-test run passed. No database permissions or Git history were changed.

## Session 1 review and cleanup

### Prompt

The user asked whether the missing local `staticfiles` directory needed immediate attention, requested a Session 1 requirements review, then asked to refresh stale docs, align `.env.example` with `support_ticketing`, add unknown-email and seed-command tests where simple, and rerun all tests/checks. They explicitly prohibited starting Session 2 or changing Git history.

### What you got

The warning came from the absent local `STATIC_ROOT`; templates use Bootstrap from a CDN and Render runs `collectstatic`. The review found stale test-history documentation and a database-name mismatch in `.env.example`, plus missing direct coverage for unknown-email login and seed idempotency.

### What you corrected

This cleanup updates `docs/plan.md` and this prompt history with the successful PostgreSQL 16.16 connection, migrations, checks, and test results; changes the example database to `support_ticketing`; and adds tests for unknown-email rejection and repeatable seed data. The final suite has 23 passing tests. The earlier 21-test failure and its correction are retained above. The staticfiles warning is left as a harmless local-development warning; Render creates the directory during its configured build step.

## Inspection correction

The initial recursive inspection did not exclude `venv`, so it emitted a very large listing of installed packages rather than useful project files. The inspection was narrowed to the assignment root and excluded generated dependency directories afterward.
