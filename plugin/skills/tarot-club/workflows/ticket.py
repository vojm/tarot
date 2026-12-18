"""Antigravity run_workflow entrypoint for Tier 1–2 Tarot tickets."""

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

from lib.engine import run_ticket_workflow  # noqa: E402

repo_dir = args.get("repoDir") or (WORKSPACES[0] if WORKSPACES else ".")
objective = str(args.get("objective") or "").strip()
if not objective:
    raise ValueError("Args.objective is required for ticket.py.")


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


result = await run_ticket_workflow(
    repo_dir=repo_dir,
    objective=objective,
    guidance=args.get("guidance") or [],
    tier_hint=int(args.get("tierHint", 1)),
    conversation_id=args.get("conversationId") or CONVERSATION_ID,
    agent_fn=_run_agent,
    parallel_fn=parallel,
    phase_fn=phase,
    log_fn=log,
)

# Print compact JSON summary (avoid dumping giant raw patches into workflow stdout; patchFile holds the full diff)
printable = {k: v for k, v in result.items() if k != "patch"}
if result.get("patch"):
    printable["patchBytes"] = len(result["patch"].encode("utf-8"))
print(json.dumps(printable, indent=2))
