import json
import os
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import AUDIT_DB_FILE


def _get_connection() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(str(AUDIT_DB_FILE)), exist_ok=True)
    conn = sqlite3.connect(str(AUDIT_DB_FILE))
    conn.row_factory = sqlite3.Row
    return conn


def _init_db():
    conn = _get_connection()
    cur = conn.cursor()

    # Main audits table
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS audits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            regulation_name TEXT NOT NULL,
            mode TEXT,
            audit_json TEXT NOT NULL,
            deployment_json TEXT,
            rbi_source_files TEXT
        )
        """
    )

    # Approvals table for HITL stages (impact, implementation, remediation, promotion, etc.)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS approvals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            stage TEXT NOT NULL,
            role TEXT NOT NULL,
            user_name TEXT,
            regulation_name TEXT,
            audit_id INTEGER,
            mode TEXT,
            notes_json TEXT,
            FOREIGN KEY(audit_id) REFERENCES audits(id)
        )
        """
    )

    conn.commit()
    conn.close()


_init_db()


def _to_json_str(obj: Any) -> str:
    """
    Safely convert Python objects to JSON strings.

    - Handles pathlib.Path, datetime, etc. by converting them to str.
    - Never raises; falls back to str(obj) on failure.
    """
    try:
        return json.dumps(obj, ensure_ascii=False, default=str)
    except Exception:
        return json.dumps(str(obj), ensure_ascii=False)


def save_audit_record(
    regulation_name: str,
    audit_data: Any,
    deployment_result: Any,
    mode: Optional[str] = None,
    rbi_source_files: Optional[List[str]] = None,
) -> int:
    """
    Save an audit record and return its numeric ID.

    - regulation_name: logical topic/bundle (e.g. "kyc", "transaction_limits").
    - audit_data: JSON-like dict describing the run (from prompts.get_deployment_summary_prompt).
    - deployment_result: JSON-like dict with test summary, etc.
    - mode: "strict" or "smart".
    - rbi_source_files: list of RBI PDF names used as evidence.
    """
    conn = _get_connection()
    cur = conn.cursor()

    created_at = datetime.utcnow().isoformat() + "Z"
    audit_json_str = _to_json_str(audit_data)
    deployment_json_str = _to_json_str(deployment_result)
    rbi_sources_str = _to_json_str(rbi_source_files or [])

    cur.execute(
        """
        INSERT INTO audits (created_at, regulation_name, mode, audit_json, deployment_json, rbi_source_files)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            created_at,
            regulation_name,
            mode,
            audit_json_str,
            deployment_json_str,
            rbi_sources_str,
        ),
    )
    audit_id = cur.lastrowid
    conn.commit()
    conn.close()
    return int(audit_id)


def list_audit_records(limit: int = 20) -> List[Dict[str, Any]]:
    """
    Return a summary list of recent audit records, newest first.

    Each item has:
      - id
      - created_at
      - regulation_name
      - mode
    """
    conn = _get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, created_at, regulation_name, mode
        FROM audits
        ORDER BY id DESC
        LIMIT ?
        """,
        (limit,),
    )
    rows = cur.fetchall()
    conn.close()

    results: List[Dict[str, Any]] = []
    for r in rows:
        results.append(
            {
                "id": r["id"],
                "created_at": r["created_at"],
                "regulation_name": r["regulation_name"],
                "mode": r["mode"],
            }
        )
    return results


def get_audit_record(audit_id: int) -> Dict[str, Any]:
    """
    Return full detail for a given audit record ID.

    Includes both raw JSON strings and parsed versions (best-effort).
    """
    conn = _get_connection()
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, created_at, regulation_name, mode, audit_json, deployment_json, rbi_source_files
        FROM audits
        WHERE id = ?
        """,
        (audit_id,),
    )
    row = cur.fetchone()
    conn.close()

    if row is None:
        return {}

    audit_json_str = row["audit_json"] or ""
    deployment_json_str = row["deployment_json"] or ""
    rbi_sources_str = row["rbi_source_files"] or "[]"

    try:
        audit_json_parsed = json.loads(audit_json_str)
    except Exception:
        audit_json_parsed = None

    try:
        deployment_json_parsed = json.loads(deployment_json_str)
    except Exception:
        deployment_json_parsed = None

    try:
        rbi_sources_parsed = json.loads(rbi_sources_str)
    except Exception:
        rbi_sources_parsed = []

    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "regulation_name": row["regulation_name"],
        "mode": row["mode"],
        "audit_json": audit_json_str,
        "deployment_json": deployment_json_str,
        "audit_json_parsed": audit_json_parsed,
        "deployment_json_parsed": deployment_json_parsed,
        "rbi_source_files": rbi_sources_parsed,
    }


def record_approval(
    stage: str,
    role: str,
    user_name: Optional[str],
    regulation_name: Optional[str] = None,
    audit_id: Optional[int] = None,
    mode: Optional[str] = None,
    notes: Optional[Dict[str, Any]] = None,
) -> int:
    """
    Record a human approval/decision event for a given stage.

    - stage: e.g. "impact_analysis", "implementation", "remediation", "promotion"
    - role: "Compliance Manager", "Project Delivery Manager", "Engineering Team", etc.
    - user_name: free-text name from the UI, if provided.
    - regulation_name: optional, useful if audit_id is not yet known.
    - audit_id: link to a row in `audits` table, if available.
    - mode: "strict" or "smart" if relevant.
    - notes: arbitrary JSON-serializable dict with extra metadata.
    """
    conn = _get_connection()
    cur = conn.cursor()

    created_at = datetime.utcnow().isoformat() + "Z"
    notes_json_str = _to_json_str(notes or {})

    cur.execute(
        """
        INSERT INTO approvals (created_at, stage, role, user_name, regulation_name, audit_id, mode, notes_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            created_at,
            stage,
            role,
            user_name,
            regulation_name,
            audit_id,
            mode,
            notes_json_str,
        ),
    )
    approval_id = cur.lastrowid
    conn.commit()
    conn.close()
    return int(approval_id)








