"""Owner-controlled evidence intake, integrity verification, and custody records."""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .db import connect

MAX_EVIDENCE_BYTES = 25 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
SAFE_EVIDENCE_ID = re.compile(r"^[0-9a-f]{32}$")


class EvidenceError(ValueError):
    """Raised when evidence metadata or storage operations are invalid."""


def evidence_directory() -> Path:
    configured = os.getenv("JMY_EVIDENCE_DIR", "./evidence_store").strip()
    if not configured:
        raise EvidenceError("Evidence storage directory is not configured")
    directory = Path(configured).expanduser()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    return directory.resolve()


def validate_filename(filename: str) -> str:
    name = (filename or "").strip()
    if (
        not name
        or len(name) > 255
        or name in {".", ".."}
        or "/" in name
        or "\\" in name
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
    ):
        raise EvidenceError("A simple filename without path components is required")
    return name


def evidence_path(evidence_id: str) -> Path:
    if not SAFE_EVIDENCE_ID.fullmatch(evidence_id or ""):
        raise EvidenceError("Invalid evidence identifier")
    return evidence_directory() / f"{evidence_id}.bin"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_custody(
    evidence_id: str,
    action: str,
    actor_session_id: str,
    details: dict | None = None,
) -> None:
    timestamp = utc_now()
    encoded = json.dumps(details or {}, sort_keys=True)
    with connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM evidence_items WHERE id=?", (evidence_id,)
        ).fetchone()
        if not exists:
            raise EvidenceError("Evidence item not found")
        conn.execute(
            """INSERT INTO evidence_custody
               (evidence_id,action,actor_session_id,details,timestamp)
               VALUES(?,?,?,?,?)""",
            (evidence_id, action, actor_session_id, encoded, timestamp),
        )
        conn.execute(
            """INSERT INTO audit_events(event,device_id,details,timestamp)
               VALUES(?,NULL,?,?)""",
            (
                f"evidence_{action}",
                json.dumps(
                    {"evidence_id": evidence_id, "owner_session_id": actor_session_id,
                     "details": details or {}},
                    sort_keys=True,
                ),
                timestamp,
            ),
        )


def register_evidence(
    evidence_id: str,
    filename: str,
    size_bytes: int,
    sha256: str,
    media_type: str,
    collected_at: str,
    collected_by: str,
) -> None:
    """Atomically register the evidence item and its first custody/audit event."""
    details = {
        "filename": filename,
        "size_bytes": size_bytes,
        "sha256": sha256,
    }
    encoded = json.dumps(details, sort_keys=True)
    with connect() as conn:
        conn.execute(
            """INSERT INTO evidence_items
               (id,original_filename,storage_name,size_bytes,sha256,media_type,
                collected_at,collected_by)
               VALUES(?,?,?,?,?,?,?,?)""",
            (
                evidence_id, filename, f"{evidence_id}.bin", size_bytes, sha256,
                media_type, collected_at, collected_by,
            ),
        )
        conn.execute(
            """INSERT INTO evidence_custody
               (evidence_id,action,actor_session_id,details,timestamp)
               VALUES(?,?,?,?,?)""",
            (evidence_id, "collected", collected_by, encoded, collected_at),
        )
        conn.execute(
            """INSERT INTO audit_events(event,device_id,details,timestamp)
               VALUES(?,NULL,?,?)""",
            (
                "evidence_collected",
                json.dumps(
                    {"evidence_id": evidence_id, "owner_session_id": collected_by,
                     "details": details},
                    sort_keys=True,
                ),
                collected_at,
            ),
        )


def list_evidence(limit: int = 100) -> list[dict]:
    bounded_limit = max(1, min(int(limit), 500))
    with connect() as conn:
        rows = conn.execute(
            """SELECT id,original_filename,size_bytes,sha256,media_type,
                      collected_at,collected_by
               FROM evidence_items ORDER BY collected_at DESC LIMIT ?""",
            (bounded_limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_evidence(evidence_id: str) -> dict | None:
    if not SAFE_EVIDENCE_ID.fullmatch(evidence_id or ""):
        return None
    with connect() as conn:
        row = conn.execute(
            """SELECT id,original_filename,size_bytes,sha256,media_type,
                      collected_at,collected_by
               FROM evidence_items WHERE id=?""",
            (evidence_id,),
        ).fetchone()
        if row is None:
            return None
        item = dict(row)
        custody = conn.execute(
            """SELECT action,actor_session_id,details,timestamp
               FROM evidence_custody WHERE evidence_id=? ORDER BY id ASC""",
            (evidence_id,),
        ).fetchall()
    item["custody"] = [dict(event) for event in custody]
    return item


def verify_evidence(evidence_id: str) -> tuple[dict, bool]:
    item = get_evidence(evidence_id)
    if item is None:
        raise EvidenceError("Evidence item not found")
    path = evidence_path(evidence_id)
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as source:
            while True:
                chunk = source.read(CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                digest.update(chunk)
    except OSError as exc:
        raise EvidenceError("Evidence file is missing or unreadable") from exc
    actual_hash = digest.hexdigest()
    valid = size == item["size_bytes"] and actual_hash == item["sha256"]
    return {
        "evidence_id": evidence_id,
        "expected_size_bytes": item["size_bytes"],
        "actual_size_bytes": size,
        "expected_sha256": item["sha256"],
        "actual_sha256": actual_hash,
        "integrity_valid": valid,
        "verified_at": utc_now(),
    }, valid
