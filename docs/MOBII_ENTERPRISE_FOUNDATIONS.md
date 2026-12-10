# MOBII Enterprise Foundations — implementation status

This release is an additive foundation, not a claim that all 27 supplied formulas are production-complete. The submitted list includes formulas 1–20 and 24–30; numbers 21–23 were not supplied.

## Implemented in this foundation PR

- **11 — Double-entry ledger:** tenant-scoped accounts and journals; every posted journal must have equal positive debits and credits in one currency. Journal writes require a finance/super role and an idempotency key.
- **2 — Audit trail foundation:** append-only application endpoint with before/after snapshots and a SHA-256 hash chain, plus a chain verification endpoint. This detects tampering but is not physically immutable against a database administrator. Production should export signed events to independently controlled write-once storage.
- **15 — Idempotency foundation:** journal references are protected by unique idempotency hashes. The generic idempotency table is reserved for extending this protection to payment providers; existing M-Pesa flows still need provider-level callback/query reconciliation before being called fully idempotent.
- **29 — Feature flags:** admin-managed enable/rollout values are persisted and audited. Individual product features must still consult their flags before rollout percentages have an effect.
- **16 — Developer API-key issuance:** keys are generated once, stored as SHA-256 hashes, and never returned again. API-key authentication, scopes, quotas, rate limits, and per-call metering are not enabled yet.
- **17 — Event outbox:** authenticated staff can enqueue events. A signed, retrying webhook worker and destination management are not enabled yet.
- **28 — Health capability endpoint:** exposes a truthful status inventory at `GET /api/platform/health`.

## Existing MOBII capabilities reused, not newly certified

- **1 — RBAC:** existing role-based dependencies remain in place. Fine-grained ABAC policy evaluation is not complete.
- **3 — Multi-tenancy:** existing MOBII Billing records are tenant-scoped. The whole marketplace schema is not yet tenant-keyed end-to-end.
- **4 — KYC/KYB:** existing provider/organisation document and completeness-review workflows remain human-review workflows; no biometric liveness or automated authenticity decision is claimed.
- **12 — Escrow:** existing booking escrow workflow records payment, delivery, dispute and release states. It does not automatically custody funds or perform regulated settlement.
- **13 — Fees/tax:** existing service commission and invoice tax calculations exist. Tax rules, jurisdiction configuration and legal remittance are not a complete tax engine.
- **6–7 — Security:** existing signed JWT sessions, password hashing, encrypted router credentials and HTTPS integrations are present. TLS policy, key rotation, end-to-end encryption and a formal zero-trust policy need further work.
- **9 — Backups:** database backup and tested disaster-recovery automation still need deployment-level configuration.

## Not implemented / requires external systems or further phases

- **5:** digital signatures with managed signing keys and independent timestamping.
- **8:** multi-region high availability and a measured 99.99% SLA.
- **10:** edge WAF/DDoS protection and distributed rate limiting.
- **14:** automated three-way reconciliation against provider statements and bank statements.
- **18:** governed analytics lake, tenant consent/aggregation controls and AI reporting.
- **19:** ISO 27001/SOC 2 audits, GDPR and applicable local-law assessments. Software code alone cannot grant certifications.
- **20:** valuation is a business outcome, not a software feature. ARR and tenant-count calculations are targets, not a valuation guarantee.
- **24:** distributed circuit breaker and durable retry queue.
- **25:** SAML/OIDC SSO and enterprise identity provisioning.
- **26:** regional data residency and country-specific storage routing.
- **27:** verified delivery evidence and legally approved automated escrow settlement. No smart-contract release or automatic bank payout is enabled.
- **30:** network effects are a business/product outcome, not a deployable code switch.
- **16–17:** API authentication/metering and webhook delivery worker remain incomplete as noted above.

## API endpoints added

- `GET /api/platform/health`
- `POST /api/platform/ledger/accounts`
- `POST /api/platform/ledger/journals`
- `GET /api/platform/ledger/journals?tenant_id=...`
- `POST /api/platform/audit/events`
- `GET /api/platform/audit/verify`
- `PUT /api/platform/feature-flags/{key}`
- `GET /api/platform/feature-flags`
- `POST /api/platform/developer-keys`
- `POST /api/platform/events`

All protected endpoints require a valid MOBII bearer token and the listed staff role. Ledger endpoints are finance/super-admin only. Developer keys are shown once; treat them as secrets.

## Operational notes

The tables are registered through SQLAlchemy metadata during app startup, consistent with the current project bootstrap. A production release should move these tables into a reviewed Alembic migration before relying on automated migration workflows. Run the full test suite and backup/restore checks before deploying. No live bank transfers, M-Pesa production payments, webhook deliveries, SSO, regional hosting, or compliance certification are activated by this PR.
