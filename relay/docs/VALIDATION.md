# Validation record · 26 November 2026

## Verified in the build environment

- Node.js 24.22.3 on Linux.
- All 40 automated tests passed. The original 30 cover workflow control, approvals, persistence, HTTP authentication, native transport fixtures and sandbox policy. The 10 added tests cover the Empress brief, clarification through HTTP and after restart, frozen criteria through repairs, per-criterion evidence, stale revisions, protected-change approvals, native transport schemas and quota handoff.
- Fixtures and demo agents make no real model requests. Native SDK contract tests replace provider transport and capture functions.
- Public JavaScript parses with Node's syntax checker.
- HTTP control-plane tests exercise a real local server, cookie authentication, Host/Origin rejection, and access refusal without a token.

- Built the local npm package with no lifecycle scripts or runtime dependencies, then installed it offline into a separate consumer project.
- Imported the v0.2 SDK by package name from that consumer, completed a simulated Empress ticket, and served the new dashboard controls.
- The GitHub starter includes source, tests, documentation and launchers. Create an installable package from the bundled source with `npm pack --ignore-scripts`. Runtime databases, private launch links and credentials are excluded.

## Not verified

- PowerShell scripts, Windows executable resolution, process-tree termination, UAC interactions, native Windows sandbox behavior, and actual Windows client versions.
- Real Claude/Codex subscription sign-in and real model turns. No user's subscription allowance was consumed to test this package.
- Live provider-specific usage-limit and reset reporting. Explicit signals are handled; unknown reset times require an owner retry.
- Native Windows test execution against a real repository. The sandbox probe itself must be confirmed on the laptop.
- Visual browser QA and responsive interaction. The build environment lacked a usable Chromium executable. UI source and HTTP routes were checked. Browser-level behavior remains a smoke-test item.
- Internet exposure, multi-user use, hostile code, recovery after arbitrary disk failure, and enforcement against a malicious local process running as the same OS user. These are outside this prototype's support scope.

## Windows smoke checklist

1. Run the demo with no native clients invoked. Create a normal task; inspect its simulated checks and independent review.
2. Create `[approval]`; verify no candidate changes apply until approval. Reject it, then try a fresh task and accept once.
3. Create `[quota]`; verify Codex takeover and independent review pending. Request a Claude retry and inspect its review.
4. Pause a running demo task, close/reopen the runtime, and explicitly resume the preserved task. Verify stale approvals are not reused.
5. Enable The Empress and submit `Improve the greeting [question]`. Answer the question and inspect the brief, numbered check result and per-criterion evidence. Try `[review-gap]` to see a passing check on a blocked ticket.
6. Check a narrow phone-sized browser window locally before adding private remote access.
7. Run native Doctor. Confirm both subscription auth routes and complete Codex's normal native sandbox setup.
8. Use a disposable standard-library project with a benign check. Submit a tiny change. Inspect the sandbox probe event, actual exit code, changed file, and independent review.
9. Verify a denied operation cannot reach outside the candidate. Keep important projects and production credentials out until the native boundary is understood.
10. Confirm provider extra-usage settings remain disabled. Relay does not administer provider billing settings.

Report the installed versions, error kind, task status, and redacted event details for failures. Never share auth files, dashboard tokens, or raw logs containing private code/secrets.
