# Roadmap

| Phase | Status | Delivered |
| --- | --- | --- |
| **Phase 1 · Core Plugin & Tier 0–1** | Shipped | Zero-dependency Antigravity plugin (`plugin/`), `tarot.json` + stack auto-detection, `policy_gate.py` (`PreToolUse`), Empress/Magician/Judgment seats, and `ticket.py` workflow. |
| **Phase 2 · Hardening** | Shipped | SQLite WAL evidence ledger (`ledger.py`), `evidence_ledger.py` (`PostToolUse`), `stop_guard.py` (`Stop`), Tier 2 **The Sun** adversarial QA, and Round 2 **The Star** root-cause escalation. |
| **Phase 3 · Parallel Sprint & Integration** | Shipped (v1.0) | Tier 3 **The Hanged Man** DAG planner, automatic wave overlap splitting, `sprint.py` parallel runner, sequential Integration Gate, Windows global installer, and automated test suite. |
| **v1.1 · Speed, Parallelism & True Worktree Isolation** | Shipped (v1.1) | Parallel `The Sun \|\| The Magician` on Tier 2, per-seat model tiering (`models` in `tarot.json`), dedicated per-worker detached git worktrees with deterministic diff extraction, progressive Tier 3 wave integration, and Windows App Control JSON ledger fallback. |
| **Optional Phase 4 · MCP App Board** | Deferred | Only if needed after real usage: a lightweight MCP App side-pane reading directly from `$PLUGIN_DATA/ledger.sqlite` to inspect criteria and approve protected patches visually. |
