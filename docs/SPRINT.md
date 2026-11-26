# Sprint brief and gathering

Set the objective and permission boundaries once. Expand the objective into independently verifiable tickets, and start with the work whose dependencies are satisfied.

## Sprint brief template

- **Goal.** What user-visible outcome is worth having?
- **Workspace.** Which project and base revision are in scope?
- **Acceptance.** Which observable behaviors and configured checks establish success?
- **Allowed scope.** Which files and changes are eligible for routine work? Which require the owner's decision?
- **Budget.** How many concurrent workers and repair attempts can this sprint use?
- **Tickets.** List ticket ID, dependency IDs, specialist outputs and check evidence required.
- **Stop.** Record what to do when evidence is missing, a budget is exhausted, or an approval is pending.

## CSV export example

The World defines success as exporting every row matching the current filter across all pages, preserving header order and omitting nonmatching rows. The Empress maps those criteria to a registered test suite and asks for guidance if the export scope is unclear.

1. The Magician prepares the patch. In the proposed parallel mode, The Sun designs cases for page-two matches, no matches, and excluded rows at the same time. The current sequential loop lets the implementer propose those tests for approval.
2. Relay runs the configured checks against the candidate. Judgment reviews the tested revision with the results attached.
3. If only page one is exported, The Magician gets the failing case and a bounded repair turn. If stakeholders disagree about which rows should be exported, Justice puts the precise product decision to The World or The Fool.
4. The record contains the patch, revision, criteria, recorded check results, and Judgment’s assessment per criterion. A protected proposal waits for its own decision. When a ticket is waiting for input, unrelated queued work can use Relay’s active slot.

## Gathering record

Capture the trigger, affected ticket and revision, relevant findings by seat, the selected next action and its owner, and unresolved dissent. Record exact approvals against the proposal they cover. A gathering can happen asynchronously. Use the ordinary event log for routine progress.
