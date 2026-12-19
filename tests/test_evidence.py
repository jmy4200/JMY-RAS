import hashlib
import json

from fastapi.testclient import TestClient

from backend import db, evidence
from backend.main import app
from backend.owner_password import hash_password


OWNER_PASSWORD = "JMY-RAS-Evidence-Owner-2026!"


def owner_client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "evidence-test.sqlite3")
    monkeypatch.setenv("JMY_EVIDENCE_DIR", str(tmp_path / "private-evidence"))
    monkeypatch.setenv(
        "JMY_OWNER_PASSWORD_HASH",
        hash_password(OWNER_PASSWORD, iterations=100_000),
    )
    client = TestClient(app)
    client.__enter__()
    login = client.post("/api/owner/login", json={"password": OWNER_PASSWORD})
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    return client, headers


def test_evidence_upload_hash_verify_download_and_custody(tmp_path, monkeypatch):
    client, headers = owner_client(tmp_path, monkeypatch)
    try:
        payload = b"Digital forensic evidence sample\n"
        uploaded = client.post(
            "/api/owner/evidence",
            content=payload,
            headers={
                **headers,
                "X-Evidence-Filename": "network-capture.txt",
                "Content-Type": "text/plain",
            },
        )
        assert uploaded.status_code == 200
        item = uploaded.json()
        assert item["sha256"] == hashlib.sha256(payload).hexdigest()
        assert item["size_bytes"] == len(payload)
        assert item["integrity_algorithm"] == "SHA-256"

        evidence_id = item["evidence_id"]
        listed = client.get("/api/owner/evidence", headers=headers)
        assert listed.status_code == 200
        assert listed.headers["cache-control"] == "no-store"
        assert listed.json()["evidence"][0]["id"] == evidence_id

        verified = client.post(
            f"/api/owner/evidence/{evidence_id}/verify", headers=headers
        )
        assert verified.status_code == 200
        assert verified.headers["cache-control"] == "no-store"
        assert verified.json()["integrity_valid"] is True

        note = client.post(
            f"/api/owner/evidence/{evidence_id}/custody-note",
            json={"note": "Transferred to the forensic analysis workstation."},
            headers=headers,
        )
        assert note.status_code == 200
        assert note.headers["cache-control"] == "no-store"

        download = client.get(
            f"/api/owner/evidence/{evidence_id}/download", headers=headers
        )
        assert download.status_code == 200
        assert download.content == payload
        assert download.headers["cache-control"] == "no-store"
        assert download.headers["x-content-type-options"] == "nosniff"

        detail = client.get(f"/api/owner/evidence/{evidence_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.headers["cache-control"] == "no-store"
        actions = [event["action"] for event in detail.json()["custody"]]
        assert actions == ["collected", "integrity_verified", "custody_note", "downloaded"]
        assert json.loads(detail.json()["custody"][0]["details"])["sha256"] == item["sha256"]

        chain = client.post(
            f"/api/owner/evidence/{evidence_id}/verify-custody", headers=headers
        )
        assert chain.status_code == 200
        assert chain.headers["cache-control"] == "no-store"
        assert chain.json()["chain_valid"] is True
        assert chain.json()["event_count"] == 4
        custody_events = detail.json()["custody"]
        assert custody_events[0]["previous_hash"] == evidence.ZERO_HASH
        assert all(len(event["event_hash"]) == 64 for event in custody_events)
    finally:
        client.__exit__(None, None, None)


def test_evidence_endpoints_require_owner_authentication():
    with TestClient(app) as unauthenticated:
        assert unauthenticated.get("/api/owner/evidence").status_code == 401
        assert unauthenticated.post(
            "/api/owner/evidence",
            content=b"secret",
            headers={"X-Evidence-Filename": "evidence.bin"},
        ).status_code == 401


def test_evidence_integrity_verification_detects_tampering(tmp_path, monkeypatch):
    client, headers = owner_client(tmp_path, monkeypatch)
    try:
        payload = b"original evidence"
        uploaded = client.post(
            "/api/owner/evidence",
            content=payload,
            headers={**headers, "X-Evidence-Filename": "sample.bin"},
        )
        evidence_id = uploaded.json()["evidence_id"]
        stored_file = tmp_path / "private-evidence" / f"{evidence_id}.bin"
        stored_file.write_bytes(b"modified evidence")

        result = client.post(
            f"/api/owner/evidence/{evidence_id}/verify", headers=headers
        )
        assert result.status_code == 200
        assert result.json()["integrity_valid"] is False
        assert result.json()["actual_sha256"] != result.json()["expected_sha256"]
    finally:
        client.__exit__(None, None, None)


def test_evidence_upload_rejects_path_traversal_and_empty_files(tmp_path, monkeypatch):
    client, headers = owner_client(tmp_path, monkeypatch)
    try:
        traversal = client.post(
            "/api/owner/evidence",
            content=b"data",
            headers={**headers, "X-Evidence-Filename": "../outside.txt"},
        )
        assert traversal.status_code == 400

        empty = client.post(
            "/api/owner/evidence",
            content=b"",
            headers={**headers, "X-Evidence-Filename": "empty.bin"},
        )
        assert empty.status_code == 400
    finally:
        client.__exit__(None, None, None)

def test_evidence_upload_rejects_declared_oversized_body(tmp_path, monkeypatch):
    client, headers = owner_client(tmp_path, monkeypatch)
    try:
        response = client.post(
            "/api/owner/evidence",
            content=b"small body",
            headers={
                **headers,
                "X-Evidence-Filename": "oversized.bin",
                "Content-Length": str(25 * 1024 * 1024 + 1),
            },
        )
        assert response.status_code == 413
    finally:
        client.__exit__(None, None, None)


def test_custody_hash_chain_detects_database_tampering(tmp_path, monkeypatch):
    client, headers = owner_client(tmp_path, monkeypatch)
    try:
        uploaded = client.post(
            "/api/owner/evidence",
            content=b"chain integrity sample",
            headers={**headers, "X-Evidence-Filename": "chain.bin"},
        )
        assert uploaded.status_code == 200
        evidence_id = uploaded.json()["evidence_id"]

        valid = client.post(
            f"/api/owner/evidence/{evidence_id}/verify-custody", headers=headers
        )
        assert valid.status_code == 200
        assert valid.json()["chain_valid"] is True

        with db.connect() as conn:
            conn.execute(
                """UPDATE evidence_custody SET details=?
                   WHERE evidence_id=? AND action='collected'""",
                ('{"filename":"tampered.bin"}', evidence_id),
            )

        tampered = client.post(
            f"/api/owner/evidence/{evidence_id}/verify-custody", headers=headers
        )
        assert tampered.status_code == 200
        assert tampered.json()["chain_valid"] is False
        assert tampered.json()["first_invalid_event_id"] is not None
    finally:
        client.__exit__(None, None, None)


def test_custody_chain_migration_marker_prevents_silent_reinitialization(tmp_path, monkeypatch):
    client, headers = owner_client(tmp_path, monkeypatch)
    try:
        uploaded = client.post(
            "/api/owner/evidence",
            content=b"chain migration marker sample",
            headers={**headers, "X-Evidence-Filename": "marker.bin"},
        )
        evidence_id = uploaded.json()["evidence_id"]
        with db.connect() as conn:
            marker = conn.execute(
                "SELECT 1 FROM schema_migrations WHERE version=?",
                ("evidence_custody_hash_chain_v1",),
            ).fetchone()
            assert marker is not None
            conn.execute(
                """UPDATE evidence_custody SET previous_hash='',event_hash=''
                   WHERE evidence_id=?""",
                (evidence_id,),
            )

        # Startup migration must not silently rebuild a chain after it was
        # initialized once; that would hide tampering with its stored hashes.
        evidence.migrate_custody_chain()
        result = evidence.verify_custody_chain(evidence_id)
        assert result["chain_valid"] is False
    finally:
        client.__exit__(None, None, None)
