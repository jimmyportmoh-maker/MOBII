# MOBII Global Expansion — Target Architecture

**Status:** Proposed target architecture and design guidance. This document is not a claim that the listed modules, infrastructure, external contracts, or integrations have been implemented or deployed.

## 1. Executive decision

Evolve MOBII from its current FastAPI application into a **modular, multi-tenant platform with event-driven integration boundaries**. Keep the existing application as a modular monolith initially. Extract independently deployable services only when measured scale, team ownership, reliability, security isolation, or regulatory needs justify the added operational cost.

Do not begin with dozens of microservices or a multi-region active-active database. Those choices add deployment, networking, observability, data consistency, and operational complexity before the product has demonstrated the need.

### Recommended architecture principles

1. **Domain ownership:** each business capability owns its API contracts, domain rules, data model, permissions, tests and operational metrics.
2. **Tenant isolation by design:** carry a verified tenant context from authentication through API, background jobs, database access, object storage and analytics.
3. **API-first integration:** versioned REST/OpenAPI contracts; webhooks for outbound events; idempotency for retryable writes.
4. **Event-driven workflows:** transactional outbox from PostgreSQL; worker/queue delivery; retries, dead-letter queues and replay controls.
5. **Secure-by-default:** least privilege, MFA for privileged roles, secure secret management, encryption, audit trails, rate limiting, abuse controls and privacy by design.
6. **Portable infrastructure:** keep domain code cloud-neutral and isolate provider-specific adapters.
7. **Observable operations:** structured logs, metrics, traces, SLOs, alerts, incident runbooks and cost attribution.
8. **Progressive scaling:** single-region, highly available deployment first; add regional cells when user latency, regulation or recovery objectives require them.

## 2. Target system context

```mermaid
flowchart TB
  subgraph Actors
    C[Customers]
    P[Providers and creators]
    B[Businesses and institutions]
    D[Developers and integration partners]
    O[Operations and administrators]
  end

  subgraph Experience["MOBII experience layer"]
    WEB[Web and PWA]
    MOB[Mobile applications]
    PORTAL[Business and developer portals]
    ADMIN[Operations console]
  end

  subgraph Edge["Edge and access"]
    CDN[CDN and static asset delivery]
    WAF[WAF, bot and DDoS controls]
    GATE[API gateway and routing]
    ID[Identity, OIDC and MFA]
  end

  subgraph Core["MOBII modular application core"]
    TEN[Tenant, organization and entitlement]
    MARKET[Marketplace and procurement]
    FIN[Billing, invoices and payment orchestration]
    COMM[Communication and creator network]
    AI[AI and automation]
    LOG[Logistics and mobility]
    EDU[Education]
    HEALTH[Health integrations]
    AGRI[Agriculture]
    TRAVEL[Travel and booking integrations]
    DEV[Developer platform and API products]
    TRUST[Trust, verification, safety and disputes]
    CLOUD[Enterprise cloud and managed services]
  end

  subgraph Platform["Shared platform services"]
    PG[(PostgreSQL)]
    REDIS[(Redis cache and rate limits)]
    OBJ[(Private object storage)]
    QUEUE[Queue and transactional outbox]
    SEARCH[Search index]
    ANALYTICS[Warehouse and BI]
    OBS[OpenTelemetry, logs, metrics and traces]
    SECRETS[Secrets and key management]
  end

  subgraph Partners["External partner adapters"]
    PSP[Licensed payment providers]
    MAPS[Maps and location providers]
    MSG[SMS, email and push providers]
    VIDEO[Voice and video providers]
    IDP[External identity and verification]
    AIEXT[AI model providers]
    SHIP[Carriers and logistics partners]
    INST[Education, health and travel institutions]
  end

  Actors --> Experience
  Experience --> Edge
  Edge --> Core
  Core --> Platform
  Core --> Partners
  Platform --> OBS
```

This is a logical target diagram. It does not assert that every named provider or subsystem is connected.

## 3. Deployment evolution

### Stage A — current foundation
- Keep FastAPI and SQLAlchemy as the primary application.
- Keep PostgreSQL as the production system of record.
- Keep SQLite for local development only until a tested sync design exists.
- Keep Redis for shared rate limiting and cache/runtime coordination.
- Keep the separate worker and transactional outbox for asynchronous delivery.
- Continue the current Render deployment while validating product-market fit and operational requirements.

### Stage B — modular platform
- Formalize Python package boundaries by domain.
- Add explicit service interfaces and dependency injection.
- Add API versioning, OpenAPI contract tests and event schemas.
- Add object storage abstraction, search adapter, notification adapter and payment-provider adapter.
- Add OpenTelemetry instrumentation and central dashboards.
- Introduce a durable managed queue when worker throughput or isolation requires it; retain outbox as the source of truth for publishable events.
- Add tenant-aware admin, support and metering controls.

### Stage C — selectively distributed services
Extract a domain only when it has a clear independent scaling/security/release requirement. Likely early candidates are:
- media processing and delivery;
- notifications and webhook delivery;
- search indexing;
- AI inference and document processing;
- analytics ingestion and reporting.

Use synchronous APIs for immediate queries and asynchronous events for long-running or cross-domain workflows. Avoid distributed transactions; use idempotent consumers, state machines, compensating actions and reconciliation.

### Stage D — regional cells
When required by market demand or law, create regional application/data cells. Route each tenant to an approved home region. Keep global control-plane metadata minimal and avoid copying regulated personal data across borders without a lawful basis and approved policy.

## 4. Domain capability map

Each domain must own its business rules and expose documented interfaces. A domain may initially be a Python module/router, not a separate deployment.

| Domain | Capabilities | Key integrations / dependencies |
|---|---|---|
| MOBII Global Business Network | Business profiles, discovery, supplier directories, procurement, RFQs, contracts metadata, partner discovery | Marketplace, identity, messaging, search, document storage |
| MOBII AI Intelligence | Assistants, service matching, support automation, document extraction, analytics explanations, workflow suggestions | Model-provider adapter, consent, audit, rate limits, human review |
| MOBII Financial Ecosystem | Invoices, payment orchestration, subscriptions, reconciliation, settlement status and finance reporting | Licensed PSPs, bank/payment statements, ledger, fraud controls |
| MOBII Logistics | Delivery requests, carrier selection, shipment status, proof of delivery, warehouse integrations | Maps, carriers, notifications, marketplace orders |
| MOBII Developer Platform | API keys, OAuth clients, scopes, API catalog, sandbox, usage plans, webhooks, developer docs | Gateway, OIDC, rate limits, usage metering, audit |
| MOBII Cloud and Enterprise | Organization workspaces, tenant administration, managed integrations, enterprise support and reporting | Tenant control plane, billing, identity, infrastructure partners |
| MOBII Education | Institution pages, course catalog, learning spaces, assignments and completion records | Institution systems, content storage, notifications |
| MOBII Agriculture | Farm profiles, crop issue reporting, agronomy workflows, farm service marketplace and produce buyer discovery | Existing crop AI, marketplace, maps, agronomist review |
| MOBII Health Network | Institution discovery, appointment requests and approved telehealth integrations | Licensed providers, consent, sensitive-data controls, jurisdiction review |
| MOBII Trust and Identity | KYC/KYB partner workflow, verification status, reputation, abuse reports, disputes, moderation | Identity partners, document storage, risk rules, audit |
| MOBII Travel and Mobility | Flight/hotel/ground transport search and booking orchestration through authorized partners | Travel inventory providers, PSP, identity, support |
| MOBII Creator Economy | Creator profiles, short-video publishing, feed, moderation, subscriptions and analytics | Media storage/transcoding/CDN, rights management, moderation |

### Shared platform capabilities
- Organization/tenant registry, memberships, roles and entitlements.
- Identity, sessions, MFA, OIDC and account recovery.
- Global catalog, search, localization, currencies and country configuration.
- Notification preferences and delivery adapters.
- Document/media storage with malware scanning and access policies.
- Consent, privacy requests, retention and deletion workflows.
- Audit, feature flags, configuration, support and incident management.
- Usage metering, subscription plans and billing entitlements.

## 5. Tenant model and data isolation

Adopt a **pool-first with bridge/silo options** strategy:
- Pool: shared database and tables with mandatory tenant key and database-enforced row isolation for standard tenants.
- Bridge: dedicated schema or database for tenants with stronger isolation requirements.
- Silo: dedicated stack/data plane for large regulated or enterprise tenants where commercially and legally justified.

Requirements:
- Resolve tenant membership from authenticated identity and server-side membership records; never trust a client-supplied tenant ID alone.
- Every tenant-owned row includes a tenant identifier and appropriate compound indexes.
- Enforce isolation in application authorization and database policy (for PostgreSQL, evaluate Row-Level Security).
- Include tenant context in worker messages and re-check authorization before side effects.
- Scope object-storage paths and signed URLs to tenant permissions.
- Add automated cross-tenant access tests for every endpoint and background task.
- Separate platform operator access from customer tenant access and audit break-glass access.
- Support tenant data export, retention, deletion and legal holds.

## 6. Data architecture

### System of record
PostgreSQL remains authoritative for transactional records: users, organizations, catalog, bookings, orders, invoices, ledger journals, disputes, subscriptions and audit metadata.

### Supporting stores
- Redis: short-lived cache, rate limits, locks only where safe, ephemeral coordination. Never use it as the sole record for money or durable workflow state.
- Object storage: private documents, profile media, crop images and creator media; use signed access, lifecycle policies, encryption and malware scanning.
- Search engine: derived index only; rebuildable from source records/events.
- Analytics warehouse: governed copies/aggregates, not the transactional ledger.
- Queue: asynchronous delivery; use outbox pattern to avoid lost events between database commit and message publish.

### Event envelope
Every event should include: event_id, event_type, schema_version, occurred_at, tenant_id, actor_id (where applicable), correlation_id, causation_id, producer, and a data payload with only necessary fields. Do not place secrets, payment credentials or unnecessary personal data in events.

### Data lifecycle
Define classification, lawful purpose, retention, deletion, export, backup, restore, encryption and residency policy per data domain and country.

## 7. API and integration standards

- REST APIs described using OpenAPI, with versioning and deprecation policy.
- OAuth 2.0/OIDC for delegated access; scoped, hashed API keys for machine-to-machine access where appropriate.
- Per-client quotas and per-tenant usage plans.
- Idempotency keys for payment initiation, booking creation and other retryable commands.
- Webhooks signed with HMAC, timestamped, replay-protected, retried with bounded backoff and dead-lettered after policy limits.
- Verify inbound webhook signatures and enforce replay windows.
- Use an adapter/anti-corruption layer for each external provider; do not spread provider-specific payloads through domain logic.
- Publish SDKs only after stable contracts, security review and API version policy exist.

## 8. Payments and financial boundaries

MOBII should orchestrate payments through licensed payment service providers and approved banking/settlement partners. The platform should not imply it is holding safeguarded funds or operating a regulated escrow/wallet unless the appropriate legal structure, licenses and partner contracts are in place.

Required design:
- Provider-neutral payment adapter and country-specific routing.
- Explicit payment states and state-machine transitions.
- Idempotent collection/refund commands and verified callbacks.
- Double-entry ledger with immutable journal entries and controlled corrections.
- Daily reconciliation and exception queue.
- Separate commission, tax, provider payable and refund accounting.
- Role separation for refunds, adjustments and settlement approval.
- No card or bank credentials stored by MOBII unless a reviewed compliant design requires it.
- Production enablement gated on partner approval, compliance review, security tests and operational runbooks.

## 9. Security, privacy and trust

- Threat modeling for each domain and integration.
- MFA for privileged users; least privilege and short-lived credentials.
- Strong session management, token rotation and revocation.
- Secrets manager/KMS-backed key lifecycle; rotate keys using planned re-encryption.
- TLS in transit and encryption at rest; private storage by default.
- WAF, bot protection, edge rate limiting and application quotas.
- Secure file upload: size/type checks, malware scanning, quarantine and signed access.
- Central audit trail for sensitive actions; append-only external retention for critical records.
- Dependency, container and secret scanning in CI.
- Backup encryption and restore drills.
- Privacy impact assessments and consent controls for sensitive domains.
- Human review and escalation for AI decisions affecting access, health, money or identity.

## 10. Reliability and observability

Use OpenTelemetry-compatible traces, metrics and structured logs across web requests, workers and partner adapters.

Define service-level indicators and objectives for:
- availability and latency by API/domain;
- successful booking/payment callback processing;
- outbox age, queue lag, retry count and dead-letter count;
- payment reconciliation exceptions;
- media upload/transcode completion;
- notification delivery;
- tenant isolation and security events.

Set alert thresholds, on-call ownership, incident severity, runbooks, status communication and post-incident review. Define recovery point objective (RPO) and recovery time objective (RTO) per domain before selecting backup/replication architecture.

## 11. Global and multi-region strategy

Do not deploy active-active multi-region by default. Start with one well-operated region and tested backups. Consider multi-region only where a documented requirement exists:
- legal data residency or cross-border transfer restrictions;
- user latency that cannot be met by edge caching and a regional backend;
- recovery objectives that a single region cannot satisfy;
- contractual availability requirements.

For regional expansion:
1. Define tenant home-region and data classification.
2. Identify which records may be replicated and where.
3. Deploy regional compute, database, object storage, keys and observability.
4. Keep region-local data and backups within approved boundaries.
5. Route users and jobs to the tenant's home region.
6. Test failover, restore, data consistency and regional isolation.
7. Document RPO/RTO, data transfer and cost.
8. Complete local legal and regulatory review before launch.

## 12. Suggested cloud and vendor posture

Use a cloud-neutral architecture and select vendors per country and workload:
- Current phase: retain Render while the product is early; provision managed PostgreSQL and Redis, private object storage, monitoring and backups.
- Scale phase: evaluate AWS, Azure or Google Cloud against region availability, data residency, managed database/queue/object storage, identity, security tooling, cost and team skills.
- Edge: use a reputable CDN/WAF provider for caching, TLS, bot controls and DDoS protection.
- Payments: use locally approved PSP/bank partners; evaluate availability and legal eligibility country by country.
- Messaging/media/maps/AI: use replaceable adapters, data-processing agreements and fallback paths.

No single external reference architecture is universally best. The recommended design combines AWS SaaS Lens multi-tenant patterns, cloud-native modularity, OpenTelemetry observability and licensed payment-provider integration, while avoiding premature vendor lock-in.

## 13. Architecture decision records

### ADR-001: Modular monolith before microservices
**Decision:** Keep one deployable FastAPI application with explicit domain boundaries initially.  
**Reason:** Current product maturity and team size favor simpler deployment and transactions.  
**Revisit when:** independent scaling, team ownership, reliability isolation or regulatory boundary is demonstrated.

### ADR-002: Pool-first tenancy with enterprise isolation tiers
**Decision:** Standard tenants share infrastructure with enforced tenant isolation; offer bridge/silo only when required.  
**Reason:** Balance cost, operations and isolation.  
**Guardrail:** cross-tenant access tests and database-level policies are release blockers.

### ADR-003: PostgreSQL system of record plus transactional outbox
**Decision:** PostgreSQL owns transactional state; workers publish events from outbox.  
**Reason:** Avoid dual-write loss and preserve auditability.

### ADR-004: Single-region first, regional cells later
**Decision:** Begin with a single well-operated region and backups.  
**Reason:** Multi-region increases failure modes and cost; adopt when residency, latency or RTO/RPO requires it.

### ADR-005: Licensed payment partners
**Decision:** MOBII orchestrates provider APIs; it does not independently claim custody/escrow capability.  
**Reason:** Payments and custody have jurisdiction-specific legal obligations.

## 14. External architecture references

These are design references, not vendor endorsements or proof of MOBII compliance:
- AWS Well-Architected SaaS Lens — tenant isolation, tenant-aware operations and silo/bridge/pool patterns: https://docs.aws.amazon.com/wellarchitected/latest/saas-lens/
- AWS SaaS architecture patterns — deployment model trade-offs: https://docs.aws.amazon.com/wellarchitected/latest/saas-lens/software-and-architecture-patterns.html
- AWS guidance for multi-tenant architectures — pool, bridge and silo database models: https://docs.aws.amazon.com/solutions/multi-tenant-architectures-on-aws/
- AWS multi-Region fundamentals — decide based on resilience, sovereignty and latency needs: https://docs.aws.amazon.com/prescriptive-guidance/latest/aws-multi-region-fundamentals/
- OpenTelemetry documentation — vendor-neutral telemetry standards: https://opentelemetry.io/docs/
- Stripe Connect marketplace overview — example of a licensed-provider marketplace payments model; availability and eligibility must be checked per country: https://stripe.com/connect/marketplaces

## 15. Acceptance criteria for implementation

A capability is not marked production-ready until:
- its owner, threat model, API contract and data model are documented;
- tenant authorization and cross-tenant tests pass;
- migrations, backup and restore behavior are tested;
- external provider sandbox and failure paths are tested;
- idempotency, retries, timeouts and reconciliation are implemented where relevant;
- logs, metrics, traces, alerts and runbooks exist;
- privacy, legal and security reviews are complete where required;
- deployment and rollback have been verified in a production-like environment.
