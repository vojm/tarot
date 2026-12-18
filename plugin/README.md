# The Tarot Club (Antigravity Plugin)

An adaptive, zero-dependency engineering workflow built natively for Antigravity.

## Tiers
- **Tier 0 (Quick):** Single agent + repo checks. Zero workflow overhead.
- **Tier 1 (Standard):** Empress (frozen criteria) → Magician (isolated `share` workspace) → Deterministic Checks → Judgment (independent per-criterion audit).
- **Tier 2 (High-Risk):** Adds **The Sun** (writes failing adversarial tests from criteria before implementation) and **The Star** (root-cause escalation after 2 failed rounds).
- **Tier 3 (Sprint):** **The Hanged Man** splits an epic into a file-disjoint DAG, executes independent tickets in parallel, and runs a sequential **Integration Gate** on the combined branch.

## Per-Project Configuration (Optional)
Drop a `tarot.json` in any repository root to customize `checks.fast`, `checks.full`, `protectedPaths`, and `maxRounds`. Without `tarot.json`, The Tarot Club auto-detects Node, Python, Rust, Go, and Make projects.
