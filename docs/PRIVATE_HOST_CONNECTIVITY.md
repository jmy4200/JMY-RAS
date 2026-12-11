# Private host connectivity: Kali + cloud backend

## Scope and current behavior

The Linux host agent is currently read-only (v0.1.0). It reports health and host inventory only. It does not capture the screen, control keyboard/mouse, execute commands, or transfer files.

The FastAPI backend proxies two fixed agent endpoints:
- `GET /api/host-agent/health`
- `GET /api/host-agent/host`

Both require a paired-device bearer token. The backend reads the separate host-agent bearer token from a local file and accepts only a literal IPv4 address in the Tailscale range (`100.64.0.0/10`). The agent itself binds only to loopback or an IPv4 address actually assigned to `tailscale0`.

## Intended online topology

1. Kali home computer runs the JMY-RAS Linux host agent.
2. Kali and the cloud VM join the same private Tailscale tailnet.
3. The FastAPI backend runs on that cloud VM and reaches Kali's Tailscale IP on TCP 8765.
4. The phone/laptop uses the hosted HTTPS dashboard and authenticates to the FastAPI backend.

The cloud backend must be on the tailnet. A public Render web service does not automatically have a route to a private Tailscale IP. Until a reviewed private-network route exists, keep the current Render deployment as a preview/fallback and do not expect its backend proxy to reach the home agent.

The current dashboard uses same-origin relative API paths. Serving the dashboard from Render while sending its API requests to a separate Oracle origin is not configured yet. Initially deploy the dashboard and API together on one host (Oracle VM when available); split Render frontend from Oracle API only after adding and testing an explicit API base URL, CORS policy, and HTTPS configuration.

## Step A — Join Kali to the tailnet

Install Tailscale on Kali using the official Linux instructions: https://tailscale.com/kb/installation

After installation:
```bash
sudo tailscale up
tailscale status
tailscale ip -4
``

Sign in to the tailnet using an account you control and enable MFA. Do not share an auth key or login link. Record the Kali Tailscale IPv4 address locally; it should be in the `100.64.0.0/10` range.

## Step B — Start the read-only agent on Kali

From the JMY-RAS repository:
```bash
sudo apt update
sudo apt install -y python3-psutil
python3 host_agent/agent.py --bind "$(tailscale ip -4)" --port 8765
``

The first run creates `~/.config/jmy-ras/agent.token` with mode `0600`. Keep the token secret. Do not paste it into GitHub, screenshots, chat, or a shell command that may be saved in history.

In another Kali terminal, verify the listener and local health:
```bash
ss -lnt | grep ':8765'
TOKEN="$(cat ~/.config/jmy-ras/agent.token)"
curl -i http://127.0.0.1:8765/health -H "Authorization: Bearer $TOKEN"
``

For the remote path, the backend host must be able to reach Kali's Tailscale IP on TCP 8765. Do not create router port forwards and do not bind the agent to `0.0.0.0`.

## Step C — Join the cloud VM to the same tailnet

When an eligible Oracle Always Free VM is actually provisioned:
1. Install Tailscale on Ubuntu using the official Linux instructions.
2. Join the same tailnet as Kali; use an interactive login or a narrowly scoped, tagged, short-lived/pre-approved auth key stored only in the VM's secret environment.
3. Confirm `tailscale status` lists both the cloud VM and Kali.
4. From the VM, test reachability to Kali's Tailscale address on TCP 8765.

Do not create Oracle resources outside Always Free eligibility and do not upgrade the tenancy to paid. If the required free VM shape is unavailable, stop and retain the existing Render deployment.

## Step D — Configure the backend's agent connection

The backend process must run on the cloud VM that has Tailscale connectivity. Set these environment variables on that VM's private environment (not in Git):
- `JMY_HOST_AGENT_URL=http://KALI_TAILSCALE_IP:8765`
- `JMY_HOST_AGENT_TOKEN_FILE=/secure/path/jmy-ras/agent.token`

Provision the exact token generated on Kali to the cloud VM using an authenticated encrypted administrative channel (for example, SSH/SCP). Store it in a file owned by the backend service user with mode `0600`; parent directories should be restricted to that user (`0700`). Never commit the token file.

The agent currently accepts HTTP at its private Tailscale interface; the HTTP traffic is protected by the WireGuard tunnel while it remains inside the tailnet. Do not route this endpoint over the public internet.

Restart the backend after configuring the variables. Test the two authenticated backend proxy endpoints using a paired device session. Expected behavior:
- HTTP 200 and agent data when the agent and private route are healthy.
- HTTP 503 when the agent is unreachable or its token is rejected.
- HTTP 401 when the dashboard request has no valid paired-device token.

## Step E — Verify private-network access controls

In the Tailscale admin console:
- Enable MFA for the identity provider.
- Use device approval and remove devices that are no longer trusted.
- Apply least-privilege ACLs/grants so only the cloud backend can reach Kali TCP 8765 and only the owner's approved client can reach the dashboard.
- Do not advertise broad subnet routes unless there is a specific reviewed need.
- Keep the agent bound to its Tailscale IP only.

## Offline LAN mode is a separate path

When the home internet is down but the phone and Kali are on the same local Wi-Fi/LAN, the cloud backend cannot reach the home network. A future local mode must let the phone connect directly to a local JMY-RAS service on Kali over a trusted LAN, with authenticated encrypted transport and a local API origin. The current dashboard/API prototype uses same-origin routes and development HTTP; do not expose it on an untrusted LAN or public Wi-Fi.

Offline PWA cache and queued notes do not provide live access to a computer that is powered off, disconnected, or on an unreachable network.

## Troubleshooting checklist

Run on both Kali and the cloud VM:
```bash
tailscale status
tailscale ip -4
``

On Kali:
```bash
ss -lnt | grep ':8765'
``

On the cloud VM, test TCP reachability (replace the address):
```bash
nc -vz KALI_TAILSCALE_IP 8765
``

If connectivity fails, check tailnet membership, device approval, ACL/grant rules, whether the Kali host is awake, whether the agent is running, and whether it is bound to the current Tailscale IP. Never solve the problem by exposing port 8765 publicly.

## Security and acceptance criteria

- Agent is read-only until separate reviewed capabilities are implemented.
- Agent listener is never bound to a wildcard or public interface.
- Backend-to-agent traffic stays inside the private encrypted tailnet.
- Owner/device bearer tokens and the agent token are never exposed to frontend JavaScript or Git.
- Cloud backend uses HTTPS; local LAN production mode must also use TLS or an equivalently reviewed encrypted transport.
- Only authorized paired devices can call the backend proxy endpoints.
- Device revocation and owner audit controls remain enabled.
- Remote screen, keyboard/mouse, terminal, and file-transfer capabilities remain marked unavailable until implemented, tested, and explicitly consent-gated.


## Optional Render Free outbound Tailscale mode (experimental)

The Render Blueprint uses a Docker runtime to start Tailscale in **userspace
networking** mode. This is an outbound-only path: the Render backend uses a
loopback HTTP proxy to reach the Kali host's private Tailscale IPv4 address.
It does not make the Render service a general-purpose subnet router, and it
does not expose the Kali agent to the public internet.

Render Free web services can initiate private-network requests but cannot
receive private-network requests. Tailscale userspace mode is suitable for
container environments without `/dev/net/tun`; the application must explicitly
use its local HTTP/SOCKS proxy. JMY-RAS configures an HTTP proxy only for the
fixed host-agent client requests.

### 1. Prepare the Kali host

- Install and connect Tailscale.
- Run the read-only host agent bound to its assigned Tailscale IPv4 address,
  preferably using the systemd service described in [the host-agent guide](../host_agent/README.md).
- Record the current Tailscale IPv4 address.
- Keep TCP 8765 reachable only through Tailscale. Do not create router
  port-forwarding rules.

### 2. Create a restricted Tailscale auth key

In the Tailscale admin console, create an **ephemeral**, pre-approved auth key
tagged for the backend, for example `tag:jmy-ras-backend`. The tailnet policy
must allow the identity creating the key to own that tag and must grant only
the backend tag access to the Kali host agent's TCP port 8765. Do not use an
unrestricted reusable key or an exit-node/subnet-router configuration.

The Render service has ephemeral local state. On restart it rejoins using the
auth key; use an ephemeral key so abandoned backend nodes do not accumulate.
Treat the key as a secret and rotate it if exposed.

### 3. Configure Render environment secrets

After deploying the Blueprint, set these values in the Render service
environment. Do not commit them to Git:

- `TS_AUTHKEY`: the ephemeral, tagged Tailscale auth key.
- `JMY_HOST_AGENT_URL`: `http://KALI_TAILSCALE_IPV4:8765`.
- `JMY_HOST_AGENT_TOKEN`: the bearer token generated by the Kali agent.

The startup script writes the agent token to a mode-0600 file inside the
container, removes the token variable from the backend process environment,
starts Tailscale's userspace HTTP proxy on loopback port 1055, and launches
FastAPI. The Python client accepts only a loopback HTTP proxy and only applies
it to the two fixed read-only host-agent endpoints. It does not inherit ambient
`HTTP_PROXY` settings, and redirects are rejected to prevent bearer-token
forwarding.

Set a strong owner password hash separately as `JMY_OWNER_PASSWORD_HASH`
before enabling owner administration. Keep the Render dashboard/API on HTTPS.

### 4. Verify the private path

1. Confirm the Render deploy reaches a healthy state at `/api/health`.
2. Confirm the Render Tailscale node appears in the intended tailnet with the
   backend tag.
3. Confirm the tailnet policy allows only that backend node to reach Kali TCP
   8765.
4. Pair an authorized device and call the authenticated
   `GET /api/host-agent/health` and `GET /api/host-agent/host` endpoints.
5. Expect HTTP 200 with agent data when the private path is healthy, HTTP 503
   when the agent/proxy is unavailable, and HTTP 401 without a valid paired
   device token.

### Limitations and rollback

This integration is experimental until tested against the actual Render
service and tailnet. A successful GitHub Actions run validates application
logic, not live Tailscale connectivity. Render Free instances can sleep or
restart; the host computer must remain powered on and connected. The Render
filesystem is ephemeral, so SQLite records and forensic evidence are not
durable there. Do not use this preview for real forensic evidence or as the
only copy of important records.

To disable the integration, remove the three secret variables
(`TS_AUTHKEY`, `JMY_HOST_AGENT_URL`, and `JMY_HOST_AGENT_TOKEN`) from Render
and redeploy. The public preview health/dashboard can continue to run, but
host-agent proxy requests will return HTTP 503 until the private path is
configured again.
