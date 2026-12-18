# Repository Configuration (`tarot.json`)

`tarot.json` is optional. Without it, The Tarot Club auto-detects Node (`npm`/`pnpm`/`yarn`), Python (`pytest`/`unittest`), Rust (`cargo`), Go (`go`), and Make (`make test`).

Add `tarot.json` to your repository root to customize check speeds, protected boundaries, and repair limits:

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
  "integrationBranchPrefix": "tarot/sprint-"
}
```

## Fields

| Field | Default | Meaning |
| --- | --- | --- |
| `checks.fast` | Auto-detected | Fast feedback commands The Magician can run iteratively during implementation. |
| `checks.full` | Auto-detected | Authoritative numbered check commands (`1..N`) run deterministically before Judgment. |
| `protectedPaths` | `[]` | Repo-relative path prefixes that trigger **The Fool** approval (`force_ask` interactively, separated into `protectedPatch` in workflows). |
| `maxRounds` | `3` | Maximum repair rounds (`1–6`). On Round 2 failure, **The Star** is automatically summoned before Round 3. |
| `strictPolicy` | `true` | When `true`, `policy_gate.py` prompts on protected paths even during interactive sessions in this repo. |
| `integrationBranchPrefix` | `"tarot/sprint-"` | Prefix for Tier 3 sprint integration branches. |
