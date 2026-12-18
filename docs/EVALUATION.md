# Evaluating Workflow Tiers

Keep every added seat accountable to real outcomes. When testing The Tarot Club on your repositories, compare tiers on matched tasks from the same base commit:

- **Tier 0 vs. Tier 1:** Does Empress + Judgment catch missed requirements or regressions worth the extra turns?
- **Tier 1 vs. Tier 2 (The Sun):** Does independent failing-test authoring catch edge cases that implementer-written tests missed?
- **Tier 3 (Parallel Sprint):** Does DAG wave parallelism + Sequential Integration Gate reduce wall-clock time without raising merge conflict rate?

## Outcome Metrics (Queryable from `$PLUGIN_DATA/ledger.sqlite`)
- Final status (`ready`, `ready_with_protected`, `needs_input`, `blocked`)
- Repair rounds used and whether **The Star** resolved Round 2 failures
- Whether **The Sun's** tests actually failed on base (`sunFailedOnBase`)
- Integration conflicts and combined-tree check pass rate
- Escaped defects discovered during human review or CI
