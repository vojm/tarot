"""Antigravity run_workflow entrypoint for Tier 3 Tarot parallel sprints."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _resolve_plugin_root() -> Path:
    if args.get("pluginRoot"):
        return Path(str(args["pluginRoot"])).resolve()
    if "__file__" in globals():
        return Path(__file__).resolve().parents[3]
    for candidate in (
        Path.home() / ".gemini" / "config" / "plugins" / "tarot-club",
        Path.home() / ".gemini" / "config" / "plugins" / "tarot",
    ):
        if (candidate / "lib" / "engine.py").is_file():
            return candidate
    raise RuntimeError("Could not locate Tarot plugin root; pass Args.pluginRoot.")


PLUGIN_ROOT = _resolve_plugin_root()
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.engine import run_sprint_workflow  # noqa: E402

repo_dir = args.get("repoDir") or (WORKSPACES[0] if WORKSPACES else ".")
goal = str(args.get("goal") or "").strip()
if not goal:
    raise ValueError("Args.goal is required for sprint.py.")


async def _run_agent(prompt, schema, role, type_name="self", workspace="inherit", model="inherit"):
    effective_ws = workspace if WORKSPACES else "inherit"
    return await agent(
        prompt,
        schema=schema,
        role=role,
        type_name=type_name,
        workspace=effective_ws,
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
