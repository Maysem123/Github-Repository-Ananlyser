"""Static manifest parsing for dependency and framework detection.

Parses requirements*.txt, pyproject.toml, setup.py (AST only — never executed),
and package.json to extract dependencies, frameworks, and package managers.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any

from app.schemas import DependencyItem, StackInfo


# ── Framework detection ──────────────────────────────────────────────────────

# Package name → framework display name
FRAMEWORK_MAP: dict[str, str] = {
    # Python
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "starlette": "Starlette",
    "tornado": "Tornado",
    "sanic": "Sanic",
    "aiohttp": "aiohttp",
    "bottle": "Bottle",
    "pyramid": "Pyramid",
    "celery": "Celery",
    "pytest": "pytest",
    "sqlalchemy": "SQLAlchemy",
    "pydantic": "Pydantic",
    # JavaScript / TypeScript
    "react": "React",
    "react-dom": "React",
    "next": "Next.js",
    "vue": "Vue.js",
    "nuxt": "Nuxt.js",
    "angular": "Angular",
    "@angular/core": "Angular",
    "svelte": "Svelte",
    "express": "Express",
    "fastify": "Fastify",
    "nest": "NestJS",
    "@nestjs/core": "NestJS",
    "koa": "Koa",
    "vite": "Vite",
    "webpack": "webpack",
    "tailwindcss": "Tailwind CSS",
    "typescript": "TypeScript",
    "jest": "Jest",
    "mocha": "Mocha",
    "vitest": "Vitest",
    "electron": "Electron",
}


def _detect_frameworks(deps: list[DependencyItem]) -> list[str]:
    """Detect known frameworks from dependency names."""
    found: set[str] = set()
    for dep in deps:
        name_lower = dep.name.lower().strip()
        if name_lower in FRAMEWORK_MAP:
            found.add(FRAMEWORK_MAP[name_lower])
    return sorted(found)


# ── requirements*.txt ────────────────────────────────────────────────────────

_REQ_LINE_RE = re.compile(
    r"^([A-Za-z0-9][\w.\-]*(?:\[[^\]]+\])?)\s*"  # package name (with extras)
    r"([<>=!~]+\s*[\w.*]+(?:\s*,\s*[<>=!~]+\s*[\w.*]+)*)?"  # version spec
)


def _parse_requirements_txt(
    path: Path,
    source_file: str,
) -> list[DependencyItem]:
    """Parse a requirements*.txt file."""
    deps: list[DependencyItem] = []
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return deps

    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        match = _REQ_LINE_RE.match(line)
        if match:
            name = match.group(1)
            # Strip extras bracket
            bracket_idx = name.find("[")
            if bracket_idx > 0:
                name = name[:bracket_idx]
            version = (match.group(2) or "").strip()
            deps.append(DependencyItem(
                name=name,
                version=version,
                ecosystem="python",
                source_file=source_file,
            ))
    return deps


# ── pyproject.toml ───────────────────────────────────────────────────────────


def _parse_pyproject_toml(
    path: Path,
    source_file: str,
) -> tuple[list[DependencyItem], list[str]]:
    """Parse pyproject.toml for dependencies and entry points.

    Returns (dependencies, manifest_entry_points).
    Uses a simple TOML subset parser (no external dependency required).
    """
    deps: list[DependencyItem] = []
    manifest_entries: list[str] = []

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return deps, manifest_entries

    # Try to use tomllib (Python 3.11+)
    try:
        import tomllib
        data = tomllib.loads(content)
    except Exception:
        # Fallback: regex-based extraction of dependencies
        return _parse_pyproject_toml_fallback(content, source_file)

    # Extract [project] dependencies
    project = data.get("project", {})
    for dep_str in project.get("dependencies", []):
        dep = _parse_dep_string(dep_str, "python", source_file)
        if dep:
            deps.append(dep)

    # Extract optional-dependencies
    for group, group_deps in project.get("optional-dependencies", {}).items():
        for dep_str in group_deps:
            dep = _parse_dep_string(dep_str, "python", source_file)
            if dep:
                deps.append(dep)

    # Extract console_scripts entry points
    scripts = project.get("scripts", {})
    for name, entry in scripts.items():
        # entry like "app.main:cli" → resolve to app/main.py
        if ":" in entry:
            module_part = entry.split(":")[0]
            file_path = module_part.replace(".", "/") + ".py"
            manifest_entries.append(file_path)

    # Also check [project.scripts] and [project.gui-scripts]
    gui_scripts = project.get("gui-scripts", {})
    for name, entry in gui_scripts.items():
        if ":" in entry:
            module_part = entry.split(":")[0]
            file_path = module_part.replace(".", "/") + ".py"
            manifest_entries.append(file_path)

    return deps, manifest_entries


def _parse_pyproject_toml_fallback(
    content: str,
    source_file: str,
) -> tuple[list[DependencyItem], list[str]]:
    """Regex fallback for pyproject.toml when tomllib fails."""
    deps: list[DependencyItem] = []
    # Find dependencies = [...] blocks
    dep_pattern = re.compile(r'dependencies\s*=\s*\[(.*?)\]', re.DOTALL)
    for match in dep_pattern.finditer(content):
        block = match.group(1)
        for line in block.splitlines():
            line = line.strip().strip(",").strip('"').strip("'")
            if line:
                dep = _parse_dep_string(line, "python", source_file)
                if dep:
                    deps.append(dep)
    return deps, []


def _parse_dep_string(
    dep_str: str,
    ecosystem: str,
    source_file: str,
) -> DependencyItem | None:
    """Parse a dependency string like 'fastapi>=0.104.0' into a DependencyItem."""
    dep_str = dep_str.strip().strip('"').strip("'")
    if not dep_str:
        return None
    # Split on version specifiers
    match = re.match(r'^([A-Za-z0-9][\w.\-]*(?:\[[^\]]+\])?)\s*(.*)', dep_str)
    if not match:
        return None
    name = match.group(1)
    bracket_idx = name.find("[")
    if bracket_idx > 0:
        name = name[:bracket_idx]
    version = match.group(2).strip().rstrip(",")
    return DependencyItem(
        name=name,
        version=version,
        ecosystem=ecosystem,
        source_file=source_file,
    )


# ── setup.py (AST only) ─────────────────────────────────────────────────────


def _parse_setup_py(
    path: Path,
    source_file: str,
) -> tuple[list[DependencyItem], list[str]]:
    """Parse setup.py using Python AST only — NEVER executes the file.

    Extracts install_requires and entry_points/console_scripts from the
    setup() call.
    """
    deps: list[DependencyItem] = []
    manifest_entries: list[str] = []

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return deps, manifest_entries

    try:
        tree = ast.parse(content, filename=source_file)
    except SyntaxError:
        return deps, manifest_entries

    # Find setup() call and extract keyword arguments
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        # Check if this is a setup() or setuptools.setup() call
        func = node.func
        is_setup = False
        if isinstance(func, ast.Name) and func.id == "setup":
            is_setup = True
        elif isinstance(func, ast.Attribute) and func.attr == "setup":
            is_setup = True
        if not is_setup:
            continue

        for keyword in node.keywords:
            if keyword.arg == "install_requires" and isinstance(keyword.value, ast.List):
                for elt in keyword.value.elts:
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        dep = _parse_dep_string(elt.value, "python", source_file)
                        if dep:
                            deps.append(dep)

            elif keyword.arg == "entry_points":
                # Can be a dict or a string
                if isinstance(keyword.value, ast.Dict):
                    for key, val in zip(keyword.value.keys, keyword.value.values):
                        if (isinstance(key, ast.Constant) and key.value == "console_scripts"
                                and isinstance(val, ast.List)):
                            for elt in val.elts:
                                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                    # "name = module:func"
                                    if "=" in elt.value:
                                        entry = elt.value.split("=", 1)[1].strip()
                                        if ":" in entry:
                                            module_part = entry.split(":")[0]
                                            fp = module_part.replace(".", "/") + ".py"
                                            manifest_entries.append(fp)

    return deps, manifest_entries


# ── package.json ─────────────────────────────────────────────────────────────


def _parse_package_json(
    path: Path,
    source_file: str,
) -> tuple[list[DependencyItem], list[str]]:
    """Parse package.json for dependencies, scripts, and main entry.

    Returns (dependencies, manifest_entry_points).
    """
    deps: list[DependencyItem] = []
    manifest_entries: list[str] = []

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return deps, manifest_entries

    try:
        data = json.loads(content)
    except (json.JSONDecodeError, ValueError):
        return deps, manifest_entries

    if not isinstance(data, dict):
        return deps, manifest_entries

    # Extract dependencies + devDependencies
    for key in ("dependencies", "devDependencies", "peerDependencies"):
        section = data.get(key, {})
        if isinstance(section, dict):
            for name, version in section.items():
                deps.append(DependencyItem(
                    name=name,
                    version=str(version) if version else "",
                    ecosystem="node",
                    source_file=source_file,
                ))

    # Main entry point
    main = data.get("main")
    if isinstance(main, str) and main:
        manifest_entries.append(main.replace("\\", "/").lstrip("./"))

    # Bin entries
    bin_field = data.get("bin")
    if isinstance(bin_field, str):
        manifest_entries.append(bin_field.replace("\\", "/").lstrip("./"))
    elif isinstance(bin_field, dict):
        for entry in bin_field.values():
            if isinstance(entry, str):
                manifest_entries.append(entry.replace("\\", "/").lstrip("./"))

    return deps, manifest_entries


# ── Public API ───────────────────────────────────────────────────────────────

# Manifest filenames to look for and their parsers
MANIFEST_FILES: dict[str, str] = {
    "requirements.txt": "requirements",
    "requirements-dev.txt": "requirements",
    "requirements_dev.txt": "requirements",
    "requirements-test.txt": "requirements",
    "dev-requirements.txt": "requirements",
    "pyproject.toml": "pyproject",
    "setup.py": "setup",
    "package.json": "package_json",
}


def parse_manifests(
    root_path: Path,
    file_paths: list[str],
) -> tuple[StackInfo, list[str], list[str]]:
    """Parse all manifests found in the repository.

    Args:
        root_path: Absolute path to the repository root.
        file_paths: All relative file paths from the scan.

    Returns:
        (stack_info, manifest_entry_points, warnings)
    """
    root_path = root_path.resolve()
    all_deps: list[DependencyItem] = []
    all_entries: list[str] = []
    package_managers: set[str] = set()
    warnings: list[str] = []

    # Find manifest files in the repo
    file_set = {p.replace("\\", "/").lower(): p.replace("\\", "/") for p in file_paths}

    for rel_path_str in file_paths:
        rel_norm = rel_path_str.replace("\\", "/")
        filename = Path(rel_norm).name.lower()

        if filename not in MANIFEST_FILES:
            continue

        manifest_type = MANIFEST_FILES[filename]
        full_path = root_path / rel_norm

        if not full_path.exists():
            continue

        try:
            if manifest_type == "requirements":
                deps = _parse_requirements_txt(full_path, rel_norm)
                all_deps.extend(deps)
                package_managers.add("pip")

            elif manifest_type == "pyproject":
                deps, entries = _parse_pyproject_toml(full_path, rel_norm)
                all_deps.extend(deps)
                all_entries.extend(entries)
                package_managers.add("pip")
                # Check for poetry or hatch
                try:
                    content = full_path.read_text(encoding="utf-8", errors="replace")
                    if "[tool.poetry]" in content:
                        package_managers.add("poetry")
                    if "[tool.hatch]" in content or "[build-system]" in content and "hatchling" in content:
                        package_managers.add("hatch")
                except Exception:
                    pass

            elif manifest_type == "setup":
                deps, entries = _parse_setup_py(full_path, rel_norm)
                all_deps.extend(deps)
                all_entries.extend(entries)
                package_managers.add("pip")

            elif manifest_type == "package_json":
                deps, entries = _parse_package_json(full_path, rel_norm)
                all_deps.extend(deps)
                all_entries.extend(entries)
                package_managers.add("npm")
                # Check for yarn/pnpm lockfiles
                parent_dir = Path(rel_norm).parent
                for lockfile, mgr in [("yarn.lock", "yarn"), ("pnpm-lock.yaml", "pnpm")]:
                    lock_path = str(parent_dir / lockfile).replace("\\", "/")
                    if lock_path.lower() in file_set:
                        package_managers.add(mgr)

        except Exception as exc:
            warnings.append(f"Error parsing {rel_norm}: {exc}")

    # Deduplicate dependencies (keep first occurrence)
    seen: set[tuple[str, str]] = set()
    unique_deps: list[DependencyItem] = []
    for dep in all_deps:
        key = (dep.name.lower(), dep.ecosystem)
        if key not in seen:
            seen.add(key)
            unique_deps.append(dep)

    frameworks = _detect_frameworks(unique_deps)

    stack = StackInfo(
        frameworks=frameworks,
        package_managers=sorted(package_managers),
        dependencies=unique_deps,
    )

    return stack, all_entries, warnings
