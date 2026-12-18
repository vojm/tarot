"""End-to-end tests on real temporary git repos for worktree verification, Tier 1–3 workflows, and plugin manifests."""

from __future__ import annotations

import ast
import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugin"
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.engine import run_sprint_workflow, run_ticket_workflow  # noqa: E402
from lib.git_ops import tree_fingerprint  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def _init_sample_repo(root: Path) -> Path:
    repo = root / "sample"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")

    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "math_ops.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "src" / "greet.py").write_text('def greet(name):\n    return f"Hi {name}"\n', encoding="utf-8")
    (repo / "tests" / "test_all.py").write_text(
        "import unittest\n"
        "from src.math_ops import add\n"
        "from src.greet import greet\n\n"
        "class SampleTest(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(2, 3), 5)\n"
        "    def test_greet(self):\n"
        '        self.assertTrue(greet("Fool").startswith("Hi"))\n',
        encoding="utf-8",
    )
    (repo / "tarot.json").write_text(
        json.dumps(
            {
                "checks": {
                    "fast": [[sys.executable, "-m", "unittest", "discover", "-s", "tests"]],
                    "full": [[sys.executable, "-m", "unittest", "discover", "-s", "tests"]],
                },
                "protectedPaths": ["src/protected"],
                "maxRounds": 3,
            }
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "initial commit")
    return repo


def _make_patch(repo: Path, rel_path: str, new_content: str) -> str:
    """Create a genuine unified git diff against HEAD without altering the repo."""
    wt = repo.parent / f"patchgen-{abs(hash((rel_path, new_content))) % 100000}"
    _git(repo, "worktree", "add", "--detach", str(wt), "HEAD")
    try:
        target = wt / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(new_content, encoding="utf-8")
        _git(wt, "add", "-N", ".")
        return _git(wt, "diff", "HEAD")
    finally:
        _git(repo, "worktree", "remove", "--force", str(wt))


class GitAndWorkflowTests(unittest.TestCase):
    def test_tree_fingerprint_includes_dot_github_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = _init_sample_repo(Path(tmp))
            h1 = tree_fingerprint(repo)
            wf = repo / ".github" / "workflows" / "ci.yml"
            wf.parent.mkdir(parents=True, exist_ok=True)
            wf.write_text("name: CI\n", encoding="utf-8")
            h2 = tree_fingerprint(repo)
            self.assertNotEqual(h1, h2)

    def test_tier1_needs_input_and_happy_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _init_sample_repo(root)
            db = root / "ledger.sqlite"
            good_patch = _make_patch(repo, "src/greet.py", 'def greet(name):\n    return f"Hi, {name}!"\n')

            # 1. needs_input pause
            async def mock_needs_input(prompt, schema, role, **kwargs):
                if role.startswith("The Empress"):
                    return {
                        "tier": 1,
                        "status": "needs_input",
                        "summary": "Punctuation preference needed",
                        "criteria": [],
                        "questions": ["Should greet end with an exclamation mark?"],
                        "riskNotes": [],
                    }
                raise AssertionError(f"Unexpected role {role}")

            res_q = asyncio.run(
                run_ticket_workflow(
                    repo_dir=repo,
                    objective="Improve greeting",
                    tier_hint=1,
                    agent_fn=mock_needs_input,
                    db_path=db,
                )
            )
            self.assertEqual(res_q["status"], "needs_input")
            self.assertEqual(len(res_q["questions"]), 1)

            # 2. Resume with guidance -> Empress ready -> Magician -> real worktree checks -> Judgment -> ready
            async def mock_tier1(prompt, schema, role, **kwargs):
                if role.startswith("The Empress"):
                    return {
                        "tier": 1,
                        "status": "ready",
                        "summary": "Add comma and exclamation mark to greet()",
                        "criteria": [
                            {
                                "requirement": "Existing test suite passes",
                                "verification": "check",
                                "expectedEvidence": "unittest exits 0",
                                "checkNumbers": [1],
                            },
                            {
                                "requirement": "greet() formats 'Hi, <name>!'",
                                "verification": "inspection",
                                "expectedEvidence": "Inspect src/greet.py diff",
                                "checkNumbers": [],
                            },
                        ],
                        "questions": [],
                        "riskNotes": [],
                    }
                if role.startswith("The Magician"):
                    return {
                        "verdict": "complete",
                        "summary": "Updated greet() formatting",
                        "patch": good_patch,
                        "protectedPatch": "",
                        "touchedPaths": ["src/greet.py"],
                        "protectedPaths": [],
                        "notes": [],
                    }
                if role.startswith("Judgment"):
                    return {
                        "verdict": "complete",
                        "summary": "All criteria supported by diff and passing check 1.",
                        "assessments": [
                            {"criterionId": "AC1", "result": "supported", "evidence": "Check 1 exited 0."},
                            {"criterionId": "AC2", "result": "supported", "evidence": "src/greet.py returns Hi, {name}!"},
                        ],
                        "notes": [],
                    }
                raise AssertionError(f"Unexpected role {role}")

            res = asyncio.run(
                run_ticket_workflow(
                    repo_dir=repo,
                    objective="Improve greeting",
                    guidance=["Yes, add comma and exclamation mark."],
                    tier_hint=1,
                    agent_fn=mock_tier1,
                    db_path=db,
                )
            )
            self.assertEqual(res["status"], "ready")
            self.assertTrue(res["evidence"]["supported"])
            self.assertTrue(Path(res["patchFile"]).is_file())

    def test_tier2_sun_adversarial_test_and_star_escalation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _init_sample_repo(root)
            db = root / "ledger.sqlite"

            # The Sun adds a failing regression test for multiply()
            sun_patch = _make_patch(
                repo,
                "tests/test_multiply.py",
                "import unittest\n"
                "from src.math_ops import multiply\n\n"
                "class MultiplyTest(unittest.TestCase):\n"
                "    def test_mul(self):\n"
                "        self.assertEqual(multiply(3, 4), 12)\n",
            )
            broken_patch = _make_patch(
                repo,
                "src/math_ops.py",
                "def add(a, b):\n    return a + b\n\ndef multiply(a, b):\n    return a + b  # bug\n",
            )
            fixed_patch = _make_patch(
                repo,
                "src/math_ops.py",
                "def add(a, b):\n    return a + b\n\ndef multiply(a, b):\n    return a * b\n",
            )

            seen_roles: list[str] = []

            async def mock_tier2(prompt, schema, role, **kwargs):
                seen_roles.append(role)
                if role.startswith("The Empress"):
                    return {
                        "tier": 2,
                        "status": "ready",
                        "summary": "Implement multiply(a, b)",
                        "criteria": [
                            {
                                "requirement": "multiply(3, 4) returns 12",
                                "verification": "check",
                                "expectedEvidence": "unittest passes with Sun test",
                                "checkNumbers": [1],
                            }
                        ],
                        "questions": [],
                        "riskNotes": ["High-risk math helper"],
                    }
                if role.startswith("The Sun"):
                    return {
                        "summary": "Added failing test for multiply()",
                        "testPatch": sun_patch,
                        "testPaths": ["tests/test_multiply.py"],
                        "coveredCriteria": ["AC1"],
                        "notes": [],
                    }
                if role.startswith("The Magician R1") or role.startswith("The Magician R2"):
                    return {
                        "verdict": "complete",
                        "summary": "Buggy attempt",
                        "patch": broken_patch,
                        "protectedPatch": "",
                        "touchedPaths": ["src/math_ops.py"],
                        "protectedPaths": [],
                        "notes": [],
                    }
                if role.startswith("The Star"):
                    return {
                        "rootCause": "multiply() used + instead of *",
                        "evidence": "src/math_ops.py line 5 returns a + b",
                        "repairPlan": "Change a + b to a * b in multiply()",
                        "suspectedFiles": ["src/math_ops.py"],
                        "confidence": "high",
                    }
                if role.startswith("The Magician R3"):
                    # Verify Star diagnosis was injected into Magician R3 prompt
                    self.assertIn("multiply() used + instead of *", prompt)
                    return {
                        "verdict": "complete",
                        "summary": "Fixed multiply() using Star diagnosis",
                        "patch": fixed_patch,
                        "protectedPatch": "",
                        "touchedPaths": ["src/math_ops.py"],
                        "protectedPaths": [],
                        "notes": [],
                    }
                if role.startswith("Judgment"):
                    return {
                        "verdict": "complete",
                        "summary": "Sun test failed on base and passes on candidate.",
                        "assessments": [{"criterionId": "AC1", "result": "supported", "evidence": "Check 1 passed"}],
                        "notes": [],
                    }
                raise AssertionError(f"Unexpected role {role}")

            res = asyncio.run(
                run_ticket_workflow(
                    repo_dir=repo,
                    objective="Add multiply(a, b)",
                    tier_hint=2,
                    agent_fn=mock_tier2,
                    db_path=db,
                )
            )
            # Because Sun added a test file, status must be ready_with_protected!
            self.assertEqual(res["status"], "ready_with_protected")
            self.assertTrue(res["sunFailedOnBase"])
            self.assertEqual(res["round"], 3)
            self.assertIsNotNone(res["starDiagnosis"])
            self.assertIn("The Sun", seen_roles)
            self.assertIn("The Star", seen_roles)

    def test_tier3_sprint_parallel_waves_and_sequential_integration_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _init_sample_repo(root)
            db = root / "ledger.sqlite"

            patch_t1 = _make_patch(repo, "src/math_ops.py", "def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n")
            patch_t2 = _make_patch(repo, "src/greet.py", 'def greet(name):\n    return f"Hi, {name}!"\n')
            # T3 intentionally conflicts with T1 on src/math_ops.py to verify conflict isolation!
            patch_t3_conflict = _make_patch(repo, "src/math_ops.py", "def add(a, b):\n    return a + b + 0\n")

            async def mock_sprint(prompt, schema, role, **kwargs):
                if role == "The Hanged Man":
                    return {
                        "summary": "Split math and greeting work",
                        "tickets": [
                            {"id": "T1", "title": "Add sub", "objective": "add sub()", "tier": 1, "dependsOn": [], "ownedPaths": ["src/math_ops.py"], "acceptanceHints": []},
                            {"id": "T2", "title": "Polish greet", "objective": "polish greet()", "tier": 1, "dependsOn": [], "ownedPaths": ["src/greet.py"], "acceptanceHints": []},
                            {"id": "T3", "title": "Conflicting tweak", "objective": "tweak add()", "tier": 1, "dependsOn": ["T1"], "ownedPaths": ["src/math_ops.py"], "acceptanceHints": []},
                            {"id": "T4", "title": "Downstream of T3", "objective": "uses T3", "tier": 1, "dependsOn": ["T3"], "ownedPaths": ["src/other.py"], "acceptanceHints": []},
                        ],
                    }
                if role.startswith("The Empress"):
                    return {
                        "tier": 1,
                        "status": "ready",
                        "summary": "Brief",
                        "criteria": [{"requirement": "Tests pass", "verification": "check", "expectedEvidence": "exit 0", "checkNumbers": [1]}],
                        "questions": [],
                        "riskNotes": [],
                    }
                if role.startswith("The Magician"):
                    if "T1)" in role:
                        return {"verdict": "complete", "summary": "T1", "patch": patch_t1, "protectedPatch": "", "touchedPaths": ["src/math_ops.py"], "protectedPaths": [], "notes": []}
                    if "T2)" in role:
                        return {"verdict": "complete", "summary": "T2", "patch": patch_t2, "protectedPatch": "", "touchedPaths": ["src/greet.py"], "protectedPaths": [], "notes": []}
                    if "T3)" in role:
                        return {"verdict": "complete", "summary": "T3", "patch": patch_t3_conflict, "protectedPatch": "", "touchedPaths": ["src/math_ops.py"], "protectedPaths": [], "notes": []}
                    if "T4)" in role:
                        return {"verdict": "complete", "summary": "T4", "patch": "", "protectedPatch": "", "touchedPaths": [], "protectedPaths": [], "notes": []}
                if role.startswith("Judgment"):
                    return {
                        "verdict": "complete",
                        "summary": "Supported",
                        "assessments": [{"criterionId": "AC1", "result": "supported", "evidence": "Check 1 passed"}],
                        "notes": [],
                    }
                raise AssertionError(f"Unexpected role {role}")

            res = asyncio.run(
                run_sprint_workflow(
                    repo_dir=repo,
                    goal="Sprint math + greeting",
                    agent_fn=mock_sprint,
                    db_path=db,
                )
            )
            integ = res["integration"]
            # T1 and T2 applied cleanly onto the integration branch; T3 conflicted cleanly; T4 skipped cleanly!
            self.assertEqual(integ["appliedTickets"], ["T1", "T2"])
            self.assertEqual([c["id"] for c in integ["conflicts"]], ["T3"])
            self.assertEqual(integ["skippedTickets"], ["T4"])
            self.assertTrue(all(c["exitCode"] == 0 for c in integ["checks"]))
            # Verify the integration branch actually exists in git with T1 & T2 commits
            log_out = _git(repo, "log", "--oneline", integ["branch"])
            self.assertIn("tarot(T1)", log_out)
            self.assertIn("tarot(T2)", log_out)

    def test_plugin_manifests_hooks_and_workflow_scripts_parse(self) -> None:
        manifest = json.loads((PLUGIN_ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["name"], "tarot")
        self.assertEqual(manifest["displayName"], "Tarot")
        self.assertEqual(len(manifest["suggestedPrompts"]), 3)
        allowed_keys = {
            "name", "description", "logo", "suggestedPrompts",
            "displayName", "version", "author", "homepage", "repository", "disabled",
        }
        self.assertTrue(set(manifest.keys()).issubset(allowed_keys))

        hooks = json.loads((PLUGIN_ROOT / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("tarot-policy-gate", hooks)
        self.assertIn("tarot-evidence-ledger", hooks)
        self.assertIn("tarot-stop-guard", hooks)

        skill = (PLUGIN_ROOT / "skills" / "tarot-club" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\nname: tarot-club\n"))

        # Check ticket.py and sprint.py parse cleanly with top-level await wrapped in async def
        for wf_name in ("ticket.py", "sprint.py"):
            src = (PLUGIN_ROOT / "skills" / "tarot-club" / "workflows" / wf_name).read_text(encoding="utf-8")
            wrapped = "async def _wf():\n" + "\n".join("    " + line for line in src.splitlines()) + "\n"
            ast.parse(wrapped, filename=wf_name)


if __name__ == "__main__":
    unittest.main()
