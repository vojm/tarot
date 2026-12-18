# Role Contracts

To keep latency and prompt overhead proportional to real-world work, the original 11 conceptual seats are distilled into **4 core seats** and **3 on-demand specialists** (each backed by a strict JSON contract in `plugin/lib/contracts.py` and prompt file in `plugin/skills/tarot-club/references/seats/`).

## Core Seats

| Seat | Agent Type | Decision / Output |
| --- | --- | --- |
| **The Fool** | Human (You) | Sets intent, answers Empress clarifications, approves protected diffs (`ready_with_protected`), and owns final merge/release. |
| **The Empress** | `research` (read-only) | Classifies work tier (`0–3`), surfaces unresolved product questions (`needs_input`), and freezes observable criteria `AC1..ACn` mapped to numbered checks or inspection targets. |
| **The Magician** | `self` (`workspace="share"`) | Full tool-using implementer. Iterates with fast checks in isolation and emits unified patches (`patch` / `protectedPatch`). |
| **Judgment** | `research` (read-only) | Independent fresh-context auditor. Scores every frozen criterion `AC1..ACn` (`supported`, `failed`, `insufficient`) against the actual diff and ledger check records. |

## On-Demand Specialists

| Seat | Trigger | Decision / Output |
| --- | --- | --- |
| **The Sun** | Tier 2 (High-Risk) | Runs before implementation seeing *only* the codebase and Empress brief. Produces failing regression/edge-case tests verified to fail on base HEAD. |
| **The Star** | Round 2 Failure | Summoned automatically before Round 3 to stop blind retry loops. Returns root-cause analysis, concrete file evidence, and a focused repair plan. |
| **The Hanged Man** | Tier 3 (Sprint) | Decomposes a multi-ticket epic into an acyclic dependency DAG with disjoint `ownedPaths` for safe parallel execution. |

*The original conceptual seats **The World**, **Justice**, **The Hermit**, and **The Moon** are intentionally absorbed into The Fool/Empress, the deterministic workflow engine, Antigravity's built-in `research` subagent, and `tarot.json` repo configuration.*
