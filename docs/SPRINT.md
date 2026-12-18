# Tier 3 Sprint DAG & Integration Gate

For multi-ticket epics, invoke the `tarot-club` skill at **Tier 3** (which dispatches `workflows/sprint.py`).

## Execution Flow
1. **Decomposition (`The Hanged Man`):** Inspects the repository and produces 1–12 tickets (`T1..Tn`) with `dependsOn`, `tier` (`1` or `2`), `ownedPaths`, and `acceptanceHints`.
2. **Deterministic Wave Scheduling (`validate_sprint_dag`):**
   - Rejects dependency cycles and unknown dependencies.
   - Groups dependency-ready tickets into waves.
   - Automatically splits any tickets with overlapping `ownedPaths` into separate sequential sub-waves so concurrent workers never race on the same files.
3. **Parallel Isolated Workers:** Each runnable ticket in a wave executes `run_ticket_workflow` concurrently in its own `workspace="share"`. Tickets whose upstream dependency blocked or paused for `needs_input` become `blocked_dependency` without stalling unrelated work.
4. **Sequential Integration Gate (`integrate_sprint_patches`):**
   - Checks out a clean integration branch (`tarot/sprint-<id>`) in a temporary worktree.
   - Applies each verified ticket patch sequentially as an individual commit (`tarot(T1): ...`).
   - Isolates any conflicting patch cleanly (rolling back only that ticket and skipping its dependents) without corrupting already-applied commits.
   - Runs `checks.full` on the **combined integrated tree** and records results in the SQLite evidence ledger.
