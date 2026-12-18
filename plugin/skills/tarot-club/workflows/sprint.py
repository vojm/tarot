"""Antigravity run_workflow entrypoint for Tier 3 Tarot Club parallel sprints."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.engine import run_sprint_workflow  # noqa: E402

repo_dir = args.get("repoDir") or (WORKSPACES[0] if WORKSPACES else ".")
goal = str(args.get("goal") or "").strip()
if not goal:
    raise ValueError("Args.goal is required for sprint.py.")


async def _run_agent(prompt, schema, role, type_name="self", workspace="inherit", model="inherit"):
    return await agent(
        prompt,
        schema=schema,
        role=role,
        type_name=type_name,
        workspace=workspace,
        model=model,
    )


result = await run_sprint_workflow(
    repo_dir=repo_dir,
    goal=goal,
    guidance=args.get("guidance") or [],
    conversation_id=args.get("conversationId") or CONVERSATION_ID,
    agent_fn=_run_agent,
    parallel_fn=parallel,
    phase_fn=phase,
    log_fn=log,
)

# Trim large raw patches from printed JSON; each ticket's patchFile is saved in the ledger patches directory.
compact_tickets = {}
for tid, tres in result["tickets"].items():
    compact_tickets[tid] = {k: v for k, v in tres.items() if k != "patch"}
result["tickets"] = compact_tickets
print(json.dumps(result, indent=2))
