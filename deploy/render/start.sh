#!/bin/sh
set -eu

# Keep the ordinary public preview working when private host connectivity has
# not been configured. A partial configuration is an error, not a silent bypass.
if [ -n "${TS_AUTHKEY:-}" ] || [ -n "${JMY_HOST_AGENT_URL:-}" ] || [ -n "${JMY_HOST_AGENT_TOKEN:-}" ]; then
  : "${TS_AUTHKEY:?Set TS_AUTHKEY as a Render secret using an ephemeral, tagged Tailscale auth key}"
  : "${JMY_HOST_AGENT_URL:?Set JMY_HOST_AGENT_URL to the Kali Tailscale IPv4 and port 8765}"
  : "${JMY_HOST_AGENT_TOKEN:?Set JMY_HOST_AGENT_TOKEN as a Render secret}"

  umask 077
  mkdir -p /run/jmy-ras /tmp/tailscale
  printf '%s' "$JMY_HOST_AGENT_TOKEN" > /run/jmy-ras/agent.token
  unset JMY_HOST_AGENT_TOKEN
  export JMY_HOST_AGENT_TOKEN_FILE=/run/jmy-ras/agent.token
  export JMY_HOST_AGENT_HTTP_PROXY=http://127.0.0.1:1055

  TS_SOCKET=/tmp/tailscaled.sock
  tailscaled \
    --tun=userspace-networking \
    --state=mem: \
    --socket="$TS_SOCKET" \
    --socks5-server=127.0.0.1:1055 \
    --outbound-http-proxy-listen=127.0.0.1:1055 &

  # Wait for the local daemon socket before authenticating this ephemeral node.
  attempt=0
  until tailscale --socket="$TS_SOCKET" status >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
      echo "Tailscale daemon did not become ready" >&2
      exit 1
    fi
    sleep 1
  done

  tailscale --socket="$TS_SOCKET" up \
    --auth-key="$TS_AUTHKEY" \
    --hostname="${TS_HOSTNAME:-jmy-ras-render}" \
    --advertise-tags="${TS_TAGS:-tag:jmy-ras-backend}" \
    --accept-dns=false \
    --accept-routes=false
  unset TS_AUTHKEY
else
  echo "Private Tailscale host-agent connectivity is not configured; running preview-only mode."
  unset JMY_HOST_AGENT_HTTP_PROXY || true
fi

exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-10000}"
