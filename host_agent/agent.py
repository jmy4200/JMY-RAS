#!/usr/bin/env python3
"""JMY-RAS Linux host agent: read-only inventory over an authenticated private interface.

This first release deliberately does not execute shell commands, capture the screen,
or inject keyboard/mouse input. Bind it only to loopback or an assigned Tailscale IPv4 address.
"""
from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import os
import platform
import secrets
import shutil
import socket
import stat
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil

APP_VERSION = "0.1.0"
TAILSCALE_IPV4_NETWORK = ipaddress.ip_network("100.64.0.0/10")


def validate_bind_address(bind_ip: str) -> None:
    """Allow loopback, or an IPv4 address assigned to the Tailscale interface."""
    try:
        address = ipaddress.ip_address(bind_ip)
    except ValueError as exc:
        raise ValueError("Bind address must be a valid IP address") from exc

    if not isinstance(address, ipaddress.IPv4Address):
        raise ValueError("Only IPv4 bind addresses are supported")
    if address.is_loopback:
        return
    if address not in TAILSCALE_IPV4_NETWORK:
        raise ValueError("Remote binding is allowed only on a Tailscale IPv4 address (100.64.0.0/10)")

    tailscale_addresses = {
        item.address
        for item in psutil.net_if_addrs().get("tailscale0", [])
        if item.family == socket.AF_INET
    }
    if str(address) not in tailscale_addresses:
        raise ValueError("The requested address is not assigned to the local tailscale0 interface")


def resolve_bind_address(bind_ip: str) -> str:
    """Resolve the explicit 'tailscale' selector to the current Tailscale IPv4 address."""
    if bind_ip != "tailscale":
        validate_bind_address(bind_ip)
        return bind_ip

    executable = shutil.which("tailscale")
    if not executable:
        raise ValueError("Tailscale CLI was not found; install/start Tailscale before starting the agent")
    try:
        result = subprocess.run(
            [executable, "ip", "-4"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Could not obtain the current Tailscale IPv4 address") from exc

    address = result.stdout.strip()
    if not address:
        raise ValueError("Tailscale did not return an IPv4 address; is this device connected?")
    validate_bind_address(address)
    return address


def token_path() -> Path:
    configured = os.environ.get("JMY_AGENT_TOKEN_FILE")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".config" / "jmy-ras" / "agent.token"


def load_or_create_token(path: Path | None = None) -> str:
    """Load a 0600 token, creating it atomically when missing."""
    target = path or token_path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        info = target.stat()
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError("Agent token path must be a regular file")
        if info.st_mode & 0o077:
            raise RuntimeError(f"Unsafe token permissions on {target}; run chmod 600 on it")
        token = target.read_text(encoding="utf-8").strip()
        if len(token) < 40:
            raise RuntimeError("Agent token file is invalid; remove it and restart the agent")
        return token
    except FileNotFoundError:
        token = secrets.token_urlsafe(48)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        fd = os.open(target, flags, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
        return token


def build_host_info() -> dict:
    memory = psutil.virtual_memory()
    return {
        "agent": "JMY-RAS Linux Host Agent",
        "agent_version": APP_VERSION,
        "hostname": socket.gethostname(),
        "operating_system": platform.system(),
        "distribution": platform.freedesktop_os_release().get("PRETTY_NAME", platform.platform())
        if hasattr(platform, "freedesktop_os_release") else platform.platform(),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "cpu_logical_count": psutil.cpu_count(logical=True),
        "cpu_usage_percent": psutil.cpu_percent(interval=0.1),
        "memory_total_bytes": memory.total,
        "memory_available_bytes": memory.available,
        "memory_used_percent": memory.percent,
        "capabilities": {
            "host_inventory": True,
            "screen_view": False,
            "keyboard_mouse_control": False,
            "terminal": False,
            "file_transfer": False,
        },
        "security": {
            "authentication": "bearer token",
            "transport": "private VPN interface; VPN encryption required",
            "remote_command_execution": False,
        },
    }


def make_handler(token: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "JMY-RAS-Agent"
        sys_version = ""

        def log_message(self, fmt, *args):
            # Keep concise access logs; never log Authorization headers.
            print(f"[JMY-RAS] {self.address_string()} - {fmt % args}")

        def _authorized(self) -> bool:
            supplied = self.headers.get("Authorization", "")
            expected = f"Bearer {token}"
            return hmac.compare_digest(supplied, expected)

        def _send_json(self, status: int, payload: dict):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path not in {"/health", "/v1/host"}:
                self._send_json(404, {"detail": "Not found"})
                return
            if not self._authorized():
                self._send_json(401, {"detail": "Bearer token required or invalid"})
                return
            if self.path == "/health":
                self._send_json(200, {"status": "healthy", "agent_version": APP_VERSION})
            else:
                self._send_json(200, build_host_info())

        def do_POST(self):
            self._send_json(405, {"detail": "This agent release is read-only"})

    return Handler


def main():
    parser = argparse.ArgumentParser(description="JMY-RAS Kali/Linux host agent (read-only)")
    parser.add_argument(
        "--bind",
        default="127.0.0.1",
        help="127.0.0.1, 'tailscale' (auto-detect), or an assigned Tailscale IPv4 address",
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        bind_address = resolve_bind_address(args.bind)
    except ValueError as error:
        parser.error(str(error))

    token = load_or_create_token()
    server = ThreadingHTTPServer((bind_address, args.port), make_handler(token))
    server.daemon_threads = True
    print(f"JMY-RAS Linux Host Agent {APP_VERSION} running on http://{bind_address}:{args.port}")
    print(f"Token file: {token_path()} (permissions must remain 600)")
    print("Read-only host inventory only. Stop with Ctrl+C. Do not expose outside a private VPN.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping JMY-RAS agent...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
