# Architecture

## System

The repo guide provides conventions and test commands. The runner prepares the candidate workspace, sends a scoped brief to the selected client, and applies only allowed changes. The dashboard reads the runner’s state and is where you intervene.

```mermaid
flowchart TD
    H["The Fool · intent and approvals"] <-->|Decisions and findings| D["Dashboard · local control"]
    D <-->|Task state and events| R["Relay · scheduler and approval checks"]
    P["Project · instructions and check commands"] --> R
    R <-->|Scoped proposal or review| A["Claude and Codex clients"]
    R -->|Allowed changes| W["Isolated candidate copy"]
    W -->|Exact revision| T["Sandbox · configured checks"]
    T -->|Exit code and output| R
    R <-->|Queue and checkpoint| S["SQLite · state and audit trail"]
```

The runtime has a single active task, local adapter contracts, candidate copies, event storage and exact proposal approvals. See its [implementation notes](../relay/docs/ARCHITECTURE.md) and [validation record](../relay/docs/VALIDATION.md). The proposed sprint scheduler would add dependencies, explicit worker capacity and one writer per candidate. Process access and approved commands stay enforced at the runner boundary.

## Delivery assurance in v0.2

```mermaid
flowchart TD
    B["Empress · criteria and evidence plan"] --> P{"Brief ready?"}
    P -->|Question| Q["Owner · product guidance"]
    Q --> B
    P -->|Coverage gap| H["Blocked · show gap"]
    P -->|Ready| M["Magician · isolated candidate"]
    M --> C["Relay · run configured checks"]
    C -->|Successful| J["Judgment · assess each criterion"]
    J -->|Supported| E["Evidence for exact revision"]
    C -->|Needs repair| M
    J -->|Needs repair| M
    J -->|Insufficient| H
```

The brief binds the recorded guidance, original snapshot, configured checks, and criteria. Repairs retain the brief. New owner guidance requires a new brief and invalidates pending proposal approvals. When a criterion cites a configured check, Relay links the recorded result by check number. Judgment must supply evidence for every criterion. Ready still means a candidate for inspection.

## Proposed parallel sprint ticket loop

In the proposed Club mode, drafting checks can start before implementation finishes. The review applies to the revision that the checks actually ran against. A material product decision or policy gate pauses the affected ticket. Independent ready work stays eligible.

```mermaid
flowchart TD
    B["Empress · prepare criteria"] --> M["Magician · candidate patch"]
    B --> S["Sun · checks and edge cases"]
    M --> P{"Relay · allowed change?"}
    P -->|Approval required| F["Fool · exact decision"]
    F -->|Approved and current| V["Sandbox · verify revision"]
    F -->|Rejected or stale| H["Ticket paused"]
    P -->|Allowed| V
    S --> V
    V -->|Failed with budget left| M
    V -->|Passed| J["Judgment · independent review"]
    V -->|Repair limit reached| H
    J -->|Needs scoped repair| M
    J -->|Decision needed| I["Justice · gathering"]
    J -->|Review complete| O["Ready for inspection"]
```

The runner validates policy before applying a protected change. Proposed checks from an agent go through the same policy as other changes. A changed revision invalidates the corresponding old evidence in Empress mode. Final integration and deployment are separate owner workflows.

## Handoff at a checkpoint

```mermaid
sequenceDiagram
    participant C as Claude
    participant R as Relay
    participant X as Codex
    C-->>R: Explicit usage limit
    R->>R: Persist checkpoint and end active turn
    R->>X: Send goal, diff, checks and next step
    X-->>R: Return bounded change proposal
    R->>R: Apply under policy and verify
    R->>C: Once available, review backup delta
    C-->>R: Review findings and remaining work
```

The receiver gets the objective, acceptance criteria, base and candidate identifiers, focused diff, check results, open findings, and next action. A handoff waits until the previous worker stops. Unknown quota resets remain queued for a user retry. If the backup completes implementation while the primary is unavailable, independent review stays pending.
