import pytest
from fastapi.testclient import TestClient

from backend import db
from backend.host_agent_client import HostAgentUnavailable
from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    # Keep pairing rate limits and device records isolated between tests.
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "host-agent-routes.sqlite3")
    with TestClient(app) as test_client:
        yield test_client


def paired_headers(client):
    code = client.post("/api/pairing/code")
    assert code.status_code == 200
    claim = client.post(
        "/api/pairing/claim",
        json={
            "code": code.json()["pairing_code"],
            "device_name": "host-agent-route-test",
            "platform": "Linux",
        },
    )
    assert claim.status_code == 200
    return {"Authorization": f"Bearer {claim.json()['access_token']}"}


@pytest.mark.parametrize(
    "path",
    ["/api/host-agent/health", "/api/host-agent/host"],
)
def test_host_agent_routes_require_paired_device(client, path):
    response = client.get(path)
    assert response.status_code == 401


def test_host_agent_health_route_proxies_only_health_endpoint(
    client, monkeypatch
):
    requested = []

    def fake_fetch(endpoint):
        requested.append(endpoint)
        return {"status": "healthy", "agent_version": "0.1.0"}

    monkeypatch.setattr("backend.main.fetch_host_agent", fake_fetch)
    response = client.get(
        "/api/host-agent/health",
        headers=paired_headers(client),
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "agent_version": "0.1.0",
    }
    assert requested == ["/health"]


def test_host_agent_inventory_route_proxies_fixed_read_only_endpoint(
    client, monkeypatch
):
    requested = []

    def fake_fetch(endpoint):
        requested.append(endpoint)
        return {
            "hostname": "jmy-test-host",
            "capabilities": {
                "host_inventory": True,
                "terminal": False,
                "file_transfer": False,
            },
        }

    monkeypatch.setattr("backend.main.fetch_host_agent", fake_fetch)
    response = client.get(
        "/api/host-agent/host",
        headers=paired_headers(client),
    )

    assert response.status_code == 200
    assert response.json()["hostname"] == "jmy-test-host"
    assert requested == ["/v1/host"]


@pytest.mark.parametrize(
    "path",
    ["/api/host-agent/health", "/api/host-agent/host"],
)
def test_host_agent_routes_return_503_when_agent_is_unavailable(
    client, monkeypatch, path
):
    def unavailable(_endpoint):
        raise HostAgentUnavailable("Host agent is unreachable")

    monkeypatch.setattr("backend.main.fetch_host_agent", unavailable)
    response = client.get(path, headers=paired_headers(client))

    assert response.status_code == 503
    assert response.json()["detail"] == "Host agent is unreachable"
