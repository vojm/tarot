# Repository Configuration (`tarot.json`)

`tarot.json` is optional. Without it, Tarot auto-detects Node (`npm`/`pnpm`/`yarn`), Python (`pytest`/`unittest`), Rust (`cargo`), Go (`go`), and Make (`make test`).

Add `tarot.json` to your repository root to customize check speeds, protected boundaries, model tiering, and parallel Sun execution:

```json
{
  "checks": {
    "fast": [
      ["npm", "run", "typecheck"],
      ["npm", "test"]
    ],
    "full": [
      ["npm", "run", "typecheck"],
      ["npm", "test"],
      ["npm", "run", "lint"]
    ]
  },
  "protectedPaths": [
    "src/auth",
    "src/billing",
    "migrations"
  ],
  "maxRounds": 3,
  "strictPolicy": true,
  "parallelSun": true,
  "models": {
    "empressTier1": "flash",
    "empressTier2": "inherit",
    "hangedMan": "flash",
    "magician": "inherit",
    "sun": "inherit",
    "star": "inherit",
    "judgmentTier1": "flash",
    "judgmentTier2": "inherit"
  },
  "integrationBranchPrefix": "tarot/sprint-"
}
```

## Fields

| Field | Default | Meaning |
| --- | --- | --- |
| `checks.fast` | Auto-detected | Fast feedback commands The Magician can run iteratively during implementation. |
| `checks.full` | Auto-detected | Authoritative numbered check commands (`1..N`) run deterministically before Judgment. |
| `protectedPaths` | `[]` | Repo-relative path prefixes that trigger **The Fool** approval (`force_ask` interactively, `ready_with_protected` in workflows). |
| `maxRounds` | `3` | Maximum repair rounds (`1–6`). On Round 2 failure, **The Star** is automatically summoned before Round 3. |
| `strictPolicy` | `true` | When `true`, `policy_gate.py` prompts on protected paths even during interactive sessions in this repo. |
| `parallelSun` | `true` | On Tier 2, runs **The Sun** and **The Magician** concurrently in separate detached worktrees right after The Empress freezes the contract. Set `false` for sequential Sun → Magician. |
| `models` | Tiered (`flash` for Tier 1 scoping/review & Hanged Man; `inherit` for coding & Tier 2) | Optional map of seat → Antigravity model tier (`"inherit"`, `"flash"`, `"flash_lite"`, `"pro"`). Supports `"empress"` / `"judgment"` shorthand keys. |
| `integrationBranchPrefix` | `"tarot/sprint-"` | Prefix for Tier 3 sprint integration branches. |
