"""Strict JSON schemas, contract validators, evidence assembly, and DAG validation."""

from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any


class ContractError(ValueError):
    """Raised when an agent reply violates a Tarot Club seat contract."""


def stable_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def guidance_digest(objective: str, guidance: list[str] | tuple[str, ...] = ()) -> str:
    return stable_hash([objective.strip(), [g.strip() for g in guidance if g and g.strip()]])


EMPRESS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "tier": {"type": "integer", "enum": [0, 1, 2, 3]},
        "status": {"type": "string", "enum": ["ready", "needs_input", "blocked"]},
        "summary": {"type": "string"},
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "requirement": {"type": "string"},
                    "verification": {"type": "string", "enum": ["check", "inspection", "uncovered"]},
                    "expectedEvidence": {"type": "string"},
                    "checkNumbers": {"type": "array", "items": {"type": "integer"}},
                },
                "required": ["requirement", "verification", "expectedEvidence", "checkNumbers"],
            },
        },
        "questions": {"type": "array", "items": {"type": "string"}},
        "riskNotes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["tier", "status", "summary", "criteria", "questions", "riskNotes"],
}

SUN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "testPatch": {"type": "string"},
        "testPaths": {"type": "array", "items": {"type": "string"}},
        "coveredCriteria": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "testPatch", "testPaths", "coveredCriteria", "notes"],
}

MAGICIAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": ["complete", "blocked"]},
        "summary": {"type": "string"},
        "patch": {"type": "string"},
        "protectedPatch": {"type": "string"},
        "touchedPaths": {"type": "array", "items": {"type": "string"}},
        "protectedPaths": {"type": "array", "items": {"type": "string"}},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "summary", "patch", "protectedPatch", "touchedPaths", "protectedPaths", "notes"],
}

JUDGMENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": ["complete", "revise", "blocked"]},
        "summary": {"type": "string"},
        "assessments": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "criterionId": {"type": "string"},
                    "result": {"type": "string", "enum": ["supported", "failed", "insufficient"]},
                    "evidence": {"type": "string"},
                },
                "required": ["criterionId", "result", "evidence"],
            },
        },
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "summary", "assessments", "notes"],
}

STAR_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "rootCause": {"type": "string"},
        "evidence": {"type": "string"},
        "repairPlan": {"type": "string"},
        "suspectedFiles": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["rootCause", "evidence", "repairPlan", "suspectedFiles", "confidence"],
}

HANGED_MAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string"},
        "tickets": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "objective": {"type": "string"},
                    "tier": {"type": "integer", "enum": [1, 2]},
                    "dependsOn": {"type": "array", "items": {"type": "string"}},
                    "ownedPaths": {"type": "array", "items": {"type": "string"}},
                    "acceptanceHints": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "title", "objective", "tier", "dependsOn", "ownedPaths", "acceptanceHints"],
            },
        },
    },
    "required": ["summary", "tickets"],
}


def _nonempty(value: Any, max_len: int) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= max_len


def validate_empress_brief(
    raw: dict[str, Any],
    full_checks: list[list[str]],
    base_revision: str,
    objective: str,
    guidance: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate and freeze The Empress's acceptance brief with a deterministic digest."""
    if not isinstance(raw, dict):
        raise ContractError("The Empress must return a JSON object.")
    if "patch" in raw or "changes" in raw:
        raise ContractError("The Empress is read-only and cannot propose file changes.")

    tier = raw.get("tier")
    status = raw.get("status")
    summary = raw.get("summary")
    criteria_in = raw.get("criteria")
    questions_in = raw.get("questions")
    risk_notes_in = raw.get("riskNotes", [])

    if tier not in (0, 1, 2, 3):
        raise ContractError(f"Invalid work tier: {tier!r}")
    if status not in ("ready", "needs_input", "blocked"):
        raise ContractError(f"Invalid brief status: {status!r}")
    if not _nonempty(summary, 4000):
        raise ContractError("Brief summary must be a non-empty string (<= 4000 chars).")
    if not isinstance(criteria_in, list) or len(criteria_in) > 15:
        raise ContractError("Brief criteria must be a list of at most 15 items.")
    if not isinstance(questions_in, list) or len(questions_in) > 5:
        raise ContractError("Brief questions must be a list of at most 5 items.")
    if any(not _nonempty(q, 1000) for q in questions_in):
        raise ContractError("Every Empress question must be a non-empty string.")
    if not isinstance(risk_notes_in, list) or any(not isinstance(n, str) for n in risk_notes_in):
        raise ContractError("riskNotes must be a list of strings.")

    if status == "ready" and (not criteria_in or questions_in):
        raise ContractError("A ready brief requires at least one criterion and zero open questions.")
    if status == "needs_input" and not questions_in:
        raise ContractError("A needs_input brief must include at least one question.")

    criteria: list[dict[str, Any]] = []
    num_checks = len(full_checks)
    for idx, item in enumerate(criteria_in, start=1):
        if not isinstance(item, dict):
            raise ContractError("Each criterion must be an object.")
        req = item.get("requirement")
        ver = item.get("verification")
        exp = item.get("expectedEvidence")
        nums = item.get("checkNumbers")
        if not _nonempty(req, 1600) or not _nonempty(exp, 1600):
            raise ContractError(f"Criterion {idx} has empty requirement or expectedEvidence.")
        if ver not in ("check", "inspection", "uncovered"):
            raise ContractError(f"Criterion {idx} has invalid verification kind: {ver!r}")
        if not isinstance(nums, list) or any(not isinstance(n, int) or isinstance(n, bool) for n in nums):
            raise ContractError(f"Criterion {idx} checkNumbers must be a list of integers.")
        if len(set(nums)) != len(nums) or any(n < 1 or n > num_checks for n in nums):
            raise ContractError(f"Criterion {idx} references invalid or duplicate check number: {nums!r}")
        if ver == "check" and not nums:
            raise ContractError(f"Criterion {idx} with verification='check' must cite at least one checkNumber.")
        if ver != "check" and nums:
            raise ContractError(f"Criterion {idx} with verification='{ver}' must have empty checkNumbers.")
        criteria.append(
            {
                "id": f"AC{idx}",
                "requirement": req.strip(),
                "verification": ver,
                "expectedEvidence": exp.strip(),
                "checkNumbers": list(nums),
            }
        )

    has_uncovered = any(c["verification"] == "uncovered" for c in criteria)
    effective_status = "blocked" if (status == "ready" and has_uncovered) else status

    in_digest = guidance_digest(objective, guidance)
    brief_digest = stable_hash([in_digest, base_revision, full_checks, criteria])

    return {
        "tier": tier,
        "status": effective_status,
        "summary": summary.strip(),
        "criteria": criteria,
        "questions": [q.strip() for q in questions_in],
        "riskNotes": [n.strip() for n in risk_notes_in if n.strip()],
        "baseRevision": base_revision,
        "inputDigest": in_digest,
        "digest": brief_digest,
    }


def validate_judgment_review(raw: dict[str, Any], brief: dict[str, Any]) -> dict[str, Any]:
    """Validate Judgment's review ensuring every frozen criterion is assessed exactly once."""
    if not isinstance(raw, dict):
        raise ContractError("Judgment must return a JSON object.")
    if "patch" in raw or "changes" in raw:
        raise ContractError("Judgment is read-only and cannot propose file edits.")

    verdict = raw.get("verdict")
    summary = raw.get("summary")
    assessments_in = raw.get("assessments")
    notes_in = raw.get("notes", [])

    if verdict not in ("complete", "revise", "blocked"):
        raise ContractError(f"Invalid Judgment verdict: {verdict!r}")
    if not _nonempty(summary, 6000):
        raise ContractError("Judgment summary must be a non-empty string.")
    if not isinstance(notes_in, list) or any(not isinstance(n, str) for n in notes_in):
        raise ContractError("Judgment notes must be a list of strings.")

    expected_ids = {c["id"] for c in brief["criteria"]}
    if not isinstance(assessments_in, list) or len(assessments_in) != len(expected_ids):
        raise ContractError(
            f"Judgment must assess every acceptance criterion exactly once (expected {len(expected_ids)})."
        )

    seen: set[str] = set()
    assessments: list[dict[str, Any]] = []
    for item in assessments_in:
        if not isinstance(item, dict):
            raise ContractError("Each assessment must be an object.")
        cid = item.get("criterionId")
        res = item.get("result")
        ev = item.get("evidence")
        if cid not in expected_ids or cid in seen:
            raise ContractError(f"Invalid or duplicate criterionId in Judgment assessment: {cid!r}")
        if res not in ("supported", "failed", "insufficient"):
            raise ContractError(f"Invalid result for {cid}: {res!r}")
        if not _nonempty(ev, 2500):
            raise ContractError(f"Assessment for {cid} must include concrete evidence.")
        seen.add(cid)
        assessments.append({"criterionId": cid, "result": res, "evidence": ev.strip()})

    return {
        "verdict": verdict,
        "summary": summary.strip(),
        "assessments": assessments,
        "notes": [n.strip() for n in notes_in if n.strip()],
    }


def assemble_evidence(
    brief: dict[str, Any],
    review: dict[str, Any],
    recorded_checks: list[dict[str, Any]],
    candidate_tree_hash: str,
) -> dict[str, Any]:
    """Combine frozen brief, deterministic ledger check results, and Judgment assessments."""
    by_id = {a["criterionId"]: a for a in review["assessments"]}
    by_check_num = {
        c["checkNumber"]: c
        for c in recorded_checks
        if c.get("treeHash") == candidate_tree_hash
    }

    criteria_evidence: list[dict[str, Any]] = []
    for criterion in brief["criteria"]:
        assessment = by_id[criterion["id"]]
        linked_checks: list[dict[str, Any]] = []
        missing_or_failed = False

        for num in criterion["checkNumbers"]:
            rec = by_check_num.get(num)
            exit_code = rec["exitCode"] if rec is not None else None
            mutated = bool(rec.get("mutatedWorkspace")) if rec is not None else False
            linked_checks.append({"number": num, "exitCode": exit_code, "mutated": mutated})
            if exit_code != 0 or mutated:
                missing_or_failed = True

        result = "insufficient" if missing_or_failed else assessment["result"]
        evidence_text = (
            "Mapped check is missing, mutated the workspace, or failed on this candidate revision."
            if missing_or_failed
            else assessment["evidence"]
        )
        criteria_evidence.append(
            {
                "criterionId": criterion["id"],
                "requirement": criterion["requirement"],
                "verification": criterion["verification"],
                "checks": linked_checks,
                "result": result,
                "evidence": evidence_text,
            }
        )

    all_supported = bool(criteria_evidence) and all(c["result"] == "supported" for c in criteria_evidence)
    supported = all_supported and review["verdict"] == "complete"
    any_failed = any(c["result"] == "failed" for c in criteria_evidence) or review["verdict"] == "revise"

    return {
        "briefDigest": brief["digest"],
        "candidateTreeHash": candidate_tree_hash,
        "verdict": review["verdict"],
        "summary": review["summary"],
        "criteria": criteria_evidence,
        "supported": supported,
        "needsRepair": any_failed and not supported,
        "stale": False,
    }


def is_evidence_stale(
    evidence: dict[str, Any],
    brief: dict[str, Any],
    current_tree_hash: str,
    current_base_revision: str,
    objective: str,
    guidance: list[str] | tuple[str, ...] = (),
) -> bool:
    return (
        evidence.get("candidateTreeHash") != current_tree_hash
        or evidence.get("briefDigest") != brief.get("digest")
        or brief.get("baseRevision") != current_base_revision
        or brief.get("inputDigest") != guidance_digest(objective, guidance)
    )


def _paths_overlap(a_paths: list[str], b_paths: list[str]) -> bool:
    norm_a = [p.replace("\\", "/").strip("/").lower() for p in a_paths if p.strip()]
    norm_b = [p.replace("\\", "/").strip("/").lower() for p in b_paths if p.strip()]
    for pa in norm_a:
        for pb in norm_b:
            if pa == pb or pa.startswith(pb + "/") or pb.startswith(pa + "/"):
                return True
    return False


def validate_sprint_dag(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate The Hanged Man's sprint DAG, reject cycles, and group into non-overlapping waves."""
    if not isinstance(raw, dict):
        raise ContractError("The Hanged Man must return a JSON object.")
    summary = raw.get("summary")
    tickets = raw.get("tickets")
    if not _nonempty(summary, 4000):
        raise ContractError("Sprint plan summary must be a non-empty string.")
    if not isinstance(tickets, list) or not (1 <= len(tickets) <= 12):
        raise ContractError("Sprint plan must contain between 1 and 12 tickets.")

    by_id: dict[str, dict[str, Any]] = {}
    for t in tickets:
        if not isinstance(t, dict):
            raise ContractError("Each ticket must be an object.")
        tid = t.get("id")
        if not _nonempty(tid, 40) or tid in by_id:
            raise ContractError(f"Invalid or duplicate ticket id: {tid!r}")
        if not _nonempty(t.get("title"), 200) or not _nonempty(t.get("objective"), 4000):
            raise ContractError(f"Ticket {tid} needs a title and objective.")
        if t.get("tier") not in (1, 2):
            raise ContractError(f"Ticket {tid} tier must be 1 or 2.")
        deps = t.get("dependsOn")
        owned = t.get("ownedPaths")
        hints = t.get("acceptanceHints")
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            raise ContractError(f"Ticket {tid} dependsOn must be a list of ticket IDs.")
        if not isinstance(owned, list) or not owned or not all(_nonempty(p, 220) for p in owned):
            raise ContractError(f"Ticket {tid} must declare non-empty ownedPaths.")
        if not isinstance(hints, list) or not all(isinstance(h, str) for h in hints):
            raise ContractError(f"Ticket {tid} acceptanceHints must be a list of strings.")
        by_id[tid] = {
            "id": tid.strip(),
            "title": t["title"].strip(),
            "objective": t["objective"].strip(),
            "tier": t["tier"],
            "dependsOn": [d.strip() for d in deps],
            "ownedPaths": [p.replace("\\", "/").strip("/") for p in owned],
            "acceptanceHints": [h.strip() for h in hints if h.strip()],
        }

    # Check dependency existence & build in-degree table
    indegree: dict[str, int] = {tid: 0 for tid in by_id}
    children: dict[str, list[str]] = {tid: [] for tid in by_id}
    for tid, ticket in by_id.items():
        for dep in ticket["dependsOn"]:
            if dep == tid:
                raise ContractError(f"Ticket {tid} cannot depend on itself.")
            if dep not in by_id:
                raise ContractError(f"Ticket {tid} depends on unknown ticket '{dep}'.")
            indegree[tid] += 1
            children[dep].append(tid)

    # Kahn's topological wave scheduling, automatically splitting overlapping ownedPaths into sequential sub-waves
    ready = deque(sorted(tid for tid, deg in indegree.items() if deg == 0))
    waves: list[list[str]] = []
    visited = 0

    while ready:
        current_layer = [ready.popleft() for _ in range(len(ready))]
        # Pack non-overlapping tickets into parallel waves
        remaining = list(current_layer)
        while remaining:
            wave: list[str] = []
            next_remaining: list[str] = []
            for tid in remaining:
                if any(_paths_overlap(by_id[tid]["ownedPaths"], by_id[w]["ownedPaths"]) for w in wave):
                    next_remaining.append(tid)
                else:
                    wave.append(tid)
            waves.append(wave)
            visited += len(wave)
            for tid in wave:
                for child in sorted(children[tid]):
                    indegree[child] -= 1
                    if indegree[child] == 0:
                        ready.append(child)
            remaining = next_remaining

    if visited != len(by_id):
        raise ContractError("Sprint DAG contains a dependency cycle.")

    return {
        "summary": summary.strip(),
        "tickets": list(by_id.values()),
        "waves": waves,
    }
