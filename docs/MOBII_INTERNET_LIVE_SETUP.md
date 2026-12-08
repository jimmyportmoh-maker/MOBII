# MOBII Internet: MikroTik, captive portal and M-Pesa setup

## What this release adds

- Customer internet subscriptions linked to a MOBII Billing customer, package and MikroTik router.
- Daraja STK Push checkout. A subscription is created only after callback amount and receipt checks and STK Query confirms success.
- Plan-specific HotSpot profiles and generated subscriber credentials.
- RouterOS HotSpot activation, session disconnect on expiry, usage snapshots and customer usage view.
- One-time admin vouchers linked to a customer, package and router.

New SQLAlchemy tables are created at application startup. Existing data is not reset.

## Prerequisites

1. RouterOS v7 with REST support and HotSpot configured on the customer-facing bridge or VLAN.
2. A stable HTTPS management endpoint reachable from Render through a private VPN or restricted management network.
3. A trusted TLS certificate for the router management hostname.
4. A dedicated RouterOS API user with only required HotSpot and read-only system permissions.
5. Approved Safaricom Daraja credentials and an eligible merchant settlement arrangement before production use.

Do not expose RouterOS REST/API to the public internet. The adapter rejects plain HTTP management URLs and uses normal TLS certificate verification. MikroTik documents REST HTTPS, PUT resource creation, and HotSpot rate, uptime and byte limits:
- https://manual.mikrotik.com/docs/developer-guides/rest-api/
- https://manual.mikrotik.com/docs/authentication-authorization-accounting/hotspot-captive-portal/

## Render environment variables

Set these in the MOBII Render service:
- MOBI_ROUTER_ENCRYPTION_KEY: existing Fernet key used to encrypt router credentials.
- MOBII_ROUTER_LIVE_ENABLED: keep false until the HTTPS VPN path is working and tested; then set true.
- DARAJA_ENV: keep sandbox.
- DARAJA_CONSUMER_KEY, DARAJA_CONSUMER_SECRET, DARAJA_SHORTCODE, DARAJA_PASSKEY: Safaricom sandbox credentials.
- DARAJA_BILLING_CALLBACK_URL: https://mobii.onrender.com/api/billing/payments/daraja/callback
- DARAJA_INTERNET_CALLBACK_URL: https://mobii.onrender.com/api/internet/payments/daraja/callback

Never commit secrets or send them in chat. Keep the Fernet key stable; rotating it without re-encrypting stored router credentials makes them unreadable.

## Configure MikroTik

1. Back up the router configuration.
2. Confirm RouterOS v7 and HotSpot is enabled on the customer-facing interface. Use the router's HotSpot setup wizard if needed.
3. Configure a trusted HTTPS certificate and enable the www-ssl service. Restrict management access to the private VPN and approved source path. Disable unneeded plain HTTP management.
4. Create a dedicated RouterOS user/group with only necessary API/HotSpot permissions. Do not use the everyday full administrator account.
5. Add the MOBII portal hostname to the HotSpot walled garden so unauthenticated customers can load the sign-in and payment page:
   /ip/hotspot/walled-garden add dst-host=mobii.onrender.com
6. Register the router in MOBII Billing. Enter an HTTPS VPN management URL such as https://router-a.vpn.example. The REST adapter uses HTTPS from the host URL; the API port field is retained for compatibility.
7. Save the dedicated API username and password. Credentials are encrypted at rest.
8. Select Test & enable. MOBII tests the RouterOS system-resource endpoint over HTTPS. Only a successful test enables live actions for that router.
9. Create an active package and customer record in MOBII Billing.

## Captive portal redirect

Back up the router's existing HotSpot files before editing login.html. Replace the unauthenticated landing page with this redirect, substituting the actual MOBII workspace ID:

    <!doctype html>
    <html><head><meta charset="utf-8"><title>MOBII Internet</title></head>
    <body>
    <p>Opening MOBII Internet sign-in…</p>
    <script>
    const base = "https://mobii.onrender.com/internet?tenant_id=YOUR_WORKSPACE_ID";
    const login = encodeURIComponent("$(link-login-only)");
    const dst = encodeURIComponent("$(link-orig-esc)");
    location.replace(base + "&login_url=" + login + "&dst=" + dst);
    </script>
    </body></html>

MOBII customers register/sign in, choose a package and request M-Pesa STK Push. After Daraja confirms payment, MOBII creates a HotSpot user. The customer presses Connect to Wi-Fi to submit the generated credentials to the router captive login URL. Test on a spare SSID first. Configure the HotSpot login method to support the selected login form; prefer HTTPS HotSpot login with a trusted certificate. Do not send passwords over an untrusted network.

## Customer flow

- Phone/password: first-time registration requires an existing Billing customer record with matching account number and phone.
- Voucher: an administrator creates a one-use voucher linked to a customer, active package, router and expiry. Voucher sign-in provisions that HotSpot subscription.
- M-Pesa: a signed-in customer selects a package and router and requests STK Push. An accepted STK request is not proof of payment. Activation waits for callback checks and STK Query confirmation.
- After activation, the customer sees subscription expiry and the latest usage snapshot.

## Usage and expiry operations

- In Billing → Routers, use the router usage-sync control to record current HotSpot user counters. Customers see the latest sample in the Internet portal.
- Run the expiry operation regularly. It removes the active HotSpot session and subscriber account. The portal also checks expiry when a customer opens subscription status.
- For unattended expiry and usage collection, schedule authenticated calls to:
  - POST /api/internet/admin/expire?tenant_id=WORKSPACE_ID
  - POST /api/internet/admin/sync-usage?tenant_id=WORKSPACE_ID with JSON body {"router_id": ROUTER_ID}
  These require an administrator JWT with network/ISP-admin permissions. Store it in a protected scheduler secret, never in browser code or a public URL.

## Known limitations and production acceptance tests

- Render must actually have network reachability to the router HTTPS endpoint. A private LAN IP such as 192.168.x.x is unreachable unless the VPN path exists.
- This adapter manages local HotSpot users; it is not a RADIUS/PPPoE implementation.
- Usage is a periodic snapshot of RouterOS counters, not live per-second metering.
- Automatic expiry requires the expiry endpoint to be scheduled regularly; a web process alone is not a reliable scheduler.
- Daraja production mode remains blocked. Live collection requires merchant onboarding, approved callback handling, and settlement arrangements through an eligible account holder.
- Test payment success, cancellation, wrong amount, duplicate callback, router outage, expiry, voucher reuse and usage increments. A verified payment with router failure remains paid_pending_activation and must never be reported as connected.
