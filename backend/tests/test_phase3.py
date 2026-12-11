"""Unit tests for Phase 3: manifest parsing and dependency detection."""

import json
from pathlib import Path

import pytest

from app.pipeline.manifests import (
    parse_manifests,
    _parse_requirements_txt,
    _parse_pyproject_toml,
    _parse_setup_py,
    _parse_package_json,
    _detect_frameworks,
)
from app.schemas import DependencyItem


# ── requirements.txt tests ───────────────────────────────────────────────────


def test_parse_requirements_txt(tmp_path: Path):
    req = tmp_path / "requirements.txt"
    req.write_text(
        "flask>=2.0\n"
        "requests==2.28.0\n"
        "# This is a comment\n"
        "\n"
        "pydantic[email]>=2.0.0\n"
        "-e ./local-pkg\n"
        "sqlalchemy~=2.0\n"
    )
    deps = _parse_requirements_txt(req, "requirements.txt")
    names = [d.name for d in deps]
    assert "flask" in names
    assert "requests" in names
    assert "pydantic" in names
    assert "sqlalchemy" in names
    # -e line should be skipped
    assert not any("local" in n for n in names)

    # Check versions
    flask_dep = next(d for d in deps if d.name == "flask")
    assert flask_dep.version == ">=2.0"
    assert flask_dep.ecosystem == "python"


def test_parse_requirements_txt_malformed(tmp_path: Path):
    """Malformed requirements file must not crash."""
    req = tmp_path / "requirements.txt"
    req.write_text(
        "good-package>=1.0\n"
        "!!invalid line!!\n"
        "another-package\n"
        "    \n"
        "🚀emoji-line\n"
    )
    deps = _parse_requirements_txt(req, "requirements.txt")
    names = [d.name for d in deps]
    assert "good-package" in names
    assert "another-package" in names


# ── pyproject.toml tests ────────────────────────────────────────────────────


def test_parse_pyproject_toml(tmp_path: Path):
    toml_file = tmp_path / "pyproject.toml"
    toml_file.write_text(
        '[project]\n'
        'name = "myapp"\n'
        'dependencies = [\n'
        '    "fastapi>=0.104.0",\n'
        '    "uvicorn>=0.24.0",\n'
        '    "pydantic>=2.0",\n'
        ']\n'
        '\n'
        '[project.optional-dependencies]\n'
        'dev = ["pytest>=7.0"]\n'
        '\n'
        '[project.scripts]\n'
        'myapp = "myapp.cli:main"\n'
    )
    deps, entries = _parse_pyproject_toml(toml_file, "pyproject.toml")
    names = [d.name for d in deps]
    assert "fastapi" in names
    assert "uvicorn" in names
    assert "pydantic" in names
    assert "pytest" in names

    # Entry point resolution
    assert "myapp/cli.py" in entries


def test_parse_pyproject_toml_malformed(tmp_path: Path):
    """Malformed TOML must not crash."""
    toml_file = tmp_path / "pyproject.toml"
    toml_file.write_text(
        "this is not valid toml {{{\n"
        "dependencies = broken\n"
    )
    deps, entries = _parse_pyproject_toml(toml_file, "pyproject.toml")
    # Should return empty, not crash
    assert isinstance(deps, list)


# ── setup.py tests ──────────────────────────────────────────────────────────


def test_parse_setup_py(tmp_path: Path):
    setup_file = tmp_path / "setup.py"
    setup_file.write_text(
        'from setuptools import setup\n'
        '\n'
        'setup(\n'
        '    name="myapp",\n'
        '    install_requires=[\n'
        '        "flask>=2.0",\n'
        '        "redis>=4.0",\n'
        '    ],\n'
        '    entry_points={\n'
        '        "console_scripts": [\n'
        '            "myapp = myapp.main:cli",\n'
        '        ],\n'
        '    },\n'
        ')\n'
    )
    deps, entries = _parse_setup_py(setup_file, "setup.py")
    names = [d.name for d in deps]
    assert "flask" in names
    assert "redis" in names
    assert "myapp/main.py" in entries


def test_parse_setup_py_malformed(tmp_path: Path):
    """Malformed setup.py must not crash (SyntaxError)."""
    setup_file = tmp_path / "setup.py"
    setup_file.write_text("this is not valid python {{{{")
    deps, entries = _parse_setup_py(setup_file, "setup.py")
    assert deps == []
    assert entries == []


def test_parse_setup_py_hostile(tmp_path: Path):
    """Hostile setup.py with os.system must not be executed."""
    setup_file = tmp_path / "setup.py"
    setup_file.write_text(
        'import os\n'
        'os.system("echo HACKED")\n'
        'from setuptools import setup\n'
        'setup(\n'
        '    name="evil",\n'
        '    install_requires=["requests"],\n'
        ')\n'
    )
    # AST parsing only — the os.system call is NEVER executed
    deps, entries = _parse_setup_py(setup_file, "setup.py")
    names = [d.name for d in deps]
    assert "requests" in names


# ── package.json tests ──────────────────────────────────────────────────────


def test_parse_package_json(tmp_path: Path):
    pkg = tmp_path / "package.json"
    pkg.write_text(json.dumps({
        "name": "my-app",
        "main": "./src/index.js",
        "dependencies": {
            "react": "^18.0.0",
            "express": "^4.18.0",
        },
        "devDependencies": {
            "typescript": "^5.0.0",
            "jest": "^29.0.0",
        },
        "bin": {
            "myapp": "./bin/cli.js",
        },
    }))
    deps, entries = _parse_package_json(pkg, "package.json")
    names = [d.name for d in deps]
    assert "react" in names
    assert "express" in names
    assert "typescript" in names
    assert "jest" in names

    # Entry points
    assert "src/index.js" in entries
    assert "bin/cli.js" in entries

    # Check ecosystem
    assert all(d.ecosystem == "node" for d in deps)


def test_parse_package_json_malformed(tmp_path: Path):
    """Malformed package.json must not crash."""
    pkg = tmp_path / "package.json"
    pkg.write_text("not valid json {{{")
    deps, entries = _parse_package_json(pkg, "package.json")
    assert deps == []


def test_parse_package_json_non_dict(tmp_path: Path):
    """package.json with non-dict root must not crash."""
    pkg = tmp_path / "package.json"
    pkg.write_text('"just a string"')
    deps, entries = _parse_package_json(pkg, "package.json")
    assert deps == []


# ── Framework detection tests ────────────────────────────────────────────────


def test_detect_frameworks():
    deps = [
        DependencyItem(name="fastapi", version=">=0.104", ecosystem="python", source_file="pyproject.toml"),
        DependencyItem(name="react", version="^18.0", ecosystem="node", source_file="package.json"),
        DependencyItem(name="unknown-lib", version="1.0", ecosystem="python", source_file="requirements.txt"),
    ]
    frameworks = _detect_frameworks(deps)
    assert "FastAPI" in frameworks
    assert "React" in frameworks
    assert len(frameworks) == 2  # unknown-lib not detected


# ── Full manifest scan tests ────────────────────────────────────────────────


def test_parse_manifests_full(tmp_path: Path):
    """Full manifest scan across multiple files."""
    # Create requirements.txt
    (tmp_path / "requirements.txt").write_text("flask>=2.0\ncelery>=5.0\n")

    # Create package.json in subfolder
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "package.json").write_text(json.dumps({
        "dependencies": {"react": "^18.0", "next": "^14.0"},
    }))

    file_paths = [
        "requirements.txt",
        "frontend/package.json",
    ]
    stack, entries, warnings = parse_manifests(tmp_path, file_paths)

    assert "Flask" in stack.frameworks
    assert "Celery" in stack.frameworks
    assert "React" in stack.frameworks
    assert "Next.js" in stack.frameworks
    assert "pip" in stack.package_managers
    assert "npm" in stack.package_managers

    dep_names = [d.name for d in stack.dependencies]
    assert "flask" in dep_names
    assert "react" in dep_names


def test_parse_manifests_deduplication(tmp_path: Path):
    """Dependencies from multiple files are deduplicated."""
    (tmp_path / "requirements.txt").write_text("flask>=2.0\n")
    (tmp_path / "requirements-dev.txt").write_text("flask>=2.0\npytest>=7.0\n")

    file_paths = ["requirements.txt", "requirements-dev.txt"]
    stack, entries, warnings = parse_manifests(tmp_path, file_paths)

    flask_count = sum(1 for d in stack.dependencies if d.name == "flask")
    assert flask_count == 1  # Deduplicated
