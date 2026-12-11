"""Static analysis integration for ruff, bandit, and ESLint.

Enforces strict security isolation:
- Never executes code from the analyzed repository.
- Linters ignore the repository's own configuration files:
  - ruff: runs with --isolated and --no-cache
  - bandit: runs without external config files, pure AST security scan
  - eslint: runs with --no-config-lookup (or --no-eslintrc)
- Enforces strict timeouts and sandboxed relative path resolution.
- Normalizes findings into the IssueItem schema with a documented severity mapping.
- Caps results to the top 30 issues ranked by severity, then file, then line.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Literal

from app.schemas import IssueItem


# ── Severity Mapping Documentation ───────────────────────────────────────────
#
# Bandit:
#   - "HIGH"   -> "high"
#   - "MEDIUM" -> "medium"
#   - "LOW"    -> "low"
#
# Ruff:
#   - Security rules (codes starting with 'S'): "high"
#   - Critical errors (E999 syntax error, F821 undefined name, F822, F823): "high"
#   - Bugbear & general errors (starting with 'B', 'F', 'E'): "medium"
#   - Warnings, formatting, imports, conventions ('W', 'I', 'D', 'C', 'N', 'UP'): "low"
#
# ESLint:
#   - severity == 2 (error):
#     - security or syntax rules: "high"
#     - standard errors: "medium"
#   - severity == 1 (warning): "low"
# ─────────────────────────────────────────────────────────────────────────────


SEVERITY_ORDER: dict[str, int] = {
    "high": 0,
    "medium": 1,
    "low": 2,
}


def _find_executable(name: str) -> str | None:
    """Find a tool executable in the current virtualenv or system PATH."""
    scripts_dir = Path(sys.prefix) / ("Scripts" if os.name == "nt" else "bin")
    for ext in (".exe", ".cmd", ".bat", ""):
        candidate = scripts_dir / f"{name}{ext}"
        if candidate.is_file():
            return str(candidate)

    found = shutil.which(name)
    if found:
        return found
    return None


def _map_ruff_severity(code: str, ruff_severity: str) -> Literal["low", "medium", "high"]:
    """Map ruff rule codes and severity strings to our 3-tier severity."""
    code_upper = code.upper()
    if code_upper.startswith("S") or code_upper in {"E999", "F821", "F822", "F823"}:
        return "high"
    if code_upper.startswith("B") or code_upper.startswith("F") or code_upper.startswith("E"):
        return "medium"
    return "low"


def _map_bandit_severity(severity_str: str) -> Literal["low", "medium", "high"]:
    """Map bandit severity to our 3-tier severity."""
    sev = severity_str.strip().upper()
    if sev == "HIGH":
        return "high"
    if sev == "MEDIUM":
        return "medium"
    return "low"


def _map_eslint_severity(eslint_severity: int, rule_id: str) -> Literal["low", "medium", "high"]:
    """Map eslint numerical severity to our 3-tier severity."""
    if eslint_severity == 2:
        rule_lower = rule_id.lower()
        if "security" in rule_lower or "no-eval" in rule_lower:
            return "high"
        return "medium"
    return "low"


def _safe_relative_path(file_path_str: str, root_path: Path) -> str | None:
    """Validate that the file path is safely contained within root_path.

    Returns the normalized relative path string or None if path traversal is detected.
    """
    try:
        raw_path = Path(file_path_str)
        if not raw_path.is_absolute():
            resolved = (root_path / raw_path).resolve()
        else:
            resolved = raw_path.resolve()

        rel_path = resolved.relative_to(root_path.resolve())
        return str(rel_path).replace("\\", "/")
    except (ValueError, OSError):
        return None


def run_ruff(
    root_path: Path,
    timeout_seconds: int = 30,
    executable: str | None = None,
) -> tuple[list[IssueItem], list[str]]:
    """Run ruff in isolated mode with JSON output."""
    issues: list[IssueItem] = []
    warnings: list[str] = []

    ruff_bin = executable or _find_executable("ruff")
    if not ruff_bin or not Path(ruff_bin).is_file():
        warnings.append("ruff executable not found; skipping ruff linting.")
        return issues, warnings

    cmd = [
        ruff_bin,
        "check",
        "--isolated",
        "--no-cache",
        "--output-format=json",
        str(root_path),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        warnings.append(f"ruff timed out after {timeout_seconds} seconds.")
        return issues, warnings
    except Exception as exc:
        warnings.append(f"Failed to execute ruff: {exc}")
        return issues, warnings

    if proc.stdout.strip():
        try:
            records = json.loads(proc.stdout)
            for i, rec in enumerate(records):
                file_full = rec.get("filename", "")
                rel_file = _safe_relative_path(file_full, root_path)
                if not rel_file:
                    continue

                code = rec.get("code") or "RUFF"
                loc = rec.get("location", {})
                line = int(loc.get("row", 1)) if loc else 1
                msg = rec.get("message", "")
                sev = _map_ruff_severity(code, rec.get("severity", "error"))

                issues.append(
                    IssueItem(
                        id=f"ruff-{rel_file}:{line}-{code}",
                        tool="ruff",
                        rule_id=code,
                        severity=sev,
                        file=rel_file,
                        line=line,
                        message=msg,
                    )
                )
        except Exception as exc:
            warnings.append(f"Failed to parse ruff output: {exc}")

    return issues, warnings


def run_bandit(
    root_path: Path,
    timeout_seconds: int = 30,
    executable: str | None = None,
) -> tuple[list[IssueItem], list[str]]:
    """Run bandit in isolated mode with JSON output."""
    issues: list[IssueItem] = []
    warnings: list[str] = []

    bandit_bin = executable or _find_executable("bandit")
    if not bandit_bin or not Path(bandit_bin).is_file():
        warnings.append("bandit executable not found; skipping bandit security analysis.")
        return issues, warnings

    cmd = [
        bandit_bin,
        "-f",
        "json",
        "-r",
        str(root_path),
        "-q",
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        warnings.append(f"bandit timed out after {timeout_seconds} seconds.")
        return issues, warnings
    except Exception as exc:
        warnings.append(f"Failed to execute bandit: {exc}")
        return issues, warnings

    if proc.stdout.strip():
        try:
            data = json.loads(proc.stdout)
            results = data.get("results", [])
            for res in results:
                file_full = res.get("filename", "")
                rel_file = _safe_relative_path(file_full, root_path)
                if not rel_file:
                    continue

                test_id = res.get("test_id", "B000")
                line = int(res.get("line_number", 1))
                msg = res.get("issue_text", "")
                sev = _map_bandit_severity(res.get("issue_severity", "LOW"))

                issues.append(
                    IssueItem(
                        id=f"bandit-{rel_file}:{line}-{test_id}",
                        tool="bandit",
                        rule_id=test_id,
                        severity=sev,
                        file=rel_file,
                        line=line,
                        message=msg,
                    )
                )
        except Exception as exc:
            warnings.append(f"Failed to parse bandit output: {exc}")

    return issues, warnings


def run_eslint(
    root_path: Path,
    timeout_seconds: int = 30,
    executable: str | None = None,
) -> tuple[list[IssueItem], list[str]]:
    """Run ESLint with --no-config-lookup (or --no-eslintrc) and JSON output."""
    issues: list[IssueItem] = []
    warnings: list[str] = []

    eslint_bin = executable or _find_executable("eslint")
    if not eslint_bin or not Path(eslint_bin).is_file():
        warnings.append("eslint executable not found; skipping ESLint analysis.")
        return issues, warnings

    # Try --no-config-lookup first, fall back to --no-eslintrc if needed
    cmd = [
        eslint_bin,
        "--no-config-lookup",
        "-f",
        "json",
        str(root_path),
    ]

    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        warnings.append(f"eslint timed out after {timeout_seconds} seconds.")
        return issues, warnings
    except Exception as exc:
        warnings.append(f"Failed to execute eslint: {exc}")
        return issues, warnings

    # If --no-config-lookup is unrecognized on older versions, retry with --no-eslintrc
    if proc.returncode != 0 and "Unknown option '--no-config-lookup'" in proc.stderr:
        cmd[1] = "--no-eslintrc"
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except Exception:
            warnings.append("Failed to execute eslint with legacy config option.")
            return issues, warnings

    if proc.stdout.strip():
        try:
            file_results = json.loads(proc.stdout)
            for file_res in file_results:
                file_full = file_res.get("filePath", "")
                rel_file = _safe_relative_path(file_full, root_path)
                if not rel_file:
                    continue

                for msg_obj in file_res.get("messages", []):
                    rule_id = msg_obj.get("ruleId") or "eslint-error"
                    line = int(msg_obj.get("line", 1))
                    message = msg_obj.get("message", "")
                    raw_sev = int(msg_obj.get("severity", 1))
                    sev = _map_eslint_severity(raw_sev, rule_id)

                    issues.append(
                        IssueItem(
                            id=f"eslint-{rel_file}:{line}-{rule_id}",
                            tool="eslint",
                            rule_id=rule_id,
                            severity=sev,
                            file=rel_file,
                            line=line,
                            message=message,
                        )
                    )
        except Exception as exc:
            warnings.append(f"Failed to parse eslint output: {exc}")

    return issues, warnings


def run_static_analysis(
    root_path: Path,
    has_python: bool = True,
    has_javascript: bool = True,
    timeout_seconds: int = 30,
) -> tuple[list[IssueItem], list[str]]:
    """Run all relevant linters, aggregate findings, sort and cap at top 30.

    Sorting order:
      1. Severity: high (0) > medium (1) > low (2)
      2. File path (lexicographical)
      3. Line number (ascending)
    """
    root_path = root_path.resolve()
    all_issues: list[IssueItem] = []
    all_warnings: list[str] = []

    if has_python:
        ruff_issues, ruff_warnings = run_ruff(root_path, timeout_seconds=timeout_seconds)
        all_issues.extend(ruff_issues)
        all_warnings.extend(ruff_warnings)

        bandit_issues, bandit_warnings = run_bandit(root_path, timeout_seconds=timeout_seconds)
        all_issues.extend(bandit_issues)
        all_warnings.extend(bandit_warnings)

    if has_javascript:
        eslint_issues, eslint_warnings = run_eslint(root_path, timeout_seconds=timeout_seconds)
        all_issues.extend(eslint_issues)
        all_warnings.extend(eslint_warnings)

    # Sort deterministically
    all_issues.sort(
        key=lambda item: (
            SEVERITY_ORDER.get(item.severity, 99),
            item.file,
            item.line,
            item.rule_id,
        )
    )

    # Cap to top 30
    capped_issues = all_issues[:30]

    return capped_issues, all_warnings
