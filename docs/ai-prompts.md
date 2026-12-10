# AI Prompts

This document contains the prompts used during the AI-assisted development of the Support Ticketing System, organized chronologically by development phase.

## 1. Planning and Technical Proposal

### Prompt 1 – Project Analysis and Technical Proposal

```text
Analyze the project's README.md, SUBMISSION.md, and all five
templates available in the docs/ directory.

Based on these files, prepare a comprehensive technical proposal
covering all ten mandatory project goals.

The proposal should include:

1. Analysis of all ten project requirements.
2. Comparison of suitable technology stacks and justification
   for the recommended stack.
3. Proposed application architecture.
4. Database schema and entity relationships.
5. API endpoints and their responsibilities.
6. Core business logic and application workflows.
7. A development plan divided into five implementation sessions.
8. Documentation requirements and how each document will be maintained.
9. Potential technical risks and implementation challenges.
10. Decisions and configuration options requiring my approval.

Do not write or modify any application code at this stage.
First, present the complete proposal and wait for my approval
before proceeding with implementation.
```

## 2. Session 1 – Foundation and Core Backend

### Prompt 2 – Implement Session 1

```text
I have reviewed and approved the technical proposal and all
twelve configuration decisions.

Proceed with Session 1 only.

The scope of this session includes:

1. Set up the Django application with PostgreSQL integration
   and environment-based configuration.
2. Implement a custom user model supporting email-based login
   and the required user roles.
3. Implement session-based authentication, including login
   and logout functionality.
4. Create the ticket and collaborator database models.
5. Implement approved ticket creation functionality.
6. Implement role-based ticket queue scoping and access control.
7. Create a management command to seed the database with
   three initial users.
8. Add authentication, authorization, and relevant
   business-logic tests.
9. Prepare the application for deployment.
10. Update all five project documentation files to reflect
    the implemented functionality.

Follow the approved architecture and business rules strictly.

Implement changes incrementally and maintain appropriate Git
milestones throughout the session.

Do not proceed to Session 2. Stop after completing Session 1,
run the relevant tests, update the documentation, and provide
a summary of the completed work and any remaining issues.
```

## 3. Local PostgreSQL Configuration and Verification

### Prompt 3 – Verify PostgreSQL and Run Session 1 Tests

```text
PostgreSQL 16 is installed and running on my local machine.

Verify the database configuration in the project's .env file.
Then establish a connection to PostgreSQL, apply the required
migrations, and execute the Session 1 test suite.

Check for configuration or migration issues and report
the test results.
```

### Prompt 4 – Update the Local Database Name

```text
The correct local database name is support_ticketing.

Update the DATABASE_URL configuration in my local .env file
to use this database instead of the previously configured name.

Preserve the existing database credentials and do not expose
the password in the terminal output or response.
```

### Prompt 5 – Retry Database Connection and Run the Complete Test Suite

```text
I have reset the PostgreSQL role password and updated the
local .env file with the correct credentials.

First, verify that the application can successfully connect
to the support_ticketing database.

After confirming the connection:

1. Apply all pending migrations.
2. Verify that the Django models and database schema are
   correctly synchronized.
3. Execute the complete project test suite.
4. Report the test results and any failures.

Do not assume the database connection is working without
verifying it first.
```

### Prompt 6 – Run Tests Using the Existing Test Database

```text
The test_support_ticketing database already exists.

Run the complete Django test suite using the --keepdb option
so that the existing test database is reused.

Do not modify PostgreSQL role permissions or make any
database privilege changes.

Do not modify or rewrite Git history.

Execute the tests, identify any failures, and report
the final test results.
```