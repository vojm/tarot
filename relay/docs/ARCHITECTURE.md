# Architecture and extension points

One library implements the workflow. The CLI and browser dashboard call it; neither duplicates its task state machine.

| Module | Authority |
| --- | --- |
| `runtime.mjs` | Queue, frozen task contracts, bounded phases, ownership, approvals, handoffs, cancellation |
| `workspace.mjs` | Snapshot creation, normalized paths, proposal hashes, protected file categories, checkpointed writes |
| `store.mjs` | SQLite state/events and a single-owner process lock |
| `adapters.mjs` | Native client lifecycle, subscription auth checks, structured outputs, explicit sandboxed checks; demo substitutes |
| `assurance.mjs` | Empress and Judgment response contracts, numbered check mapping, brief digest, evidence assembly |
| `rpc.mjs`, `process.mjs` | JSON-RPC/stdio, known executable resolution, bounded output, process-tree termination |
| `server.mjs`, `public/` | Authenticated loopback HTTP control plane and browser UI |

## Why proposals instead of unrestricted agent editing

The native Windows prototype can keep Claude as the implementer without giving Claude shell access. Both agents receive context and produce structured file proposals. The host can inspect and gate every proposed file operation. Claude gets no tools; Codex generation uses read-only mode with shell tools disabled. The host applies allowed edits to independent copies.

This costs flexibility and context capacity. Future adapters may support interactive file tools, but they must preserve the same pre-execution approval boundary. A replacement runner must not default to full access or turn an unknown permission request into acceptance.

Checks are separate: the owner registers an argv vector and accepts execution of that project's code. The host invokes that exact argv through Codex's sandbox API, without letting an agent rewrite the command or grant an escalation. A negative write probe gates the real command. No `process/spawn` unsandboxed API is used.

## Adapter contract

`run({agent, phase, task, context, signal, onEvent})` returns `AgentReply`. It must return before ownership can transfer. `check({cwd, command, signal, onEvent})` returns actual exit code and captured output. `doctor()` reports diagnostics without a model turn. Quota errors use `RelayError(message, 'quota', resetAt)` only for a verified usage-limit signal. Unknown reset times remain null. Other errors block.

The demo adapter implements the same contract but labels all evidence simulated. `mode: demo` must never be represented as a tested native run. Custom adapters are trusted host code; importing one can change the security boundary and must be reviewed by the application's developer.

When opted in, `run` receives phase `brief` with the original snapshot and numbered configured checks. The response is a `BriefReply` with observable criteria and open questions. Phase `review` receives the frozen `assuranceBrief` and returns an `AssuranceReviewReply` with one assessment per criterion ID. Phase `handoff_review` keeps its ordinary contract. Both providers use phase-specific output schemas and the same read-only transport restrictions.

## State transitions

Implementation produces a proposal. A protected proposal waits for an exact decision; ordinary proposals apply inside the candidate. Successful apply produces a checkpoint and enters validation. Failed checks request another bounded implementation round. Successful checks enter independent review. A positive independent review plus configured successful checks makes the task ready for human inspection, not merged or deployed.

A primary usage limit allows the backup to implement. A returned primary reviews the backup delta before resuming a needed repair. The same agent may test its own code, but independent review remains outstanding until the other agent is available. An ambiguous provider failure is not a handoff signal.

Pause/cancel requests abort active work. The owner slot remains held until the adapter process has stopped. New owner messages are checkpointed; messages arriving during proposal generation invalidate that response before writes. Incoming messages cannot edit policy.

SQLite stores task progress, proposal hashes, check results, reviews, and audit history independently of model conversations. Crash recovery expires old approvals and interrupts tasks. It does not blindly replay external actions. There are no external publishing actions in this prototype.

An Empress ticket can remain in `waiting_clarification` across restarts. A new message re-queues it. The recorded brief digest binds the original snapshot, owner input, numbered checks, and criteria. Checks and the independent review are tied to the candidate fingerprint. If that fingerprint changes out of band, Relay blocks further progression or marks already recorded evidence stale in task details. Evidence refers to the tracked snapshot and the checks configured by the owner.

## Planned next steps

1. Qualify installed native Windows versions and subscription behavior with a disposable project.
2. Add richer context selection and proven native quota-event ingestion where supported.
3. Separate the runtime into a persistent daemon with an SDK client for cross-process embedding.
4. Add opt-in Windows startup and private remote access after lifecycle/authorization checks.
5. Support additional worker environments only when they pass the same contract and isolation tests.

## Protocol references

Native integration was checked against vendor documentation on 14 November 2026. Actual installed versions remain authoritative; unsupported protocols fail closed.

- Codex app-server: https://learn.chatgpt.com/docs/app-server
- Codex configuration: https://learn.chatgpt.com/docs/config-file/config-reference
- Codex Windows sandbox: https://learn.chatgpt.com/docs/windows/windows-sandbox
- Claude CLI: https://code.claude.com/docs/en/cli-reference
- Claude programmatic execution: https://code.claude.com/docs/en/headless
- Claude native Windows restrictions: https://code.claude.com/docs/en/setup

No third-party orchestration implementation was copied or installed. Keeping a small direct adapter layer for this prototype avoids inheriting a wrapper's permission defaults; those adapters still need vendor-version qualification.
