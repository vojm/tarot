"""Tamper-resistant evidence ledger for The Tarot Club (SQLite WAL with pure-Python JSON fallback)."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import sqlite3  # type: ignore[import-not-found]
except Exception:
    sqlite3 = None  # Windows Application Control / restricted sandbox fallback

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
    """
    Evidence store persisting runs, frozen briefs, check outputs, assessments, and events.
    Uses SQLite WAL when _sqlite3 is available, and transparently falls back to an atomic
    pure-Python JSON store when DLL policies block _sqlite3 inside sandboxed workflows.
    """

    def __init__(self, db_path: str | Path | None = None, *, force_json: bool = False) -> None:
        if db_path is None:
            base_dir = default_ledger_dir()
            base_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = base_dir / "ledger.sqlite"
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self.patches_dir = self.db_path.parent / "patches"
        self.patches_dir.mkdir(parents=True, exist_ok=True)
        self.json_path = self.db_path.with_suffix(".json")
        self.backend = "json" if (force_json or sqlite3 is None) else "sqlite"
        self.conn = None

        if self.backend == "sqlite":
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
        else:
            if not self.json_path.exists():
                self._save_json({"runs": {}, "briefs": [], "checks": [], "assessments": [], "events": []})

    def _load_json(self) -> dict[str, Any]:
        if not self.json_path.exists():
            return {"runs": {}, "briefs": [], "checks": [], "assessments": [], "events": []}
        try:
            return json.loads(self.json_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"runs": {}, "briefs": [], "checks": [], "assessments": [], "events": []}

    def _save_json(self, state: dict[str, Any]) -> None:
        tmp = self.json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        os.replace(tmp, self.json_path)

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
        safe_obj = redact_text(objective)
        if self.backend == "sqlite" and self.conn is not None:
            with self.conn:
                self.conn.execute(
                    """
                    INSERT INTO runs(run_id, conversation_id, repo_root, kind, tier, objective, status,
                                     base_revision, candidate_tree_hash, created_at, updated_at, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, 'running', ?, NULL, ?, ?, '{}')
                    """,
                    (rid, conversation_id, str(repo_root), kind, tier, safe_obj, base_revision, now, now),
                )
        else:
            state = self._load_json()
            state["runs"][rid] = {
                "run_id": rid,
                "conversation_id": conversation_id,
                "repo_root": str(repo_root),
                "kind": kind,
                "tier": tier,
                "objective": safe_obj,
                "status": "running",
                "base_revision": base_revision,
                "candidate_tree_hash": None,
                "created_at": now,
                "updated_at": now,
                "payload": {},
            }
            self._save_json(state)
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
        if self.backend == "sqlite" and self.conn is not None:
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
        else:
            state = self._load_json()
            rec = state["runs"].get(run_id)
            if not rec:
                return
            rec["status"] = status
            if tier is not None:
                rec["tier"] = tier
            if candidate_tree_hash is not None:
                rec["candidate_tree_hash"] = candidate_tree_hash
            rec["updated_at"] = now
            if payload is not None:
                rec["payload"] = redact_obj(payload)
            self._save_json(state)

    def record_brief(self, run_id: str, brief: dict[str, Any]) -> None:
        now = utc_now()
        safe = redact_obj(brief)
        if self.backend == "sqlite" and self.conn is not None:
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
        else:
            state = self._load_json()
            state["briefs"].append({"run_id": run_id, "created_at": now, **safe})
            self._save_json(state)
        self.log_event("brief.recorded", {"digest": safe["digest"], "status": safe["status"], "tier": safe["tier"]}, run_id=run_id)

    def record_check(
        self,
        repo_root: str,
        check: dict[str, Any],
        run_id: str | None = None,
        conversation_id: str | None = None,
    ) -> None:
        now = utc_now()
        entry = {
            "run_id": run_id,
            "conversation_id": conversation_id,
            "repo_root": str(repo_root),
            "checkNumber": int(check.get("checkNumber", 0)),
            "command": redact_obj(check.get("command", [])),
            "exitCode": int(check.get("exitCode", -1)),
            "treeHash": str(check.get("treeHash", "")),
            "mutatedWorkspace": bool(check.get("mutatedWorkspace")),
            "durationMs": int(check.get("durationMs", 0)),
            "stdout": redact_text(str(check.get("stdout", ""))[-40_000:]),
            "stderr": redact_text(str(check.get("stderr", ""))[-20_000:]),
            "createdAt": now,
        }
        if self.backend == "sqlite" and self.conn is not None:
            with self.conn:
                self.conn.execute(
                    """
                    INSERT INTO checks(run_id, conversation_id, repo_root, check_number, command_json,
                                       exit_code, tree_hash, mutated, duration_ms, stdout, stderr, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry["run_id"],
                        entry["conversation_id"],
                        entry["repo_root"],
                        entry["checkNumber"],
                        json.dumps(entry["command"]),
                        entry["exitCode"],
                        entry["treeHash"],
                        1 if entry["mutatedWorkspace"] else 0,
                        entry["durationMs"],
                        entry["stdout"],
                        entry["stderr"],
                        entry["createdAt"],
                    ),
                )
        else:
            state = self._load_json()
            state["checks"].append(entry)
            self._save_json(state)

    def record_assessment(self, run_id: str, evidence: dict[str, Any]) -> None:
        now = utc_now()
        safe = redact_obj(evidence)
        if self.backend == "sqlite" and self.conn is not None:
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
        else:
            state = self._load_json()
            state["assessments"].append({"run_id": run_id, "created_at": now, **safe})
            self._save_json(state)
        self.log_event(
            "judgment.recorded",
            {"verdict": safe["verdict"], "supported": safe["supported"], "treeHash": safe["candidateTreeHash"]},
            run_id=run_id,
        )

    def log_event(self, event_type: str, payload: dict[str, Any], run_id: str | None = None) -> None:
        now = utc_now()
        safe = redact_obj(payload)
        if self.backend == "sqlite" and self.conn is not None:
            with self.conn:
                self.conn.execute(
                    "INSERT INTO events(run_id, event_type, created_at, payload_json) VALUES (?, ?, ?, ?)",
                    (run_id, event_type, now, json.dumps(safe)),
                )
        else:
            state = self._load_json()
            state["events"].append({"run_id": run_id, "event_type": event_type, "created_at": now, "payload": safe})
            self._save_json(state)

    def save_patch_artifact(self, run_id: str, patch_text: str, suffix: str = "patch") -> Path:
        out = self.patches_dir / f"{run_id}.{suffix}"
        out.write_text(patch_text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
        return out

    def is_active_conversation(self, conversation_id: str) -> bool:
        return self.latest_active_run(conversation_id) is not None

    def latest_active_run(self, conversation_id: str) -> dict[str, Any] | None:
        if self.backend == "sqlite" and self.conn is not None:
            row = self.conn.execute(
                "SELECT * FROM runs WHERE conversation_id=? AND status='running' ORDER BY updated_at DESC LIMIT 1",
                (conversation_id,),
            ).fetchone()
            return dict(row) if row else None
        state = self._load_json()
        matches = [
            r for r in state["runs"].values()
            if r.get("conversation_id") == conversation_id and r.get("status") == "running"
        ]
        if not matches:
            return None
        matches.sort(key=lambda r: r.get("updated_at", ""), reverse=True)
        return dict(matches[0])

    def latest_checks_for_tree(self, repo_root: str, tree_hash: str) -> list[dict[str, Any]]:
        if self.backend == "sqlite" and self.conn is not None:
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
        state = self._load_json()
        return [
            {
                "checkNumber": c["checkNumber"],
                "command": c["command"],
                "exitCode": c["exitCode"],
                "treeHash": c["treeHash"],
                "mutatedWorkspace": c["mutatedWorkspace"],
                "durationMs": c["durationMs"],
                "stdout": c["stdout"],
                "stderr": c["stderr"],
                "createdAt": c["createdAt"],
            }
            for c in state["checks"]
            if c.get("repo_root") == str(repo_root) and c.get("treeHash") == tree_hash
        ]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        if self.backend == "sqlite" and self.conn is not None:
            row = self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["payload"] = json.loads(d.pop("payload_json"))
            return d
        state = self._load_json()
        rec = state["runs"].get(run_id)
        return dict(rec) if rec else None

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None
