# Delivery Coverage

| Stage | Authority | v1.0 Enforcement |
| --- | --- | --- |
| **Triage & Tiering** | `tarot-club` Skill & The Empress | Routes trivial tweaks to Tier 0 (no workflow overhead), standard work to Tier 1, high-risk to Tier 2, epics to Tier 3. |
| **Specification** | The Empress + `contracts.py` | Freezes `AC1..ACn` bound to `baseRevision`, guidance digest, and numbered `checks.full`. Uncovered criteria block before editing. |
| **Adversarial QA** | The Sun (Tier 2) | Authors failing tests from the brief before seeing implementation; `verify_patch_in_worktree()` records `sunFailedOnBase`. |
| **Implementation** | The Magician (`workspace="share"`) | Full tool use with real repo dependencies; `audit_touched_paths()` independently flags protected files and blocks forbidden secrets. |
| **Deterministic Verification** | `git_ops.py` + `ledger.py` | Executes exact `checks.full` argv arrays (`shell=False`) in a detached git worktree, checks workspace purity, and logs to SQLite WAL. |
| **Root-Cause Escalation** | The Star | Automatically diagnoses persistent failures after Round 2 before Round 3 runs. |
| **Independent Audit** | Judgment + `assemble_evidence()` | Requires 1-to-1 assessment of every frozen criterion; passing exit codes cannot override an `insufficient` criterion, and missing checks override `supported`. |
| **Sprint Integration** | The Hanged Man + `integrate_sprint_patches()` | Parallel wave execution with automatic overlap serialization, followed by sequential commits on `tarot/sprint-<id>` and combined-tree verification. |
| **Release & Merge** | The Fool | Protected patches (`ready_with_protected`) and final merges always wait for explicit human approval. |
