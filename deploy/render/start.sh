#!/bin/sh
set -eu

# Preview-only mode remains available when private connectivity is not configured.
# Partial configuration is rejected rather than silently weakening security.
if [ -n "${TS_AUTHKEY:-}" ] || [ -n "${JMY_HOST_AGENT_URL:-}" ] || [ -n "${JMY_HOST_AGENT_TOKEN:-}" ]; then
  : "${TS_AUTHKEY:?Set a restricted ephemeral Tailscale auth key secret}"
  : "${JMY_HOST_AGENT_URL:?Set the Kali Tailscale IPv4 address and port 8765}"
  : "${JMY_HOST_AGENT_TOKEN:?Set the host-agent bearer token secret}"

  umask 077
  mkdir -p /run/jmy-ras
  printf '%s' "$JMY_HOST_AGENT_TOKEN" > /run/jmy-ras/agent.token
  unset JMY_HOST_AGENT_TOKEN
  export JMY_HOST_AGENT_TOKEN_FILE=/run/jmy-ras/agent.token
  export JMY_HOST_AGENT_HTTP_PROXY=http://127.0.0.1:1055

  TS_SOCKET=/tmp/tailscaled.sock
  tailscaled \
    --tun=userspace-networking \
    --state=mem: \
    --socket="$TS_SOCKET" \
    --outbound-http-proxy-listen=127.0.0.1:1055 &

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
  echo "Private Tailscale connectivity is not configured; running preview-only mode."
  unset JMY_HOST_AGENT_HTTP_PROXY || true
fi

exec uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-10000}"
