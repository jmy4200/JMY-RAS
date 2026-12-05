# Secure Home LAN Mode

This deployment runs the JMY-RAS API and dashboard on the home Kali computer.
Phones and laptops on the same Wi-Fi can reach it without the internet. The
browser-to-server connection uses HTTPS through Caddy; the API itself listens
only on loopback.

This is a separate local instance from the Render preview. It does not migrate,
overwrite, or synchronize the Render database.

## What works when the internet is down

- A phone or laptop connected to the same working home Wi-Fi can open the local
  dashboard and reach the local API.
- Authenticated device pairing, local notes, system inventory, and the
  configured local host-agent connection can operate on the LAN.
- Internet-dependent services, remote access from outside the home, and cloud
  synchronization are unavailable while the WAN connection is down.
- The Kali computer and router must remain powered on. A powered-off or sleeping
  host cannot serve requests.

The PWA app shell is cached by the browser after the first successful HTTPS
visit. A first-time visit while the internet is already down is possible only
if the local server and its certificate are already configured and reachable.

## Network and security design

- API bind address: `127.0.0.1:8000` only.
- LAN entry point: Caddy HTTPS on TCP port 443.
- Local name: `jmy-ras.local` (mDNS/Avahi).
- TLS: Caddy's local internal CA. Each client device must explicitly trust the
  public root certificate.
- No router port forwarding. Do not expose ports 8000 or 443 to the public
  internet.
- Use a strong WPA2/WPA3 Wi-Fi password and disable guest/client isolation for
  the trusted devices that need to communicate.
- Keep the Caddy CA private key on Kali. Never copy or share `root.key`.

A local HTTP-only setup is intentionally not documented as a production option:
it would expose bearer tokens and owner credentials to anyone able to observe
the Wi-Fi traffic.

## Install on Kali

These instructions assume the repository is at `~/JMY-RAS`. Adjust paths if
your checkout is elsewhere.

1. Update packages and install the local DNS and HTTPS proxy services. Install
   Caddy using the official instructions for your Kali/Debian base if it is not
   available in the configured repositories.

   ```bash
   sudo apt update
   sudo apt install -y avahi-daemon python3-venv
   sudo systemctl enable --now avahi-daemon
   ```

2. Configure Avahi to advertise the host as `jmy-ras.local`. Edit
   `/etc/avahi/avahi-daemon.conf` and set the following under `[server]`:

   ```ini
   host-name=jmy-ras
   ```

   Restart Avahi:

   ```bash
   sudo systemctl restart avahi-daemon
   hostname -I
   ```

3. Create the Python virtual environment and install project dependencies:

   ```bash
   cd ~/JMY-RAS
   python3 -m venv .venv
   . .venv/bin/activate
   pip install -r requirements.txt
   deactivate
   ```

4. Prepare private local storage and the optional environment file:

   ```bash
   install -d -m 700 ~/.local/share/jmy-ras/evidence
   install -d -m 700 ~/.config/jmy-ras
   touch ~/.config/jmy-ras/lan.env
   chmod 600 ~/.config/jmy-ras/lan.env
   ```

   Configure the owner password hash and host-agent settings in
   `~/.config/jmy-ras/lan.env` only when needed. Do not commit this file or
   paste its contents into chat. Example variable names are documented in
   `.env.example`.

5. Install the user service and start it:

   ```bash
   mkdir -p ~/.config/systemd/user
   cp deploy/lan/jmy-ras.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now jmy-ras.service
   systemctl --user status jmy-ras.service
   ```

   The service binds only to `127.0.0.1:8000`; it is not directly reachable
   from other LAN devices.

6. Install Caddy and copy `deploy/lan/Caddyfile` to
   `/etc/caddy/Caddyfile`. Then validate and reload:

   ```bash
   sudo caddy validate --config /etc/caddy/Caddyfile
   sudo systemctl enable --now caddy
   sudo systemctl reload caddy
   ```

7. Check the local endpoints on Kali:

   ```bash
   curl -I https://jmy-ras.local/dashboard/
   curl https://jmy-ras.local/api/health
   ```

   The first request may show a certificate trust error until Kali and the
   client devices trust Caddy's local root CA. Do not bypass certificate
   warnings as a permanent solution.

## Trust Caddy's local root certificate

After Caddy has started for the first time, its public root certificate is
normally stored at:

```text
/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
```

Confirm the actual path on your installation before copying it:

```bash
sudo find /var/lib/caddy -type f -name root.crt 2>/dev/null
```

Install the public certificate into Kali's system trust store:

```bash
sudo cp /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt \
  /usr/local/share/ca-certificates/jmy-ras-local.crt
sudo update-ca-certificates
```

Transfer only `root.crt` to your own phone/laptop using a trusted method such
as USB. Verify its SHA-256 fingerprint against the value shown on Kali:

```bash
sudo openssl x509 -in \
  /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt \
  -noout -fingerprint -sha256
```

Install the certificate as a trusted CA on each client device using that
device's operating-system instructions. Some mobile browsers/apps do not trust
user-installed CAs; test the browser before relying on the local PWA. Never
install a certificate received from an unverified source.

## Open from another device

1. Connect the phone/laptop to the trusted `jmy 4G` Wi-Fi.
2. Confirm that `jmy-ras.local` resolves to the Kali computer's current LAN IP.
3. Open `https://jmy-ras.local/dashboard/`.
4. Sign in as owner and generate a short-lived pairing code, then pair the
   device. Store its bearer token only on that trusted device.
5. Confirm the dashboard reports HTTPS and that authenticated inventory loads.

If the name does not resolve on a client, check Avahi/mDNS support and the
router's client-isolation settings. Do not solve name-resolution problems by
turning off TLS or exposing the API on all interfaces.

## Firewall

Allow TCP 443 only from the trusted home subnet. Determine the actual subnet
from `ip -4 route` before adding a firewall rule. Do not blindly assume the
router still uses `192.168.1.0/24`. Do not create WAN port-forwarding rules.

## Operational checks

```bash
systemctl --user status jmy-ras.service
sudo systemctl status caddy
sudo systemctl status avahi-daemon
ss -lntp | grep -E ':(443|8000)\\b'
```

Expected: Caddy listens on the LAN-facing HTTPS port; Uvicorn listens only on
`127.0.0.1:8000`.

## Limitations

- This is a local LAN instance with its own SQLite database and evidence
  directory. It is not automatically replicated to Render or Oracle Cloud.
- While the internet is down, only devices on the same functioning LAN can
  connect. Access from college or another external network is not possible
  without a separate working WAN path.
- The local CA must remain trusted and its private key protected. If the CA is
  recreated, client trust must be updated.
- Confirm that the router does not isolate wireless clients from one another.
