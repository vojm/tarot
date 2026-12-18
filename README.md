# The Tarot Club

An adaptive, zero-dependency engineering workflow packaged as a native **Antigravity Plugin**. Give the club a goal—it routes the work to the smallest intensity tier that safely verifies it, freezes acceptance criteria before edits, enforces protected-path boundaries, and returns independently audited patches or integrated sprint branches.

**Status (v1.1 · Antigravity-Native).** Replaces the legacy standalone `relay/` Codex/Claude CLI prototype (preserved in git history) with native Antigravity primitives: `plugin.json`, `hooks.json` (`PreToolUse`, `PostToolUse`, `Stop`), `run_workflow` Python orchestration (`ticket.py`, `sprint.py`), parallel **The Sun || The Magician** Tier 2 execution, per-seat model tiering, dedicated per-worker detached git worktrees with progressive Tier 3 wave integration, and a zero-dependency SQLite WAL / pure-Python JSON evidence ledger.

```mermaid
flowchart TD
    F["The Fool (You) · Goal & Approvals"] --> S["tarot-club Skill · Tier Router"]
    S -->|Tier 0: Quick| T0["Single Agent + Checks"]
    S -->|Tier 1–2: Ticket| E["The Empress · Frozen AC1..ACn"]
    E -->|Needs input| F
    E -->|Tier 2| Sun["The Sun · Failing Tests First"]
    E -->|Tier 1| M["The Magician · Isolated Patch"]
    Sun --> M
    M --> V["Worktree Checks + SQLite Ledger"]
    V -->|Fail Round 2| Star["The Star · Root-Cause Diagnosis"]
    Star --> M
    V -->|Pass| J["Judgment · Per-Criterion Audit"]
    J -->|All supported| O["Verified Patch / Branch"]
    S -->|Tier 3: Sprint| HM["The Hanged Man · File-Disjoint DAG"]
    HM --> Par["Parallel Isolated Workers"]
    Par --> IG["Sequential Integration Gate"]
```

## Adaptive Work Intensities

| Tier | When to Use | What Runs |
| --- | --- | --- |
| **Tier 0 · Quick** | Typos, tiny 1-file tweaks | Direct edit + repo check. Zero workflow overhead. |
| **Tier 1 · Standard** | Daily feature work & normal bugfixes | **Empress** → **Magician** (isolated) → **Checks + Ledger** → **Judgment** |
| **Tier 2 · High-Risk** | Auth, billing, migrations, subtle bugs | Adds **The Sun** (independent failing tests first) + **The Star** (root-cause escalation on Round 2 failure) |
| **Tier 3 · Sprint** | Multi-ticket epics & large refactors | **The Hanged Man** (file-disjoint DAG) → parallel Tier 1/2 workers → **Sequential Integration Gate** |

## Install on Windows (Global Antigravity Plugin)

Requires **Git** and **Python 3.8+** (`python3` on PATH). Zero npm or pip packages required.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-plugin.ps1
```

This syncs [`plugin/`](plugin/) into `%USERPROFILE%\.gemini\config\plugins\tarot-club\`. Outside Tarot Club runs (and repos without `tarot.json`), `policy_gate.py` only hard-blocks writes to credential/secret files so casual sessions stay friction-free.

Optionally add a `tarot.json` to any repository root to declare custom `checks.fast`, `checks.full`, and `protectedPaths` (see [`plugin/skills/tarot-club/references/tarot-config.md`](plugin/skills/tarot-club/references/tarot-config.md)). Without it, Node, Python, Rust, Go, and Make projects are auto-detected.

## Run Tests

```powershell
python -m unittest discover -s tests -v
```

## Documentation

| Doc | Contents |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | Plugin components, lifecycle hooks, evidence ledger, and integration gate |
| [Role contracts](docs/ROLES.md) | The 4 core seats + 3 on-demand specialists |
| [Sprint brief](docs/SPRINT.md) | Tier 3 DAG decomposition, disjoint file ownership, and sequential integration |
| [Delivery coverage](docs/DELIVERY.md) | How each stage is enforced deterministically vs. by agent review |
| [Evaluation](docs/EVALUATION.md) | Protocol for benchmarking workflow tiers against a plain baseline |
| [Roadmap](docs/ROADMAP.md) | Completed overhaul phases and optional future extensions |
