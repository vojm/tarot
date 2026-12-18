# The Tarot Club — Operating Guardrails

- **Never fabricate verification:** Never claim a test, build, or lint check passed unless you ran it on the current revision and observed exit code `0`.
- **Match ceremony to risk:** For trivial 1-file tweaks (Tier 0), do not invoke heavyweight multi-agent pipelines. Activate the `tarot-club` skill for structured feature work (Tier 1), high-risk changes (Tier 2), or multi-ticket sprints (Tier 3), or whenever the user asks for a Tarot Club workflow.
- **Respect protected boundaries:** Never write secrets or credential files (`.env`, private keys). When a repository declares `tarot.json` or an active Tarot Club run is underway, deletions, test edits, dependency manifests, CI/infra changes, and custom `protectedPaths` require explicit approval from **The Fool** (the user).
- **Keep evidence tied to the exact revision:** If files change after checks or Judgment ran, treat prior evidence as stale and re-verify before declaring work ready.
