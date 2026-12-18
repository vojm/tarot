"""Tests for Empress/Judgment/DAG contracts, SQLite evidence ledger, PostToolUse, and Stop guard."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugin"
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from hooks.evidence_ledger import record_post_tool_use  # noqa: E402
from hooks.stop_guard import evaluate_stop  # noqa: E402
from lib.contracts import (  # noqa: E402
    ContractError,
    assemble_evidence,
    is_evidence_stale,
    validate_empress_brief,
    validate_judgment_review,
    validate_sprint_dag,
)
from lib.git_ops import tree_fingerprint  # noqa: E402
from lib.ledger import EvidenceLedger  # noqa: E402


class ContractsAndLedgerTests(unittest.TestCase):
    def test_empress_brief_validation_and_uncovered_blocking(self) -> None:
        checks = [["python", "-m", "unittest"]]
        # Uncovered criterion downgrades ready -> blocked
        brief = validate_empress_brief(
            {
                "tier": 1,
                "status": "ready",
                "summary": "Add CSV export",
                "criteria": [
                    {
                        "requirement": "Exported CSV matches schema",
                        "verification": "uncovered",
                        "expectedEvidence": "Needs a CSV test",
                        "checkNumbers": [],
                    }
                ],
                "questions": [],
                "riskNotes": [],
            },
            full_checks=checks,
            base_revision="base-hash",
            objective="Add CSV export",
        )
        self.assertEqual(brief["status"], "blocked")
        self.assertEqual(brief["criteria"][0]["id"], "AC1")

        # Invalid check number fails contract
        with self.assertRaises(ContractError):
            validate_empress_brief(
                {
                    "tier": 1,
                    "status": "ready",
                    "summary": "Bad check ref",
                    "criteria": [
                        {
                            "requirement": "Passes check 99",
                            "verification": "check",
                            "expectedEvidence": "exit 0",
                            "checkNumbers": [99],
                        }
                    ],
                    "questions": [],
                    "riskNotes": [],
                },
                full_checks=checks,
                base_revision="base-hash",
                objective="Bad check ref",
            )

        # Empress cannot propose patches
        with self.assertRaises(ContractError):
            validate_empress_brief(
                {
                    "tier": 1,
                    "status": "ready",
                    "summary": "Illegal patch",
                    "patch": "diff --git ...",
                    "criteria": [],
                    "questions": [],
                    "riskNotes": [],
                },
                full_checks=checks,
                base_revision="base-hash",
                objective="Illegal",
            )

    def test_judgment_and_evidence_assembly_anti_rubber_stamp(self) -> None:
        checks = [["python", "-m", "unittest"]]
        brief = validate_empress_brief(
            {
                "tier": 1,
                "status": "ready",
                "summary": "Greeting change",
                "criteria": [
                    {
                        "requirement": "Greeting returns hello",
                        "verification": "check",
                        "expectedEvidence": "test passes",
                        "checkNumbers": [1],
                    },
                    {
                        "requirement": "Docstring updated",
                        "verification": "inspection",
                        "expectedEvidence": "Check app.py",
                        "checkNumbers": [],
                    },
                ],
                "questions": [],
                "riskNotes": [],
            },
            full_checks=checks,
            base_revision="base1",
            objective="Update greeting",
        )

        # Missing criterion AC2 must raise ContractError
        with self.assertRaises(ContractError):
            validate_judgment_review(
                {
                    "verdict": "complete",
                    "summary": "Looks fine",
                    "assessments": [{"criterionId": "AC1", "result": "supported", "evidence": "ok"}],
                    "notes": [],
                },
                brief,
            )

        # Passing verdict + insufficient AC2 must NOT be supported
        review = validate_judgment_review(
            {
                "verdict": "complete",
                "summary": "Check exited 0",
                "assessments": [
                    {"criterionId": "AC1", "result": "supported", "evidence": "Test passed"},
                    {"criterionId": "AC2", "result": "insufficient", "evidence": "Docstring missing"},
                ],
                "notes": [],
            },
            brief,
        )
        ev = assemble_evidence(
            brief,
            review,
            recorded_checks=[{"checkNumber": 1, "exitCode": 0, "treeHash": "cand1", "mutatedWorkspace": False}],
            candidate_tree_hash="cand1",
        )
        self.assertFalse(ev["supported"])

        # Judgment claiming supported when mapped check failed/mismatched treeHash -> forced insufficient!
        review_all_ok = validate_judgment_review(
            {
                "verdict": "complete",
                "summary": "All good",
                "assessments": [
                    {"criterionId": "AC1", "result": "supported", "evidence": "ok"},
                    {"criterionId": "AC2", "result": "supported", "evidence": "ok"},
                ],
                "notes": [],
            },
            brief,
        )
        ev_stale_check = assemble_evidence(
            brief,
            review_all_ok,
            recorded_checks=[{"checkNumber": 1, "exitCode": 0, "treeHash": "DIFFERENT_TREE", "mutatedWorkspace": False}],
            candidate_tree_hash="cand1",
        )
        self.assertFalse(ev_stale_check["supported"])
        self.assertEqual(ev_stale_check["criteria"][0]["result"], "insufficient")

        # Valid matching check -> supported, and staleness helper detects mutation
        ev_good = assemble_evidence(
            brief,
            review_all_ok,
            recorded_checks=[{"checkNumber": 1, "exitCode": 0, "treeHash": "cand1", "mutatedWorkspace": False}],
            candidate_tree_hash="cand1",
        )
        self.assertTrue(ev_good["supported"])
        self.assertFalse(is_evidence_stale(ev_good, brief, "cand1", "base1", "Update greeting"))
        self.assertTrue(is_evidence_stale(ev_good, brief, "cand2", "base1", "Update greeting"))

    def test_sprint_dag_cycles_and_overlap_splitting(self) -> None:
        # Cycle rejected
        with self.assertRaises(ContractError):
            validate_sprint_dag(
                {
                    "summary": "Cyclic",
                    "tickets": [
                        {"id": "T1", "title": "A", "objective": "A", "tier": 1, "dependsOn": ["T2"], "ownedPaths": ["a.py"], "acceptanceHints": []},
                        {"id": "T2", "title": "B", "objective": "B", "tier": 1, "dependsOn": ["T1"], "ownedPaths": ["b.py"], "acceptanceHints": []},
                    ],
                }
            )

        # Overlapping ownedPaths in the same dependency layer are automatically split into separate waves
        plan = validate_sprint_dag(
            {
                "summary": "Parallel + overlap split",
                "tickets": [
                    {"id": "T1", "title": "Auth core", "objective": "core", "tier": 1, "dependsOn": [], "ownedPaths": ["src/auth"], "acceptanceHints": []},
                    {"id": "T2", "title": "Auth login", "objective": "login", "tier": 1, "dependsOn": [], "ownedPaths": ["src/auth/login.py"], "acceptanceHints": []},
                    {"id": "T3", "title": "Billing", "objective": "billing", "tier": 1, "dependsOn": [], "ownedPaths": ["src/billing"], "acceptanceHints": []},
                    {"id": "T4", "title": "Integration", "objective": "wire", "tier": 1, "dependsOn": ["T1", "T3"], "ownedPaths": ["src/app.py"], "acceptanceHints": []},
                ],
            }
        )
        # T1 and T3 run together in Wave 1; T2 overlaps T1 so moves to Wave 2; T4 waits on T1 & T3
        self.assertEqual(plan["waves"][0], ["T1", "T3"])
        self.assertIn("T2", plan["waves"][1])

    def test_ledger_redaction_post_tool_and_stop_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "repo"
            ws.mkdir()
            (ws / "app.py").write_text("x = 1\n", encoding="utf-8")
            db = Path(tmp) / "ledger.sqlite"

            base = tree_fingerprint(ws)
            ledger = EvidenceLedger(db_path=db)
            run_id = ledger.start_run(
                str(ws),
                "ticket",
                1,
                "Fix token sk-abcdefghijklmno123456 and Bearer secretToken999",
                base,
                conversation_id="conv-1",
            )
            run = ledger.get_run(run_id)
            self.assertNotIn("sk-abcdefghijklmno123456", run["objective"])
            self.assertNotIn("secretToken999", run["objective"])
            ledger.close()

            # Mutate file without running checks -> stop_guard requests continue
            (ws / "app.py").write_text("x = 2\n", encoding="utf-8")
            stop1 = evaluate_stop({"conversationId": "conv-1", "terminationReason": "NO_TOOL_CALL"}, db_path=db)
            self.assertEqual(stop1["decision"], "continue")

            # When continuationActive is True -> stop_guard allows (never loops)
            stop_loop = evaluate_stop(
                {"conversationId": "conv-1", "terminationReason": "NO_TOOL_CALL", "continuationActive": True},
                db_path=db,
            )
            self.assertEqual(stop_loop["decision"], "allow")

            # Record passing PostToolUse check on mutated tree -> stop_guard now allows
            record_post_tool_use(
                {
                    "conversationId": "conv-1",
                    "workspacePaths": [str(ws)],
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "python -m unittest"}},
                },
                db_path=db,
            )
            stop2 = evaluate_stop({"conversationId": "conv-1", "terminationReason": "NO_TOOL_CALL"}, db_path=db)
            self.assertEqual(stop2["decision"], "allow")

    def test_pure_python_json_ledger_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "repo"
            ws.mkdir()
            db = Path(tmp) / "ledger.sqlite"
            ledger = EvidenceLedger(db_path=db, force_json=True)
            self.assertEqual(ledger.backend, "json")
            rid = ledger.start_run(str(ws), "ticket", 1, "Token sk-1234567890abcdef", "base0", conversation_id="conv-json")
            self.assertTrue(ledger.is_active_conversation("conv-json"))
            self.assertNotIn("sk-1234567890abcdef", ledger.get_run(rid)["objective"])
            ledger.record_check(
                str(ws),
                {"checkNumber": 1, "command": ["python", "-V"], "exitCode": 0, "treeHash": "tree1", "mutatedWorkspace": False},
                run_id=rid,
            )
            checks = ledger.latest_checks_for_tree(str(ws), "tree1")
            self.assertEqual(len(checks), 1)
            self.assertEqual(checks[0]["exitCode"], 0)
            ledger.update_run(rid, "ready", candidate_tree_hash="tree1")
            self.assertFalse(ledger.is_active_conversation("conv-json"))
            ledger.close()


if __name__ == "__main__":
    unittest.main()
