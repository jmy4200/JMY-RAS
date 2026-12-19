# JMY-RAS Linux Host Agent

First Linux agent release: **0.1.0 (read-only host inventory)**.

## What it does
- Exposes authenticated health and host-inventory endpoints.
- Creates a random bearer token in `~/.config/jmy-ras/agent.token` with file mode `0600`.
- Uses constant-time token comparison and never logs the Authorization header.
- Binds to loopback by default. For remote use, it binds only to the host's assigned Tailscale IPv4 address.
- Can run in the foreground or as a systemd service.

## What it does not do yet
No screen capture, remote desktop, keyboard/mouse injection, shell execution, or file transfer. The systemd unit only starts the existing read-only agent; it does not add remote-control capabilities.

## Install dependencies on Kali

From the repository root:

```bash
sudo apt update
sudo apt install -y python3-psutil tailscale
```

Make sure Tailscale is connected to the intended private tailnet:

```bash
tailscale status
tailscale ip -4
```

## Run manually

Local-only mode (default):

```bash
python3 host_agent/agent.py
```

Private Tailscale mode (automatically discovers and validates the current Tailscale IPv4 address):

```bash
python3 host_agent/agent.py --bind tailscale
```

The first run creates the token file. Keep it private and do not paste it into chats or screenshots.

## Run as a systemd service

The repository includes a systemd template unit at `deploy/systemd/jmy-ras-host-agent@.service`. It waits for `tailscaled.service`, runs as the specified non-root user, automatically discovers the current Tailscale IPv4 address, and restarts if the agent exits.

The unit expects the repository at `/home/USERNAME/JMY-RAS`. Replace `USERNAME` below with the Linux account that owns the repository:

```bash
sudo install -m 0644 deploy/systemd/jmy-ras-host-agent@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now jmy-ras-host-agent@USERNAME.service
sudo systemctl status jmy-ras-host-agent@USERNAME.service --no-pager
```

To inspect logs:

```bash
sudo journalctl -u jmy-ras-host-agent@USERNAME.service -n 50 --no-pager
```

To stop and disable the service:

```bash
sudo systemctl disable --now jmy-ras-host-agent@USERNAME.service
```

Do not start a foreground copy on port 8765 while the systemd service is running. The service runs as the selected user, not root. It requires Tailscale; if Tailscale is unavailable, systemd will not start the agent. The token remains in that user's home directory with mode `0600`.

## Local test

With the agent running on loopback:

```bash
TOKEN="$(cat ~/.config/jmy-ras/agent.token)"
curl -i http://127.0.0.1:8765/health -H "Authorization: Bearer $TOKEN"
curl -i http://127.0.0.1:8765/v1/host -H "Authorization: Bearer $TOKEN"
```

An unauthenticated request should return HTTP 401. When running on Tailscale, use the host's Tailscale IPv4 address instead of `127.0.0.1`.

## Secure remote access using Tailscale

1. Install Tailscale on the Kali host and on the authorized remote device, using the official instructions: https://tailscale.com/kb/installation
2. Sign both devices into the same tailnet and enable MFA on the identity provider.
3. Start the agent with `--bind tailscale` or enable the systemd service above.
4. From an authorized remote device, access `http://TAILSCALE_IP:8765/health` and `http://TAILSCALE_IP:8765/v1/host`.
5. Add a tailnet ACL/grant so only the intended backend host can reach Kali TCP port 8765. Keep the token file private.

The HTTP application traffic is protected by the Tailscale WireGuard tunnel while it stays inside the tailnet. The agent token is separate from the dashboard pairing token. Never share the token publicly. If compromised, stop the agent, remove the token file, and restart to generate a new one.

## Network limitations

Remote access requires the Kali PC to be powered on, awake, connected to the internet, and running the agent. Tailscale can traverse many NAT/CGNAT setups, but it cannot connect a powered-off or disconnected computer. Do not port-forward this agent or expose it directly to the public internet.
