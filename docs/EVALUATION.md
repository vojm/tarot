# Evaluate workflow changes

Compare the sequential Relay baseline with one change at a time, such as having a separate QA role draft checks while the implementer works. Use the same starting revision, acceptance criteria, permissions, fixtures and success checks for each arm. Keep provider usage and model versions in the record when known.

## First comparison

- **Baseline.** Implement → configured checks → independent review.
- **Variant.** The Empress opt-in loop with a prepared brief and per-criterion evidence. In a later experiment, compare it with dedicated QA design started during implementation.
- **Cases.** Use disposable copies of the CSV export example with pagination, a simple header fix, and an unrelated ready ticket during a blocked approval. Use matched cases or start each arm from a fresh copy.
- **Score.** Judge the final candidate against fixed requirements and an independent check. Measure active time and human waiting separately. Count time spent drafting briefs, answering questions, maintaining checks, and reviewing evidence, alongside model turns.
- **Decision.** Adopt the change only if the added complexity buys measurable improvement on the tested workload. Record regressions and report how many cases ran.

## Outcome record template

| Field | Record |
| --- | --- |
| Run and variant | Date, task ID, workflow version, baseline or variant, simulation or native |
| Inputs | Base revision, acceptance criteria, model clients and versions, check commands |
| Result | Accepted candidate, blocked, cancelled, or rejected with reason |
| Evidence | Candidate revision, check exit codes, review findings, escaped defects discovered later |
| Cost and flow | Elapsed time, waiting time, model turns, repair rounds, handoffs, human interventions |
| Decision | Keep, revise, or remove the workflow change, with evidence |

No comparative performance measurements have been recorded in this starter. The baseline software test suite verifies mechanisms using simulations and fixture transports. Keep benchmark data separate from functional test counts.
