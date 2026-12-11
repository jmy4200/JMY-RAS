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
