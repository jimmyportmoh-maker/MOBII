# Mobi Billing — Mobi Network Management

Mobi Billing is a separate module inside the Mobi Hub repository. It is developed on branch `feature/mobi-billing-console` and opens at `/billing`.

## Current branch delivery
- Adds a Mobi Billing entry point to the Mobi Hub customer/provider header and staff admin navigation.
- Adds the `/billing` FastAPI page route and a responsive billing workspace.
- Organizes the product around CRM, plans, invoices, payments, MikroTik/RADIUS, hotspot vouchers, notifications, tickets, inventory, reports, Mobi workspaces and Kenya compliance.
- Uses the existing Mobi Hub sign-in session in browser storage and checks `/api/me` before displaying the workspace.

## Important status
This branch is a navigation and product-workspace foundation, not a production Mobi billing engine. The cards showing dashes are intentionally unconnected; sample plan prices are illustrative only. No real M-Pesa payment, internet activation/suspension, tax invoice, SMS, router command or tenant isolation is performed by this screen.

## Suggested implementation sequence
1. Database schema and tenant isolation: Mobi workspaces, staff, subscribers, service addresses, plans, subscriptions, invoices, invoice lines, payments, payment allocations, credit notes, routers, NAS devices, RADIUS identities, vouchers, tickets, inventory and audit events.
2. Customer and package CRUD with role/tenant scoping, validation, import/export and customer portal.
3. Invoice lifecycle: recurring schedule, due dates, pro-rata calculation, credits, waivers and configurable tax treatment. Validate VAT and eTIMS requirements with KRA/professional tax advice.
4. Daraja sandbox: STK Push, C2B validation/confirmation callbacks, idempotent payment matching, receipts and reconciliation. Production requires Safaricom approval and secure per-tenant credentials.
5. Network lab: FreeRADIUS and MikroTik test environment, PPPoE/hotspot provisioning, speed profiles, suspend/restore and usage accounting. Never test cut-off automation against a live customer network without an approved maintenance plan.
6. Notifications, tickets, technician workflow, inventory and reporting.
7. Independent tenant security review, backups, monitoring, disaster recovery, ODPC/Data Protection Act assessment and CAK/KRA compliance review before commercial onboarding.

## Architecture direction
The existing repository is FastAPI + SQLAlchemy + PostgreSQL/SQLite. This branch keeps the current stack to avoid replacing the Mobi Hub foundation. PostgreSQL should be the production database. Use Redis for background queues and caching when the asynchronous billing and network jobs are implemented. Keep router secrets and Daraja credentials server-side and encrypted; do not store them in browser localStorage.
