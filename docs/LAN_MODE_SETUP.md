# Secure Home LAN and Tailscale Access

JMY-RAS uses **one FastAPI process and one existing data store** for both access
paths. The API listens on loopback only. Caddy provides HTTPS to trusted devices
on the home LAN, while Tailscale Serve provides HTTPS to authorized tailnet
devices. This avoids a second API process, duplicate SQLite databases, split
device inventories, and divergent evidence/audit histories.

This does not migrate, overwrite, or synchronize the Render preview database.
The existing Render preview remains a separate deployment.

## Access paths

- Home Wi-Fi: `https://jmy-ras.local:8443/dashboard/` through Caddy.
- Away from home: use the HTTPS URL printed by `tailscale serve status`
  (normally a `.ts.net` hostname) through Tailscale.
- FastAPI: `127.0.0.1:8000` only; never bind it to `0.0.0.0`.
- Tailscale Serve uses HTTPS on the tailnet hostname and proxies to the same
  loopback API.
- Caddy uses port 8443 so it does not compete with Tailscale Serve's HTTPS
  listener on port 443.

No router port forwarding is needed. Do not expose ports 8000, 8443, or 443
through the router's WAN interface.

## Offline behavior

When the internet/WAN is unavailable, a phone connected to the same functioning
home Wi-Fi can still use the LAN URL, provided the Kali computer, router,
Avahi, Caddy, and local certificate trust are operational. Access from outside
the home is unavailable without an internet path for Tailscale. The host and
router must remain powered on.

The PWA app shell can be reopened offline after a successful first load. A
first-time visit still requires the local server and trusted certificate to be
available.

## Important: preserve the existing service and data

**Do not install a second `jmy-ras` service.** The existing system service
already runs the API and owns the active database and evidence directory.
The deployment drop-in below changes only its bind address to loopback and
removes its Tailscale startup dependency. It deliberately does not set
`JMY_DATABASE_PATH` or `JMY_EVIDENCE_DIR`, so the existing `.env` and current
storage configuration remain in use.

Before applying the change, back up the current unit:

```bash
sudo cp /etc/systemd/system/jmy-ras.service \
  /etc/systemd/system/jmy-ras.service.backup
```

Install the drop-in (from the repository root):

```bash
sudo install -d -m 755 /etc/systemd/system/jmy-ras.service.d
sudo install -m 644 deploy/lan/10-loopback.conf \
  /etc/systemd/system/jmy-ras.service.d/10-loopback.conf
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/jmy-ras.service
```

Review the effective unit before restarting:

```bash
systemctl cat jmy-ras.service
```

The effective `ExecStart` must show `--host 127.0.0.1 --port 8000`. The
existing `User`, `WorkingDirectory`, `.env` loading, database path, evidence
directory, restart policy, and security settings remain unchanged.

Apply the change during a maintenance window:

```bash
sudo systemctl restart jmy-ras.service
sudo systemctl status jmy-ras.service --no-pager
curl -fsS http://127.0.0.1:8000/api/health
```

If the service does not start, restore the backup and restart:

```bash
sudo rm -f /etc/systemd/system/jmy-ras.service.d/10-loopback.conf
sudo systemctl daemon-reload
sudo systemctl restart jmy-ras.service
```

Do not delete or move the existing database or evidence directory.

## Tailscale remote access

The Tailscale daemon must already be installed, logged in, and connected.
After the loopback API health check succeeds, enable Tailscale Serve:

```bash
sudo tailscale serve --bg http://127.0.0.1:8000
sudo tailscale serve status
```

Open the HTTPS hostname displayed by `tailscale serve status`, followed by
`/dashboard/` or `/docs`. Keep Tailscale access restricted to the intended
tailnet users/devices. Do not use Funnel and do not publish this service to the
public internet.

To inspect or disable this Serve configuration later:

```bash
sudo tailscale serve status
sudo tailscale serve reset
```

Only run `serve reset` if you intend to remove the Serve configuration on this
machine; it may remove other Serve handlers configured there.

## Install LAN name resolution and HTTPS proxy

Install Avahi and Caddy. Caddy installation instructions depend on the Kali
repository configuration; use the official Caddy Debian instructions if the
package is not available from configured repositories.

```bash
sudo apt update
sudo apt install -y avahi-daemon
sudo systemctl enable --now avahi-daemon
```

Set `host-name=jmy-ras` under the `[server]` section of
`/etc/avahi/avahi-daemon.conf`, then restart Avahi:

```bash
sudo systemctl restart avahi-daemon
hostname -I
```

Install Caddy using its official package instructions, then copy the project
configuration:

```bash
sudo cp deploy/lan/Caddyfile /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
```

Caddy serves only the LAN hostname on TCP port 8443 and proxies to the same
loopback API. The local address is:

```text
https://jmy-ras.local:8443/dashboard/
```

If mDNS does not resolve on the phone, verify that both devices are on the
trusted Wi-Fi and that the router does not isolate wireless clients. Do not
work around name-resolution problems by disabling TLS or exposing Uvicorn.

## Trust Caddy's local root certificate

Caddy's internal CA root certificate is commonly located at:

```text
/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
```

Confirm the actual path:

```bash
sudo find /var/lib/caddy -type f -name root.crt 2>/dev/null
```

Install the public certificate into Kali's trust store:

```bash
sudo cp /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt \
  /usr/local/share/ca-certificates/jmy-ras-local.crt
sudo update-ca-certificates
```

Transfer only the public `root.crt` to your own phone using a trusted method.
Verify its SHA-256 fingerprint on Kali before installing it on the phone:

```bash
sudo openssl x509 -in \
  /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt \
  -noout -fingerprint -sha256
```

Install it as a trusted CA using the phone's operating-system instructions.
Some Android versions/browsers do not trust user-installed CAs for every
application; verify the actual browser behavior. Never copy or share Caddy's
private `root.key`.

## Firewall and network boundaries

- Allow TCP 8443 only from the trusted home LAN subnet.
- Keep TCP 8000 loopback-only.
- Tailscale Serve handles remote HTTPS over the private tailnet.
- Do not create WAN port-forwarding rules for 8000, 8443, or 443.
- Use a strong Wi-Fi password and avoid guest Wi-Fi/client isolation for
  devices that must communicate with the host.

Determine the actual LAN subnet before configuring firewall rules:

```bash
ip -4 route
```

Do not assume the subnet remains `192.168.1.0/24`.

## Validation

On Kali:

```bash
sudo systemctl status jmy-ras.service --no-pager
sudo systemctl status caddy --no-pager
sudo systemctl status avahi-daemon --no-pager
ss -lntp | grep -E ':(8000|8443)\\b'
curl -fsS http://127.0.0.1:8000/api/health
curl -I https://jmy-ras.local:8443/dashboard/
sudo tailscale serve status
```

Expected topology:

- Uvicorn listens on `127.0.0.1:8000` only.
- Caddy listens on the LAN HTTPS port `8443`.
- Tailscale Serve exposes the same API to the tailnet over HTTPS.
- There is exactly one JMY-RAS API process and one active database/evidence
  location.

On a phone connected to the home Wi-Fi, open
`https://jmy-ras.local:8443/dashboard/`. When away from home, connect
Tailscale and open the HTTPS hostname shown by `tailscale serve status`.

## Limitations

- LAN access requires the home router and Kali host to be powered and working.
- Remote access requires an active internet path and Tailscale connectivity.
- Render remains a separate preview; this configuration does not synchronize
  local SQLite data to Render or Oracle Cloud.
- Screen capture, keyboard/mouse control, remote terminal, and file transfer
  are separate roadmap features and are not implemented by this deployment.
- Only install agents and enable remote access on devices you own or are
  explicitly authorized to administer.
