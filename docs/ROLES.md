# Role contracts

The seats are reusable instructions and output contracts. Relay assigns a client when a ticket needs the work. Only evidence and context relevant to that role travels with the brief.

| Seat | Decision or output |
| --- | --- |
| **The Fool** | The human overseer. Sets scope and operating boundaries, and decides whether a consequential action may proceed on the named revision. |
| **The World** | Product Owner. Orders the backlog and supplies observable acceptance criteria. Resolves product choices within the approved sprint scope. |
| **The Empress** | Delivery Assurance. Turns a rough request into a scoped brief, maps criteria to configured checks or inspection, and surfaces gaps or product questions. Relay combines the frozen brief and Judgment’s findings into the evidence view. |
| **Justice** | Scrum Master. Calls a gathering for unresolved blockers, asks who can resolve each one, and records the decision or remaining disagreement. |
| **The Hanged Man** | Technical planner. Compares designs, identifies dependencies and failure cases, and proposes work that can be separated safely. |
| **The Magician** | Implementer. Produces a scoped patch and checkpoint. Claude is the preferred client. Codex takes over on an explicit Claude usage limit. |
| **The Sun** | QA specialist. Derives edge cases independently from the criteria. Returns the proposed checks and interprets recorded results. |
| **The Hermit** | Researcher. Returns source-backed findings and uncertainty for a specific question. |
| **The Moon** | Build and environment specialist. Diagnoses setup and fixture differences and proposes reproducibility improvements. |
| **The Star** | Debugger. Returns a reproducible failure, the suspected cause, and a focused repair brief. |
| **Judgment** | Independent reviewer. Checks the tested revision and returns ready, needs changes, or needs a decision with supporting evidence. |

Standing project instructions describe repo conventions. Each dispatch adds the ticket ID, base revision, allowed scope, relevant artifacts, and expected result. A finding should name an observable failure or an inspection target. Preserve competing findings in the record and resolve them with a test or a documented decision.

Relay is the authority on allowed actions, ownership and state transitions. The human decides protected actions. If Codex implements a patch, another eligible agent must review it before it can become ready. Releases and external writes follow the project owner’s normal approval process.

## The Empress in Relay

The Empress is an opt-in briefing phase on the same Claude/Codex adapters. Her inputs are the objective, owner guidance, original snapshot context, and numbered configured checks. She returns a brief, its criteria and verification plan, and any open questions. Her contract has no file operations.

The World or the owner resolves product choices. The Sun can design better tests in a future dedicated phase. Today the implementer can propose a regression test through the protected-change gate. Judgment assesses the fixed criteria independently. A criterion its reviewer marks unsupported blocks readiness even if checks pass.
