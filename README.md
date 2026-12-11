# JMY Remote Access System (JMY-RAS)

Cross-platform, consent-based remote administration and digital forensics platform under active development.

## Current status

**Backend/dashboard v0.9.0 + Linux host agent v0.1.0.** The project includes an installable offline-first dashboard, authenticated device pairing, owner authentication and device revocation, audit review, owner-only forensic evidence intake with SHA-256 verification and custody records, and authenticated read-only Linux host inventory through a backend proxy.

The Linux agent currently supports health and host-inventory reads only. Screen capture, keyboard/mouse control, remote terminal, and file transfer are not implemented.

## Linux host agent and private connectivity

See:
- [Host agent guide](host_agent/README.md)
- [Cloud/private-network deployment guide](docs/PRIVATE_HOST_CONNECTIVITY.md)
- [Online/offline remote access roadmap](docs/ONLINE_OFFLINE_REMOTE_ACCESS_PLAN.md)

The agent defaults to loopback and may bind remotely only to an IPv4 address assigned to `tailscale0`. The cloud backend must join the same private Tailscale tailnet to reach a home Kali agent. The Render Blueprint includes an experimental Docker/userspace Tailscale outbound path; it is disabled until its secrets are configured. Never use `0.0.0.0`, public port forwarding, or expose the agent to the public internet.

## Goals

- Local offline access on a shared LAN using a dedicated local connection mode.
- Offline-first local notes with authenticated, idempotent synchronization.
- Secure remote access over a private encrypted network.
- Linux and Windows host agents.
- Remote screen, keyboard/mouse, terminal, and file transfer with explicit user consent.
- Forensic collection with audit trails and SHA-256 integrity verification.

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

The existing LAN setup is a development-only HTTP prototype. Use it only on a trusted network you control; HTTP does not encrypt bearer tokens. Do not use public Wi-Fi, port forwarding, or expose the server to the internet. Production LAN access requires TLS, explicit owner approval, and network access controls.

1. Connect the Linux host and phone to the same trusted Wi-Fi network or phone hotspot.
2. Start the development API on the LAN interface only for this isolated test:
   ```bash
   uvicorn backend.main:app --host 0.0.0.0 --port 8000
   ```
3. On the Linux host, open http://127.0.0.1:8000/docs and call `POST /api/pairing/code`. Pairing-code creation is restricted to loopback clients.
4. Call `GET /api/network/lan-info` to obtain the host LAN IPv4 address.
5. On the phone, open `http://HOST_LAN_IP:8000/docs` and call `POST /api/pairing/claim` with the six-digit code, device name, and platform.
6. Keep the returned access token private.

## Offline-first behavior

- The dashboard application shell can be cached for reopening after it has loaded successfully once.
- Operator notes are stored in the current browser's local storage while offline.
- When the API becomes reachable and a valid paired bearer token is present, queued notes synchronize to `POST /api/sync/events`.
- The server deduplicates events by UUID so retries do not create duplicate notes.
- Clearing browser site data can erase notes that have not synchronized. Do not use the local queue as the only copy of critical forensic evidence.
- Offline PWA access does not mean live remote access works without a network path. A powered-off or disconnected computer cannot provide live screen, terminal, or file access.

## Security defaults

- The backend quick-start command binds to loopback.
- Pairing codes are generated locally, expire after five minutes, and can be used once.
- Pairing claims are rate-limited.
- Access tokens are stored as hashes in SQLite; raw tokens are returned only during pairing.
- A paired device can view only its own device record and audit events. A separately authenticated owner can view all devices and revoke devices.
- The host-agent proxy allows only fixed read-only endpoints and stores its separate agent token server-side.
- Never commit a real `.env`, owner password hash, device token, VPN auth key, or host-agent token.
- Install agents only on devices you own or are authorized to administer.

## Testing

Run the automated test suite with:

```bash
pytest -v
```

GitHub Actions also checks the supported Python versions and dashboard JavaScript syntax.
