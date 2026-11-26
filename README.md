# The Tarot Club

A proposed sprint workflow for local coding agents, built around Agent Relay. Give the team a goal, let specialists pick up scoped work, and come back to tested changes and the decisions that need you.

**Status.** [Agent Relay v0.2](relay/README.md) runs a sequential loop with checkpoints, an approval inbox, and a local dashboard. Opt in to **The Empress** on any ticket to prepare acceptance criteria, pause for unresolved decisions, and see review evidence per criterion. Parallel sprint scheduling and gathering views are designs. Live Windows and subscription-client behavior still needs verification.

```mermaid
flowchart TD
    F["The Fool · goal and authority"] --> W["The World · sprint brief"]
    W --> E["Empress · brief and verification plan"]
    E --> R["Agent Relay · queue and policy"]
    R --> M["Magician · scoped change"]
    R --> S["Sun · independent checks"]
    M --> V["Sandbox · test candidate"]
    S --> V
    V --> J["Judgment · reviewed revision"]
    J -->|Evidence complete| O["Candidate for inspection"]
    J -->|Decision needed| G["Justice · gathering"]
    G -->|Consequential action| F
    G -->|Scoped next step| R
```

An ordinary Relay ticket uses one implementer, configured checks, and an independent reviewer. The Empress adds one planning turn when a brief needs development. Judgment returns evidence for each criterion in the review it already performs. The proposed Club sprint mode would schedule independent tickets together and assign additional seats when they have distinct work.

## Explore or try the project

| Start here | What you’ll find |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | System, ticket loop, and quota handoff diagrams |
| [Role contracts](docs/ROLES.md) | Eleven seats, individual outputs, and decision rights |
| [Sprint brief](docs/SPRINT.md) | A reusable brief plus a worked CSV export ticket |
| [Delivery coverage](docs/DELIVERY.md) | Development stages covered today and the gaps to close |
| [Evaluation](docs/EVALUATION.md) | A baseline comparison, outcome record, and adoption criteria |
| [Roadmap](docs/ROADMAP.md) | What exists today and what to ship next |
| [GitHub setup](docs/GITHUB.md) | Publish a private repository and keep a reviewable change history |

To explore the baseline on Windows, install Node 22.13 or newer and open **`relay/Start-Demo.cmd`**. It prints a private local dashboard link. The demo uses simulated agent replies and checks and makes no model requests. The bundled source is also an [importable Node library](relay/README.md#import-the-library).

Start a task with **The Empress** checked and use `Improve the greeting [question]` to try a clarification. Answer the question in task details, then inspect the frozen brief and Judgment’s revision evidence.

## Inspiration

[Department of Internal Arguments](https://github.com/ChiefGyk3D/department-of-internal-arguments) separates reusable roles from domain context. [Scrum Around and Find Out](https://github.com/ChiefGyk3D/scrum-around-and-find-out) links work to a board and revises routing based on observed results. This repository applies those ideas to a local runner with persistent state and explicit approval boundaries. The meeting theme comes from *Lord of Mysteries*.
