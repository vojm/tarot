# Architecture (Antigravity-Native v1.0)

The Tarot Club runs as a self-contained **Antigravity Plugin** ([`plugin/`](../plugin/)) with zero third-party runtime dependencies.

## Component Authority

| Component | Path | Authority |
| --- | --- | --- |
| **Plugin Manifest & Rules** | `plugin/plugin.json`, `plugin/rules/AGENTS.md` | Discovery metadata and minimal always-on guardrails |
| **Policy Gate (`PreToolUse`)** | `plugin/hooks/policy_gate.py` | Hard-denies credential/secret writes globally; enforces `force_ask` on protected paths when `tarot.json` or an active run is present |
| **Evidence Recorder (`PostToolUse`)** | `plugin/hooks/evidence_ledger.py` | Records executed commands, exit codes, and git tree hashes into SQLite |
| **Stop Guard (`Stop`)** | `plugin/hooks/stop_guard.py` | Prevents ending an active Tarot run with unverified workspace edits (respects `continuationActive` so it never loops) |
| **Config & Risk Policy** | `plugin/lib/config.py` | Loads `tarot.json` or auto-detects Node/Python/Rust/Go/Make `fast` & `full` checks; classifies path risk |
| **Contracts & DAG Validator** | `plugin/lib/contracts.py` | Enforces JSON schemas, `AC1..ACn` coverage, check-number binding, cycle rejection, and wave overlap splitting |
| **Git & Integration Gate** | `plugin/lib/git_ops.py` | Full tree fingerprinting (including `.github/`), isolated detached-worktree verification, and sequential sprint integration |
| **Evidence Ledger** | `plugin/lib/ledger.py` | SQLite WAL database (`$PLUGIN_DATA/ledger.sqlite`) with secret redaction |
| **Workflow Engine** | `plugin/lib/engine.py`, `workflows/ticket.py`, `workflows/sprint.py` | Drives Tier 1–2 tickets and Tier 3 parallel DAG sprints via Antigravity `run_workflow` |

## Why Isolated Workspaces + Deterministic Verification

- Writing seats (**The Magician**, **The Sun**) run with full native tool access inside ephemeral `workspace="share"` workspaces, so real repository dependencies (`node_modules`, `.venv`, Cargo/Go caches) and surgical diffs work out of the box.
- Before any candidate reaches **Judgment**, the workflow engine applies the patch in a clean detached git worktree, computes the exact `tree_fingerprint`, executes `checks.full` directly (`shell=False`), audits every touched diff header against `classify_path_risk`, and writes check outcomes into SQLite.
- **Judgment** runs as a fresh-context read-only `research` agent. Even if Judgment returns `verdict: "complete"`, `assemble_evidence()` downgrades any criterion to `"insufficient"` if its mapped check is missing, mutated the workspace, or failed on that exact candidate tree hash.

## Tier 3 Sequential Integration Gate

Parallel workers never write to the same branch. `validate_sprint_dag()` splits tickets with overlapping `ownedPaths` into separate waves. After parallel waves complete, `integrate_sprint_patches()` creates a clean integration branch (`tarot/sprint-<id>`), applies verified patches one commit at a time in topological order, isolates any conflicting ticket cleanly without corrupting already-applied commits, and re-runs `checks.full` on the combined tree.
