---
name: tarot-club
description: >-
  Adaptive multi-tier coding workflow for real repositories (Tier 0 Quick, Tier 1 Standard,
  Tier 2 High-Risk with adversarial tests, Tier 3 Parallel Sprint DAG with sequential
  integration gate). Use when the user asks to run a Tarot Club ticket or sprint, wants
  frozen acceptance criteria (The Empress) and independent per-criterion verification (Judgment),
  or wants parallel isolated execution across multiple tickets.
---

# The Tarot Club Workflow

Run the **smallest intensity tier** that safely verifies the work. Never burn multi-agent turns on a 2-line fix, and never skip independent verification on meaningful changes.

## Step 1: Pick the Intensity Tier

If the user specified a tier (`Tier 0`, `Tier 1`, `Tier 2`, `Tier 3`, or `sprint`), honor it. Otherwise classify quickly:

- **Tier 0 (Quick):** Single trivial tweak (typo, copy change, obvious 1-file config/style edit with clear behavior).
  - **Do NOT run `run_workflow`.** Edit directly, run the repo's relevant check command, report the exact exit code and concise diff.
- **Tier 1 (Standard Ticket):** Normal feature, refactor, or bugfix spanning one coherent change.
  - Dispatch `workflows/ticket.py` with `tierHint: 1`.
- **Tier 2 (High-Risk Ticket):** Security, auth, billing, migrations, subtle regressions, concurrency, or critical bugfixes.
  - Dispatch `workflows/ticket.py` with `tierHint: 2` (activates **The Sun** to write failing regression tests from criteria *before* implementation).
- **Tier 3 (Parallel Sprint):** Multi-ticket epic or large multi-module goal that decomposes into independent workstreams.
  - Dispatch `workflows/sprint.py` (**The Hanged Man** DAG → parallel isolated Tier 1/2 workers → sequential **Integration Gate**).

Read [tarot-config.md](./references/tarot-config.md) if the user wants to configure `tarot.json` for a repository.

## Step 2: Run the Workflow

Locate the absolute path of this skill directory's `workflows/ticket.py` (or `workflows/sprint.py`) and invoke `run_workflow`:

### Tier 1–2 Ticket
```text
run_workflow(
  ScriptPath="<abs-path-to-plugin>/skills/tarot-club/workflows/ticket.py",
  Description="Tarot Club Ticket: <short goal>",
  Args={
    "objective": "<user's full goal>",
    "guidance": [],
    "tierHint": 1,
    "repoDir": "<workspace-root>",
    "conversationId": "<current-conversation-id>"
  }
)
```

### Tier 3 Sprint
```text
run_workflow(
  ScriptPath="<abs-path-to-plugin>/skills/tarot-club/workflows/sprint.py",
  Description="Tarot Club Sprint: <short epic>",
  Args={
    "goal": "<sprint goal>",
    "guidance": [],
    "repoDir": "<workspace-root>",
    "conversationId": "<current-conversation-id>"
  }
)
```

## Step 3: Handle Outcomes with The Fool (User)

Inspect the structured JSON printed by the workflow:

1. **`status == "needs_input"` (The Empress paused for a product decision):**
   - Present The Empress's questions cleanly to the user (use `ask_question` when options are clear, or plain text for open choices).
   - Once answered, re-run `ticket.py` passing the user's answers in `Args.guidance`.
2. **`status == "ready_with_protected"` (Verified, but contains protected changes):**
   - Show the exact `protectedPatch` diff, the protected file list, and the per-criterion **Judgment Evidence Table**.
   - Ask **The Fool** explicitly before applying the protected patch to the working tree or integration branch.
3. **`status == "ready"` (All criteria `supported`, all mapped checks exit `0`):**
   - Present the concise summary, the per-criterion Evidence Table (`AC1..ACn`, check exit codes, Judgment evidence), and the exact branch/patch path ready for review or application.
   - Ask if the user wants the verified patch applied to their current working tree (for `ticket.py`) or checked out on the integration branch (for `sprint.py`).
4. **`status == "blocked"`:**
   - Show the exact blocker (uncovered criteria, failed/insufficient assessment, Star root-cause diagnosis, or integration conflict) so the user can decide next steps without guessing.
