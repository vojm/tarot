"""Core async orchestration engine for Tier 1–2 tickets and Tier 3 parallel sprints."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any, Awaitable, Callable

from lib.config import classify_path_risk, load_repo_config
from lib.contracts import (
    EMPRESS_SCHEMA,
    HANGED_MAN_SCHEMA,
    JUDGMENT_SCHEMA,
    MAGICIAN_SCHEMA,
    STAR_SCHEMA,
    SUN_SCHEMA,
    assemble_evidence,
    validate_empress_brief,
    validate_judgment_review,
    validate_sprint_dag,
)
from lib.git_ops import integrate_sprint_patches, tree_fingerprint, verify_patch_in_worktree
from lib.ledger import EvidenceLedger

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SEATS_DIR = PLUGIN_ROOT / "skills" / "tarot-club" / "references" / "seats"

DIFF_HEADER_RE = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.MULTILINE)


def _load_seat(name: str) -> str:
    return (SEATS_DIR / f"{name}.md").read_text(encoding="utf-8")


def extract_patch_operations(patch_text: str) -> list[tuple[str, str]]:
    """Deterministically extract (op, path) tuples from a unified git diff."""
    if not patch_text or not patch_text.strip():
        return []
    ops: list[tuple[str, str]] = []
    chunks = re.split(r"(?m)^(?=diff --git )", patch_text)
    for chunk in chunks:
        if not chunk.startswith("diff --git "):
            continue
        m = DIFF_HEADER_RE.search(chunk)
        if not m:
            continue
        a_path, b_path = m.group(1), m.group(2)
        if "\n+++ /dev/null" in chunk or "\ndeleted file mode " in chunk:
            ops.append(("delete", a_path))
        else:
            ops.append(("write", b_path))
    return ops


def combine_patches(*patches: str) -> str:
    parts = [p.rstrip() + "\n" for p in patches if p and p.strip()]
    return "\n".join(parts)


def audit_touched_paths(
    patch_text: str,
    reported_paths: list[str],
    protected_prefixes: list[str],
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Return (denied_items, protected_items) across both actual diff headers and reported paths."""
    denied: list[dict[str, str]] = []
    protected: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    operations = extract_patch_operations(patch_text)
    for path_str in reported_paths:
        if not any(p == path_str for _, p in operations):
            operations.append(("write", path_str))

    for op, path_str in operations:
        key = (op, path_str)
        if key in seen:
            continue
        seen.add(key)
        level, reason = classify_path_risk(path_str, op=op, protected_paths=protected_prefixes)
        if level == "deny":
            denied.append({"op": op, "path": path_str, "reason": reason or "Denied path."})
        elif level == "protected":
            protected.append({"op": op, "path": path_str, "reason": reason or "Protected path."})
    return denied, protected


async def _default_parallel(items: list[Any], fn: Callable[[Any], Awaitable[Any]]) -> list[Any]:
    return list(await asyncio.gather(*(fn(item) for item in items)))


async def run_ticket_workflow(
    *,
    repo_dir: str | Path,
    objective: str,
    guidance: list[str] | None = None,
    tier_hint: int = 1,
    conversation_id: str | None = None,
    agent_fn: Callable[..., Awaitable[dict[str, Any]]],
    phase_fn: Callable[[str], None] = lambda _: None,
    log_fn: Callable[..., None] = lambda *_: None,
    db_path: str | Path | None = None,
    verify_fn: Callable[..., dict[str, Any]] | None = None,
    owned_paths: list[str] | None = None,
    ticket_id: str | None = None,
) -> dict[str, Any]:
    """Execute a complete Tier 1–2 Tarot Club ticket loop with deterministic verification."""
    repo_root = Path(repo_dir).resolve()
    guidance_list = [g for g in (guidance or []) if g and g.strip()]
    cfg = load_repo_config(repo_root)
    base_revision = tree_fingerprint(repo_root)
    verifier = verify_fn or verify_patch_in_worktree

    ledger = EvidenceLedger(db_path=db_path)
    run_id = ledger.start_run(
        repo_root=str(repo_root),
        kind="ticket",
        tier=tier_hint,
        objective=objective,
        base_revision=base_revision,
        conversation_id=conversation_id,
        run_id=ticket_id,
    )

    try:
        configured_checks = [{"number": idx, "command": cmd} for idx, cmd in enumerate(cfg.full_checks, start=1)]

        # ── Phase 1: The Empress ────────────────────────────────────────────
        phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Empress · Acceptance Brief")
        empress_prompt = (
            f"{_load_seat('empress')}\n\n"
            f"INPUT:\n"
            f"{json.dumps({'repoRoot': str(repo_root), 'objective': objective, 'guidance': guidance_list, 'tierHint': tier_hint, 'ownedPaths': owned_paths or [], 'detectedStack': cfg.detected_stack, 'configuredChecks': configured_checks, 'protectedPaths': cfg.protected_paths}, indent=2)}"
        )
        raw_brief = await agent_fn(
            prompt=empress_prompt,
            schema=EMPRESS_SCHEMA,
            role=f"The Empress{f' ({ticket_id})' if ticket_id else ''}",
            type_name="research",
            workspace="inherit",
            model="inherit",
        )
        brief = validate_empress_brief(
            raw=raw_brief,
            full_checks=cfg.full_checks,
            base_revision=base_revision,
            objective=objective,
            guidance=guidance_list,
        )
        ledger.record_brief(run_id, brief)
        effective_tier = max(tier_hint, brief["tier"])
        log_fn(f"Empress brief {brief['digest'][:12]}: status={brief['status']}, tier={effective_tier}, criteria={len(brief['criteria'])}")

        if brief["status"] == "needs_input":
            result = {
                "runId": run_id,
                "ticketId": ticket_id,
                "status": "needs_input",
                "tier": effective_tier,
                "brief": brief,
                "questions": brief["questions"],
            }
            ledger.update_run(run_id, "needs_input", tier=effective_tier, payload=result)
            return result

        if brief["status"] == "blocked":
            result = {
                "runId": run_id,
                "ticketId": ticket_id,
                "status": "blocked",
                "tier": effective_tier,
                "reason": "The Empress found uncovered criteria or missing configured checks.",
                "brief": brief,
            }
            ledger.update_run(run_id, "blocked", tier=effective_tier, payload=result)
            return result

        if brief["tier"] == 3 and ticket_id is None and tier_hint < 3:
            result = {
                "runId": run_id,
                "ticketId": ticket_id,
                "status": "escalate_sprint",
                "tier": 3,
                "reason": "The Empress classified this goal as a multi-ticket Tier 3 sprint. Route through sprint.py.",
                "brief": brief,
            }
            ledger.update_run(run_id, "escalate_sprint", tier=3, payload=result)
            return result

        # ── Phase 2 (Tier 2): The Sun — Adversarial QA ──────────────────────
        sun_result: dict[str, Any] | None = None
        sun_test_patch = ""
        if effective_tier >= 2:
            phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Sun · Adversarial Tests")
            sun_prompt = (
                f"{_load_seat('sun')}\n\n"
                f"INPUT:\n"
                f"{json.dumps({'repoRoot': str(repo_root), 'brief': brief, 'fastChecks': cfg.fast_checks, 'fullChecks': cfg.full_checks, 'ownedPaths': owned_paths or []}, indent=2)}"
            )
            sun_result = await agent_fn(
                prompt=sun_prompt,
                schema=SUN_SCHEMA,
                role=f"The Sun{f' ({ticket_id})' if ticket_id else ''}",
                type_name="self",
                workspace="share",
                model="inherit",
            )
            sun_test_patch = str(sun_result.get("testPatch") or "")
            ledger.log_event("sun.completed", {"testPaths": sun_result.get("testPaths", []), "coveredCriteria": sun_result.get("coveredCriteria", [])}, run_id=run_id)
            log_fn(f"The Sun drafted tests: {sun_result.get('testPaths', [])}")

        # ── Phases 3–5: Bounded Implement → Verify → Judgment (+ Star) ──────
        prior_failures: list[dict[str, Any]] = []
        star_diagnosis: dict[str, Any] | None = None
        last_evidence: dict[str, Any] | None = None
        last_diff = ""

        for round_num in range(1, cfg.max_rounds + 1):
            phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Magician · Round {round_num}/{cfg.max_rounds}")
            magician_input = {
                "repoRoot": str(repo_root),
                "round": round_num,
                "maxRounds": cfg.max_rounds,
                "brief": brief,
                "fastChecks": cfg.fast_checks,
                "protectedPaths": cfg.protected_paths,
                "ownedPaths": owned_paths or [],
                "sunTestPatch": sun_test_patch,
                "priorFailures": prior_failures[-2:],
                "starDiagnosis": star_diagnosis,
            }
            magician_prompt = f"{_load_seat('magician')}\n\nINPUT:\n{json.dumps(magician_input, indent=2)}"
            mag = await agent_fn(
                prompt=magician_prompt,
                schema=MAGICIAN_SCHEMA,
                role=f"The Magician R{round_num}{f' ({ticket_id})' if ticket_id else ''}",
                type_name="self",
                workspace="share",
                model="inherit",
            )
            ledger.log_event("magician.completed", {"round": round_num, "verdict": mag["verdict"], "touchedPaths": mag.get("touchedPaths", [])}, run_id=run_id)

            if mag["verdict"] == "blocked":
                result = {
                    "runId": run_id,
                    "ticketId": ticket_id,
                    "status": "blocked",
                    "tier": effective_tier,
                    "round": round_num,
                    "reason": mag["summary"],
                    "brief": brief,
                    "notes": mag.get("notes", []),
                }
                ledger.update_run(run_id, "blocked", tier=effective_tier, payload=result)
                return result

            combined_mag_patch = combine_patches(mag.get("patch", ""), mag.get("protectedPatch", ""))
            full_candidate_patch = combine_patches(sun_test_patch, combined_mag_patch)

            # Deterministic policy audit — never rely solely on Magician's self-reported protectedPaths
            denied_items, protected_items = audit_touched_paths(
                full_candidate_patch,
                list(mag.get("touchedPaths", [])) + list(mag.get("protectedPaths", [])),
                cfg.protected_paths,
            )
            if denied_items:
                result = {
                    "runId": run_id,
                    "ticketId": ticket_id,
                    "status": "blocked",
                    "tier": effective_tier,
                    "round": round_num,
                    "reason": f"Forbidden path touched: {denied_items[0]['reason']}",
                    "deniedPaths": denied_items,
                    "brief": brief,
                }
                ledger.update_run(run_id, "blocked", tier=effective_tier, payload=result)
                return result

            # Deterministic worktree verification & ledger recording
            phase_fn(f"{ticket_id + ': ' if ticket_id else ''}Verification Gate · Round {round_num}")
            ver = verifier(
                repo_dir=repo_root,
                patch_text=combined_mag_patch,
                full_checks=cfg.full_checks,
                test_patch_text=sun_test_patch,
            )
            for chk in ver.get("checks", []):
                ledger.record_check(str(repo_root), chk, run_id=run_id, conversation_id=conversation_id)

            checks_failed = (
                not ver.get("applied")
                or any(c["exitCode"] != 0 or c.get("mutatedWorkspace") for c in ver.get("checks", []))
            )
            last_diff = ver.get("diff") or full_candidate_patch

            if checks_failed:
                failure_rec = {
                    "round": round_num,
                    "stage": "checks",
                    "applyError": ver.get("applyError"),
                    "checks": [
                        {
                            "checkNumber": c["checkNumber"],
                            "command": c["command"],
                            "exitCode": c["exitCode"],
                            "mutatedWorkspace": c.get("mutatedWorkspace", False),
                            "stderr": c.get("stderr", "")[-4000:],
                            "stdout": c.get("stdout", "")[-4000:],
                        }
                        for c in ver.get("checks", [])
                    ],
                }
                prior_failures.append(failure_rec)
                log_fn(f"Round {round_num} checks failed (applied={ver.get('applied')}).")

                if round_num == 2 and round_num < cfg.max_rounds:
                    star_diagnosis = await _summon_star(
                        agent_fn=agent_fn,
                        phase_fn=phase_fn,
                        repo_root=repo_root,
                        brief=brief,
                        diff_text=last_diff,
                        failures=prior_failures,
                        ticket_id=ticket_id,
                    )
                    ledger.log_event("star.diagnosed", star_diagnosis, run_id=run_id)
                continue

            # ── Phase 5: Judgment — Independent Per-Criterion Audit ─────────
            phase_fn(f"{ticket_id + ': ' if ticket_id else ''}Judgment · Independent Review (R{round_num})")
            candidate_hash = ver["candidateTreeHash"]
            recorded_checks = ledger.latest_checks_for_tree(str(repo_root), candidate_hash)
            judgment_input = {
                "repoRoot": str(repo_root),
                "brief": brief,
                "candidateTreeHash": candidate_hash,
                "diff": last_diff[:120_000],
                "diffTruncated": len(last_diff) > 120_000,
                "recordedChecks": recorded_checks,
                "sunFailedOnBase": ver.get("sunFailedOnBase"),
                "protectedItems": protected_items,
            }
            judgment_prompt = f"{_load_seat('judgment')}\n\nINPUT:\n{json.dumps(judgment_input, indent=2)}"
            raw_review = await agent_fn(
                prompt=judgment_prompt,
                schema=JUDGMENT_SCHEMA,
                role=f"Judgment R{round_num}{f' ({ticket_id})' if ticket_id else ''}",
                type_name="research",
                workspace="inherit",
                model="inherit",
            )
            review = validate_judgment_review(raw_review, brief)
            evidence = assemble_evidence(
                brief=brief,
                review=review,
                recorded_checks=recorded_checks,
                candidate_tree_hash=candidate_hash,
            )
            ledger.record_assessment(run_id, evidence)
            last_evidence = evidence

            if evidence["supported"]:
                patch_path = ledger.save_patch_artifact(run_id, last_diff)
                final_status = "ready_with_protected" if protected_items else "ready"
                result = {
                    "runId": run_id,
                    "ticketId": ticket_id,
                    "status": final_status,
                    "tier": effective_tier,
                    "round": round_num,
                    "baseRevision": base_revision,
                    "candidateTreeHash": candidate_hash,
                    "brief": brief,
                    "evidence": evidence,
                    "checks": recorded_checks,
                    "patch": last_diff,
                    "patchFile": str(patch_path),
                    "protectedItems": protected_items,
                    "protectedPatch": combine_patches(sun_test_patch, mag.get("protectedPatch", "")),
                    "sunFailedOnBase": ver.get("sunFailedOnBase"),
                    "starDiagnosis": star_diagnosis,
                }
                ledger.update_run(run_id, final_status, tier=effective_tier, candidate_tree_hash=candidate_hash, payload={"patchFile": str(patch_path), "evidence": evidence})
                log_fn(f"Ticket {run_id} finished: {final_status} (round {round_num}, tree={candidate_hash[:12]})")
                return result

            if evidence["needsRepair"] and round_num < cfg.max_rounds:
                prior_failures.append({"round": round_num, "stage": "judgment", "evidence": evidence})
                log_fn(f"Judgment requested revision on round {round_num}.")
                if round_num == 2:
                    star_diagnosis = await _summon_star(
                        agent_fn=agent_fn,
                        phase_fn=phase_fn,
                        repo_root=repo_root,
                        brief=brief,
                        diff_text=last_diff,
                        failures=prior_failures,
                        ticket_id=ticket_id,
                    )
                    ledger.log_event("star.diagnosed", star_diagnosis, run_id=run_id)
                continue

            # Blocked by Judgment (insufficient evidence or explicit blocked verdict)
            result = {
                "runId": run_id,
                "ticketId": ticket_id,
                "status": "blocked",
                "tier": effective_tier,
                "round": round_num,
                "reason": "Judgment found incomplete or unsupported acceptance evidence.",
                "brief": brief,
                "evidence": evidence,
                "starDiagnosis": star_diagnosis,
            }
            ledger.update_run(run_id, "blocked", tier=effective_tier, candidate_tree_hash=candidate_hash, payload=result)
            return result

        # Exhausted repair rounds
        result = {
            "runId": run_id,
            "ticketId": ticket_id,
            "status": "blocked",
            "tier": effective_tier,
            "round": cfg.max_rounds,
            "reason": f"Repair-round limit ({cfg.max_rounds}) reached.",
            "brief": brief,
            "evidence": last_evidence,
            "priorFailures": prior_failures,
            "starDiagnosis": star_diagnosis,
        }
        ledger.update_run(run_id, "blocked", tier=effective_tier, payload=result)
        return result
    finally:
        ledger.close()


async def _summon_star(
    *,
    agent_fn: Callable[..., Awaitable[dict[str, Any]]],
    phase_fn: Callable[[str], None],
    repo_root: Path,
    brief: dict[str, Any],
    diff_text: str,
    failures: list[dict[str, Any]],
    ticket_id: str | None = None,
) -> dict[str, Any]:
    phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Star · Root-Cause Escalation")
    star_prompt = (
        f"{_load_seat('star')}\n\n"
        f"INPUT:\n"
        f"{json.dumps({'repoRoot': str(repo_root), 'brief': brief, 'latestDiff': diff_text[:80_000], 'failures': failures}, indent=2)}"
    )
    return await agent_fn(
        prompt=star_prompt,
        schema=STAR_SCHEMA,
        role=f"The Star{f' ({ticket_id})' if ticket_id else ''}",
        type_name="research",
        workspace="inherit",
        model="inherit",
    )


async def run_sprint_workflow(
    *,
    repo_dir: str | Path,
    goal: str,
    guidance: list[str] | None = None,
    conversation_id: str | None = None,
    agent_fn: Callable[..., Awaitable[dict[str, Any]]],
    parallel_fn: Callable[[list[Any], Callable[[Any], Awaitable[Any]]], Awaitable[list[Any]]] | None = None,
    phase_fn: Callable[[str], None] = lambda _: None,
    log_fn: Callable[..., None] = lambda *_: None,
    db_path: str | Path | None = None,
    verify_fn: Callable[..., dict[str, Any]] | None = None,
    integrate_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute a Tier 3 Sprint: Hanged Man DAG → parallel isolated workers → Sequential Integration Gate."""
    repo_root = Path(repo_dir).resolve()
    cfg = load_repo_config(repo_root)
    base_revision = tree_fingerprint(repo_root)
    par = parallel_fn or _default_parallel
    integrator = integrate_fn or integrate_sprint_patches

    ledger = EvidenceLedger(db_path=db_path)
    sprint_id = ledger.start_run(
        repo_root=str(repo_root),
        kind="sprint",
        tier=3,
        objective=goal,
        base_revision=base_revision,
        conversation_id=conversation_id,
    )

    try:
        # ── Phase 1: The Hanged Man — DAG Decomposition ─────────────────────
        phase_fn("The Hanged Man · Sprint DAG")
        hm_prompt = (
            f"{_load_seat('hanged-man')}\n\n"
            f"INPUT:\n"
            f"{json.dumps({'repoRoot': str(repo_root), 'goal': goal, 'guidance': guidance or [], 'detectedStack': cfg.detected_stack, 'fullChecks': cfg.full_checks, 'protectedPaths': cfg.protected_paths}, indent=2)}"
        )
        raw_plan = await agent_fn(
            prompt=hm_prompt,
            schema=HANGED_MAN_SCHEMA,
            role="The Hanged Man",
            type_name="research",
            workspace="inherit",
            model="inherit",
        )
        plan = validate_sprint_dag(raw_plan)
        tickets_by_id = {t["id"]: t for t in plan["tickets"]}
        ledger.log_event("sprint.planned", {"waves": plan["waves"], "ticketCount": len(plan["tickets"])}, run_id=sprint_id)
        log_fn(f"Sprint {sprint_id}: {len(plan['tickets'])} tickets across {len(plan['waves'])} wave(s): {plan['waves']}")

        # ── Phase 2: Parallel Wave Execution ────────────────────────────────
        results_by_id: dict[str, dict[str, Any]] = {}
        ordered_ready_patches: list[dict[str, Any]] = []

        for wave_idx, wave in enumerate(plan["waves"], start=1):
            phase_fn(f"Sprint Wave {wave_idx}/{len(plan['waves'])} · {', '.join(wave)}")
            runnable: list[dict[str, Any]] = []
            for tid in wave:
                t = tickets_by_id[tid]
                failed_deps = [
                    d for d in t["dependsOn"]
                    if results_by_id.get(d, {}).get("status") not in ("ready", "ready_with_protected")
                ]
                if failed_deps:
                    results_by_id[tid] = {
                        "ticketId": tid,
                        "status": "blocked_dependency",
                        "reason": f"Waiting on unresolved dependencies: {', '.join(failed_deps)}",
                    }
                else:
                    runnable.append(t)

            async def _run_one(ticket: dict[str, Any]) -> dict[str, Any]:
                t_guidance = list(guidance or [])
                if ticket["acceptanceHints"]:
                    t_guidance.append("Sprint acceptance hints: " + "; ".join(ticket["acceptanceHints"]))
                return await run_ticket_workflow(
                    repo_dir=repo_root,
                    objective=f"[{ticket['id']}] {ticket['title']}: {ticket['objective']}",
                    guidance=t_guidance,
                    tier_hint=ticket["tier"],
                    conversation_id=conversation_id,
                    agent_fn=agent_fn,
                    phase_fn=lambda _: None,
                    log_fn=log_fn,
                    db_path=db_path,
                    verify_fn=verify_fn,
                    owned_paths=ticket["ownedPaths"],
                    ticket_id=f"{sprint_id}-{ticket['id']}",
                )

            if runnable:
                wave_results = await par(runnable, _run_one)
                for ticket, res in zip(runnable, wave_results):
                    tid = ticket["id"]
                    results_by_id[tid] = res
                    if res.get("status") in ("ready", "ready_with_protected"):
                        ordered_ready_patches.append(
                            {
                                "id": tid,
                                "title": ticket["title"],
                                "dependsOn": ticket["dependsOn"],
                                "patch": res.get("patch", ""),
                                "protectedItems": res.get("protectedItems", []),
                            }
                        )

        # ── Phase 3: Sequential Integration Gate ────────────────────────────
        phase_fn("Sequential Integration Gate")
        branch_name = f"{cfg.integration_branch_prefix}{sprint_id}"
        integration = integrator(
            repo_dir=repo_root,
            branch_name=branch_name,
            ordered_tickets=ordered_ready_patches,
            full_checks=cfg.full_checks,
        )
        for chk in integration.get("checks", []):
            ledger.record_check(str(repo_root), chk, run_id=sprint_id, conversation_id=conversation_id)

        all_protected = [
            {"ticketId": p["id"], **item}
            for p in ordered_ready_patches
            for item in p.get("protectedItems", [])
        ]
        all_tickets_ok = all(
            results_by_id[tid].get("status") in ("ready", "ready_with_protected")
            for tid in tickets_by_id
        )
        if integration.get("integrationPassed") and all_tickets_ok:
            sprint_status = "ready_with_protected" if all_protected else "ready"
        elif any(r.get("status") == "needs_input" for r in results_by_id.values()):
            sprint_status = "needs_input"
        else:
            sprint_status = "partial_or_blocked"

        summary = {
            "sprintId": sprint_id,
            "status": sprint_status,
            "plan": plan,
            "tickets": results_by_id,
            "integration": integration,
            "protectedItems": all_protected,
        }
        ledger.update_run(
            sprint_id,
            sprint_status,
            tier=3,
            candidate_tree_hash=integration.get("treeHash"),
            payload={"branch": branch_name, "applied": integration.get("appliedTickets", []), "conflicts": integration.get("conflicts", [])},
        )
        log_fn(f"Sprint {sprint_id} finished: {sprint_status} on branch {branch_name}")
        return summary
    finally:
        ledger.close()
