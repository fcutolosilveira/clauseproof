#!/usr/bin/env python3
"""Deterministic self-check gate for the ClauseProof repository.

Run before concluding any task:

    python scripts/verify_branch.py

Stdlib only. Exits 0 when every check passes (warnings allowed), exits 1
when any check fails. Checks performed:

1. Current git branch is NOT `main` (detached HEAD -> warning only).
2. Forbidden paths (.env, .venv/, test.png, __pycache__/) are neither tracked
   (`git ls-files`) nor staged (`git diff --cached --name-only`).
3. Every *.json file under data/ parses as valid JSON.
4. data/dataset_manifest.json (if present) carries the required per-case keys.
5. STATUS.md exists and is non-empty.
6. python -m unittest discover -s . -p "test_*.py" passes.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_MANIFEST_KEYS = (
    "id",
    "name",
    "source_url",
    "license",
    "license_status",
    "modality",
    "pii_risk",
    "target_rule",
    "expected_verdicts",
)
FORBIDDEN_PATHS = (".env", ".venv/", "test.png", "__pycache__/")

NO_TESTS_EXIT_CODE = 5  # unittest returns 5 when no tests were discovered


def run_git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def git_lines(*args: str) -> list[str]:
    result = run_git(*args)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line.strip()]


def is_forbidden(path: str) -> bool:
    normalized = path.replace("\\", "/")
    return any(
        normalized == entry.rstrip("/")
        or normalized.startswith(entry.rstrip("/") + "/")
        for entry in FORBIDDEN_PATHS
    )


def load_json(path: Path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    checks: list[tuple[str, str, str]] = []

    def record(name: str, ok: bool, detail: str = "", warn: bool = False) -> None:
        status = "WARN" if warn else ("PASS" if ok else "FAIL")
        checks.append((name, status, detail))

    # 1) Branch guard -------------------------------------------------------
    try:
        branch = git_lines("rev-parse", "--abbrev-ref", "HEAD")[0]
    except (RuntimeError, IndexError) as exc:
        record("branch is not main", False, f"could not resolve branch: {exc}")
    else:
        if branch == "HEAD":
            record("branch is not main", True, "detached HEAD state - warning only", warn=True)
        elif branch == "main":
            record("branch is not main", False, "currently on main; use a feature branch")
        else:
            record("branch is not main", True, branch)

    # 2) Forbidden paths ----------------------------------------------------
    try:
        tracked = git_lines("ls-files")
        staged = git_lines("diff", "--cached", "--name-only")
    except RuntimeError as exc:
        record("forbidden paths not tracked/staged", False, str(exc))
    else:
        bad_tracked = sorted(p for p in tracked if is_forbidden(p))
        bad_staged = sorted(p for p in staged if is_forbidden(p))
        parts = []
        if bad_tracked:
            parts.append(f"tracked: {', '.join(bad_tracked)}")
        if bad_staged:
            parts.append(f"staged: {', '.join(bad_staged)}")
        record(
            "forbidden paths not tracked/staged",
            not parts,
            "; ".join(parts) if parts else f"{len(tracked)} tracked, {len(staged)} staged path(s) clean",
        )

    # 3) JSON files under data/ --------------------------------------------
    data_dir = ROOT / "data"
    json_files = sorted(data_dir.rglob("*.json")) if data_dir.is_dir() else []
    json_errors = []
    for path in json_files:
        try:
            load_json(path)
        except (OSError, ValueError) as exc:
            json_errors.append(f"{path.name}: {exc}")
    record(
        "data/*.json parse cleanly",
        not json_errors,
        f"{len(json_files)} file(s) checked" + (f"; errors: {'; '.join(json_errors)}" if json_errors else ""),
    )

    # 4) Manifest required keys --------------------------------------------
    manifest_path = data_dir / "dataset_manifest.json"
    if not manifest_path.exists():
        record("manifest required keys", True, "data/dataset_manifest.json absent - skipped")
    else:
        try:
            manifest = load_json(manifest_path)
        except ValueError as exc:
            record("manifest required keys", False, f"unparseable: {exc}")
        else:
            cases = manifest.get("cases") if isinstance(manifest, dict) else None
            if not isinstance(cases, list):
                record("manifest required keys", False, "manifest is missing a top-level 'cases' list")
            else:
                problems = []
                for index, case in enumerate(cases):
                    if not isinstance(case, dict):
                        problems.append(f"cases[{index}]: entry is not an object")
                        continue
                    for key in REQUIRED_MANIFEST_KEYS:
                        if key not in case:
                            problems.append(f"cases[{index}] ({case.get('id', '?')}): missing '{key}'")
                record(
                    "manifest required keys",
                    not problems,
                    f"{len(cases)} case(s) checked" + (f"; problems: {'; '.join(problems)}" if problems else ""),
                )

    # 5) STATUS.md ----------------------------------------------------------
    status_md = ROOT / "STATUS.md"
    if status_md.exists():
        size = status_md.stat().st_size
        record("STATUS.md exists and non-empty", size > 0, f"{size} byte(s)")
    else:
        record("STATUS.md exists and non-empty", False, "missing")

    # 6) Unit tests ----------------------------------------------------------
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    meaningful = [line for line in output.splitlines() if line.strip()]
    tail = " | ".join(meaningful[-2:]) if meaningful else ""
    if proc.returncode == 0:
        record("unittest discover", True, tail or "all tests passed")
    elif proc.returncode == NO_TESTS_EXIT_CODE:
        record("unittest discover", True, "no test files discovered - warning only", warn=True)
    else:
        record(
            "unittest discover",
            False,
            output[-600:] if output else f"exit code {proc.returncode}",
        )

    # Summary -----------------------------------------------------------------
    width = 66
    print("=" * width)
    print(f"VERIFY_BRANCH SELF-CHECK - repo: {ROOT}")
    print("=" * width)
    for name, status, detail in checks:
        line = f"[{status}] {name}"
        if detail:
            line += f" - {detail}"
        print(line)
    print("-" * width)
    failures = sum(1 for _, status, _ in checks if status == "FAIL")
    warnings = sum(1 for _, status, _ in checks if status == "WARN")
    if failures:
        print(f"RESULT: FAIL - {failures} check(s) failed, {warnings} warning(s)")
        return 1
    print(f"RESULT: PASS - {len(checks)} check(s) passed, {warnings} warning(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())