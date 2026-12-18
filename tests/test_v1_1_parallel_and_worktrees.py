"""Tests for Tarot v1.1: parallel Sun||Magician, worktree diff extraction, model tiering, and progressive waves."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugin"
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from lib.config import load_repo_config  # noqa: E402
from lib.engine import run_sprint_workflow, run_ticket_workflow  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=True)
    return proc.stdout


def _extract_input(prompt: str) -> dict:
    marker = "INPUT:\n"
    return json.loads(prompt[prompt.index(marker) + len(marker):])


def _init_repo(root: Path) -> Path:
    repo = root / "v11_sample"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "import unittest\nfrom src.calc import add\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(1, 2), 3)\n",
        encoding="utf-8",
    )
    (repo / "tarot.json").write_text(
        json.dumps(
            {
                "checks": {
                    "fast": [[sys.executable, "-m", "unittest", "discover", "-s", "tests"]],
                    "full": [[sys.executable, "-m", "unittest", "discover", "-s", "tests"]],
                },
                "protectedPaths": ["tests"],
                "maxRounds": 3,
                "parallelSun": True,
            }
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    return repo


class TarotV11Tests(unittest.TestCase):
    def test_model_tiering_defaults_and_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = load_repo_config(root)
            self.assertEqual(cfg.model_for("empress", 1), "flash")
            self.assertEqual(cfg.model_for("empress", 2), "inherit")
            self.assertEqual(cfg.model_for("judgment", 1), "flash")
            self.assertEqual(cfg.model_for("judgment", 2), "inherit")
            self.assertEqual(cfg.model_for("hangedMan", 3), "flash")
            self.assertEqual(cfg.model_for("magician", 1), "inherit")
            self.assertEqual(cfg.model_for("sun", 2), "inherit")
            self.assertTrue(cfg.parallel_sun)

            (root / "tarot.json").write_text(
                json.dumps({"parallelSun": False, "models": {"empress": "pro", "magician": "flash"}}),
                encoding="utf-8",
            )
            cfg2 = load_repo_config(root)
            self.assertFalse(cfg2.parallel_sun)
            self.assertEqual(cfg2.model_for("empress", 1), "pro")
            self.assertEqual(cfg2.model_for("empress", 2), "pro")
            self.assertEqual(cfg2.model_for("magician", 1), "flash")

            (root / "tarot.json").write_text(json.dumps({"models": {"magician": "invalid_tier"}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_repo_config(root)

    def test_tier2_parallel_sun_and_magician_with_worktree_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _init_repo(root)
            db = root / "ledger.sqlite"

            in_flight = 0
            max_concurrent = 0
            observed_models: dict[str, str] = {}

            async def mock_parallel_tier2(prompt, schema, role, model="inherit", **kwargs):
                nonlocal in_flight, max_concurrent
                observed_models[role] = model
                inp = _extract_input(prompt)

                if role.startswith("The Empress"):
                    return {
                        "tier": 2,
                        "status": "ready",
                        "summary": "Add mul(a, b) with adversarial test",
                        "criteria": [
                            {
                                "requirement": "mul(3, 4) == 12 passes unittest",
                                "verification": "check",
                                "expectedEvidence": "unittest exits 0",
                                "checkNumbers": [1],
                            }
                        ],
                        "questions": [],
                        "riskNotes": [],
                    }

                if role.startswith("The Sun") or role.startswith("The Magician"):
                    in_flight += 1
                    max_concurrent = max(max_concurrent, in_flight)
                    try:
                        await asyncio.sleep(0.08)  # Ensure overlap when truly concurrent
                        worker_dir = Path(inp["workerDir"])
                        self.assertNotEqual(worker_dir.resolve(), repo.resolve())

                        if role.startswith("The Sun"):
                            # Edit directly inside workerDir and return empty testPatch!
                            (worker_dir / "tests" / "test_mul.py").write_text(
                                "import unittest\nfrom src.calc import mul\n\nclass MulTest(unittest.TestCase):\n    def test_mul(self):\n        self.assertEqual(mul(3, 4), 12)\n",
                                encoding="utf-8",
                            )
                            return {
                                "summary": "Wrote test_mul.py inside workerDir",
                                "testPatch": "",
                                "testPaths": ["tests/test_mul.py"],
                                "coveredCriteria": ["AC1"],
                                "notes": [],
                            }

                        # Magician writes directly inside its separate workerDir and returns empty patch!
                        (worker_dir / "src" / "calc.py").write_text(
                            "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n",
                            encoding="utf-8",
                        )
                        return {
                            "verdict": "complete",
                            "summary": "Added mul() inside workerDir",
                            "patch": "",
                            "protectedPatch": "",
                            "touchedPaths": ["src/calc.py"],
                            "protectedPaths": [],
                            "notes": [],
                        }
                    finally:
                        in_flight -= 1

                if role.startswith("Judgment"):
                    return {
                        "verdict": "complete",
                        "summary": "All criteria supported.",
                        "assessments": [{"criterionId": "AC1", "result": "supported", "evidence": "Check 1 passed"}],
                        "notes": [],
                    }
                raise AssertionError(f"Unexpected role {role}")

            res = asyncio.run(
                run_ticket_workflow(
                    repo_dir=repo,
                    objective="Add mul(a, b)",
                    tier_hint=2,
                    agent_fn=mock_parallel_tier2,
                    db_path=db,
                )
            )
            self.assertEqual(res["status"], "ready_with_protected")
            self.assertTrue(res["parallelSun"])
            self.assertTrue(res["sunFailedOnBase"])
            self.assertEqual(max_concurrent, 2, "Sun and Magician must execute concurrently in Tier 2")
            self.assertEqual(observed_models["The Empress"], "inherit")
            self.assertEqual(observed_models["Judgment R1"], "inherit")
            # Main working tree must remain 100% spotless!
            self.assertEqual(_git(repo, "status", "--porcelain").strip(), "")

    def test_tier3_progressive_wave_sees_upstream_files_and_keeps_main_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _init_repo(root)
            db = root / "ledger.sqlite"
            wave2_saw_wave1_file = False
            observed_models: dict[str, str] = {}

            async def mock_progressive_sprint(prompt, schema, role, model="inherit", **kwargs):
                nonlocal wave2_saw_wave1_file
                observed_models[role] = model
                inp = _extract_input(prompt)

                if role == "The Hanged Man":
                    return {
                        "summary": "Two dependent waves",
                        "tickets": [
                            {"id": "T1", "title": "Add shared API", "objective": "Create src/shared_api.py", "tier": 1, "dependsOn": [], "ownedPaths": ["src/shared_api.py"], "acceptanceHints": []},
                            {"id": "T2", "title": "Consume shared API", "objective": "Create src/consumer.py using shared_api", "tier": 1, "dependsOn": ["T1"], "ownedPaths": ["src/consumer.py"], "acceptanceHints": []},
                        ],
                    }

                if role.startswith("The Empress"):
                    if "T2)" in role:
                        # Wave 2 Empress inspects a read-only checkout of Wave 1's sprint branch!
                        self.assertTrue((Path(inp["repoRoot"]) / "src" / "shared_api.py").is_file())
                    return {
                        "tier": 1,
                        "status": "ready",
                        "summary": "Brief",
                        "criteria": [{"requirement": "Tests pass", "verification": "check", "expectedEvidence": "exit 0", "checkNumbers": [1]}],
                        "questions": [],
                        "riskNotes": [],
                    }

                if role.startswith("The Magician"):
                    worker_dir = Path(inp["workerDir"])
                    if "T1)" in role:
                        (worker_dir / "src" / "shared_api.py").write_text("ANSWER = 42\n", encoding="utf-8")
                        return {"verdict": "complete", "summary": "T1", "patch": "", "protectedPatch": "", "touchedPaths": ["src/shared_api.py"], "protectedPaths": [], "notes": []}
                    if "T2)" in role:
                        wave2_saw_wave1_file = (worker_dir / "src" / "shared_api.py").is_file()
                        (worker_dir / "src" / "consumer.py").write_text("from src.shared_api import ANSWER\nDOUBLE = ANSWER * 2\n", encoding="utf-8")
                        return {"verdict": "complete", "summary": "T2", "patch": "", "protectedPatch": "", "touchedPaths": ["src/consumer.py"], "protectedPaths": [], "notes": []}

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
                    goal="Two-wave progressive integration",
                    agent_fn=mock_progressive_sprint,
                    db_path=db,
                )
            )
            self.assertEqual(res["status"], "ready")
            self.assertTrue(wave2_saw_wave1_file, "Wave 2 worker must see Wave 1 committed files!")
            self.assertTrue(res["integration"]["progressiveWaves"])
            self.assertEqual(res["integration"]["appliedTickets"], ["T1", "T2"])
            self.assertEqual(observed_models["The Hanged Man"], "flash")
            # Main working tree stayed 100% spotless throughout the entire sprint!
            self.assertEqual(_git(repo, "status", "--porcelain").strip(), "")


if __name__ == "__main__":
    unittest.main()
