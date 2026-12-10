# MOBII Global Expansion Roadmap

**Status:** Proposed delivery plan. Dates and valuations are intentionally not promised. Prioritize evidence, safe operation and customer value over feature count.

## Product ambition

Build MOBII as a global business operating platform connecting customers, service providers, businesses, institutions, creators and developers. The ambition is not a valuation guarantee: enterprise value will depend on adoption, retention, revenue quality, margins, defensible technology, execution and legal ability to operate.

## Workstream inventory

| Workstream | Target outcome | Initial release boundary | Dependencies |
|---|---|---|---|
| Global Business Network | Business directory, supplier discovery, RFQs and procurement workflows | Profiles, search, RFQ and provider responses | Tenant model, marketplace, messaging |
| AI Intelligence | Assistant, support automation, service matching and document extraction | Retrieval-grounded assistant with human escalation | Consent, audit, AI provider adapter, quotas |
| Financial Ecosystem | Invoices, subscriptions, payment status and reconciliation | Provider-neutral payment orchestration; licensed partner only | Ledger, PSP contract, country compliance |
| Logistics | Delivery requests and shipment visibility | Manual partner assignment and status updates | Orders, maps, notification adapter |
| Developer Platform | API keys, OAuth clients, docs, sandbox and usage plans | Versioned APIs, scopes, usage metering and signed webhooks | Identity, gateway, tenant entitlements |
| Cloud and Enterprise | Organization workspaces and admin controls | Tenant console, roles, audit and subscription plans | Tenant control plane |
| Education | Course and institution workflows | Institution profiles and course catalog | Identity, content storage |
| Agriculture | Farm issue and service workflows | Build on crop diagnosis and marketplace | Agronomist workflow, maps |
| Health Network | Institution discovery and appointment requests | Discovery and referral/request workflow only | Licensed providers, privacy review |
| Trust and Identity | Verification, reputation, moderation and disputes | Verification state and evidence audit | Identity partner, policy, secure storage |
| Travel and Mobility | Travel search and booking requests | Partner discovery and booking handoff | Authorized inventory providers, payment partner |
| Creator Economy | Short video and creator business tools | Upload, moderation, feed and creator profile | Object storage, transcoding, CDN, moderation |

## Delivery phases

### Phase 0 — Stabilize what exists
- Verify current main branch and Render deployment.
- Configure and test PostgreSQL, Redis and the worker.
- Establish migrations, automated backups and restore drills.
- Finish tenant isolation and authorization tests.
- Add central logs, metrics, traces, alerting and operational runbooks.
- Keep production payments and router automation disabled until approved and tested.

**Exit evidence:** repeatable deployment, tested restore, green CI, security review and measurable API/worker health.

### Phase 1 — Platform control plane
- Organization and tenant registry.
- Membership, roles, entitlements and tenant-aware admin.
- API versioning and OpenAPI contract tests.
- Developer API key lifecycle, OAuth scopes and usage plans.
- Event catalog, transactional outbox, webhook replay/dead-letter operations.
- Object storage and notification provider abstractions.

**Exit evidence:** tenant onboarding can be performed safely; every tenant-owned endpoint and worker job has isolation tests.

### Phase 2 — Revenue-generating business workflows
- Global business directory and procurement/RFQ workflows.
- Enterprise workspace subscriptions and billing records.
- Marketplace improvements and service-provider business tools.
- Payment-provider adapter and reconciliation with a properly approved partner.
- Logistics partner handoff and shipment status.

**Exit evidence:** real organizations use workflows, repeat, and pay for clearly defined value; financial flows are partner-approved and reconciled.

### Phase 3 — High-value verticals
- Agriculture workflows linked to crop diagnosis and agronomist review.
- Education institution and course workflows.
- Health institution discovery and appointment request integrations.
- Travel inventory/booking integrations through authorized partners.
- Trust, verification and dispute operations.

**Exit evidence:** each vertical has partner agreements, privacy controls, clear user support and repeat usage.

### Phase 4 — AI, media and developer ecosystem
- AI assistants with source grounding, human escalation and safety evaluation.
- Creator media pipeline with private upload, scanning, moderation, transcoding and CDN.
- Developer portal, SDKs and partner app integrations.
- Usage-based billing and partner revenue reporting.

**Exit evidence:** measurable task success, moderation response, API adoption and sustainable unit economics.

### Phase 5 — Regional expansion
- Country configuration for languages, currencies, tax, payment partners and consumer disclosures.
- Legal/privacy assessment for each jurisdiction.
- Regional cell architecture where residency, latency or recovery needs justify it.
- Regional support, incident response and disaster recovery exercises.

**Exit evidence:** country-specific approvals and operating capability; tested regional restore/failover.

## Business model hypotheses to validate

- Business subscriptions by feature tier.
- Enterprise contracts and managed integrations.
- Marketplace transaction fees where legally and commercially appropriate.
- Developer API usage plans.
- Logistics coordination fees from contracted partners.
- Creator subscriptions and business tools.
- Institution software subscriptions.
- AI usage plans with transparent limits.

Treat each as a hypothesis. Validate willingness to pay, costs, refunds, support burden, partner revenue share and legal obligations before building complex billing logic.

## Metrics that matter

### Product
- Monthly active customers, providers, organizations and developers.
- Activation, repeat usage, retention and churn.
- Successful matches, bookings, fulfilled orders and dispute rates.
- Time to first value for new businesses.

### Financial
- Recurring revenue, gross margin and contribution margin by domain.
- Revenue concentration, renewal rate and customer acquisition payback.
- Payment success, refund rate, reconciliation exceptions and settlement timing.
- Infrastructure and support cost per active tenant.

### Platform
- Availability and latency by domain.
- Error rates, queue lag, outbox age and dead-letter count.
- Recovery time and recovery point achieved in drills.
- Security incidents, account takeover attempts and cross-tenant test failures.
- API adoption, active developers and integration success.

## Governance and release gates

- No feature is labelled live because a UI page or database table exists.
- No financial product is described as a wallet, escrow or custody service without an approved legal and partner structure.
- No health workflow stores or processes sensitive records without a reviewed privacy and security design.
- No AI output is the sole authority for consequential health, identity, payment or access decisions.
- No global availability claim until country-by-country operations, support, legal and infrastructure are in place.
- Every domain requires an accountable owner, support path, security review, tests, monitoring and rollback plan.

## Valuation discipline

A very large valuation cannot be engineered by feature count. Build a credible company through sustained user value, recurring revenue, high retention, efficient growth, strong governance, defensible technology and a capable team. Track audited operating performance and independent market evidence rather than presenting a target valuation as a forecast.
