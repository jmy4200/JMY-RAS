"""Owner-controlled evidence intake, integrity verification, and custody records."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from .db import connect

MAX_EVIDENCE_BYTES = 25 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
ZERO_HASH = "0" * 64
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


def _custody_event_hash(
    row_id: int,
    evidence_id: str,
    action: str,
    actor_session_id: str,
    details: str,
    timestamp: str,
    previous_hash: str,
) -> str:
    payload = {
        "id": row_id,
        "evidence_id": evidence_id,
        "action": action,
        "actor_session_id": actor_session_id,
        "details": details,
        "timestamp": timestamp,
        "previous_hash": previous_hash,
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _append_custody(
    conn,
    evidence_id: str,
    action: str,
    actor_session_id: str,
    encoded_details: str,
    timestamp: str,
) -> int:
    previous = conn.execute(
        """SELECT event_hash FROM evidence_custody
           WHERE evidence_id=? ORDER BY id DESC LIMIT 1""",
        (evidence_id,),
    ).fetchone()
    previous_hash = previous["event_hash"] if previous and previous["event_hash"] else ZERO_HASH
    cursor = conn.execute(
        """INSERT INTO evidence_custody
           (evidence_id,action,actor_session_id,details,timestamp,previous_hash,event_hash)
           VALUES(?,?,?,?,?,?,?)""",
        (
            evidence_id, action, actor_session_id, encoded_details,
            timestamp, previous_hash, "",
        ),
    )
    row_id = cursor.lastrowid
    event_hash = _custody_event_hash(
        row_id, evidence_id, action, actor_session_id,
        encoded_details, timestamp, previous_hash,
    )
    conn.execute(
        "UPDATE evidence_custody SET event_hash=? WHERE id=?",
        (event_hash, row_id),
    )
    return row_id


def migrate_custody_chain() -> None:
    """Backfill pre-chain custody rows once, with a persistent migration marker."""
    migration_version = "evidence_custody_hash_chain_v1"
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        applied = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version=?",
            (migration_version,),
        ).fetchone()
        if applied:
            return

        evidence_ids = conn.execute(
            "SELECT DISTINCT evidence_id FROM evidence_custody"
        ).fetchall()
        for item in evidence_ids:
            rows = conn.execute(
                """SELECT id,evidence_id,action,actor_session_id,details,timestamp,
                          previous_hash,event_hash
                   FROM evidence_custody WHERE evidence_id=? ORDER BY id ASC""",
                (item["evidence_id"],),
            ).fetchall()
            if not rows:
                continue
            if not all(
                not row["previous_hash"] and not row["event_hash"] for row in rows
            ):
                raise EvidenceError(
                    "Custody chain migration found partially initialized records; "
                    "manual review is required"
                )
            previous_hash = ZERO_HASH
            for row in rows:
                event_hash = _custody_event_hash(
                    row["id"], row["evidence_id"], row["action"],
                    row["actor_session_id"], row["details"], row["timestamp"],
                    previous_hash,
                )
                conn.execute(
                    """UPDATE evidence_custody SET previous_hash=?,event_hash=?
                       WHERE id=?""",
                    (previous_hash, event_hash, row["id"]),
                )
                previous_hash = event_hash

        conn.execute(
            "INSERT INTO schema_migrations(version,applied_at) VALUES(?,?)",
            (migration_version, utc_now()),
        )


def record_custody(
    evidence_id: str,
    action: str,
    actor_session_id: str,
    details: dict | None = None,
) -> None:
    timestamp = utc_now()
    encoded = json.dumps(details or {}, sort_keys=True, ensure_ascii=False)
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        exists = conn.execute(
            "SELECT 1 FROM evidence_items WHERE id=?", (evidence_id,)
        ).fetchone()
        if not exists:
            raise EvidenceError("Evidence item not found")
        _append_custody(
            conn, evidence_id, action, actor_session_id, encoded, timestamp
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
                    ensure_ascii=False,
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
    """Atomically register the evidence item and its first hash-chained custody event."""
    details = {
        "filename": filename,
        "size_bytes": size_bytes,
        "sha256": sha256,
    }
    encoded = json.dumps(details, sort_keys=True, ensure_ascii=False)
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
        _append_custody(
            conn, evidence_id, "collected", collected_by, encoded, collected_at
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
                    ensure_ascii=False,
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
            """SELECT id,action,actor_session_id,details,timestamp,
                      previous_hash,event_hash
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


def verify_custody_chain(evidence_id: str) -> dict:
    if get_evidence(evidence_id) is None:
        raise EvidenceError("Evidence item not found")
    with connect() as conn:
        rows = conn.execute(
            """SELECT id,evidence_id,action,actor_session_id,details,timestamp,
                      previous_hash,event_hash
               FROM evidence_custody WHERE evidence_id=? ORDER BY id ASC""",
            (evidence_id,),
        ).fetchall()

    previous_hash = ZERO_HASH
    first_invalid_event_id = None
    for row in rows:
        expected_hash = _custody_event_hash(
            row["id"], row["evidence_id"], row["action"],
            row["actor_session_id"], row["details"], row["timestamp"],
            previous_hash,
        )
        if (
            row["previous_hash"] != previous_hash
            or row["event_hash"] != expected_hash
        ):
            first_invalid_event_id = row["id"]
            break
        previous_hash = row["event_hash"]

    return {
        "evidence_id": evidence_id,
        "event_count": len(rows),
        "chain_valid": bool(rows) and first_invalid_event_id is None,
        "first_invalid_event_id": first_invalid_event_id,
        "verified_at": utc_now(),
    }


def record_chain_verification(
    evidence_id: str, actor_session_id: str, result: dict
) -> None:
    """Audit chain checks separately so verification does not mutate the chain checked."""
    with connect() as conn:
        conn.execute(
            """INSERT INTO audit_events(event,device_id,details,timestamp)
               VALUES(?,NULL,?,?)""",
            (
                "evidence_custody_chain_verified",
                json.dumps(
                    {
                        "evidence_id": evidence_id,
                        "owner_session_id": actor_session_id,
                        "chain_valid": result["chain_valid"],
                        "event_count": result["event_count"],
                        "first_invalid_event_id": result["first_invalid_event_id"],
                    },
                    sort_keys=True,
                ),
                result["verified_at"],
            ),
        )
