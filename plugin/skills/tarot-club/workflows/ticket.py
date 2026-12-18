"""Antigravity run_workflow entrypoint for Tier 1–2 Tarot Club tickets."""

from __future__ import annotations

import json
import sys
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.engine import run_ticket_workflow  # noqa: E402

repo_dir = args.get("repoDir") or (WORKSPACES[0] if WORKSPACES else ".")
objective = str(args.get("objective") or "").strip()
if not objective:
    raise ValueError("Args.objective is required for ticket.py.")


async def _run_agent(prompt, schema, role, type_name="self", workspace="inherit", model="inherit"):
    return await agent(
        prompt,
        schema=schema,
        role=role,
        type_name=type_name,
        workspace=workspace,
        model=model,
    )


result = await run_ticket_workflow(
    repo_dir=repo_dir,
    objective=objective,
    guidance=args.get("guidance") or [],
    tier_hint=int(args.get("tierHint", 1)),
    conversation_id=args.get("conversationId") or CONVERSATION_ID,
    agent_fn=_run_agent,
    phase_fn=phase,
    log_fn=log,
)

# Print compact JSON summary (avoid dumping giant raw patches into workflow stdout; patchFile holds the full diff)
printable = {k: v for k, v in result.items() if k != "patch"}
if result.get("patch"):
    printable["patchBytes"] = len(result["patch"].encode("utf-8"))
print(json.dumps(printable, indent=2))
