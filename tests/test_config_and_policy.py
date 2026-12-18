"""Tests for repo stack detection, tarot.json config, path risk classification, and PreToolUse hook."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugin"
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from hooks.policy_gate import evaluate_pre_tool_use  # noqa: E402
from lib.config import classify_path_risk, load_repo_config, normalize_rel_path  # noqa: E402
from lib.ledger import EvidenceLedger  # noqa: E402


class ConfigAndPolicyTests(unittest.TestCase):
    def test_windows_and_traversal_paths_fail_closed(self) -> None:
        bad_paths = [
            "../outside.txt",
            "src/../../etc/passwd",
            "src/NUL.txt",
            "x/COM1",
            "trailing.",
            "trailing ",
            "bad:name.txt",
            "C:/outside.txt",
            "/etc/hosts",
        ]
        for bad in bad_paths:
            with self.subTest(path=bad):
                level, _ = classify_path_risk(bad)
                self.assertEqual(level, "deny")

        self.assertEqual(normalize_rel_path(r"src\app\main.py"), "src/app/main.py")

    def test_risk_classification_categories(self) -> None:
        for secret in [".env", ".env.production", ".ssh/id_rsa", "certs/server.pem", ".git/config"]:
            level, _ = classify_path_risk(secret)
            self.assertEqual(level, "deny", secret)

        for prot in [
            "package.json",
            "package-lock.json",
            "tests/test_app.py",
            "src/foo.test.ts",
            ".github/workflows/ci.yml",
            "scripts/deploy.ps1",
            "src/auth/login.py",
        ]:
            level, _ = classify_path_risk(prot, protected_paths=["src/auth"])
            self.assertEqual(level, "protected", prot)

        level_del, _ = classify_path_risk("src/app.py", op="delete")
        self.assertEqual(level_del, "protected")

        level_ok, _ = classify_path_risk("src/app.py", protected_paths=["src/auth"])
        self.assertEqual(level_ok, "routine")

    def test_auto_detection_and_explicit_tarot_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "package.json").write_text(
                json.dumps({"scripts": {"typecheck": "tsc --noEmit", "test": "vitest run", "lint": "eslint ."}}),
                encoding="utf-8",
            )
            (root / "pnpm-lock.yaml").write_text("lockfileVersion: 9\n", encoding="utf-8")
            cfg = load_repo_config(root)
            self.assertFalse(cfg.has_explicit_config)
            self.assertEqual(cfg.detected_stack, "node")
            self.assertEqual(cfg.fast_checks, [["pnpm", "run", "typecheck"]])
            self.assertEqual(cfg.full_checks, [["pnpm", "test"], ["pnpm", "run", "lint"]])

            # Explicit tarot.json overrides auto-detected checks
            (root / "tarot.json").write_text(
                json.dumps(
                    {
                        "checks": {"fast": [["node", "--test"]], "full": [["node", "--test"]]},
                        "protectedPaths": ["src/billing"],
                        "maxRounds": 2,
                    }
                ),
                encoding="utf-8",
            )
            cfg2 = load_repo_config(root)
            self.assertTrue(cfg2.has_explicit_config)
            self.assertEqual(cfg2.full_checks, [["node", "--test"]])
            self.assertEqual(cfg2.protected_paths, ["src/billing"])
            self.assertEqual(cfg2.max_rounds, 2)

    def test_policy_gate_hook_subprocess_behavior(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "repo"
            art = Path(tmp) / "artifacts"
            ws.mkdir()
            art.mkdir()

            def run_hook(payload: dict, plugin_data: Path | None = None) -> dict:
                env = dict(os.environ)
                if plugin_data:
                    env["PLUGIN_DATA"] = str(plugin_data)
                proc = subprocess.run(
                    [sys.executable, str(PLUGIN_ROOT / "hooks" / "policy_gate.py")],
                    input=json.dumps(payload),
                    capture_output=True,
                    text=True,
                    cwd=str(PLUGIN_ROOT),
                    env=env,
                    check=True,
                )
                out = json.loads(proc.stdout)
                self.assertTrue(set(out.keys()).issubset({"decision", "reason"}))
                return out

            # 1. Always denies .env even in casual repo
            res = run_hook(
                {
                    "workspacePaths": [str(ws)],
                    "artifactDirectoryPath": str(art),
                    "toolCall": {"name": "write_file", "args": {"Path": str(ws / ".env")}},
                }
            )
            self.assertEqual(res["decision"], "deny")

            # 2. Allows Antigravity artifact writes
            res = run_hook(
                {
                    "workspacePaths": [str(ws)],
                    "artifactDirectoryPath": str(art),
                    "toolCall": {"name": "write_file", "args": {"Path": str(art / "plan.md")}},
                }
            )
            self.assertEqual(res["decision"], "allow")

            # 3. Casual repo without tarot.json or active run: no nagging on test edits
            res = run_hook(
                {
                    "workspacePaths": [str(ws)],
                    "artifactDirectoryPath": str(art),
                    "toolCall": {"name": "edit_file", "args": {"Path": str(ws / "tests" / "a.test.js")}},
                }
            )
            self.assertEqual(res["decision"], "allow")

            # 4. With tarot.json present: prompts force_ask on protected paths
            (ws / "tarot.json").write_text(
                json.dumps({"protectedPaths": ["src/auth"], "strictPolicy": True}),
                encoding="utf-8",
            )
            res = run_hook(
                {
                    "workspacePaths": [str(ws)],
                    "artifactDirectoryPath": str(art),
                    "toolCall": {"name": "edit_file", "args": {"Path": str(ws / "src" / "auth" / "jwt.ts")}},
                }
            )
            self.assertEqual(res["decision"], "force_ask")

            # 5. Destructive git command triggers force_ask
            res = run_hook(
                {
                    "workspacePaths": [str(ws)],
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "git push --force origin main"}},
                }
            )
            self.assertEqual(res["decision"], "force_ask")

            # 5b. No active workspace open: allows non-secret absolute paths, still denies .env
            res = run_hook(
                {
                    "workspacePaths": [],
                    "toolCall": {"name": "write_file", "args": {"Path": str(ws / "README.md")}},
                }
            )
            self.assertEqual(res["decision"], "allow")
            res = run_hook(
                {
                    "workspacePaths": [],
                    "toolCall": {"name": "write_file", "args": {"Path": str(ws / ".env")}},
                }
            )
            self.assertEqual(res["decision"], "deny")

            # 6. Active ledger conversation enforces force_ask even without tarot.json
            (ws / "tarot.json").unlink()
            pdata = Path(tmp) / "pdata"
            ledger = EvidenceLedger(db_path=pdata / "ledger.sqlite")
            ledger.start_run(str(ws), "ticket", 1, "test", "base123", conversation_id="conv-active")
            ledger.close()
            res = run_hook(
                {
                    "conversationId": "conv-active",
                    "workspacePaths": [str(ws)],
                    "toolCall": {"name": "edit_file", "args": {"Path": str(ws / "package.json")}},
                },
                plugin_data=pdata,
            )
            self.assertEqual(res["decision"], "force_ask")


if __name__ == "__main__":
    unittest.main()
