"""Tamper-resistant SQLite WAL evidence ledger for The Tarot Club."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SECRET_RE_LIST = (
    (re.compile(r"\b(?:sk|sess|ghp|gho|glpat)-[A-Za-z0-9_-]{12,}\b"), "[REDACTED]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._~-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (
        re.compile(r"((?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)\s*[=:]\s*)[^\s,;\"']+", re.IGNORECASE),
        r"\1[REDACTED]",
    ),
)


def redact_text(value: str) -> str:
    text = str(value)
    for pattern, repl in SECRET_RE_LIST:
        text = pattern.sub(repl, text)
    return text


def redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact_obj(v) for v in value]
    if isinstance(value, dict):
        return {k: redact_obj(v) for k, v in value.items()}
    return value


def default_ledger_dir() -> Path:
    plugin_data = os.environ.get("PLUGIN_DATA")
    if plugin_data:
        return Path(plugin_data)
    return Path.home() / ".gemini" / "tarot-club"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EvidenceLedger:
    """SQLite WAL ledger storing runs, frozen briefs, check outputs, assessments, and events."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        if db_path is None:
            base_dir = default_ledger_dir()
            base_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = base_dir / "ledger.sqlite"
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.patches_dir = self.db_path.parent / "patches"
        self.patches_dir.mkdir(parents=True, exist_ok=True)

        self.conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(
            """
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            PRAGMA busy_timeout=5000;

            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                conversation_id TEXT,
                repo_root TEXT NOT NULL,
                kind TEXT NOT NULL,
                tier INTEGER NOT NULL,
                objective TEXT NOT NULL,
                status TEXT NOT NULL,
                base_revision TEXT,
                candidate_tree_hash TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS briefs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                digest TEXT NOT NULL,
                input_digest TEXT NOT NULL,
                base_revision TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT,
                conversation_id TEXT,
                repo_root TEXT NOT NULL,
                check_number INTEGER NOT NULL,
                command_json TEXT NOT NULL,
                exit_code INTEGER NOT NULL,
                tree_hash TEXT NOT NULL,
                mutated INTEGER NOT NULL,
                duration_ms INTEGER NOT NULL,
                stdout TEXT NOT NULL,
                stderr TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS assessments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                brief_digest TEXT NOT NULL,
                tree_hash TEXT NOT NULL,
                verdict TEXT NOT NULL,
                supported INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT,
                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            """
        )

    def start_run(
        self,
        repo_root: str,
        kind: str,
        tier: int,
        objective: str,
        base_revision: str,
        conversation_id: str | None = None,
        run_id: str | None = None,
    ) -> str:
        rid = run_id or uuid.uuid4().hex[:12]
        now = utc_now()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO runs(run_id, conversation_id, repo_root, kind, tier, objective, status,
                                 base_revision, candidate_tree_hash, created_at, updated_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, 'running', ?, NULL, ?, ?, '{}')
                """,
                (rid, conversation_id, str(repo_root), kind, tier, redact_text(objective), base_revision, now, now),
            )
        self.log_event("run.started", {"kind": kind, "tier": tier, "baseRevision": base_revision}, run_id=rid)
        return rid

    def update_run(
        self,
        run_id: str,
        status: str,
        tier: int | None = None,
        candidate_tree_hash: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        now = utc_now()
        row = self.conn.execute("SELECT tier, candidate_tree_hash, payload_json FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return
        new_tier = row["tier"] if tier is None else tier
        new_hash = row["candidate_tree_hash"] if candidate_tree_hash is None else candidate_tree_hash
        new_payload = row["payload_json"] if payload is None else json.dumps(redact_obj(payload))
        with self.conn:
            self.conn.execute(
                """
                UPDATE runs
                SET status=?, tier=?, candidate_tree_hash=?, updated_at=?, payload_json=?
                WHERE run_id=?
                """,
                (status, new_tier, new_hash, now, new_payload, run_id),
            )

    def record_brief(self, run_id: str, brief: dict[str, Any]) -> None:
        now = utc_now()
        safe = redact_obj(brief)
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO briefs(run_id, digest, input_digest, base_revision, status, created_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    safe["digest"],
                    safe["inputDigest"],
                    safe["baseRevision"],
                    safe["status"],
                    now,
                    json.dumps(safe),
                ),
            )
        self.log_event("brief.recorded", {"digest": safe["digest"], "status": safe["status"], "tier": safe["tier"]}, run_id=run_id)

    def record_check(
        self,
        repo_root: str,
        check: dict[str, Any],
        run_id: str | None = None,
        conversation_id: str | None = None,
    ) -> None:
        now = utc_now()
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO checks(run_id, conversation_id, repo_root, check_number, command_json,
                                   exit_code, tree_hash, mutated, duration_ms, stdout, stderr, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    conversation_id,
                    str(repo_root),
                    int(check.get("checkNumber", 0)),
                    json.dumps(redact_obj(check.get("command", []))),
                    int(check.get("exitCode", -1)),
                    str(check.get("treeHash", "")),
                    1 if check.get("mutatedWorkspace") else 0,
                    int(check.get("durationMs", 0)),
                    redact_text(str(check.get("stdout", ""))[-40_000:]),
                    redact_text(str(check.get("stderr", ""))[-20_000:]),
                    now,
                ),
            )

    def record_assessment(self, run_id: str, evidence: dict[str, Any]) -> None:
        now = utc_now()
        safe = redact_obj(evidence)
        with self.conn:
            self.conn.execute(
                """
                INSERT INTO assessments(run_id, brief_digest, tree_hash, verdict, supported, created_at, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    safe["briefDigest"],
                    safe["candidateTreeHash"],
                    safe["verdict"],
                    1 if safe["supported"] else 0,
                    now,
                    json.dumps(safe),
                ),
            )
        self.log_event(
            "judgment.recorded",
            {"verdict": safe["verdict"], "supported": safe["supported"], "treeHash": safe["candidateTreeHash"]},
            run_id=run_id,
        )

    def log_event(self, event_type: str, payload: dict[str, Any], run_id: str | None = None) -> None:
        now = utc_now()
        with self.conn:
            self.conn.execute(
                "INSERT INTO events(run_id, event_type, created_at, payload_json) VALUES (?, ?, ?, ?)",
                (run_id, event_type, now, json.dumps(redact_obj(payload))),
            )

    def save_patch_artifact(self, run_id: str, patch_text: str, suffix: str = "patch") -> Path:
        out = self.patches_dir / f"{run_id}.{suffix}"
        out.write_text(patch_text, encoding="utf-8")
        return out

    def is_active_conversation(self, conversation_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM runs WHERE conversation_id=? AND status='running' LIMIT 1",
            (conversation_id,),
        ).fetchone()
        return row is not None

    def latest_active_run(self, conversation_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM runs WHERE conversation_id=? AND status='running' ORDER BY updated_at DESC LIMIT 1",
            (conversation_id,),
        ).fetchone()
        return dict(row) if row else None

    def latest_checks_for_tree(self, repo_root: str, tree_hash: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT check_number, command_json, exit_code, tree_hash, mutated, duration_ms, stdout, stderr, created_at
            FROM checks
            WHERE repo_root=? AND tree_hash=?
            ORDER BY id ASC
            """,
            (str(repo_root), tree_hash),
        ).fetchall()
        return [
            {
                "checkNumber": r["check_number"],
                "command": json.loads(r["command_json"]),
                "exitCode": r["exit_code"],
                "treeHash": r["tree_hash"],
                "mutatedWorkspace": bool(r["mutated"]),
                "durationMs": r["duration_ms"],
                "stdout": r["stdout"],
                "stderr": r["stderr"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["payload"] = json.loads(d.pop("payload_json"))
        return d

    def close(self) -> None:
        self.conn.close()
