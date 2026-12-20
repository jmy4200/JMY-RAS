from fastapi.testclient import TestClient

from backend.main import app


def test_dashboard_page_serves_html():
    with TestClient(app) as client:
        response = client.get("/dashboard/")
    assert response.status_code == 200
    assert "JMY-RAS" in response.text
    assert "Control Center" in response.text
    assert 'data-page="overview"' in response.text
    assert 'data-page="host-agent"' in response.text
    assert 'data-page="owner"' in response.text
    assert 'data-page="evidence"' in response.text
    assert 'id="evidenceAdminControls"' in response.text
    assert 'data-nav="devices"' in response.text
    assert 'id="installAppButton"' in response.text
    assert "Linux Host Agent" in response.text
    assert 'id="refreshHostAgent"' in response.text
    assert 'id="ownerLoginForm"' in response.text


def test_dashboard_assets_are_served():
    with TestClient(app) as client:
        css = client.get("/dashboard/assets/style.css")
        js = client.get("/dashboard/assets/app.js")
    assert css.status_code == 200
    assert "--bg" in css.text
    assert js.status_code == 200
    assert "api/system/info" in js.text
    assert "api/host-agent/health" in js.text
    assert "api/host-agent/host" in js.text
    assert "Last checked " in js.text
    assert "Response time " in js.text
    assert "checkStartedAt" in js.text
    assert 'document.addEventListener("visibilitychange"' in js.text
    assert 'document.visibilityState === "visible"' in js.text
    assert 'if (document.visibilityState !== "visible") return;' in js.text
    assert "OWNER_TOKEN_KEY" in js.text
    assert "updateTransportSecurityStatus" in js.text
    assert "showPage" in js.text
    assert 'evidence:["Evidence collection","Owner-only forensic evidence intake, integrity verification, and custody records."]' in js.text
    assert "beforeinstallprompt" in js.text
    assert "Dashboard/API transport is not encrypted" in js.text
    assert "/api/owner/devices" in js.text
    assert "/api/owner/audit/recent" in js.text

def test_host_agent_refresh_guard_does_not_lock_when_token_is_missing():
    from pathlib import Path

    script = Path("frontend/dashboard/assets/app.js").read_text(encoding="utf-8")
    start = script.index("async function refreshHostAgent()")
    end = script.index("\nasync function refresh()", start)
    function = script[start:end]

    token_check = function.index('if (!token)')
    lock_acquire = function.index("hostAgentRefreshInFlight = true")
    lock_release = function.index("hostAgentRefreshInFlight = false")

    assert token_check < lock_acquire
    assert lock_release > function.index("} finally {")


def test_service_worker_caches_only_safe_dashboard_responses():
    from pathlib import Path

    worker = Path("frontend/dashboard/sw.js").read_text(encoding="utf-8")
    assert 'url.origin !== self.location.origin' in worker
    assert '!url.pathname.startsWith("/dashboard/")' in worker
    assert 'event.request.headers.has("Authorization")' in worker
    assert r'/\bno-store\b/i.test(cacheControl)' in worker
    assert 'response.type !== "opaque"' in worker
