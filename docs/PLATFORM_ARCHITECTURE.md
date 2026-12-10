# MOBII Platform Architecture

**Status:** Architecture and implementation map for the current repository. This document distinguishes deployed code foundations from integrations that still require external configuration, infrastructure, contracts, or verification.

## 1. System overview

MOBII is a modular service marketplace and super-app built around a single FastAPI application. The current repository uses SQLAlchemy for persistence, PostgreSQL for production, and SQLite for local/offline development. Static web portals are served by the same application. Platform operations use Redis where configured, while continuous webhook delivery runs in a separate worker process.

```mermaid
flowchart TB
  U[Customers / Providers / Organisations] --> WEB[Static web portals and PWA]
  A[Administrators and operations staff] --> WEB
  WEB --> API[FastAPI application]
  API --> AUTH[JWT and role-based access]
  API --> MOD[Marketplace, super-app, billing, internet, crop AI]
  API --> OPS[Platform foundations and operations]
  MOD --> DB[(PostgreSQL production / SQLite local)]
  OPS --> DB
  OPS --> REDIS[(Redis shared runtime)]
  OPS --> OUT[Event outbox]
  OUT --> WORKER[Separate webhook worker]
  WORKER --> EXT[Customer HTTPS webhook endpoints]
  API --> MPESA[Safaricom Daraja sandbox]
  API --> ROUTER[MikroTik RouterOS integration]
  API --> IDP[OIDC identity provider]
```

The diagram shows integration boundaries, not a claim that every external provider is currently connected or production-enabled.

## 2. Application layers

### Presentation
- Static customer/provider portal and global landing page.
- Super-app dashboard, admin dashboard, billing portal, internet portal, crop diagnosis, communication and entertainment pages.
- PWA manifest and service worker are served by the FastAPI application.

### API and domain modules
- `app/main.py`: application composition, authentication endpoints, admin resources, health/root pages, and router registration.
- `app/superapp.py`: marketplace and super-app workflows.
- `app/billing.py`: invoices, marketplace payment records and Daraja payment integration.
- `app/internet_portal.py` and `app/internet_runtime.py`: internet subscriptions and router runtime integration.
- `app/crop_ai.py`: authenticated crop-photo diagnosis and history.
- `app/platform_foundations.py`: tenant-scoped ledger primitives, audit chain, feature flags, developer API keys and event outbox.
- `app/platform_operations.py`: API usage metering, webhook destinations/attempts, circuit-state endpoints and statement reconciliation.
- `app/ops_runtime.py`: shared Redis rate-limit and circuit-breaker runtime primitives.
- `app/platform_worker.py`: continuously polls the event outbox and dispatches signed webhooks.
- `app/oidc.py`: OIDC sign-in flow.

### Persistence
SQLAlchemy models are stored in the configured database. PostgreSQL is the intended production database. SQLite is available for local development and offline-oriented use; a complete conflict-safe offline synchronisation engine is not yet established. Existing startup schema creation/compatibility code is present; a fully managed migration lifecycle should be used for production schema evolution.

## 3. Identity and access control

- Local login verifies bcrypt password hashes and issues JWTs.
- API access uses the authenticated user and role checks; administrative capabilities are separated into roles such as super, verification, operations, finance, support, catalogue and analytics.
- Customer, provider and organisation account types have distinct profiles and workflows.
- OIDC authorization-code sign-in is available as an integration path. A real identity provider, client credentials, redirect URI, issuer and production callback configuration must be supplied by the operator.
- SAML is not part of the current OIDC implementation.
- Secrets belong in the hosting provider's private environment configuration, never in source control or browser storage.

## 4. Marketplace and super-app domains

The application includes catalogue, provider and organisation profiles, verification documents, service listings, bookings, payment records, escrow workflow records, reviews, disputes/complaints, audit logging, community and communication foundations, product listings/orders, appointments, jobs, rewards foundations and crop diagnosis.

These modules should be treated according to their implemented workflows. A database record or UI surface does not by itself mean an external service is operational. In particular, live messaging presence, voice/video calls, flight/hotel partner booking, ride dispatch, reward redemption and complete offline synchronisation require additional services and end-to-end verification.

## 5. Billing, ledger and settlement boundaries

- Daraja STK Push and callback handling are configured for sandbox use in the current release.
- The platform foundation includes tenant-scoped double-entry journal primitives and idempotency/audit foundations.
- Reconciliation can compare supplied bank or M-Pesa statement rows (including CSV imports) against MOBII ledger references and amounts.
- Reconciliation is not a direct live bank feed or direct Safaricom statement API connection.
- Commission and provider allocations recorded in MOBII are accounting entries; they are not proof of a bank transfer.
- Production collections, custody/escrow, settlement and automatic provider payouts require approved merchant onboarding and a suitably licensed payment/escrow partner, safeguarded funds arrangements, callbacks, reconciliation, dispute handling and legal/compliance review. Keep live collection and payout disabled until those are established.

## 6. Internet and router architecture

The internet portal manages subscriptions and router-related records/jobs. Router integration code uses a guarded RouterOS request path and encrypted router credentials. The router management plane must remain on a restricted private network or VPN; do not expose RouterOS management ports to the public internet.

Before enabling live subscriber provisioning or suspension, validate the exact RouterOS adapter capabilities, TLS/certificate handling, least-privilege router account, network reachability, idempotency, rollback and maintenance-window procedures against a test router. A queued job or saved router record is not proof that a subscriber change occurred.

## 7. Platform operations

### Distributed rate limiting
The protected developer API route uses a shared Redis-backed rate limiter when configured. Production configuration should fail closed when the shared limiter is unavailable. Configure a managed Redis service and set `REDIS_URL` on both the web service and worker. This is application-level limiting, not a complete edge WAF or DDoS protection service.

### Webhooks
Webhook destinations require HTTPS and are checked against unsafe/local destinations. Signing secrets are encrypted using `MOBII_WEBHOOK_ENCRYPTION_KEY`; deliveries use HMAC-SHA256 signatures, bounded retry scheduling and dead-letter handling in the worker. Run the separate `mobii-platform-worker` service for continuous delivery. Monitor attempts and dead letters; build replay and operator procedures around the persisted records.

### Circuit breakers
The shared runtime circuit-breaker primitives are connected to the Daraja and MikroTik outbound request paths. Tune thresholds and recovery behavior through tests and monitoring before production use. Persisted operational state and runtime protection should be checked together during incident response.

### Audit and ledger
Platform foundations provide a tenant-scoped journal model, balanced debit/credit line validation, idempotency support, audit hash-chain verification and feature-flag records. These controls do not replace independent financial controls, external immutable audit retention or a formal security review.

## 8. Deployment topology

The Render blueprint defines:
- **Web service `mobii`:** runs `uvicorn app.main:app`.
- **Worker service `mobii-platform-worker`:** runs `python -m app.platform_worker`.
- **Shared PostgreSQL:** `DATABASE_URL` must point both services to the same production database.
- **Shared Redis:** `REDIS_URL` must point both services to the same managed Redis instance.
- **Private secrets/configuration:** `SECRET_KEY`, `ADMIN_PASSWORD`, `MOBI_ROUTER_ENCRYPTION_KEY`, `MOBII_WEBHOOK_ENCRYPTION_KEY`, and OIDC settings are configured privately in Render.

The Render blueprint is configuration-as-code, not evidence that services, databases, Redis, secrets or network connectivity have been provisioned. Verify each resource and the latest deployment in the Render dashboard.

## 9. Environment configuration inventory

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Shared production database connection |
| `SECRET_KEY` | Application/JWT signing secret |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Initial/super-admin configuration |
| `REDIS_URL` | Shared rate-limit/runtime Redis |
| `MOBI_ROUTER_ENCRYPTION_KEY` | Encryption for stored router credentials |
| `MOBII_WEBHOOK_ENCRYPTION_KEY` | Encryption for webhook signing secrets |
| `OIDC_ISSUER` | Identity provider issuer |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | OIDC application credentials |
| `OIDC_REDIRECT_URI` | Registered OIDC callback URL |
| `OPENAI_API_KEY` | Optional crop-diagnosis model access |

Never put secret values in this document, GitHub issues, screenshots or chat. Keep encryption keys backed up securely; changing a key without a planned data re-encryption/credential replacement process can make stored secrets unreadable.

## 10. Production readiness checklist

- [ ] Confirm the latest GitHub main commit is deployed successfully on Render.
- [ ] Provision PostgreSQL and Redis; configure the same connection values on web and worker.
- [ ] Deploy and observe the webhook worker; test signed delivery, retries and dead-letter handling.
- [ ] Configure OIDC with a real provider and test login, logout, issuer/audience validation and account lifecycle.
- [ ] Keep Daraja sandbox until merchant onboarding and production approval are complete.
- [ ] Complete a licensed PSP/escrow partner design before handling customer funds or automated payouts.
- [ ] Validate MikroTik connectivity through private networking and a restricted test router before enabling live changes.
- [ ] Establish backups, restore drills, monitoring, alerting, incident response and database migration procedures.
- [ ] Complete tenant-isolation, access-control, file-storage, privacy and penetration testing.
- [ ] Provision regional infrastructure and data-residency controls before claiming regional hosting.
- [ ] Complete applicable Kenyan data-protection, consumer, tax, telecom and payment compliance reviews with qualified advisers.

## 11. Regional hosting and disaster recovery

Regional hosting is a future infrastructure capability, not achieved by a single application setting. It requires regional compute, databases and file storage; data-residency rules; tenant-to-region routing; replication and recovery objectives; encryption/key management; observability; and tested failover. The current blueprint uses one configured database URL and does not implement multi-region data routing.

## 12. Architecture change policy

Keep this document aligned with code. Any new module should identify its API/router, domain models, persistence, authorization roles, external dependencies, secrets, background jobs, failure behavior, tests and deployment changes. Mark a capability as production-ready only after its external dependencies are configured and end-to-end tests have passed.
