#!/usr/bin/env python3
"""
Antigravity Stop hook: prevents finishing an active Tarot Club run with unverified edits.

Safety guarantees:
- Immediately allows stop when continuationActive is True (never loops).
- Only inspects normal turn completions (terminationReason == "NO_TOOL_CALL").
- No-op outside active Tarot Club runs.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.git_ops import tree_fingerprint  # noqa: E402
from lib.ledger import EvidenceLedger  # noqa: E402


def evaluate_stop(payload: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    if payload.get("continuationActive"):
        return {"decision": "allow"}
    if payload.get("terminationReason") not in (None, "", "NO_TOOL_CALL"):
        return {"decision": "allow"}

    conversation_id = payload.get("conversationId")
    if not conversation_id:
        return {"decision": "allow"}

    ledger = EvidenceLedger(db_path=db_path)
    try:
        active = ledger.latest_active_run(conversation_id)
        if not active:
            return {"decision": "allow"}
        repo_root = Path(active["repo_root"])
        if not repo_root.exists():
            return {"decision": "allow"}

        current_hash = tree_fingerprint(repo_root)
        if current_hash == active.get("base_revision"):
            return {"decision": "allow"}

        checks = ledger.latest_checks_for_tree(str(repo_root), current_hash)
        if not checks or any(c["exitCode"] != 0 for c in checks):
            return {
                "decision": "continue",
                "reason": (
                    "[Tarot Club · Stop Guard] This active Tarot Club run has workspace edits "
                    "without passing recorded checks on the current tree hash. Run verification "
                    "and report the exact evidence (or explicitly mark the run blocked) before stopping."
                ),
            }
        return {"decision": "allow"}
    finally:
        ledger.close()


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        print(json.dumps({"decision": "allow"}))
        return 0
    try:
        payload = json.loads(raw)
        result = evaluate_stop(payload)
    except Exception:
        result = {"decision": "allow"}

    clean = {"decision": result.get("decision", "allow")}
    if result.get("reason"):
        clean["reason"] = str(result["reason"])
    print(json.dumps(clean))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
