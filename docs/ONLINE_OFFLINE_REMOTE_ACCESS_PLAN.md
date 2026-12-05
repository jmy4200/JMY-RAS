# JMY-RAS Online and Offline Remote Access Plan

## Objective

Provide the owner with secure, consent-based access to their own enrolled computers from a phone or laptop. The system must work on a trusted local network without internet where possible, and remotely over an encrypted private network when internet connectivity is available.

This document describes the target architecture. It does not claim that remote desktop, input control, terminal execution, or file transfer are implemented today.

## Current implementation (main, v0.9.0)

- Installable dashboard/PWA with an offline application shell.
- Local browser notes and queued, idempotent note synchronization.
- Owner authentication, paired-device credentials, device revocation, and audit events.
- Owner-only forensic evidence intake with SHA-256 verification and custody records.
- Linux host agent v0.1.0 with authenticated, read-only host inventory.
- Backend proxy endpoints for the host agent.
- No remote screen capture, keyboard/mouse control, terminal execution, or file transfer.

## Connectivity modes

### 1. Local offline mode (same LAN)

Goal: a phone/laptop and the home computer can communicate over the same trusted Wi-Fi, Ethernet LAN, or phone hotspot even when the internet connection is unavailable.

Requirements:
- A local JMY-RAS service must be running on the home computer or another reachable device on that LAN.
- The client must use the local service address, not a cloud-only URL.
- Pairing and all authenticated API traffic must use an encrypted local transport before credentials or sensitive data are sent. A plain HTTP prototype is for isolated development only.
- The PWA may reopen its cached interface and preserve local notes offline; live host access still requires the target computer and local network to be reachable.

### 2. Remote online mode (away from home)

Goal: reach the home computer from a different network.

Requirements:
- The home computer is powered on, awake, connected to the internet, and running its host agent.
- The home computer and authorized remote client join the same private WireGuard-based network (for example, Tailscale).
- The backend-to-agent path must also be a member of, or securely connected to, that private network. A public Render service cannot simply reach a private Tailscale address unless a secure network path is deliberately provisioned.
- Do not expose the host agent through public port forwarding or bind it to 0.0.0.0.
- Use short-lived sessions, strong owner authentication, device revocation, least privilege, and audit logging.

### 3. Powered-off / disconnected computer

A powered-off computer cannot provide live screen, terminal, or file access. Wake-on-LAN may be added as a separate optional capability only when the hardware/BIOS, network adapter, router, and network path support it. A small always-on relay or router may be required to send the wake packet from outside the home. Wake-on-LAN wakes a device; it does not provide remote access while the device remains off.

## Target deployment layout

- Render: keep the existing preview during development; optionally serve only the static dashboard/PWA after the frontend and API are cleanly separated.
- Oracle Always Free (only if the account and eligible capacity are available): host the primary API and persistent database/evidence storage. Do not create paid resources or upgrade the account.
- Home Kali/Linux computer: run the visible JMY-RAS host agent, joined to the private VPN.
- Phone/laptop: install the PWA and join the same private VPN for remote sessions.
- GitHub: source control, CI tests, reviewed pull requests, and release history.

The Oracle backend must be able to reach the home host agent over the private network. Agent credentials must be provisioned to the backend through a secure secret channel and must never be committed to Git. The Render frontend must call the selected API origin over HTTPS and must not store long-lived owner or agent secrets in static JavaScript.

## Implementation phases

1. **Foundation and deployment correctness**
   - Reconcile release/version documentation.
   - Separate frontend API-origin configuration from the backend.
   - Define persistent database and evidence-storage requirements.
   - Add deployment health, backup, restore, and migration tests.
2. **Secure private connectivity**
   - Document and test Tailscale/WireGuard enrollment for the host and authorized client.
   - Establish the backend-to-agent private route.
   - Add connection status and actionable diagnostics.
3. **Reliable local offline mode**
   - Provide a local API endpoint and local dashboard configuration.
   - Support encrypted local transport and secure pairing.
   - Test offline PWA startup, queued notes, reconnection, and idempotent synchronization.
4. **Consent-based remote screen session**
   - Add explicit owner-side session approval and visible session indicator.
   - Require authenticated, time-limited session grants.
   - Provide immediate local stop/revoke controls and audit events.
5. **Approved input control**
   - Add keyboard/mouse control only within an approved active session.
   - Keep least privilege and visible local consent; never add hidden control.
6. **Secure file transfer**
   - Add explicit source/destination selection, size limits, integrity hashes, and audit records.
   - Prevent path traversal and unsafe overwrite behavior.
7. **Terminal administration**
   - Add only owner-approved, time-limited terminal sessions with command/session auditing.
   - No hidden shell, persistence, or arbitrary unauthenticated command endpoint.
8. **Windows support and Wake-on-LAN**
   - Build and test a separate Windows agent.
   - Evaluate Wake-on-LAN support as an optional feature with clear hardware/network prerequisites.
9. **Release readiness**
   - Run automated tests, security review, LAN tests without internet, remote tests over VPN, backup/restore tests, and documented recovery procedures.

## Security acceptance criteria

- No public inbound port is required on the home router.
- No host agent listener is exposed on 0.0.0.0 or a public interface.
- All remote access traverses an encrypted private network or an equivalently reviewed secure transport.
- Pairing and owner authentication are rate-limited; credentials are stored hashed where appropriate.
- Agent secrets and owner password hashes are kept outside Git and outside frontend code.
- Screen/input/terminal/file operations require explicit authorization and are auditable.
- The owner can revoke a paired device and terminate an active session.
- Offline mode never implies access to a powered-off computer or a computer on an unreachable network.

## Current limitation

The present Linux host agent is read-only. JMY-RAS v0.9.0 is not yet a complete remote desktop or remote administration system. Each capability above must be implemented and tested before it is advertised as available.
