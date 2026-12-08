# MikroTik setup for MOBII Billing

This guide covers registering a MikroTik RouterOS device in MOBII Billing and storing its API credentials safely.

## Current integration status

The Billing page already supports a MikroTik router record, encrypted credential storage, and a dry-run router job queue. Live RouterOS commands are not implemented or enabled in this release. Saving a router or queuing a job does not provision, suspend, restore, or disconnect a subscriber.

Do not connect a production router expecting automatic subscriber changes until a reviewed RouterOS adapter, secure network path, and end-to-end tests have been deployed.

## 1. Prepare the router

1. Confirm you administer the MikroTik router and have a backup of its current configuration.
2. Use a dedicated management network or VPN between the router and the MOBII network connector.
3. Do not expose RouterOS management/API ports directly to the public internet.
4. Prefer the RouterOS API over TLS (commonly TCP 8729) rather than the unencrypted API port (8728).
5. Restrict the router firewall to the exact trusted management/VPN source address. Never use an unrestricted source such as 0.0.0.0/0.

A hosted Render service normally cannot reach a private LAN address such as 192.168.x.x. Use a properly secured site-to-site VPN or a future outbound local MOBII connector; do not solve this by opening the router API to the whole internet.

## 2. Create a restricted RouterOS API account

In Winbox or the RouterOS terminal, create a dedicated account for MOBII rather than using the router's full administrator account. Assign only the policies required by the eventual adapter and only after its command set has been reviewed. Do not grant broad write, policy, password, or sensitive permissions unnecessarily.

Enable the TLS API service only if your RouterOS version and certificate setup support it. Keep the service restricted to the management network and trusted source address. Exact firewall and certificate commands depend on the router model, RouterOS version, and network layout; test them during a maintenance window so you do not lock yourself out.

## 3. Generate the encryption key

MOBII encrypts the router API password before storing it in the database. Generate a Fernet key on your own trusted computer. Do not paste the key or router password into chat, GitHub, source files, or screenshots.

```powershell
py -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copy the output directly into the Render environment variable named:

```text
MOBI_ROUTER_ENCRYPTION_KEY
```

Set it as a secret/private environment variable for the MOBII web service in Render, save the change, and redeploy. Keep a secure backup of this key. If it is lost, previously stored router passwords cannot be decrypted; rotating it requires a planned credential re-entry/migration.

## 4. Register the router in MOBII

1. Open https://mobii.onrender.com/billing and sign in.
2. Select your MOBII workspace.
3. Open Routers.
4. Register the router with a clear name, its management/VPN hostname or address, API port, and MikroTik platform.
5. Select the router in the credentials form and enter the dedicated API username and password.
6. Choose Save encrypted credentials. The password is not shown again after saving.

Use the VPN-reachable address, not a private LAN address that Render cannot route to. The current screen defaults to port 8728; use the TLS API port only when the deployed connector explicitly supports TLS. Credential storage by itself does not test connectivity.

## 5. Test the current dry-run queue

Open Router job queue, select the router and (optionally) a customer, then queue a dry-run job. Confirm it appears with mode dry_run and status awaiting_adapter.

This is only a validation/queue test. It does not contact the router or change subscriber access.

## 6. Render deployment checklist

- [ ] MOBI_ROUTER_ENCRYPTION_KEY is configured as a private Render secret.
- [ ] MOBII has redeployed successfully after saving the secret.
- [ ] A MOBII workspace exists and your account has the network or workspace-admin role.
- [ ] Router is reachable only over the secured management/VPN path.
- [ ] Dedicated restricted RouterOS API account is created.
- [ ] Router record and encrypted credentials are saved.
- [ ] Dry-run job appears as awaiting_adapter.
- [ ] No live subscriber command is enabled until the adapter is implemented, reviewed, and tested.

## Troubleshooting

- 503 encryption is not configured: set MOBI_ROUTER_ENCRYPTION_KEY in Render and redeploy.
- 503 encryption key is invalid: generate a valid Fernet key and plan credential re-entry; do not overwrite a key if existing encrypted credentials must remain readable.
- Router not found: verify the selected MOBII workspace and that the router belongs to it.
- Cannot reach router: check VPN routing, firewall source restrictions, RouterOS service status, TLS/certificate configuration, and port. Do not open the API to all internet addresses.
- Job stays awaiting_adapter: expected in this release; live RouterOS execution is not implemented.