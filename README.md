# MOBII — Global Service Marketplace (Admin Core)
FastAPI + SQLAlchemy (PostgreSQL in production, SQLite local/offline mode), bcrypt, JWT, role-based access.

## Run
    python -m venv .venv && source .venv/bin/activate   # Windows: .venv\\Scripts\\activate
    pip install -r requirements.txt
    cp .env.example .env   # then set the values below
    uvicorn app.main:app --reload
Open http://localhost:8000 and sign in with ADMIN_EMAIL / ADMIN_PASSWORD. API docs: /docs.

## Production database and admin configuration
- Create a PostgreSQL database service for MOBII and set the web service's DATABASE_URL to that database's connection URL.
- Set ADMIN_EMAIL to jimmyportmoh@gmail.com.
- Set ADMIN_PASSWORD to the administrator password in the hosting provider's private environment-variable settings. Do not commit real passwords to Git.
- Set SECRET_KEY to a long, random secret.
- The app accepts postgres:// and postgresql:// URLs and normalizes them for psycopg 3. SQLite remains available for local/offline development.
- On startup, the seed routine creates the Super Admin if none exists, or updates the existing Super Admin email and password from these environment variables.

For local PostgreSQL, run `docker compose up -d` and configure DATABASE_URL as shown in .env.example.

## Included
- Auth: bcrypt hashing, JWT (8h), customer/provider registration, 7 admin roles (super, verification, operations, finance, support, catalogue, analytics)
- Admin dashboard: overview, users, providers, verification docs, industries/categories, services, bookings, payments + refunds, reviews, disputes, audit log, settings
- Global catalogue: 26 industries with subcategories seeded; unlimited depth, add/disable anything from the UI (no code change)
- Provider verification: document upload to private storage, status workflow, every document view is audit-logged
- Audit trail on every admin write

## Payments and settlement status
- MOBII Hub includes a Daraja STK Push flow for marketplace bookings and records the 10% commission / 90% provider allocation after a successful callback.
- MOBII Billing supports sandbox STK Push for invoices, invoice payment history, and payment callback reconciliation.
- Both integrations are sandbox-only in this release. Live collection and automatic bank/provider transfers are disabled pending approved merchant onboarding, production credentials, and a compliant settlement arrangement. The commission ledger is an accounting allocation, not a bank transfer.
- Configure the Daraja sandbox variables in `.env.example` or the hosting provider's private environment settings. Never commit real credentials.

## Not yet built (next steps)
notification sending (SMS/email/push), offline sync engine
(SQLite local mode + `synced` flag on bookings are the groundwork), analytics charts, customer/provider web portals,
file encryption at rest, refresh tokens, migrations (Alembic), rate limiting.

## v2: portals + manual escrow
- Customer & provider portal: `/` | Staff admin dashboard: `/admin`
- Providers register, fill profile (services, payout details), upload ID/licences (private storage, JPG/PNG/PDF, 8 MB). Admin cannot approve a provider without an ID document and payout details. 
- Manual escrow flow: customer books -> pays platform by M-Pesa/bank (instructions editable in Admin > Settings: `escrow_instructions`) and enters the code ->
  Finance admin checks the platform account and clicks **confirm** -> provider delivers -> customer approves (or disputes) ->
  Finance admin pays the provider by hand and records the payout reference (**release**), or pays the customer back (**refund**). Every step is logged (Escrow > history).
- Payment codes can't be reused across bookings. If you used v1 before, do not delete your production database; use a proper migration strategy for schema changes.


## Super app foundation (v3)
- Open the integrated module dashboard at `/superapp` after signing in to the main app.
- Global search across active user accounts, catalogue services and product listings.
- Community groups (public/private), group conversations, membership, follows, account blocking and in-app notifications.
- Product marketplace with seller listings, stock counts, order creation and order history.
- Appointment requests for service providers, including health, education, hotel, transport and consultation categories.
- Organization/provider job listings.
- Safety reporting and a MOBII Rewards points-history foundation.
- Existing chat, stories, service catalogue, provider verification, booking and admin workflows remain available.

### Important integration status
The super-app release adds working database-backed foundations and request flows, not every external service connection. Marketplace orders do not collect money; no wallet balance is held. M-Pesa Daraja and a real wallet, SMS/email/push delivery, WebSocket live presence/chat, voice notes and voice/video calls, live GPS tracking, ride/delivery dispatch, flight/hotel partner reservations, reward accrual/redemption, multi-language translation and offline sync still require additional providers, secure configuration, migrations/operations work and end-to-end testing. Do not accept real customer funds based only on an order record. Configure persistent private file storage and database backups before production use.


## MOBII AI Crop Diagnosis

The AI Crop Diagnosis branch adds authenticated crop-photo analysis and private per-user diagnosis history. To enable live analysis in deployment, set `OPENAI_API_KEY` as a private Render environment variable. `MOBII_CROP_AI_MODEL` defaults to `gpt-4.1-mini`. Uploaded crop images are stored in the app's private uploads directory; diagnosis records are stored in the existing database. The AI assessment is advisory and should be confirmed with a qualified agronomist for important treatment decisions.
