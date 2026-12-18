"""Project configuration, stack auto-detection, and protected-path risk policy."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FORBIDDEN_PATH_RE = re.compile(
    r"(^|/)(\.git|\.ssh|\.aws|\.azure|\.gnupg)(/|$)"
    r"|(^|/)(\.env(?:\.[^/]+)?|credentials(?:\.[^/]+)?|secrets(?:\.[^/]+)?|id_rsa|id_ed25519)$"
    r"|\.(pem|key|p12|pfx)$",
    re.IGNORECASE,
)

PROTECTED_CATEGORY_RE = re.compile(
    r"(^|/)(tests?|__tests__|migrations?|deploy|infra|scripts|bin|\.github)(\/|$)"
    r"|(^|/)(package(?:-lock)?\.json|pnpm-lock\.yaml|yarn\.lock|pyproject\.toml|poetry\.lock"
    r"|requirements[^/]*\.txt|cargo\.toml|cargo\.lock|go\.mod|go\.sum|dockerfile|compose[^/]*\.ya?ml"
    r"|docker-compose[^/]*\.ya?ml|[^/]*\.config\.[^/]+)$"
    r"|\.(test|spec)\."
    r"|(^|/)test_[^/]+\.py$"
    r"|_test\.go$",
    re.IGNORECASE,
)

EXECUTABLE_EXT_RE = re.compile(r"\.(ps1|cmd|bat|sh|exe|dll)$", re.IGNORECASE)
WINDOWS_RESERVED_RE = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$", re.IGNORECASE)

VALID_MODEL_TIERS = {"inherit", "flash_lite", "flash", "pro"}
DEFAULT_SEAT_MODELS: dict[str, str] = {
    "empressTier1": "flash",
    "empressTier2": "inherit",
    "hangedMan": "flash",
    "magician": "inherit",
    "sun": "inherit",
    "star": "inherit",
    "judgmentTier1": "flash",
    "judgmentTier2": "inherit",
}


@dataclass
class RepoConfig:
    repo_root: str
    has_explicit_config: bool = False
    fast_checks: list[list[str]] = field(default_factory=list)
    full_checks: list[list[str]] = field(default_factory=list)
    protected_paths: list[str] = field(default_factory=list)
    max_rounds: int = 3
    strict_policy: bool = True
    integration_branch_prefix: str = "tarot/sprint-"
    detected_stack: str = "unknown"
    models: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SEAT_MODELS))
    parallel_sun: bool = True

    def model_for(self, seat: str, tier: int = 1) -> str:
        if seat == "empress":
            key = "empressTier2" if tier >= 2 else "empressTier1"
            return self.models.get(key, DEFAULT_SEAT_MODELS[key])
        if seat == "judgment":
            key = "judgmentTier2" if tier >= 2 else "judgmentTier1"
            return self.models.get(key, DEFAULT_SEAT_MODELS[key])
        return self.models.get(seat, DEFAULT_SEAT_MODELS.get(seat, "inherit"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "repoRoot": self.repo_root,
            "hasExplicitConfig": self.has_explicit_config,
            "checks": {
                "fast": self.fast_checks,
                "full": self.full_checks,
            },
            "protectedPaths": self.protected_paths,
            "maxRounds": self.max_rounds,
            "strictPolicy": self.strict_policy,
            "integrationBranchPrefix": self.integration_branch_prefix,
            "detectedStack": self.detected_stack,
            "models": dict(self.models),
            "parallelSun": self.parallel_sun,
        }


def normalize_rel_path(raw_path: str, repo_root: str | Path | None = None) -> str:
    """Normalize a path to POSIX repo-relative form and validate Windows/traversal safety."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("Path must be a non-empty string.")
    if "\x00" in raw_path:
        raise ValueError("Path contains NUL byte.")

    candidate = raw_path
    if repo_root is not None:
        root_p = Path(repo_root).resolve()
        p = Path(candidate)
        if p.is_absolute():
            try:
                candidate = p.resolve().relative_to(root_p).as_posix()
            except ValueError as exc:
                raise ValueError(f"Path escapes repository root: {raw_path}") from exc

    posix = candidate.replace("\\", "/")
    if posix.startswith("/") or re.match(r"^[A-Za-z]:", posix):
        raise ValueError(f"Path must be repository-relative: {raw_path}")
    while posix.startswith("./"):
        posix = posix[2:]
    posix = posix.rstrip("/")

    if not posix:
        raise ValueError(f"Path must be repository-relative: {raw_path}")

    segments = posix.split("/")
    for seg in segments:
        if not seg or seg in (".", ".."):
            raise ValueError(f"Path traversal or empty segment is forbidden: {raw_path}")
        if seg.endswith(" ") or seg.endswith("."):
            raise ValueError(f"Windows-incompatible trailing space/dot in path: {raw_path}")
        if WINDOWS_RESERVED_RE.match(seg):
            raise ValueError(f"Windows reserved device name in path: {raw_path}")
        if re.search(r'[<>:"|?*\x00-\x1f\x7f]', seg):
            raise ValueError(f"Illegal character in path: {raw_path}")

    return posix


def classify_path_risk(
    rel_path: str,
    op: str = "write",
    protected_paths: list[str] | tuple[str, ...] = (),
    repo_root: str | Path | None = None,
) -> tuple[str, str | None]:
    """Return (level, reason) where level is 'deny', 'protected', or 'routine'."""
    try:
        norm = normalize_rel_path(rel_path, repo_root=repo_root)
    except ValueError as exc:
        return ("deny", str(exc))

    if FORBIDDEN_PATH_RE.search(norm):
        return ("deny", f"Credential, secret, or git-internal path is forbidden: {norm}")

    if op == "delete":
        return ("protected", f"File deletion requires owner approval: {norm}")

    lower = norm.lower()
    for prefix in protected_paths:
        clean_prefix = prefix.replace("\\", "/").strip("/").lower()
        if not clean_prefix:
            continue
        if lower == clean_prefix or lower.startswith(clean_prefix + "/"):
            return ("protected", f"Matches project protectedPaths entry '{prefix}': {norm}")

    if PROTECTED_CATEGORY_RE.search(norm):
        return ("protected", f"Tests, dependencies, CI, or operational config: {norm}")

    if EXECUTABLE_EXT_RE.search(norm):
        return ("protected", f"Executable script or binary file: {norm}")

    return ("routine", None)


def _validate_command_list(value: Any, label: str) -> list[list[str]]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 10:
        raise ValueError(f"{label} must be a list of up to 10 argv command arrays.")
    out: list[list[str]] = []
    for cmd in value:
        if (
            not isinstance(cmd, list)
            or not cmd
            or len(cmd) > 40
            or any(not isinstance(arg, str) or not arg or "\x00" in arg for arg in cmd)
        ):
            raise ValueError(f"Invalid argv entry in {label}: {cmd!r}")
        out.append(list(cmd))
    return out


def _detect_stack_checks(root: Path) -> tuple[str, list[list[str]], list[list[str]]]:
    pkg_json = root / "package.json"
    if pkg_json.is_file():
        runner = "npm"
        if (root / "pnpm-lock.yaml").is_file():
            runner = "pnpm"
        elif (root / "yarn.lock").is_file():
            runner = "yarn"
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8"))
            scripts = pkg.get("scripts") or {}
        except (OSError, ValueError):
            scripts = {}
        fast: list[list[str]] = []
        full: list[list[str]] = []
        if "typecheck" in scripts:
            fast.append([runner, "run", "typecheck"])
        if "test" in scripts:
            cmd = [runner, "test"] if runner != "pnpm" else ["pnpm", "test"]
            if not fast:
                fast.append(cmd)
            full.append(cmd)
        if "lint" in scripts:
            full.append([runner, "run", "lint"])
        if "build" in scripts:
            full.append([runner, "run", "build"])
        return ("node", fast, full)

    if (root / "pyproject.toml").is_file() or (root / "pytest.ini").is_file() or (root / "setup.cfg").is_file():
        has_pytest = (root / "pytest.ini").is_file()
        if not has_pytest and (root / "pyproject.toml").is_file():
            try:
                text = (root / "pyproject.toml").read_text(encoding="utf-8")
                has_pytest = "pytest" in text
            except OSError:
                pass
        cmd = ["python", "-m", "pytest", "-q"] if has_pytest else ["python", "-m", "unittest", "discover"]
        return ("python", [cmd], [cmd])

    if (root / "Cargo.toml").is_file():
        return ("rust", [["cargo", "check"]], [["cargo", "test"]])

    if (root / "go.mod").is_file():
        return ("go", [["go", "vet", "./..."]], [["go", "test", "./..."]])

    makefile = root / "Makefile"
    if makefile.is_file():
        try:
            text = makefile.read_text(encoding="utf-8")
            if re.search(r"^test\s*:", text, re.MULTILINE):
                return ("make", [["make", "test"]], [["make", "test"]])
        except OSError:
            pass

    if (root / "tests").is_dir() and any((root / "tests").glob("test_*.py")):
        cmd = ["python", "-m", "unittest", "discover", "-s", "tests"]
        return ("python", [cmd], [cmd])

    return ("unknown", [], [])


def load_repo_config(repo_root: str | Path) -> RepoConfig:
    """Load tarot.json if present; otherwise auto-detect stack checks safely."""
    root = Path(repo_root).resolve()
    stack, auto_fast, auto_full = _detect_stack_checks(root)
    config_file = root / "tarot.json"

    if not config_file.is_file():
        return RepoConfig(
            repo_root=str(root),
            has_explicit_config=False,
            fast_checks=auto_fast,
            full_checks=auto_full,
            protected_paths=[],
            detected_stack=stack,
        )

    raw = json.loads(config_file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("tarot.json must be a JSON object.")

    checks_raw = raw.get("checks") or {}
    if not isinstance(checks_raw, dict):
        raise ValueError("tarot.json 'checks' must be an object with 'fast' and/or 'full'.")

    full_checks = _validate_command_list(checks_raw.get("full"), "checks.full") if "full" in checks_raw else auto_full
    fast_checks = (
        _validate_command_list(checks_raw.get("fast"), "checks.fast")
        if "fast" in checks_raw
        else (auto_fast or full_checks)
    )

    protected = raw.get("protectedPaths") or []
    if not isinstance(protected, list) or not all(isinstance(p, str) and p.strip() for p in protected):
        raise ValueError("tarot.json 'protectedPaths' must be a list of non-empty path prefixes.")

    max_rounds = raw.get("maxRounds", 3)
    if not isinstance(max_rounds, int) or not (1 <= max_rounds <= 6):
        raise ValueError("tarot.json 'maxRounds' must be an integer between 1 and 6.")

    strict_policy = bool(raw.get("strictPolicy", True))
    parallel_sun = bool(raw.get("parallelSun", True))
    prefix = str(raw.get("integrationBranchPrefix", "tarot/sprint-")).strip() or "tarot/sprint-"
    if not re.match(r"^[A-Za-z0-9._/-]+$", prefix):
        raise ValueError("tarot.json 'integrationBranchPrefix' contains invalid git branch characters.")

    models = dict(DEFAULT_SEAT_MODELS)
    raw_models = raw.get("models")
    if raw_models is not None:
        if not isinstance(raw_models, dict):
            raise ValueError("tarot.json 'models' must be a JSON object mapping seat names to model tiers.")
        for k, v in raw_models.items():
            if not isinstance(v, str) or v not in VALID_MODEL_TIERS:
                raise ValueError(f"Invalid model tier for seat '{k}': {v!r} (expected one of {sorted(VALID_MODEL_TIERS)})")
            if k == "empress":
                models["empressTier1"] = v
                models["empressTier2"] = v
            elif k == "judgment":
                models["judgmentTier1"] = v
                models["judgmentTier2"] = v
            elif k in DEFAULT_SEAT_MODELS:
                models[k] = v
            else:
                raise ValueError(f"Unknown seat name in tarot.json 'models': {k!r}")

    return RepoConfig(
        repo_root=str(root),
        has_explicit_config=True,
        fast_checks=fast_checks,
        full_checks=full_checks,
        protected_paths=protected,
        max_rounds=max_rounds,
        strict_policy=strict_policy,
        integration_branch_prefix=prefix,
        detected_stack=stack,
        models=models,
        parallel_sun=parallel_sun,
    )
