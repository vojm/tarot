#!/usr/bin/env python3
"""
Antigravity PostToolUse hook: records executed commands & tree fingerprints into the
Tarot Club SQLite evidence ledger when a workspace uses tarot.json or has an active run.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.config import load_repo_config  # noqa: E402
from lib.git_ops import tree_fingerprint  # noqa: E402
from lib.ledger import EvidenceLedger  # noqa: E402


def record_post_tool_use(payload: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").lower()
    if tool_name != "run_command":
        return {}

    workspaces = payload.get("workspacePaths") or []
    cwd = payload.get("cwd")
    root_str = workspaces[0] if workspaces else cwd
    if not root_str or not Path(root_str).exists():
        return {}
    repo_root = Path(root_str).resolve()

    conversation_id = payload.get("conversationId")
    ledger = EvidenceLedger(db_path=db_path)
    try:
        active_run = ledger.latest_active_run(conversation_id) if conversation_id else None
        try:
            cfg = load_repo_config(repo_root)
            has_cfg = cfg.has_explicit_config
        except Exception:
            has_cfg = False

        if not active_run and not has_cfg:
            return {}

        args = tool_call.get("args") or {}
        cmd_line = str(args.get("CommandLine") or args.get("command") or "").strip()
        if not cmd_line:
            return {}

        error_msg = str(payload.get("error") or "")
        exit_code = 1 if error_msg else 0
        t_hash = tree_fingerprint(repo_root)

        ledger.record_check(
            repo_root=str(repo_root),
            check={
                "checkNumber": 0,
                "command": [cmd_line],
                "exitCode": exit_code,
                "treeHash": t_hash,
                "mutatedWorkspace": False,
                "durationMs": 0,
                "stdout": "",
                "stderr": error_msg,
            },
            run_id=active_run["run_id"] if active_run else None,
            conversation_id=conversation_id,
        )
    finally:
        ledger.close()
    return {}


def main() -> int:
    raw = sys.stdin.read()
    if raw.strip():
        try:
            payload = json.loads(raw)
            record_post_tool_use(payload)
        except Exception:
            pass
    print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
