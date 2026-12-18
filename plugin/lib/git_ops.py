"""Git operations, complete tree fingerprinting, check runner, and sequential integration gate."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    ".next",
    ".cache",
}


class GitError(RuntimeError):
    """Raised on git command failure."""


def _run(
    argv: list[str],
    cwd: str | Path,
    timeout_s: int = 120,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=str(cwd),
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
        shell=False,
    )


def find_git_root(cwd: str | Path) -> Path:
    res = _run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, timeout_s=15)
    if res.returncode != 0 or not res.stdout.strip():
        raise GitError(f"Not a git repository: {cwd}")
    return Path(res.stdout.strip()).resolve()


def current_head(repo_dir: str | Path) -> str:
    res = _run(["git", "rev-parse", "HEAD"], cwd=repo_dir, timeout_s=15)
    return res.stdout.strip() if res.returncode == 0 else "UNBORN"


def tree_fingerprint(repo_dir: str | Path) -> str:
    """
    Hash HEAD plus every tracked and non-ignored file in the workspace.
    Unlike v0.2, this INCLUDES non-forbidden dot-directories such as .github/
    so CI/workflow edits are always covered by staleness detection.
    """
    root = Path(repo_dir).resolve()
    hasher = hashlib.sha256()
    hasher.update(f"HEAD:{current_head(root)}\n".encode("utf-8"))

    # Use git ls-files when inside a git repo so .gitignore is honored accurately.
    ls = _run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root, timeout_s=30)
    if ls.returncode == 0:
        rel_paths = sorted(p for p in ls.stdout.split("\x00") if p)
        for rel in rel_paths:
            parts = rel.replace("\\", "/").split("/")
            if any(part in SKIP_DIRS for part in parts):
                continue
            full = root / rel
            if not full.is_file() or full.is_symlink():
                continue
            file_hash = hashlib.sha256(full.read_bytes()).hexdigest()
            hasher.update(f"{rel}:{file_hash}\n".encode("utf-8"))
        return hasher.hexdigest()

    # Fallback walk for non-git directories
    entries: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            full = Path(dirpath) / fname
            if full.is_symlink():
                continue
            rel = full.relative_to(root).as_posix()
            entries.append((rel, full))
    for rel, full in sorted(entries):
        file_hash = hashlib.sha256(full.read_bytes()).hexdigest()
        hasher.update(f"{rel}:{file_hash}\n".encode("utf-8"))
    return hasher.hexdigest()


def run_checks(
    repo_dir: str | Path,
    commands: list[list[str]],
    timeout_s: int = 180,
) -> list[dict[str, Any]]:
    """Run configured argv commands directly (shell=False) and record deterministic evidence."""
    root = Path(repo_dir).resolve()
    before_hash = tree_fingerprint(root)
    results: list[dict[str, Any]] = []

    for index, cmd in enumerate(commands, start=1):
        started = time.monotonic()
        try:
            proc = _run(cmd, cwd=root, timeout_s=timeout_s)
            exit_code = proc.returncode
            stdout = (proc.stdout or "")[-40_000:]
            stderr = (proc.stderr or "")[-20_000:]
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            exit_code = -1
            stdout = (exc.stdout or "")[-40_000:] if isinstance(exc.stdout, str) else ""
            stderr = f"Command timed out after {timeout_s}s."
            timed_out = True
        except OSError as exc:
            exit_code = -2
            stdout = ""
            stderr = f"Failed to execute command {cmd[0]!r}: {exc}"
            timed_out = False

        duration_ms = int((time.monotonic() - started) * 1000)
        after_hash = tree_fingerprint(root)
        mutated = after_hash != before_hash

        results.append(
            {
                "checkNumber": index,
                "command": list(cmd),
                "exitCode": exit_code,
                "timedOut": timed_out,
                "durationMs": duration_ms,
                "stdout": stdout,
                "stderr": stderr,
                "treeHash": before_hash,
                "afterTreeHash": after_hash,
                "mutatedWorkspace": mutated,
            }
        )
    return results


def _apply_patch(work_dir: Path, patch_text: str, three_way: bool = False) -> tuple[bool, str]:
    if not patch_text or not patch_text.strip():
        return (True, "")
    argv = ["git", "apply", "--whitespace=nowarn"]
    if three_way:
        argv.append("--3way")
    # Send raw UTF-8 LF bytes so Python's Windows text-mode pipe never translates LF -> CRLF.
    normalized_bytes = patch_text.replace("\r\n", "\n").encode("utf-8")
    proc = subprocess.run(
        argv,
        cwd=str(work_dir),
        input=normalized_bytes,
        capture_output=True,
        timeout=30,
        shell=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).decode("utf-8", errors="replace").strip()
        return (False, err)
    return (True, "")


def remove_worktree(repo_root: str | Path, wt_dir: str | Path) -> None:
    root = Path(repo_root).resolve()
    wt = Path(wt_dir)
    _run(["git", "worktree", "remove", "--force", str(wt)], cwd=root, timeout_s=30)
    if wt.exists():
        shutil.rmtree(wt, ignore_errors=True)
    _run(["git", "worktree", "prune"], cwd=root, timeout_s=15)


_remove_worktree = remove_worktree


def create_worker_worktree(
    repo_dir: str | Path,
    base_ref: str = "HEAD",
    prefix: str = "tarot-worker-",
) -> Path:
    """Create an isolated detached git worktree at base_ref for a single worker agent."""
    root = find_git_root(repo_dir)
    wt_dir = Path(tempfile.mkdtemp(prefix=prefix))
    wt_dir.rmdir()
    add = _run(["git", "worktree", "add", "--detach", str(wt_dir), base_ref], cwd=root, timeout_s=30)
    if add.returncode != 0:
        raise GitError(f"Failed to create worker worktree at {base_ref}: {add.stderr.strip()}")
    return wt_dir


def extract_worktree_patch(wt_dir: str | Path, base_ref: str = "HEAD") -> str:
    """Deterministically extract a clean LF unified git diff (including new files) from a worker worktree."""
    wt = Path(wt_dir)
    _run(["git", "add", "-N", "."], cwd=wt, timeout_s=20)
    diff_res = _run(["git", "diff", base_ref], cwd=wt, timeout_s=30)
    return (diff_res.stdout or "").replace("\r\n", "\n")


def init_sprint_branch(repo_dir: str | Path, branch_name: str, base_ref: str = "HEAD") -> str:
    """Create or reset a clean sprint integration branch at base_ref without touching the working tree."""
    root = find_git_root(repo_dir)
    res = _run(["git", "branch", "-f", branch_name, base_ref], cwd=root, timeout_s=20)
    if res.returncode != 0:
        raise GitError(f"Failed to initialize sprint branch {branch_name}: {res.stderr.strip()}")
    rev = _run(["git", "rev-parse", branch_name], cwd=root, timeout_s=15)
    return rev.stdout.strip() if rev.returncode == 0 else current_head(root)


def verify_patch_in_worktree(
    repo_dir: str | Path,
    patch_text: str,
    full_checks: list[list[str]],
    test_patch_text: str = "",
    timeout_s: int = 180,
    base_ref: str = "HEAD",
) -> dict[str, Any]:
    """
    Apply a candidate patch (and optional Sun test patch) inside an ephemeral detached worktree
    at base_ref, compute the exact candidate tree hash, run all configured full checks, and clean up.
    """
    root = find_git_root(repo_dir)
    wt_dir = create_worker_worktree(root, base_ref=base_ref, prefix="tarot-verify-")

    try:
        sun_failed_on_base = None
        if test_patch_text and test_patch_text.strip():
            ok_test, err_test = _apply_patch(wt_dir, test_patch_text)
            if not ok_test:
                return {
                    "applied": False,
                    "applyError": f"Sun test patch failed to apply cleanly: {err_test}",
                    "candidateTreeHash": None,
                    "checks": [],
                    "diff": "",
                    "sunFailedOnBase": None,
                }
            # Verify The Sun's adversarial test actually catches the bug/missing feature on base_ref.
            if full_checks:
                base_results = run_checks(wt_dir, full_checks, timeout_s=timeout_s)
                sun_failed_on_base = any(r["exitCode"] != 0 for r in base_results)

        ok_patch, err_patch = _apply_patch(wt_dir, patch_text, three_way=True)
        if not ok_patch:
            return {
                "applied": False,
                "applyError": f"Candidate patch failed to apply cleanly: {err_patch}",
                "candidateTreeHash": None,
                "checks": [],
                "diff": "",
                "sunFailedOnBase": sun_failed_on_base,
            }

        # Stage intent-to-add for any newly created files so `git diff base_ref` captures everything.
        diff_text = extract_worktree_patch(wt_dir, base_ref=base_ref)
        candidate_hash = tree_fingerprint(wt_dir)
        checks = run_checks(wt_dir, full_checks, timeout_s=timeout_s) if full_checks else []

        return {
            "applied": True,
            "applyError": None,
            "candidateTreeHash": candidate_hash,
            "checks": checks,
            "diff": diff_text,
            "sunFailedOnBase": sun_failed_on_base,
        }
    finally:
        remove_worktree(root, wt_dir)


def integrate_wave_patches(
    repo_dir: str | Path,
    branch_name: str,
    wave_tickets: list[dict[str, Any]],
    full_checks: list[list[str]],
    *,
    prior_conflicts: set[str] | None = None,
    prior_skipped: set[str] | None = None,
    run_checks_now: bool = True,
    timeout_s: int = 180,
) -> dict[str, Any]:
    """
    Progressive Wave Integration Gate:
    Checks out an existing sprint branch in a temporary worktree, applies one wave's verified
    ticket patches sequentially as commits, isolates conflicts without corrupting applied commits,
    and optionally runs full_checks on the combined tree.
    """
    root = find_git_root(repo_dir)
    wt_dir = Path(tempfile.mkdtemp(prefix="tarot-wave-"))
    wt_dir.rmdir()
    add = _run(["git", "worktree", "add", str(wt_dir), branch_name], cwd=root, timeout_s=30)
    if add.returncode != 0:
        raise GitError(f"Failed to attach worktree to sprint branch {branch_name}: {add.stderr.strip()}")

    applied: list[str] = []
    conflicts: list[dict[str, str]] = []
    skipped: list[str] = []
    blocked_ids = set(prior_conflicts or ()) | set(prior_skipped or ())

    try:
        for item in wave_tickets:
            tid = item["id"]
            title = item.get("title", tid)
            patch_text = item.get("patch", "")
            deps = item.get("dependsOn", [])

            if any(d in blocked_ids or d in {c["id"] for c in conflicts} or d in skipped for d in deps):
                skipped.append(tid)
                continue

            if not patch_text or not patch_text.strip():
                applied.append(tid)
                continue

            ok, err = _apply_patch(wt_dir, patch_text, three_way=False)
            if not ok:
                _run(["git", "reset", "--hard", "HEAD"], cwd=wt_dir, timeout_s=20)
                _run(["git", "clean", "-fd"], cwd=wt_dir, timeout_s=20)
                conflicts.append({"id": tid, "error": err})
                continue

            _run(["git", "add", "-A"], cwd=wt_dir, timeout_s=20)
            commit = _run(
                [
                    "git",
                    "-c",
                    "user.name=Tarot Club Integration Gate",
                    "-c",
                    "user.email=tarot-club@local",
                    "commit",
                    "-m",
                    f"tarot({tid}): {title}",
                ],
                cwd=wt_dir,
                timeout_s=30,
            )
            if commit.returncode != 0:
                _run(["git", "reset", "--hard", "HEAD"], cwd=wt_dir, timeout_s=20)
                conflicts.append({"id": tid, "error": commit.stderr.strip() or commit.stdout.strip()})
                continue
            applied.append(tid)

        integrated_head = current_head(wt_dir)
        integrated_tree_hash = tree_fingerprint(wt_dir)
        checks = run_checks(wt_dir, full_checks, timeout_s=timeout_s) if (run_checks_now and full_checks) else []
        all_passed = (not run_checks_now) or (
            bool(checks) and all(c["exitCode"] == 0 and not c["mutatedWorkspace"] for c in checks)
        )

        return {
            "branch": branch_name,
            "head": integrated_head,
            "treeHash": integrated_tree_hash,
            "appliedTickets": applied,
            "conflicts": conflicts,
            "skippedTickets": skipped,
            "checks": checks,
            "integrationPassed": all_passed and not conflicts and not skipped,
        }
    finally:
        remove_worktree(root, wt_dir)


def integrate_sprint_patches(
    repo_dir: str | Path,
    branch_name: str,
    ordered_tickets: list[dict[str, Any]],
    full_checks: list[list[str]],
    timeout_s: int = 180,
) -> dict[str, Any]:
    """
    Sequential Integration Gate:
    Create a clean integration branch in a temporary worktree, apply verified ticket patches
    one by one in topological order, isolate conflicts without corrupting already-applied work,
    and run full_checks on the combined integrated tree.
    """
    root = find_git_root(repo_dir)
    wt_dir = Path(tempfile.mkdtemp(prefix="tarot-integrate-"))
    wt_dir.rmdir()

    # Create or reset integration branch from current HEAD inside the worktree
    add = _run(["git", "worktree", "add", "-B", branch_name, str(wt_dir), "HEAD"], cwd=root, timeout_s=30)
    if add.returncode != 0:
        raise GitError(f"Failed to create integration worktree for {branch_name}: {add.stderr.strip()}")

    applied: list[str] = []
    conflicts: list[dict[str, str]] = []
    skipped: list[str] = []

    try:
        for item in ordered_tickets:
            tid = item["id"]
            title = item.get("title", tid)
            patch_text = item.get("patch", "")
            deps = item.get("dependsOn", [])

            if any(d in {c["id"] for c in conflicts} or d in skipped for d in deps):
                skipped.append(tid)
                continue

            if not patch_text or not patch_text.strip():
                applied.append(tid)
                continue

            ok, err = _apply_patch(wt_dir, patch_text, three_way=False)
            if not ok:
                # Reset any partial index/working-tree residue before moving on
                _run(["git", "reset", "--hard", "HEAD"], cwd=wt_dir, timeout_s=20)
                _run(["git", "clean", "-fd"], cwd=wt_dir, timeout_s=20)
                conflicts.append({"id": tid, "error": err})
                continue

            _run(["git", "add", "-A"], cwd=wt_dir, timeout_s=20)
            commit = _run(
                [
                    "git",
                    "-c",
                    "user.name=Tarot Club Integration Gate",
                    "-c",
                    "user.email=tarot-club@local",
                    "commit",
                    "-m",
                    f"tarot({tid}): {title}",
                ],
                cwd=wt_dir,
                timeout_s=30,
            )
            if commit.returncode != 0:
                _run(["git", "reset", "--hard", "HEAD"], cwd=wt_dir, timeout_s=20)
                conflicts.append({"id": tid, "error": commit.stderr.strip() or commit.stdout.strip()})
                continue
            applied.append(tid)

        integrated_head = current_head(wt_dir)
        integrated_tree_hash = tree_fingerprint(wt_dir)
        checks = run_checks(wt_dir, full_checks, timeout_s=timeout_s) if full_checks else []
        all_passed = bool(checks) and all(c["exitCode"] == 0 and not c["mutatedWorkspace"] for c in checks)

        return {
            "branch": branch_name,
            "head": integrated_head,
            "treeHash": integrated_tree_hash,
            "appliedTickets": applied,
            "conflicts": conflicts,
            "skippedTickets": skipped,
            "checks": checks,
            "integrationPassed": all_passed and not conflicts and not skipped,
        }
    finally:
        _remove_worktree(root, wt_dir)
