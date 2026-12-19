import os
from urllib.error import HTTPError
from urllib.request import ProxyHandler

import pytest

from backend.host_agent_client import (
    HostAgentUnavailable,
    _configuration,
    fetch_host_agent,
)


def configure_agent(monkeypatch, tmp_path):
    token_file = tmp_path / "agent.token"
    token_file.write_text("t" * 60)
    os.chmod(token_file, 0o600)
    monkeypatch.setenv("JMY_HOST_AGENT_URL", "http://100.86.190.101:8765")
    monkeypatch.setenv("JMY_HOST_AGENT_TOKEN_FILE", str(token_file))
    monkeypatch.delenv("JMY_HOST_AGENT_HTTP_PROXY", raising=False)
    return token_file


def test_host_agent_requires_configuration(monkeypatch):
    monkeypatch.delenv("JMY_HOST_AGENT_URL", raising=False)
    with pytest.raises(HostAgentUnavailable, match="not configured"):
        _configuration()


@pytest.mark.parametrize("url", [
    "http://192.168.1.10:8765",
    "http://0.0.0.0:8765",
    "https://100.86.190.101:8765",
    "http://example.com:8765",
    "http://100.86.190.101",
])
def test_host_agent_rejects_non_private_or_invalid_urls(monkeypatch, url):
    monkeypatch.setenv("JMY_HOST_AGENT_URL", url)
    with pytest.raises(HostAgentUnavailable):
        _configuration()


def test_host_agent_client_sends_server_side_bearer_token(monkeypatch, tmp_path):
    configure_agent(monkeypatch, tmp_path)
    monkeypatch.setenv("JMY_HOST_AGENT_HTTP_PROXY", "http://127.0.0.1:1055")
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            captured["read_size"] = size
            return b'{"status":"healthy","agent_version":"0.1.0"}'

    class FakeOpener:
        def open(self, request, timeout):
            captured["url"] = request.full_url
            captured["authorization"] = request.get_header("Authorization")
            captured["timeout"] = timeout
            return FakeResponse()

    def fake_build_opener(*handlers):
        proxy_handler = next(h for h in handlers if isinstance(h, ProxyHandler))
        captured["proxies"] = proxy_handler.proxies
        captured["redirect_handler"] = next(
            type(h).__name__ for h in handlers if type(h).__name__ == "_RejectRedirects"
        )
        return FakeOpener()

    monkeypatch.setattr("backend.host_agent_client.build_opener", fake_build_opener)
    result = fetch_host_agent("/health")
    assert result["status"] == "healthy"
    assert captured["url"] == "http://100.86.190.101:8765/health"
    assert captured["authorization"] == "Bearer " + "t" * 60
    assert captured["timeout"] == 3
    assert captured["read_size"] == 1024 * 1024 + 1
    assert captured["proxies"] == {"http": "http://127.0.0.1:1055"}
    assert captured["redirect_handler"] == "_RejectRedirects"


def test_host_agent_does_not_inherit_ambient_proxy(monkeypatch, tmp_path):
    configure_agent(monkeypatch, tmp_path)
    monkeypatch.setenv("HTTP_PROXY", "http://attacker.example:8080")
    monkeypatch.setenv("http_proxy", "http://attacker.example:8080")
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b'{"status":"healthy"}'

    class FakeOpener:
        def open(self, request, timeout):
            return FakeResponse()

    def fake_build_opener(*handlers):
        proxy_handler = next(h for h in handlers if isinstance(h, ProxyHandler))
        captured["proxies"] = proxy_handler.proxies
        return FakeOpener()

    monkeypatch.setattr("backend.host_agent_client.build_opener", fake_build_opener)
    assert fetch_host_agent("/health") == {"status": "healthy"}
    assert captured["proxies"] == {}


@pytest.mark.parametrize("proxy", [
    "http://8.8.8.8:1055",
    "https://127.0.0.1:1055",
    "http://proxy.example:1055",
    "http://user:pass@127.0.0.1:1055",
    "http://127.0.0.1",
    "http://127.0.0.1:1055/path",
])
def test_host_agent_rejects_unsafe_proxy_configuration(monkeypatch, proxy):
    monkeypatch.setenv("JMY_HOST_AGENT_URL", "http://100.86.190.101:8765")
    monkeypatch.setenv("JMY_HOST_AGENT_HTTP_PROXY", proxy)
    with pytest.raises(HostAgentUnavailable, match="proxy"):
        _configuration()


def test_host_agent_rejects_redirects(monkeypatch, tmp_path):
    configure_agent(monkeypatch, tmp_path)

    class FakeOpener:
        def open(self, request, timeout):
            # A no-redirect opener surfaces the redirect as HTTPError rather
            # than following it with the Authorization header.
            raise HTTPError(request.full_url, 302, "Found", {"Location": "https://example.com/steal"}, None)

    monkeypatch.setattr("backend.host_agent_client.build_opener", lambda *handlers: FakeOpener())
    with pytest.raises(HostAgentUnavailable, match="redirects are not allowed"):
        fetch_host_agent("/health")


def test_host_agent_rejects_oversized_response(monkeypatch, tmp_path):
    configure_agent(monkeypatch, tmp_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"x" * size

    class FakeOpener:
        def open(self, request, timeout):
            return FakeResponse()

    monkeypatch.setattr("backend.host_agent_client.build_opener", lambda *handlers: FakeOpener())
    with pytest.raises(HostAgentUnavailable, match="1 MiB limit"):
        fetch_host_agent("/health")


def test_host_agent_token_file_permissions_are_enforced(monkeypatch, tmp_path):
    token_file = configure_agent(monkeypatch, tmp_path)
    os.chmod(token_file, 0o644)
    with pytest.raises(HostAgentUnavailable, match="mode 600"):
        fetch_host_agent("/health")


def test_host_agent_rejects_unknown_endpoint(monkeypatch):
    with pytest.raises(ValueError, match="Unsupported"):
        fetch_host_agent("/shutdown")


def test_host_agent_upstream_unauthorized_is_not_exposed(monkeypatch, tmp_path):
    configure_agent(monkeypatch, tmp_path)

    class FakeOpener:
        def open(self, request, timeout):
            raise HTTPError(request.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr("backend.host_agent_client.build_opener", lambda *handlers: FakeOpener())
    with pytest.raises(HostAgentUnavailable, match="rejected"):
        fetch_host_agent("/health")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8765",
        "http://100.86.190.101:8765",
    ],
)
def test_host_agent_accepts_loopback_and_tailscale_addresses(monkeypatch, url):
    monkeypatch.setenv("JMY_HOST_AGENT_URL", url)
    assert _configuration()[0] == url


@pytest.mark.parametrize(
    "url",
    [
        "http://8.8.8.8:8765",
        "http://100.86.190.101:8765/private",
        "http://100.86.190.101:8765?token=leak",
        "http://user:password@100.86.190.101:8765",
    ],
)
def test_host_agent_rejects_public_or_ambiguous_url_components(monkeypatch, url):
    monkeypatch.setenv("JMY_HOST_AGENT_URL", url)
    with pytest.raises(HostAgentUnavailable):
        _configuration()


def test_host_agent_rejects_non_json_response(monkeypatch, tmp_path):
    configure_agent(monkeypatch, tmp_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b"not-json"

    class FakeOpener:
        def open(self, request, timeout):
            return FakeResponse()

    monkeypatch.setattr(
        "backend.host_agent_client.build_opener",
        lambda *handlers: FakeOpener(),
    )
    with pytest.raises(HostAgentUnavailable, match="invalid JSON"):
        fetch_host_agent("/health")


def test_host_agent_rejects_non_object_json_response(monkeypatch, tmp_path):
    configure_agent(monkeypatch, tmp_path)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return b'["unexpected", "list"]'

    class FakeOpener:
        def open(self, request, timeout):
            return FakeResponse()

    monkeypatch.setattr(
        "backend.host_agent_client.build_opener",
        lambda *handlers: FakeOpener(),
    )
    with pytest.raises(HostAgentUnavailable, match="unexpected response"):
        fetch_host_agent("/health")
