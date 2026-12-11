"""Unit tests for Phase 4: static analysis and issue extraction."""

from pathlib import Path
import pytest

from app.pipeline.lint import (
    run_ruff,
    run_bandit,
    run_eslint,
    run_static_analysis,
    _map_ruff_severity,
    _map_bandit_severity,
    _map_eslint_severity,
    _safe_relative_path,
)


@pytest.fixture
def python_issue_fixture(tmp_path: Path) -> Path:
    """Create a temporary mini repo with known Python issues."""
    repo = tmp_path / "flawed_repo"
    repo.mkdir()

    # File with security vulnerability (eval, assert) + lint error (unused import, syntax/undefined)
    flawed_code = (
        "import os\n"
        "import sys\n"  # unused import -> ruff finding
        "\n"
        "def run_user_input(payload):\n"
        "    assert payload is not None\n"  # bandit B101
        "    return eval(payload)\n"  # bandit B307 / ruff S307
        "\n"
    )
    (repo / "vuln.py").write_text(flawed_code)
    return repo


def test_severity_mappings():
    assert _map_bandit_severity("HIGH") == "high"
    assert _map_bandit_severity("MEDIUM") == "medium"
    assert _map_bandit_severity("LOW") == "low"

    assert _map_ruff_severity("S307", "error") == "high"
    assert _map_ruff_severity("F821", "error") == "high"
    assert _map_ruff_severity("B008", "warning") == "medium"
    assert _map_ruff_severity("I001", "warning") == "low"

    assert _map_eslint_severity(2, "no-eval") == "high"
    assert _map_eslint_severity(2, "semi") == "medium"
    assert _map_eslint_severity(1, "semi") == "low"


def test_safe_relative_path(tmp_path: Path):
    root = tmp_path / "repo"
    root.mkdir()
    child = root / "app" / "main.py"
    child.parent.mkdir()
    child.write_text("x = 1")

    # Valid inside root
    assert _safe_relative_path(str(child), root) == "app/main.py"

    # Traversal outside root
    outside = tmp_path / "outside.txt"
    outside.write_text("evil")
    assert _safe_relative_path(str(outside), root) is None


def test_run_ruff_finds_issues(python_issue_fixture: Path):
    issues, warnings = run_ruff(python_issue_fixture)
    assert len(issues) > 0
    tools = {i.tool for i in issues}
    assert tools == {"ruff"}
    files = {i.file for i in issues}
    assert "vuln.py" in files


def test_run_bandit_finds_issues(python_issue_fixture: Path):
    issues, warnings = run_bandit(python_issue_fixture)
    assert len(issues) > 0
    tools = {i.tool for i in issues}
    assert tools == {"bandit"}
    assert any("eval" in i.message.lower() or i.rule_id.startswith("B") for i in issues)


def test_missing_tool_graceful_skip(tmp_path: Path):
    """When a linter is not found, it must gracefully return empty issues and a warning."""
    issues, warnings = run_eslint(tmp_path, executable="/nonexistent/path/to/eslint")
    assert issues == []
    assert len(warnings) == 1
    assert "not found" in warnings[0].lower()


def test_hostile_repo_config_ignored(tmp_path: Path):
    """Test that hostile/broken repo config files do not break isolated lint execution."""
    repo = tmp_path / "hostile_repo"
    repo.mkdir()

    # Create Python file with known issue
    (repo / "test.py").write_text("import sys\nx = eval('1+1')\n")

    # Hostile/invalid ruff config file in repo
    (repo / "ruff.toml").write_text("this is completely invalid syntax [[[")
    (repo / "pyproject.toml").write_text("[tool.ruff]\nthis is also bad syntax {{{")

    # Ruff with --isolated should ignore ruff.toml and pyproject.toml
    issues, warnings = run_ruff(repo)
    assert len(issues) > 0
    assert any(i.file == "test.py" for i in issues)


def test_run_static_analysis_top_30_and_sorting(tmp_path: Path):
    """Test that static analysis sorts by severity and caps results at 30."""
    repo = tmp_path / "large_repo"
    repo.mkdir()

    # Generate multiple files with issues
    for i in range(20):
        code = f"import sys\nimport os\ndef f_{i}():\n    return eval('x')\n"
        (repo / f"file_{i:02d}.py").write_text(code)

    issues, warnings = run_static_analysis(repo, has_python=True, has_javascript=False)

    # Must be capped at 30
    assert len(issues) <= 30

    # Severity ordering verification: high before medium before low
    order_val = {"high": 0, "medium": 1, "low": 2}
    severities = [order_val[iss.severity] for iss in issues]
    assert severities == sorted(severities)
