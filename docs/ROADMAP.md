# Roadmap

| Milestone | Evidence required |
| --- | --- |
| **Shipped in this starter** | Sequential Relay source, dashboard, checkpoints, approval queue, native adapters and simulated tests. Opt-in Empress briefs, clarification waits, and per-criterion evidence. |
| **First live Windows run** | Run the disposable-project [smoke checklist](../relay/docs/VALIDATION.md#windows-smoke-checklist). Record actual client versions, checks, sandbox result and owner approval behavior. |
| **Independent test design** | Give The Sun a separate, read-only brief. Qualify test proposals and demonstrate that they catch a known regression before the implementation is reviewed. |
| **Sprint scheduler** | Schedule two independent candidates, wait on dependencies, preserve one writer per candidate, and prove that an approval wait leaves unrelated work eligible. |
| **Gatherings and evaluation** | Show actual decisions, dissent, and evidence in the dashboard. Compare against the baseline using the [evaluation protocol](EVALUATION.md). |
| **Integration and feedback** | Connect a verified candidate to an owner-approved PR process. Add a staging smoke check and a way to turn post-release feedback into a new ticket. See [delivery coverage](DELIVERY.md). |

Suggested first GitHub issue: **Qualify one real Windows task end to end**. Acceptance requires a candidate diff, a real sandboxed check, an independent review, and one protected proposal that waits for the exact owner decision.
