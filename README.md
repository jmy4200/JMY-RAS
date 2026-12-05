# JMY Remote Access System (JMY-RAS)

Cross-platform, consent-based remote administration and digital forensics toolkit. Early development scaffold.

## Current status
**Dashboard/backend v0.8.2 + Linux host agent v0.1.0.** The project includes an offline-first dashboard, LAN pairing, authenticated read-only Linux host monitoring, optional owner authentication, owner device administration, audit review, and an initial owner-only forensic evidence intake API with SHA-256 verification and custody records. Screen capture, keyboard/mouse control, terminal access, and file transfer are not implemented.

## Linux host agent (v0.1.0)

See [host_agent/README.md](host_agent/README.md) for installation and private Tailscale/WireGuard network setup. The agent defaults to loopback, requires a private bearer token, and exposes read-only health/inventory endpoints. Bind it only to the host's VPN IP for remote access; never use `0.0.0.0` or public port forwarding.

## Goals
- Offline access on a shared LAN
- Offline-first local notes with authenticated, idempotent synchronization
- Secure remote access over private networking (e.g. WireGuard)
- Windows and Linux host support, with additional OS adapters later
- Remote screen, keyboard/mouse, terminal, and file transfer with explicit user consent
- Forensic collection with audit trails and SHA-256 integrity verification

## Quick start (Kali Linux / Linux)
```bash
git clone https://github.com/jmy4200/JMY-RAS.git
cd JMY-RAS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 and API docs at http://127.0.0.1:8000/docs.

## Development: connect a phone on the same private LAN

1. Connect the Linux host and phone to the same trusted Wi-Fi network or phone hotspot. Internet access is not required.
2. On the Linux host, start the API on the LAN interface:
   ```bash
   uvicorn backend.main:app --host 0.0.0.0 --port 8000
   ```
3. On the Linux host itself, open http://127.0.0.1:8000/docs and call **POST /api/pairing/code**. Pairing-code creation is restricted to loopback clients.
4. Open **GET /api/network/lan-info** to see the host's LAN IPv4 address.
5. On the phone, open `http://HOST_LAN_IP:8000/docs`, then call **POST /api/pairing/claim** with the six-digit code, a device name, and platform.
6. Keep the returned access token private. It is a credential; do not post it in chats, screenshots, or issue reports.

Example claim body:
```json
{
  "code": "123456",
  "device_name": "My Android Phone",
  "platform": "Android"
}
```

This is a development-only HTTP prototype. Use only on a trusted private network that you control. HTTP does not encrypt traffic, so the access token can be exposed to other devices able to observe the network. Do not use public Wi-Fi, port forwarding, or expose this server to the internet. Production LAN pairing must use TLS, explicit owner approval, stronger owner authentication, and network access controls. The current prototype applies a per-source rate limit of 10 pairing claims per five-minute window, but that control is not a substitute for TLS or owner approval.

## Safety defaults
- Backend binds to loopback by default in the quick-start command.
- Pairing codes can only be generated locally on the host computer.
- Pairing codes expire after five minutes and can be used once.
- Pairing claims are limited to 10 attempts per source address in each five-minute window.
- Access tokens are stored as hashes in SQLite; the raw token is returned only during pairing.
- Each paired device can view only its own device record and audit events. A separately authenticated owner can view all devices and system audit events, and revoke devices.
- Do not expose the development HTTP server directly to the public internet.
- Only install agents on devices you own or are authorized to administer.
- Forensics features should preserve evidence integrity and record operator actions.

## Offline-first behavior (v0.5.0)
- The dashboard application shell is cached by its service worker for offline reopening after it has first loaded successfully.
- Operator notes are stored in the current browser's local storage while offline.
- When the host API becomes reachable and the browser has a valid paired bearer token, queued notes are sent to `POST /api/sync/events`.
- The server deduplicates events by UUID so retrying a sync does not create duplicate notes.
- Local notes remain in that browser until the server confirms the sync. Clearing browser site data can erase notes that have not synced; do not use this queue as the only copy of critical forensic evidence.
- Offline mode does not mean remote control works without a communication path. For access between sites 100 km apart, use an independently available private network link (for example a properly secured site-to-site VPN over available connectivity, or a private radio/fiber WAN).

## Owner authentication and device administration

Owner administration is optional and disabled until `JMY_OWNER_PASSWORD_HASH` is configured. Generate a salted PBKDF2-SHA256 password hash (600,000 iterations by default) with:

```bash
python -m backend.owner_password
```

The utility prompts for a password of at least 14 characters and prints a hash. Put that hash in your private `.env` file as `JMY_OWNER_PASSWORD_HASH=...` or add it to your deployment's secret environment variables. Do not commit the real `.env` file or publish the hash. Restart the API after configuring it.

Owner API:
- `POST /api/owner/login` — exchange the configured owner password for an eight-hour session token.
- `GET /api/owner/me` — inspect the current owner session.
- `GET /api/owner/devices` — list active and revoked devices.
- `POST /api/owner/devices/{device_id}/revoke` — revoke a device credential.
- `GET /api/owner/audit/recent` — review recent system-wide audit events.
- `POST /api/owner/logout` — revoke the current owner session.
- `POST /api/owner/pairing/code` — generate a one-time pairing code from a hosted dashboard after owner authentication. The existing `POST /api/pairing/code` remains restricted to loopback clients.

Owner login is limited to five failed attempts per source address in a 15-minute window. Owner session tokens are stored as hashes, expire after eight hours, and are returned with no-store cache headers. Successful owner logins, logouts, device inventory access, audit review, and device revocations are recorded in the system audit trail. Device tokens cannot access owner endpoints. Keep the owner password and session token private, and use HTTPS before operating over any network you do not fully trust.

The dashboard includes an Owner administration panel for sign-in, device inventory, revocation, recent audit review, and owner-authorized device pairing from a hosted dashboard. The panel also exposes read-only system metadata acquisition into the evidence inventory. The same protected endpoints are documented at `/docs`.


## Forensic evidence collection (initial API)

The initial evidence module accepts owner-authorized evidence uploads, calculates a SHA-256 digest while streaming the upload, records file size and collection time, and stores the file under a server-generated identifier. The dashboard Owner administration panel provides upload, inventory, verification, download, and custody-note controls. Evidence files are stored outside the web dashboard in `JMY_EVIDENCE_DIR` (default: `./evidence_store`). The directory is restricted to owner access (mode 0700) and stored files are created with mode 0600. The default evidence directory is ignored by Git.

Uploads are raw request bodies, not multipart forms. The owner bearer token is required:

```bash
curl -X POST http://127.0.0.1:8000/api/owner/evidence \
  -H "Authorization: Bearer OWNER_TOKEN" \
  -H "X-Evidence-Filename: capture.pcap" \
  -H "Content-Type: application/octet-stream" \
  --data-binary @capture.pcap
```

The maximum upload size is 25 MiB. The API rejects empty files and filenames containing path components. It never uses a supplied filename as a filesystem path.

Owner evidence endpoints:
- `POST /api/owner/evidence` — upload raw evidence bytes and create the initial collection record.
- `GET /api/owner/evidence` — list evidence metadata.
- `GET /api/owner/evidence/{evidence_id}` — retrieve the evidence manifest metadata and custody history.
- `POST /api/owner/evidence/{evidence_id}/verify` — recompute SHA-256 and compare the digest and size with the collection record.
- `POST /api/owner/evidence/{evidence_id}/verify-custody` — validate the SHA-256 hash chain linking custody events.
- `GET /api/owner/evidence/{evidence_id}/download` — download the original evidence; the action is added to custody history.
- `POST /api/owner/evidence/{evidence_id}/custody-note` — append an operator custody note.

Collection, verification, download, and custody-note actions are recorded in the evidence custody table and system audit log. Custody events are linked using SHA-256 previous-event and current-event hashes; the owner can verify the chain and detect altered or removed/inserted events. This is tamper-evident, not tamper-proof: an administrator able to rewrite the database and recompute the entire chain could still alter local records. It is not an independently signed evidence ledger. Protect the database and evidence directory with separate backups and filesystem access controls. Use HTTPS for any upload or download over a network. This is an initial evidence intake workflow, not a substitute for validated forensic acquisition, write-blocking, or an organization's formal evidence-handling procedure.

## Forensic system metadata acquisition (v0.8.0)

An owner-only, read-only acquisition endpoint collects a fixed allowlist of metadata from the machine running the API and stores the resulting JSON as a normal evidence item:

```bash
curl -X POST http://127.0.0.1:8000/api/owner/acquisition/system \
  -H "Authorization: Bearer OWNER_TOKEN"
```

The response includes the evidence ID, acquisition timestamp, byte size, SHA-256 digest, and included/excluded scope. Retrieve the manifest with `GET /api/owner/evidence/{evidence_id}`, verify its bytes with `POST /api/owner/evidence/{evidence_id}/verify`, and validate its custody chain with `POST /api/owner/evidence/{evidence_id}/verify-custody`.

The collector records hostname, OS identity/release, architecture, processor description, Python version, logical CPU count, and total memory. It does not read user files, environment variables, credentials, process command lines, browser data, or network traffic. Acquisition runs on the API server host, not on a paired remote device. The output is metadata collection, not a forensic disk image or a validated forensic acquisition. SHA-256 detects content changes relative to the stored manifest; it does not independently prove the host metadata was truthful. Keep the owner token private and use HTTPS on any network.

## Roadmap
1. Offline-first dashboard, queued notes, and authenticated synchronization
2. Owner dashboard, device administration, and audit management
3. Encrypted transport and private networking (e.g. WireGuard)
4. Consent-based screen sharing and visible input-control approval
5. Secure file transfer and explicitly approved terminal sessions
6. Forensic collection, manifests, and SHA-256 integrity verification
7. Windows/Linux packaging; mobile clients

## License
MIT (see LICENSE).


## Web Dashboard (v0.6.0)

Start the API on your host computer:

```bash
source .venv/bin/activate
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open the dashboard on the same computer: **http://127.0.0.1:8000/dashboard/**

The dashboard displays host health, operating system, CPU and memory usage; generates local one-time pairing codes; and can show the authenticated device's own record when supplied its paired bearer token. It does not expose other devices' inventory or audit activity. After pairing, the token is retained in the current browser tab session so a page refresh does not immediately lose it. Closing the tab clears that session; never share the token in screenshots or chat. It is a development interface. The prototype uses HTTP and does not implement remote screen viewing or input control. On Android, the current HTTP LAN URL is not a secure context for service-worker offline installation; HTTPS setup is a required next step for reliable offline reopening. Do not expose it to the public internet.


## Render preview deployment

The repository includes a Render Blueprint for a lightweight preview deployment. It configures the FastAPI service to bind to Render's assigned `$PORT` and uses `/api/health` as the deployment health check.

Preview URL: https://jmy-ras-preview.onrender.com/dashboard/

### Preview limitations

- The preview is a public development demonstration, not a production remote-administration service.
- Owner administration remains disabled until a private `JMY_OWNER_PASSWORD_HASH` secret is configured in the Render service environment. Generate it locally with `python -m backend.owner_password`; never commit the hash.
- Render's Free web-service filesystem is ephemeral. SQLite records and uploaded evidence may be lost when the service restarts, redeploys, or is suspended. Do not upload real forensic evidence or rely on the preview for records that must be preserved.
- Do not expose pairing or host-agent credentials to untrusted users. Remote control is not implemented.
- Production operation requires persistent database and evidence storage, hardened authentication, access restrictions, backups, and a reviewed deployment configuration.

The preview health endpoint is `/api/health`; interactive API documentation is available at `/docs`.


## Dashboard v0.9.0

The dashboard now uses separate feature views (Overview, Devices, Pairing, Host Agent, Owner Console, Forensic Evidence, Offline Notes, and Security & Audit) and supports installation as a Progressive Web App (PWA) from a compatible HTTPS browser. On Android, open the dashboard and use the browser's Install app or Add to Home screen option. On iOS, use Share → Add to Home Screen. This is a web app, not a native APK.
