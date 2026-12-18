#!/usr/bin/env python3
"""
Antigravity PreToolUse policy gate for The Tarot Club.

Global-plugin friendly design:
- Always DENIES writes to obvious credential/secret files (.env, private keys, .ssh, .aws).
- Always ALLOWS writes inside Antigravity's artifactDirectoryPath (plans, walkthroughs, scratch)
  unless the filename matches a forbidden secret pattern.
- Enforces FORCE_ASK on protected project paths (tests, deps, CI/infra, deletions,
  tarot.json protectedPaths) when the workspace opts in via tarot.json OR has an active
  Tarot Club run in the ledger—keeping casual non-Tarot sessions completely friction-free.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.config import FORBIDDEN_PATH_RE, classify_path_risk, load_repo_config  # noqa: E402

DANGEROUS_SHELL_RE = re.compile(
    r"(?:^|[;&|]\s*)(?:"
    r"git\s+push\s+.*(?:--force|-f)\b"
    r"|git\s+reset\s+--hard\b"
    r"|rm\s+-rf\s+/(?:\s|$)"
    r"|Remove-Item\s+.*-Recurse.*-Force\s+[A-Za-z]:\\(?:\s|$)"
    r")",
    re.IGNORECASE,
)


def _has_active_tarot_run(conversation_id: str | None) -> bool:
    if not conversation_id:
        return False
    try:
        from lib.ledger import EvidenceLedger

        ledger = EvidenceLedger()
        try:
            return ledger.is_active_conversation(conversation_id)
        finally:
            ledger.close()
    except Exception:
        return False


def _is_under(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _find_matching_workspace(target_str: str, payload: dict[str, Any]) -> Path | None:
    workspaces = [Path(w) for w in (payload.get("workspacePaths") or []) if w]
    cwd = payload.get("cwd")
    if cwd and not workspaces:
        workspaces = [Path(cwd)]

    target_p = Path(target_str)
    if target_p.is_absolute():
        for ws in workspaces:
            if ws.exists() and _is_under(target_p, ws):
                return ws.resolve()
        return workspaces[0].resolve() if workspaces and workspaces[0].exists() else None
    return workspaces[0].resolve() if workspaces and workspaces[0].exists() else None


def evaluate_pre_tool_use(payload: dict[str, Any]) -> dict[str, Any]:
    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name") or "").lower()
    args = tool_call.get("args") or {}
    conversation_id = payload.get("conversationId")

    if tool_name in ("edit_file", "write_file", "multi_replace_file_content", "replace_file_content"):
        target_path = str(args.get("Path") or args.get("TargetFile") or args.get("path") or "")
        if not target_path:
            return {"decision": "allow"}

        norm_raw = target_path.replace("\\", "/")
        if FORBIDDEN_PATH_RE.search(norm_raw):
            return {
                "decision": "deny",
                "reason": f"[Tarot Club Policy] Credential, secret, or git-internal path is forbidden: {target_path}",
            }

        artifact_dir = payload.get("artifactDirectoryPath")
        if artifact_dir and Path(target_path).is_absolute() and _is_under(Path(target_path), Path(artifact_dir)):
            return {"decision": "allow"}

        repo_root = _find_matching_workspace(target_path, payload)
        if repo_root is None and Path(target_path).is_absolute():
            return {"decision": "allow"}
        cfg = None
        if repo_root:
            try:
                cfg = load_repo_config(repo_root)
            except Exception:
                cfg = None

        enforce = bool(
            (cfg and cfg.has_explicit_config and cfg.strict_policy)
            or _has_active_tarot_run(conversation_id)
        )

        # If target is an absolute path outside the workspace during a casual non-Tarot session,
        # defer to Antigravity's built-in sandbox rather than throwing a false-positive deny.
        if repo_root and Path(target_path).is_absolute() and not _is_under(Path(target_path), repo_root):
            if enforce:
                return {
                    "decision": "deny",
                    "reason": f"[Tarot Club Policy] Path escapes active workspace root: {target_path}",
                }
            return {"decision": "allow"}

        protected_prefixes = cfg.protected_paths if cfg else []
        level, reason = classify_path_risk(
            target_path,
            op="write",
            protected_paths=protected_prefixes,
            repo_root=repo_root,
        )

        if level == "deny":
            return {"decision": "deny", "reason": f"[Tarot Club Policy] {reason}"}

        if level == "protected" and enforce:
            return {
                "decision": "force_ask",
                "reason": f"[Tarot Club · The Fool Approval] {reason}",
            }
        return {"decision": "allow"}

    if tool_name == "run_command":
        cmd_line = str(args.get("CommandLine") or args.get("command") or "")
        if DANGEROUS_SHELL_RE.search(cmd_line):
            return {
                "decision": "force_ask",
                "reason": "[Tarot Club Policy] Destructive or history-rewriting command requires explicit Fool confirmation.",
            }
        return {"decision": "allow"}

    return {"decision": "allow"}


def main() -> int:
    raw = sys.stdin.read()
    if not raw.strip():
        print(json.dumps({"decision": "allow"}))
        return 0
    try:
        payload = json.loads(raw)
    except ValueError:
        print(json.dumps({"decision": "allow"}))
        return 0

    result = evaluate_pre_tool_use(payload)
    # Emit strictly allowed PreToolUse protojson keys only.
    clean = {"decision": result.get("decision", "allow")}
    if result.get("reason"):
        clean["reason"] = str(result["reason"])
    print(json.dumps(clean))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
