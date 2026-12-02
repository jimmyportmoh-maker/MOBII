# MOBII Billing security and production readiness review

## Implemented in this change
- Tenant membership checks on customer, plan, invoice and router APIs.
- Router credentials accepted only by authenticated MOBII administrators/network staff.
- Router passwords encrypted with Fernet; key is read from MOBI_ROUTER_ENCRYPTION_KEY and never stored in the database or returned by an API.
- Credential audit events record metadata only, never the secret.
- Router jobs are dry-run only. No live network socket, RouterOS command or RADIUS change is executed.
- Billing UI forms and tables call the authenticated API and use tenant_id for each workspace operation.
- Alembic migration scaffold and focused money-rounding tests.

## Required deployment configuration
1. Generate a Fernet key in a secure admin environment and store it as Render secret MOBI_ROUTER_ENCRYPTION_KEY. Never commit it or paste it into chat.
2. Back up the database before running `alembic upgrade head`.
3. Set the production DATABASE_URL and SECRET_KEY in Render.
4. Run tests in CI and verify migration against a staging database before production.
5. Keep router management interfaces private; allowlist the application host and use a dedicated least-privilege router API account.

## Live router execution remains disabled
Before any production adapter is enabled, a qualified network administrator must verify ownership/authorization for each device, test on an isolated lab router, confirm rollback/recovery access, review exact RouterOS/RADIUS operations, enforce rate limits and idempotency, and approve a change window. No automatic customer suspension/disconnection should occur from an unverified payment event. Require a second-person approval for disruptive actions.

## Remaining security review
- Add comprehensive tenant-boundary integration tests for every route, including cross-tenant ID substitution.
- Add encrypted-secret rotation and recovery procedures.
- Add CSRF/origin controls where cookie authentication is introduced; current API uses bearer tokens.
- Add rate limiting, structured redacted logs, alerting, backup/restore drills and dependency scanning.
- Add invoice numbering concurrency guarantees and payment idempotency/reconciliation.
- Validate customer data retention, privacy notices and lawful basis with the relevant Kenyan professionals/authorities.
- Validate KRA/eTIMS requirements; this application does not certify tax invoices.
- Perform independent penetration testing before onboarding external MOBII network customers.
