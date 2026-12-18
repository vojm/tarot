"""Core async orchestration engine for Tier 1–2 tickets and Tier 3 parallel sprints (v1.1)."""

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
from lib.git_ops import (
    create_worker_worktree,
    extract_worktree_patch,
    init_sprint_branch,
    integrate_sprint_patches,
    integrate_wave_patches,
    remove_worktree,
    tree_fingerprint,
    verify_patch_in_worktree,
)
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


async def _run_sun_in_worktree(
    *,
    repo_root: Path,
    base_ref: str,
    brief: dict[str, Any],
    cfg: Any,
    owned_paths: list[str],
    ticket_id: str | None,
    agent_fn: Callable[..., Awaitable[dict[str, Any]]],
    use_worker_worktree: bool,
) -> tuple[dict[str, Any], str]:
    wt_dir: Path | None = None
    try:
        if use_worker_worktree:
            wt_dir = create_worker_worktree(repo_root, base_ref=base_ref, prefix="tarot-sun-")
        work_root = str(wt_dir or repo_root)
        sun_prompt = (
            f"{_load_seat('sun')}\n\n"
            f"INPUT:\n"
            f"{json.dumps({'repoRoot': work_root, 'workerDir': work_root, 'baseRef': base_ref, 'brief': brief, 'fastChecks': cfg.fast_checks, 'fullChecks': cfg.full_checks, 'ownedPaths': owned_paths}, indent=2)}"
        )
        sun_result = await agent_fn(
            prompt=sun_prompt,
            schema=SUN_SCHEMA,
            role=f"The Sun{f' ({ticket_id})' if ticket_id else ''}",
            type_name="self",
            workspace="inherit" if wt_dir is not None else "share",
            model=cfg.model_for("sun", 2),
        )
        wt_patch = extract_worktree_patch(wt_dir, base_ref=base_ref) if wt_dir is not None else ""
        test_patch = wt_patch if wt_patch.strip() else str(sun_result.get("testPatch") or "")
        return sun_result, test_patch
    finally:
        if wt_dir is not None:
            remove_worktree(repo_root, wt_dir)


async def _run_magician_in_worktree(
    *,
    repo_root: Path,
    base_ref: str,
    round_num: int,
    brief: dict[str, Any],
    cfg: Any,
    effective_tier: int,
    owned_paths: list[str],
    sun_test_patch: str,
    prior_failures: list[dict[str, Any]],
    star_diagnosis: dict[str, Any] | None,
    ticket_id: str | None,
    agent_fn: Callable[..., Awaitable[dict[str, Any]]],
    use_worker_worktree: bool,
) -> tuple[dict[str, Any], str]:
    wt_dir: Path | None = None
    try:
        if use_worker_worktree:
            wt_dir = create_worker_worktree(repo_root, base_ref=base_ref, prefix=f"tarot-mag-r{round_num}-")
        work_root = str(wt_dir or repo_root)
        magician_input = {
            "repoRoot": work_root,
            "workerDir": work_root,
            "baseRef": base_ref,
            "round": round_num,
            "maxRounds": cfg.max_rounds,
            "brief": brief,
            "fastChecks": cfg.fast_checks,
            "protectedPaths": cfg.protected_paths,
            "ownedPaths": owned_paths,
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
            workspace="inherit" if wt_dir is not None else "share",
            model=cfg.model_for("magician", effective_tier),
        )
        wt_patch = extract_worktree_patch(wt_dir, base_ref=base_ref) if wt_dir is not None else ""
        explicit_patch = combine_patches(mag.get("patch", ""), mag.get("protectedPatch", ""))
        mag_patch = wt_patch if wt_patch.strip() else explicit_patch
        return mag, mag_patch
    finally:
        if wt_dir is not None:
            remove_worktree(repo_root, wt_dir)


async def run_ticket_workflow(
    *,
    repo_dir: str | Path,
    objective: str,
    guidance: list[str] | None = None,
    tier_hint: int = 1,
    conversation_id: str | None = None,
    agent_fn: Callable[..., Awaitable[dict[str, Any]]],
    parallel_fn: Callable[[list[Any], Callable[[Any], Awaitable[Any]]], Awaitable[list[Any]]] | None = None,
    phase_fn: Callable[[str], None] = lambda _: None,
    log_fn: Callable[..., None] = lambda *_: None,
    db_path: str | Path | None = None,
    verify_fn: Callable[..., dict[str, Any]] | None = None,
    owned_paths: list[str] | None = None,
    ticket_id: str | None = None,
    base_ref: str = "HEAD",
    use_worker_worktree: bool = True,
) -> dict[str, Any]:
    """Execute a complete Tier 1–2 Tarot ticket loop with parallel Sun||Magician and per-worker worktrees."""
    repo_root = Path(repo_dir).resolve()
    guidance_list = [g for g in (guidance or []) if g and g.strip()]
    cfg = load_repo_config(repo_root)
    par = parallel_fn or _default_parallel
    verifier = verify_fn or verify_patch_in_worktree

    # If branching from a progressive sprint wave ref != HEAD, give read-only seats a clean checkout of base_ref.
    ro_wt: Path | None = None
    if use_worker_worktree and base_ref != "HEAD":
        ro_wt = create_worker_worktree(repo_root, base_ref=base_ref, prefix="tarot-ro-")

    try:
        inspect_root = ro_wt or repo_root
        base_revision = tree_fingerprint(inspect_root)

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

            # ── Phase 1: The Empress ────────────────────────────────────────
            phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Empress · Acceptance Brief")
            empress_prompt = (
                f"{_load_seat('empress')}\n\n"
                f"INPUT:\n"
                f"{json.dumps({'repoRoot': str(inspect_root), 'baseRef': base_ref, 'objective': objective, 'guidance': guidance_list, 'tierHint': tier_hint, 'ownedPaths': owned_paths or [], 'detectedStack': cfg.detected_stack, 'configuredChecks': configured_checks, 'protectedPaths': cfg.protected_paths}, indent=2)}"
            )
            raw_brief = await agent_fn(
                prompt=empress_prompt,
                schema=EMPRESS_SCHEMA,
                role=f"The Empress{f' ({ticket_id})' if ticket_id else ''}",
                type_name="research",
                workspace="inherit",
                model=cfg.model_for("empress", tier_hint),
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
            log_fn(
                f"Empress brief {brief['digest'][:12]}: status={brief['status']}, tier={effective_tier}, criteria={len(brief['criteria'])}"
            )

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

            # ── Phases 2–5: Sun (parallel or sequential) + Magician → Verify → Judgment (+ Star) ──
            sun_test_patch = ""
            ran_sun_parallel = False
            prior_failures: list[dict[str, Any]] = []
            star_diagnosis: dict[str, Any] | None = None
            last_evidence: dict[str, Any] | None = None
            last_diff = ""

            # Sequential Sun before loop ONLY when parallelSun is explicitly disabled
            if effective_tier >= 2 and not cfg.parallel_sun:
                phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Sun · Adversarial Tests")
                sun_result, sun_test_patch = await _run_sun_in_worktree(
                    repo_root=repo_root,
                    base_ref=base_ref,
                    brief=brief,
                    cfg=cfg,
                    owned_paths=owned_paths or [],
                    ticket_id=ticket_id,
                    agent_fn=agent_fn,
                    use_worker_worktree=use_worker_worktree,
                )
                ledger.log_event(
                    "sun.completed",
                    {"parallel": False, "testPaths": sun_result.get("testPaths", []), "coveredCriteria": sun_result.get("coveredCriteria", [])},
                    run_id=run_id,
                )
                log_fn(f"The Sun drafted tests (sequential): {sun_result.get('testPaths', [])}")

            for round_num in range(1, cfg.max_rounds + 1):
                if effective_tier >= 2 and cfg.parallel_sun and round_num == 1:
                    phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Sun || The Magician · Round 1/{cfg.max_rounds} (Parallel)")
                    ran_sun_parallel = True

                    async def _run_branch(kind: str) -> tuple[str, Any, str]:
                        if kind == "sun":
                            s_res, s_patch = await _run_sun_in_worktree(
                                repo_root=repo_root,
                                base_ref=base_ref,
                                brief=brief,
                                cfg=cfg,
                                owned_paths=owned_paths or [],
                                ticket_id=ticket_id,
                                agent_fn=agent_fn,
                                use_worker_worktree=use_worker_worktree,
                            )
                            return ("sun", s_res, s_patch)
                        m_res, m_patch = await _run_magician_in_worktree(
                            repo_root=repo_root,
                            base_ref=base_ref,
                            round_num=1,
                            brief=brief,
                            cfg=cfg,
                            effective_tier=effective_tier,
                            owned_paths=owned_paths or [],
                            sun_test_patch="",
                            prior_failures=[],
                            star_diagnosis=None,
                            ticket_id=ticket_id,
                            agent_fn=agent_fn,
                            use_worker_worktree=use_worker_worktree,
                        )
                        return ("magician", m_res, m_patch)

                    branch_results = await par(["sun", "magician"], _run_branch)
                    by_kind = {k: (res, p) for k, res, p in branch_results}
                    sun_result, sun_test_patch = by_kind["sun"]
                    mag, combined_mag_patch = by_kind["magician"]

                    ledger.log_event(
                        "sun.completed",
                        {"parallel": True, "testPaths": sun_result.get("testPaths", []), "coveredCriteria": sun_result.get("coveredCriteria", [])},
                        run_id=run_id,
                    )
                    log_fn(f"The Sun || The Magician finished in parallel (Sun tests: {sun_result.get('testPaths', [])})")
                else:
                    phase_fn(f"{ticket_id + ': ' if ticket_id else ''}The Magician · Round {round_num}/{cfg.max_rounds}")
                    mag, combined_mag_patch = await _run_magician_in_worktree(
                        repo_root=repo_root,
                        base_ref=base_ref,
                        round_num=round_num,
                        brief=brief,
                        cfg=cfg,
                        effective_tier=effective_tier,
                        owned_paths=owned_paths or [],
                        sun_test_patch=sun_test_patch,
                        prior_failures=prior_failures,
                        star_diagnosis=star_diagnosis,
                        ticket_id=ticket_id,
                        agent_fn=agent_fn,
                        use_worker_worktree=use_worker_worktree,
                    )

                ledger.log_event(
                    "magician.completed",
                    {"round": round_num, "verdict": mag["verdict"], "touchedPaths": mag.get("touchedPaths", [])},
                    run_id=run_id,
                )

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

                full_candidate_patch = combine_patches(sun_test_patch, combined_mag_patch)

                # Deterministic policy audit across actual diff headers + reported paths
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
                verify_kwargs: dict[str, Any] = {
                    "repo_dir": repo_root,
                    "patch_text": combined_mag_patch,
                    "full_checks": cfg.full_checks,
                    "test_patch_text": sun_test_patch,
                }
                if verifier is verify_patch_in_worktree or base_ref != "HEAD":
                    verify_kwargs["base_ref"] = base_ref
                ver = verifier(**verify_kwargs)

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
                            repo_root=inspect_root,
                            brief=brief,
                            diff_text=last_diff,
                            failures=prior_failures,
                            model=cfg.model_for("star", effective_tier),
                            ticket_id=ticket_id,
                        )
                        ledger.log_event("star.diagnosed", star_diagnosis, run_id=run_id)
                    continue

                # ── Phase 5: Judgment — Independent Per-Criterion Audit ─────
                phase_fn(f"{ticket_id + ': ' if ticket_id else ''}Judgment · Independent Review (R{round_num})")
                candidate_hash = ver["candidateTreeHash"]
                recorded_checks = ledger.latest_checks_for_tree(str(repo_root), candidate_hash)
                judgment_input = {
                    "repoRoot": str(inspect_root),
                    "baseRef": base_ref,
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
                    model=cfg.model_for("judgment", effective_tier),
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
                        "parallelSun": ran_sun_parallel,
                        "baseRef": base_ref,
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
                    ledger.update_run(
                        run_id,
                        final_status,
                        tier=effective_tier,
                        candidate_tree_hash=candidate_hash,
                        payload={"patchFile": str(patch_path), "evidence": evidence, "parallelSun": ran_sun_parallel},
                    )
                    log_fn(f"Ticket {run_id} finished: {final_status} (round {round_num}, tree={candidate_hash[:12]})")
                    return result

                if evidence["needsRepair"] and round_num < cfg.max_rounds:
                    prior_failures.append({"round": round_num, "stage": "judgment", "evidence": evidence})
                    log_fn(f"Judgment requested revision on round {round_num}.")
                    if round_num == 2:
                        star_diagnosis = await _summon_star(
                            agent_fn=agent_fn,
                            phase_fn=phase_fn,
                            repo_root=inspect_root,
                            brief=brief,
                            diff_text=last_diff,
                            failures=prior_failures,
                            model=cfg.model_for("star", effective_tier),
                            ticket_id=ticket_id,
                        )
                        ledger.log_event("star.diagnosed", star_diagnosis, run_id=run_id)
                    continue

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
    finally:
        if ro_wt is not None:
            remove_worktree(repo_root, ro_wt)


async def _summon_star(
    *,
    agent_fn: Callable[..., Awaitable[dict[str, Any]]],
    phase_fn: Callable[[str], None],
    repo_root: Path,
    brief: dict[str, Any],
    diff_text: str,
    failures: list[dict[str, Any]],
    model: str = "inherit",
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
        model=model,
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
    use_worker_worktree: bool = True,
) -> dict[str, Any]:
    """
    Execute a Tier 3 Sprint:
    The Hanged Man DAG → parallel isolated per-worker worktrees → Progressive Wave Integration Gate.
    Each completed wave commits onto tarot/sprint-<id> before the next wave launches, so downstream
    waves branch directly from real committed upstream code while main stays 100% untouched.
    """
    repo_root = Path(repo_dir).resolve()
    cfg = load_repo_config(repo_root)
    base_revision = tree_fingerprint(repo_root)
    par = parallel_fn or _default_parallel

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
            model=cfg.model_for("hangedMan", 3),
        )
        plan = validate_sprint_dag(raw_plan)
        tickets_by_id = {t["id"]: t for t in plan["tickets"]}
        ledger.log_event("sprint.planned", {"waves": plan["waves"], "ticketCount": len(plan["tickets"])}, run_id=sprint_id)
        log_fn(f"Sprint {sprint_id}: {len(plan['tickets'])} tickets across {len(plan['waves'])} wave(s): {plan['waves']}")

        branch_name = f"{cfg.integration_branch_prefix}{sprint_id}"
        progressive_mode = integrate_fn is None
        if progressive_mode:
            init_sprint_branch(repo_root, branch_name, base_ref="HEAD")

        # ── Phase 2: Parallel Wave Execution + Progressive Integration ──────
        results_by_id: dict[str, dict[str, Any]] = {}
        ordered_ready_patches: list[dict[str, Any]] = []
        applied_all: list[str] = []
        conflicts_all: list[dict[str, str]] = []
        skipped_all: list[str] = []
        final_checks: list[dict[str, Any]] = []
        final_head = ""
        final_tree_hash = base_revision
        final_integration_passed = True

        total_waves = len(plan["waves"])
        for wave_idx, wave in enumerate(plan["waves"], start=1):
            phase_fn(f"Sprint Wave {wave_idx}/{total_waves} · {', '.join(wave)}")
            conflict_ids = {c["id"] for c in conflicts_all}
            skipped_set = set(skipped_all)

            runnable: list[dict[str, Any]] = []
            for tid in wave:
                t = tickets_by_id[tid]
                failed_deps = [
                    d
                    for d in t["dependsOn"]
                    if results_by_id.get(d, {}).get("status") not in ("ready", "ready_with_protected")
                    or d in conflict_ids
                    or d in skipped_set
                ]
                if failed_deps:
                    results_by_id[tid] = {
                        "ticketId": tid,
                        "status": "blocked_dependency",
                        "reason": f"Waiting on unresolved or conflicted dependencies: {', '.join(failed_deps)}",
                    }
                    skipped_all.append(tid)
                else:
                    runnable.append(t)

            wave_base_ref = branch_name if (progressive_mode and wave_idx > 1 and applied_all) else "HEAD"

            async def _run_one(ticket: dict[str, Any], _base_ref: str = wave_base_ref) -> dict[str, Any]:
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
                    parallel_fn=par,
                    phase_fn=lambda _: None,
                    log_fn=log_fn,
                    db_path=db_path,
                    verify_fn=verify_fn,
                    owned_paths=ticket["ownedPaths"],
                    ticket_id=f"{sprint_id}-{ticket['id']}",
                    base_ref=_base_ref,
                    use_worker_worktree=use_worker_worktree,
                )

            wave_ready_patches: list[dict[str, Any]] = []
            if runnable:
                wave_results = await par(runnable, _run_one)
                for ticket, res in zip(runnable, wave_results):
                    tid = ticket["id"]
                    results_by_id[tid] = res
                    if res.get("status") in ("ready", "ready_with_protected"):
                        patch_entry = {
                            "id": tid,
                            "title": ticket["title"],
                            "dependsOn": ticket["dependsOn"],
                            "patch": res.get("patch", ""),
                            "protectedItems": res.get("protectedItems", []),
                        }
                        ordered_ready_patches.append(patch_entry)
                        wave_ready_patches.append(patch_entry)

            if progressive_mode:
                is_last_wave = wave_idx == total_waves
                phase_fn(f"Wave {wave_idx}/{total_waves} Integration Gate")
                wave_integ = integrate_wave_patches(
                    repo_dir=repo_root,
                    branch_name=branch_name,
                    wave_tickets=wave_ready_patches,
                    full_checks=cfg.full_checks,
                    prior_conflicts={c["id"] for c in conflicts_all},
                    prior_skipped=set(skipped_all),
                    run_checks_now=is_last_wave,
                )
                applied_all.extend(wave_integ["appliedTickets"])
                conflicts_all.extend(wave_integ["conflicts"])
                for s in wave_integ["skippedTickets"]:
                    if s not in skipped_all:
                        skipped_all.append(s)
                final_head = wave_integ["head"]
                final_tree_hash = wave_integ["treeHash"]
                if is_last_wave:
                    final_checks = wave_integ["checks"]
                    final_integration_passed = (
                        bool(wave_integ["integrationPassed"]) and not conflicts_all and not skipped_all
                    )

        if progressive_mode:
            integration = {
                "branch": branch_name,
                "head": final_head,
                "treeHash": final_tree_hash,
                "appliedTickets": applied_all,
                "conflicts": conflicts_all,
                "skippedTickets": skipped_all,
                "checks": final_checks,
                "integrationPassed": final_integration_passed,
                "progressiveWaves": True,
            }
        else:
            phase_fn("Sequential Integration Gate")
            integration = integrate_fn(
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
            payload={
                "branch": branch_name,
                "applied": integration.get("appliedTickets", []),
                "conflicts": integration.get("conflicts", []),
            },
        )
        log_fn(f"Sprint {sprint_id} finished: {sprint_status} on branch {branch_name}")
        return summary
    finally:
        ledger.close()
