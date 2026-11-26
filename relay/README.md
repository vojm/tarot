# Agent Relay · local prototype v0.2

A small importable Node.js library, interactive setup wizard, and browser dashboard for a Claude-first / Codex-validation workflow. This is a working prototype, not the earlier prerequisite-only Windows starter kit.

**Start in demo mode.** It exercises the same queue, checkpoints, permission gates, persistence, and dashboard while substituting simulated agents and simulated test results. It makes no model calls and executes no project commands.

## Start on your Windows laptop

You already have Git, Node, Codex, and Claude Code installed. This package does not reinstall them. It needs **Node 22.13 or newer** (current Node LTS recommended). It has no npm runtime dependencies or build step.

1. Extract this folder somewhere permanent.
2. Double-click **Start-Demo.cmd**.
3. Open the private launch link printed in the terminal. Keep that terminal running.
4. Click **New task** and select the demo greeting project.

Demo exercises:

| Objective | What it demonstrates |
| --- | --- |
| `Improve the greeting` | Claude implementation → configured checks → Codex review |
| `Improve the greeting [approval]` | A test-file change waits for an exact owner decision |
| `Improve the greeting [quota]` | Claude exhausts its simulated allowance; Codex takes over; independent review waits until you click Claude's **Request retry** |
| `Improve the greeting [question]` with **The Empress** checked | A question pauses the ticket. **Answer and resume** prepares a new brief and continues the run. |
| `Improve the greeting [coverage-gap]` with **The Empress** checked | A missing verification plan blocks implementation. |
| `Improve the greeting [review-gap]` with **The Empress** checked | A successful check can coexist with a specific criterion that remains unsupported. |

Every page is marked **DEMO · NO MODEL CALLS**, and simulated results are labelled. The demo source is `AgentRelayDemoProject` under your user folder; each task changes a separate copy. The sample is created only when that folder is absent.

From a terminal, the equivalent is:

```powershell
node bin/relay.mjs demo
```

## Connect native clients

Live adapters are implemented but have **not been run against your Windows installation or your subscriptions**. Start with a small disposable project using standard-library checks, not important or hostile code.

1. Sign in through each native client's own login: `codex` with your ChatGPT account; `claude` with your paid Claude account. No credentials are imported into Relay.
2. In the providers' own settings, disable extra usage, auto-recharge, or other paid overage if your requirement is strictly no additional spend. Relay refuses API-key/custom-provider environment variables and checks native auth modes, but **cannot guarantee $0 if an account itself permits credit/extra-usage consumption**. Subscription work still uses your allowance.
3. Run the wizard:

```powershell
node bin/relay.mjs init
```

Enter an original project folder, a name, and the exact validation argv, for example `["node", "--test"]`. Confirm that command is authorized. The wizard writes `relay.json` and does not install or execute agent work.

4. Run diagnostics:

```powershell
node bin/relay.mjs doctor
```

Doctor reads versions, supported Claude restrictions, native subscription authentication, and Codex Windows sandbox readiness. It does not run a model task or establish that the sandbox handles every attack. Complete Codex's normal interactive Windows sandbox setup if necessary; Relay never falls back to unrestricted checks.

5. Start:

```powershell
node bin/relay.mjs start
```

Alternatively, run `Setup.ps1` through PowerShell to perform the wizard and diagnostics, then use **Start-Relay.cmd**. Nothing needs to run as Administrator; native sandbox installation may separately require an OS-approved setup through Codex.

If a CLI installed outside PATH is not detected, set absolute native paths in `relay.json`:

```json
"native": {
  "cliPaths": {
    "claude": "C:/path/to/claude.exe",
    "codex": "C:/path/to/codex.exe"
  }
}
```

The standard npm Codex shim is resolved to its JavaScript entrypoint. Arbitrary batch programs are not executed via a shell. Other unusual shims are deliberately unsupported. Claude needs a recent native version supporting `--restricted`, `--safe-mode`, JSON output, and the documented tool restrictions; older versions fail instead of silently dropping controls.

## What the application actually does

- Copies allowed project files into an independent baseline and task workspace. It does not modify the original, commit, push, merge, publish, or deploy.
- Sends a bounded text context packet to the selected native agent. Agents return a validated JSON proposal or review, not arbitrary executable instructions.
- Applies ordinary source changes in the task copy. Deletions, test changes, dependency manifests, infrastructure/operational files, unknown types, and configured protected paths wait for approval of the exact batch.
- Runs only the project's owner-configured argv checks through Codex's `command/exec` sandbox. Before checks it attempts a harmless outside-workspace write; the check command is refused unless that write is denied. Network access is configured off. There is no unsandboxed execution fallback.
- Asks the other agent to review bounded baseline-to-candidate file evidence, current context, and actual recorded check results. Omitted evidence is listed explicitly. A task with no configured checks is never labelled ready.
- Repairs failed checks or review findings up to a bounded round limit. It does not have unrestricted agent-to-agent discussion loops.
- Supports a one-off future start time, a local queue, task guidance, pause, cancel, explicit resume, and persistent activity history.

### Delivery assurance with The Empress

Use **The Empress** on a task with an incomplete brief or uncertain verification. It adds a read-only model turn against the original snapshot. Each numbered criterion calls for a configured check, a specific inspection, or explicitly missing evidence. The phase can pause before code is written. Answer a question in the task view to re-queue it with your guidance. Other queued work remains eligible while it waits.

The brief is frozen for implementation and repair rounds. Fresh owner guidance triggers a fresh brief and expires a pending change approval. The reviewer assesses each criterion against the actual diff and recorded checks for the exact candidate. A missing assessment or unsupported criterion keeps the task from ready. The dashboard shows the plan, questions, check numbers, review evidence, and whether the candidate differs from the reviewed snapshot.

A check number is a reference to a configured argv. An exit code alone does not establish that a particular test case ran. Tests proposed or changed in the candidate still require the existing approval gate. The evidence summary is assembled by Relay from the brief, check results and independent review.

### Ownership and quota handoffs

Claude is the preferred implementer. Codex normally runs checks and provides an independent review. On an explicit Claude usage-limit signal, Codex can implement. Ordinary network, authentication, and protocol errors block the task instead of being misreported as quota exhaustion.

If Claude becomes available while Codex is repairing, ownership changes only after the current phase stops. Claude first reviews the backup delta, then resumes implementation. If Codex completes while Claude is unavailable, the task stays **independent review pending** rather than approving itself.

Explicit future reset timestamps can wake a waiting agent. If a vendor response has no reliable machine-readable reset, it remains unavailable until **Request retry**. The button requests a probe on the next scheduled call; it does not assert that quota has reset. This version does not scrape account pages or private usage endpoints, purchase capacity, or switch to an API key. Real installed-client quota reporting must be verified before relying on unattended return-to-Claude behavior.

### Intervening

Messages take effect at the next checkpoint. A new message during generation supersedes that response before its proposal can apply. A message while a change approval waits expires the old approval and pauses for a new plan. **Pause** and **Cancel** terminate the active adapter process and wait before releasing the single active-worker slot. Already applied candidate changes remain in the isolated workspace.

Closing the browser does not stop work. Closing the runtime terminal does. Keep the laptop awake and online; screen-off is fine. Automatic Windows startup, remote phone access, recurring schedules, and OS notifications are not configured in this version.

## Import the library

The library is real and included; this package is **not published on npm**. From the source folder:

```js
import { createWorkflow, startDashboard } from './src/index.mjs';

const workflow = await createWorkflow({
  mode: 'demo', // explicitly change to native only after the smoke checks
  dataDir: 'C:/AgentRelayState', // outside your projects
  maxRounds: 3,
});

const project = workflow.registerProject({
  name: 'My app',
  directory: 'C:/projects/my-app',
  checks: [['node', '--test']],
  checksConfirmed: true,
  protectedPaths: ['src/auth', 'migrations'],
  contextFiles: ['README.md', 'src/index.mjs'],
});

workflow.on('event', event => console.log(event.type));
const dashboard = await startDashboard(workflow);
console.log(dashboard.launchUrl); // keep private

workflow.enqueue({
  projectId: project.id,
  objective: 'Improve the greeting while preserving the public export.',
  assurance: true, // optional Empress brief and criterion evidence
});
```

For embedding in another project, run `npm pack --ignore-scripts` in this folder, then install the resulting archive in your application with `npm install <path-to-that-file>`. Import from `@random-side-hobby/agent-relay`. `examples/embed.mjs` contains a runnable example. TypeScript declarations are included. The SDK is currently in-process: the application importing it must stay alive. The CLI owns that lifecycle when using the dashboard. A separate daemon/client SDK split is a future extension.

Leave `assurance` off for the original implement, check, and review path. Custom adapters that opt in should handle phase `brief` with a `BriefReply` and add `assessments` to the independent review when the input includes `assuranceBrief`. Read `workflow.inspect(taskId).assurance` for the recorded plan and evidence.

The public operations include `registerProject`, `enqueue`, `state`, `inspect`, `message`, `pause`, `resume`, `decide`, `setAvailable`, and `close`. Only one runtime may own a state directory. Run separate state directories for independent instances.

## Data, checks, and prototype limits

- State, events, proposal decisions, and task metadata use local SQLite with WAL and full synchronous writes. Candidate files, baselines, and pre-apply checkpoints are stored beside it. Native state defaults to `~/.agent-relay`; demo state is `~/.agent-relay-demo`.
- Interrupted tasks and pending approvals require explicit resume/replanning after restart. Old approvals expire. A crashed batch may have applied some candidate files; the retained baseline and checkpoint allow inspection. File writes and database records are not one atomic filesystem transaction.
- Context is bounded to approximately 160,000 text characters, with an omission list. Whole-file replacement proposals are capped at 12 files and 128 KB per file. This is a focused-task prototype, not a large-repository autonomous agent.
- Snapshots cap projects at 1,000 included files / 20 MB, with a 1 MB file limit. Credentials, agent configuration, hidden directories, symlinks/junctions, installed dependencies, generated outputs, and caches are excluded or refused. A project depending on those files may need a different worker arrangement.
- Dependency installation is not automated. Checks need available tooling or a deliberately prepared candidate environment. Start with small standard-library projects. Network-requiring checks will fail; Relay does not weaken the sandbox to make them pass.
- Configured checks execute project code, even if their argv looks harmless. Use trusted projects. The sandbox probe proves only one write boundary, not all read/network restrictions or hostile-code containment. This is not a hardened service for untrusted tenants.
- Native clients still authenticate and perform their own housekeeping. Claude is run with tools and MCP denied plus restricted/safe modes and hooks disabled through explicit settings. Managed device policy may affect client behavior. There is no native Windows OS sandbox around the Claude client process itself.
- Dashboard access requires a private launch token, exchanged for an HttpOnly SameSite cookie. It binds to `127.0.0.1` and checks Host/Origin. It has no arbitrary shell terminal or source-project apply endpoint. Do not publish it directly to the Internet.
- Activity includes file contents, prompts, results, and paths. Keep state private. Log redaction is best effort; do not place secrets in project context. Tasks send selected context to the providers through the native clients.
- `relay.json` project entries are registered on first start. The runtime's project registry is the effective saved configuration; current task settings are frozen at enqueue. Register a revised project through Environment to use different checks or boundaries for new tasks. Existing tasks do not inherit later settings.
- This is an unpublished personal prototype with an undecided release license (`UNLICENSED`), not an established third-party package. Nothing has been deployed or published.

## Tests and validation

```powershell
node --test test/*.test.mjs
```

Tests use simulations and fixture transports, with no real provider requests. They cover handoffs, review independence, exact/stale/rejected approvals, path escapes, instructions during generation, process interruption, scheduling, recovery, authentication routes, sandbox gating, and dashboard access controls.

See [docs/VALIDATION.md](docs/VALIDATION.md) for what has and has not been verified, and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for extension points. The next required milestone is a real Windows smoke run with your installed native clients, using a disposable project.
