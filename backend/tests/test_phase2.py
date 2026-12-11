"""Unit tests for Phase 2: tree-sitter parsing and import graph."""

from pathlib import Path

import pytest

from app.pipeline.parse import parse_file, parse_repository
from app.pipeline.graph import (
    build_import_graph,
    detect_entry_points,
    generate_mermaid,
    resolve_imports,
)
from app.schemas import ImportGraph, ImportInfo, ParsedFile


# ── Fixtures: mini Python + TS repo ──────────────────────────────────────────


@pytest.fixture
def mini_repo(tmp_path: Path) -> Path:
    """Create a mini repo with Python and TypeScript files for testing."""
    # Python package
    pkg = tmp_path / "myapp"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("from .core import main_func\n")

    (pkg / "core.py").write_text(
        "from .utils import helper\n"
        "\n"
        "def main_func():\n"
        "    return helper()\n"
        "\n"
        "class AppService:\n"
        "    def run(self):\n"
        "        pass\n"
    )

    (pkg / "utils.py").write_text(
        "import os\n"
        "from pathlib import Path\n"
        "\n"
        "def helper():\n"
        "    return 42\n"
        "\n"
        "def format_output(data):\n"
        "    return str(data)\n"
    )

    # Entry point
    (tmp_path / "main.py").write_text(
        "from myapp.core import main_func\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    main_func()\n"
    )

    # TypeScript source
    ts_dir = tmp_path / "src"
    ts_dir.mkdir()

    (ts_dir / "index.ts").write_text(
        'import { Router } from "express";\n'
        'import { handler } from "./routes";\n'
        "\n"
        "export function startServer(): void {\n"
        "    const router = Router();\n"
        "}\n"
    )

    (ts_dir / "routes.ts").write_text(
        'import { helper } from "./utils";\n'
        "\n"
        "export function handler(): void {\n"
        "    helper();\n"
        "}\n"
    )

    (ts_dir / "utils.ts").write_text(
        "export function helper(): string {\n"
        '    return "ok";\n'
        "}\n"
        "\n"
        "export class Logger {\n"
        "    log(msg: string): void {\n"
        "        console.log(msg);\n"
        "    }\n"
        "}\n"
    )

    return tmp_path


# ── Python parsing tests ────────────────────────────────────────────────────


def test_parse_python_symbols(mini_repo: Path):
    result = parse_file(mini_repo / "myapp" / "core.py", "myapp/core.py")
    assert result is not None
    assert result.language == "Python"

    names = [s.name for s in result.symbols]
    assert "main_func" in names
    assert "AppService" in names
    assert "run" in names

    # Check kinds
    sym_map = {s.name: s for s in result.symbols}
    assert sym_map["main_func"].kind == "function"
    assert sym_map["AppService"].kind == "class"
    assert sym_map["run"].kind == "method"

    # Check line numbers are sensible
    assert sym_map["main_func"].start_line == 3
    assert sym_map["AppService"].start_line == 6


def test_parse_python_imports(mini_repo: Path):
    result = parse_file(mini_repo / "myapp" / "core.py", "myapp/core.py")
    assert result is not None

    assert len(result.imports) == 1
    imp = result.imports[0]
    assert imp.module == "utils"
    assert imp.is_relative is True
    assert "helper" in imp.names


def test_parse_python_init_imports(mini_repo: Path):
    result = parse_file(mini_repo / "myapp" / "__init__.py", "myapp/__init__.py")
    assert result is not None
    assert len(result.imports) == 1
    assert result.imports[0].is_relative is True


def test_parse_python_absolute_imports(mini_repo: Path):
    result = parse_file(mini_repo / "main.py", "main.py")
    assert result is not None
    assert len(result.imports) == 1
    imp = result.imports[0]
    assert imp.module == "myapp.core"
    assert imp.is_relative is False


# ── TypeScript parsing tests ────────────────────────────────────────────────


def test_parse_ts_symbols(mini_repo: Path):
    result = parse_file(mini_repo / "src" / "utils.ts", "src/utils.ts")
    assert result is not None
    assert result.language == "TypeScript"

    names = [s.name for s in result.symbols]
    assert "helper" in names
    assert "Logger" in names
    assert "log" in names

    sym_map = {s.name: s for s in result.symbols}
    assert sym_map["helper"].kind == "function"
    assert sym_map["Logger"].kind == "class"
    assert sym_map["log"].kind == "method"


def test_parse_ts_imports(mini_repo: Path):
    result = parse_file(mini_repo / "src" / "index.ts", "src/index.ts")
    assert result is not None

    modules = [i.module for i in result.imports]
    assert "express" in modules
    assert "./routes" in modules

    routes_imp = next(i for i in result.imports if i.module == "./routes")
    assert routes_imp.is_relative is True
    assert "handler" in routes_imp.names

    express_imp = next(i for i in result.imports if i.module == "express")
    assert express_imp.is_relative is False


# ── Repository-level parsing test ────────────────────────────────────────────


def test_parse_repository(mini_repo: Path):
    file_paths = [
        Path("main.py"),
        Path("myapp/__init__.py"),
        Path("myapp/core.py"),
        Path("myapp/utils.py"),
        Path("src/index.ts"),
        Path("src/routes.ts"),
        Path("src/utils.ts"),
    ]
    result = parse_repository(mini_repo, file_paths)

    assert len(result.files) == 7
    assert result.total_symbols > 0
    assert result.total_imports > 0


# ── Unsupported file test ────────────────────────────────────────────────────


def test_parse_unsupported_extension(tmp_path: Path):
    css_file = tmp_path / "style.css"
    css_file.write_text("body { margin: 0; }")
    result = parse_file(css_file, "style.css")
    assert result is None


# ── Entry point detection tests ──────────────────────────────────────────────


def test_detect_entry_points_convention():
    paths = ["src/lib.py", "main.py", "app.py", "src/index.ts", "utils.py"]
    entries = detect_entry_points(paths)
    assert "main.py" in entries
    assert "app.py" in entries
    assert "src/index.ts" in entries
    assert "utils.py" not in entries


def test_detect_entry_points_manifest():
    paths = ["src/cli.py", "src/server.py", "lib/core.py"]
    entries = detect_entry_points(paths, manifest_entries=["src/server.py"])
    assert "src/server.py" in entries
    assert "src/cli.py" in entries  # Also matched by convention


# ── Import resolution tests ─────────────────────────────────────────────────


def test_resolve_python_relative_imports(mini_repo: Path):
    """Test that relative Python imports resolve to actual files."""
    file_paths = [
        Path("main.py"),
        Path("myapp/__init__.py"),
        Path("myapp/core.py"),
        Path("myapp/utils.py"),
    ]
    result = parse_repository(mini_repo, file_paths)
    all_paths = [str(p).replace("\\", "/") for p in file_paths]

    edges, in_degree = resolve_imports(result.files, all_paths)

    # core.py imports utils.py (relative)
    edge_pairs = [(e.source, e.target) for e in edges]
    assert ("myapp/core.py", "myapp/utils.py") in edge_pairs

    # __init__.py imports core.py (relative)
    assert ("myapp/__init__.py", "myapp/core.py") in edge_pairs

    # main.py imports myapp.core (absolute → myapp/core.py)
    assert ("main.py", "myapp/core.py") in edge_pairs

    # utils.py has highest in-degree
    assert in_degree.get("myapp/utils.py", 0) >= 1
    assert in_degree.get("myapp/core.py", 0) >= 2


def test_resolve_ts_relative_imports(mini_repo: Path):
    """Test that relative TS imports resolve to actual files."""
    file_paths = [
        Path("src/index.ts"),
        Path("src/routes.ts"),
        Path("src/utils.ts"),
    ]
    result = parse_repository(mini_repo, file_paths)
    all_paths = [str(p).replace("\\", "/") for p in file_paths]

    edges, in_degree = resolve_imports(result.files, all_paths)

    edge_pairs = [(e.source, e.target) for e in edges]
    # index.ts → routes.ts
    assert ("src/index.ts", "src/routes.ts") in edge_pairs
    # routes.ts → utils.ts
    assert ("src/routes.ts", "src/utils.ts") in edge_pairs

    # External imports (express) should NOT create edges
    assert not any(e.target == "express" for e in edges)


# ── Import graph construction tests ──────────────────────────────────────────


def test_build_import_graph(mini_repo: Path):
    file_paths = [
        Path("main.py"),
        Path("myapp/__init__.py"),
        Path("myapp/core.py"),
        Path("myapp/utils.py"),
        Path("src/index.ts"),
        Path("src/routes.ts"),
        Path("src/utils.ts"),
    ]
    result = parse_repository(mini_repo, file_paths)
    all_paths = [str(p).replace("\\", "/") for p in file_paths]
    entries = detect_entry_points(all_paths)

    graph = build_import_graph(result.files, all_paths, entries)

    assert len(graph.nodes) > 0
    assert len(graph.edges) > 0

    node_paths = {n.path for n in graph.nodes}
    assert "main.py" in node_paths
    assert "myapp/core.py" in node_paths


# ── Mermaid generation tests ────────────────────────────────────────────────


def test_generate_mermaid(mini_repo: Path):
    file_paths = [
        Path("main.py"),
        Path("myapp/__init__.py"),
        Path("myapp/core.py"),
        Path("myapp/utils.py"),
        Path("src/index.ts"),
        Path("src/routes.ts"),
        Path("src/utils.ts"),
    ]
    result = parse_repository(mini_repo, file_paths)
    all_paths = [str(p).replace("\\", "/") for p in file_paths]
    entries = detect_entry_points(all_paths)

    graph = build_import_graph(result.files, all_paths, entries)
    mermaid = generate_mermaid(graph, entries)

    assert mermaid.startswith("flowchart LR")
    assert "-->" in mermaid  # Has edges
    # Entry points use stadium shape
    assert '(["main.py"])' in mermaid or '(["index.ts"])' in mermaid

    print("\n=== Generated Mermaid ===")
    print(mermaid)


def test_mermaid_empty_graph():
    """Empty graph produces empty string."""
    graph = ImportGraph(nodes=[], edges=[])
    assert generate_mermaid(graph, []) == ""
