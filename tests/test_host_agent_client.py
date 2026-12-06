import json
import os
from urllib.error import HTTPError

import pytest

from backend import host_agent_client


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8765",
        "http://100.86.190.101:8765",
    ],
)
def test_configuration_accepts_loopback_and_tailscale_ipv4(monkeypatch, url):
    monkeypatch.setenv("JMY_HOST_AGENT_URL", url)
    base_url, _ = host_agent_client._configuration()
    assert base_url == url


@pytest.mark.parametrize(
    "url",
    [
        "http://192.168.1.10:8765",
        "http://8.8.8.8:8765",
        "https://100.86.190.101:8765",
        "http://example.com:8765",
        "http://100.86.190.101:8765/private-path",
        "http://user:password@100.86.190.101:8765",
    ],
)
def test_configuration_rejects_non_private_or_ambiguous_urls(monkeypatch, url):
    monkeypatch.setenv("JMY_HOST_AGENT_URL", url)
    with pytest.raises(host_agent_client.HostAgentUnavailable):
        host_agent_client._configuration()


def test_fetch_rejects_unlisted_endpoint_before_reading_credentials():
    with pytest.raises(ValueError, match="Unsupported"):
        host_agent_client.fetch_host_agent("/execute")


def test_fetch_rejects_token_file_with_group_or_world_permissions(
    tmp_path, monkeypatch
):
    token_file = tmp_path / "agent.token"
    token_file.write_text("t" * 60, encoding="utf-8")
    os.chmod(token_file, 0o644)
    monkeypatch.setenv("JMY_HOST_AGENT_URL", "http://127.0.0.1:8765")
    monkeypatch.setenv("JMY_HOST_AGENT_TOKEN_FILE", str(token_file))

    with pytest.raises(host_agent_client.HostAgentUnavailable, match="mode 600"):
        host_agent_client.fetch_host_agent("/health")


def test_fetch_sends_bearer_token_and_returns_json(tmp_path, monkeypatch):
    token = "private-test-token-" + ("x" * 48)
    token_file = tmp_path / "agent.token"
    token_file.write_text(token, encoding="utf-8")
    os.chmod(token_file, 0o600)
    monkeypatch.setenv("JMY_HOST_AGENT_URL", "http://127.0.0.1:8765")
    monkeypatch.setenv("JMY_HOST_AGENT_TOKEN_FILE", str(token_file))

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b'{"status":"healthy"}'

    class FakeOpener:
        def open(self, request, timeout):
            assert request.full_url == "http://127.0.0.1:8765/health"
            assert request.get_header("Authorization") == f"Bearer {token}"
            assert request.get_header("Accept") == "application/json"
            assert timeout == 3
            return FakeResponse()

    monkeypatch.setattr(
        host_agent_client, "build_opener", lambda *handlers: FakeOpener()
    )
    assert host_agent_client.fetch_host_agent("/health") == {"status": "healthy"}


def test_fetch_rejects_redirect_responses(tmp_path, monkeypatch):
    token_file = tmp_path / "agent.token"
    token_file.write_text("t" * 60, encoding="utf-8")
    os.chmod(token_file, 0o600)
    monkeypatch.setenv("JMY_HOST_AGENT_URL", "http://127.0.0.1:8765")
    monkeypatch.setenv("JMY_HOST_AGENT_TOKEN_FILE", str(token_file))

    class FakeOpener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 302, "Found", {}, None)

    monkeypatch.setattr(
        host_agent_client, "build_opener", lambda *handlers: FakeOpener()
    )
    with pytest.raises(host_agent_client.HostAgentUnavailable, match="redirects"):
        host_agent_client.fetch_host_agent("/health")


def test_fetch_rejects_oversized_response(tmp_path, monkeypatch):
    token_file = tmp_path / "agent.token"
    token_file.write_text("t" * 60, encoding="utf-8")
    os.chmod(token_file, 0o600)
    monkeypatch.setenv("JMY_HOST_AGENT_URL", "http://127.0.0.1:8765")
    monkeypatch.setenv("JMY_HOST_AGENT_TOKEN_FILE", str(token_file))

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"x" * (host_agent_client.MAX_RESPONSE_BYTES + 1)

    class FakeOpener:
        def open(self, request, timeout):
            return FakeResponse()

    monkeypatch.setattr(
        host_agent_client, "build_opener", lambda *handlers: FakeOpener()
    )
    with pytest.raises(host_agent_client.HostAgentUnavailable, match="1 MiB"):
        host_agent_client.fetch_host_agent("/health")


def test_redirect_handler_never_builds_a_redirect_request():
    handler = host_agent_client._RejectRedirects()
    assert handler.redirect_request(
        None, None, 302, "Found", {}, "http://attacker.example/collect"
    ) is None
