"""Import graph resolution, entry-point detection, and Mermaid diagram generation.

Resolves internal imports to actual files, computes in-degree for each file,
detects entry points from manifests and naming conventions, and generates a
Mermaid flowchart limited to the top ~25 nodes by importance.
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
from typing import Sequence

from app.schemas import (
    GraphEdge,
    GraphNode,
    ImportGraph,
    ImportInfo,
    ParsedFile,
)


# ── Entry point detection ────────────────────────────────────────────────────

# Conventional entry-point filenames (lowercased)
ENTRY_POINT_NAMES = {
    "main.py", "app.py", "__main__.py",
    "index.js", "index.ts", "index.jsx", "index.tsx",
    "index.mjs", "index.cjs",
    "server.js", "server.ts",
    "cli.py", "manage.py",
}


def detect_entry_points(
    file_paths: Sequence[str],
    manifest_entries: list[str] | None = None,
) -> list[str]:
    """Detect entry-point files from naming conventions and manifests.

    Args:
        file_paths: All relative file paths in the repository.
        manifest_entries: Entry points extracted from package.json main/bin,
            pyproject.toml console_scripts, etc.

    Returns:
        Sorted deduplicated list of entry-point file paths.
    """
    entries: set[str] = set()

    # Manifest-defined entry points
    if manifest_entries:
        path_set = set(file_paths)
        for entry in manifest_entries:
            normalized = entry.replace("\\", "/")
            if normalized in path_set:
                entries.add(normalized)

    # Convention-based entry points
    for fp in file_paths:
        name = PurePosixPath(fp).name.lower()
        if name in ENTRY_POINT_NAMES:
            entries.add(fp)

    return sorted(entries)


# ── Import resolution ────────────────────────────────────────────────────────


def _normalize_path(p: str) -> str:
    """Normalize a file path to forward slashes."""
    return p.replace("\\", "/")


def _resolve_python_import(
    imp: ImportInfo,
    source_file: str,
    file_set: set[str],
) -> str | None:
    """Resolve a Python import to an internal file path.

    Handles:
    - Relative imports (from . import X, from ..utils import Y)
    - Absolute internal imports (from app.utils import X)
    - __init__.py resolution
    """
    module = imp.module

    if imp.is_relative:
        # Count leading dots
        dots = 0
        for ch in module:
            if ch == ".":
                dots += 1
            else:
                break
        remainder = module[dots:]

        # Resolve relative to source file's directory
        source_dir = PurePosixPath(source_file).parent
        for _ in range(dots - 1):
            source_dir = source_dir.parent

        if remainder:
            parts = remainder.split(".")
            candidate_base = str(source_dir / "/".join(parts))
        else:
            candidate_base = str(source_dir)
    else:
        # Absolute import — try as dotted path
        if not module or module.startswith("."):
            return None
        parts = module.split(".")
        candidate_base = "/".join(parts)

    # Try candidate as: exact .py file, then package/__init__.py
    candidates = [
        candidate_base + ".py",
        candidate_base + "/__init__.py",
    ]

    for candidate in candidates:
        normalized = _normalize_path(candidate)
        if normalized in file_set:
            return normalized

    return None


def _resolve_js_import(
    imp: ImportInfo,
    source_file: str,
    file_set: set[str],
) -> str | None:
    """Resolve a JS/TS import to an internal file path.

    Handles:
    - Relative imports (./foo, ../utils)
    - Extension resolution (.js, .ts, .jsx, .tsx, .mjs, .cjs)
    - index file resolution (./foo → ./foo/index.js)
    """
    module = imp.module
    if not module.startswith("."):
        return None  # External package

    source_dir = PurePosixPath(source_file).parent
    resolved = str(source_dir / module)
    resolved = _normalize_path(resolved)

    # Normalize path (handle .. segments)
    resolved = str(PurePosixPath(resolved))
    resolved = _normalize_path(resolved)

    # Try exact match first
    if resolved in file_set:
        return resolved

    # Try adding extensions
    extensions = [".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"]
    for ext in extensions:
        candidate = resolved + ext
        if candidate in file_set:
            return candidate

    # Try as directory with index file
    for ext in extensions:
        candidate = resolved + "/index" + ext
        if candidate in file_set:
            return candidate

    return None


def resolve_imports(
    parsed_files: Sequence[ParsedFile],
    all_file_paths: Sequence[str],
) -> tuple[list[GraphEdge], dict[str, int]]:
    """Resolve all internal imports and compute in-degree for each file.

    Returns:
        (edges, in_degree_map): List of resolved edges and dict of path → in-degree.
    """
    file_set = {_normalize_path(p) for p in all_file_paths}
    edges: list[GraphEdge] = []
    in_degree: dict[str, int] = {_normalize_path(p): 0 for p in all_file_paths}
    seen_edges: set[tuple[str, str]] = set()

    for pf in parsed_files:
        source = _normalize_path(pf.path)
        is_python = pf.language == "Python"

        for imp in pf.imports:
            if is_python:
                target = _resolve_python_import(imp, source, file_set)
            else:
                target = _resolve_js_import(imp, source, file_set)

            if target and target != source:
                edge_key = (source, target)
                if edge_key not in seen_edges:
                    seen_edges.add(edge_key)
                    edges.append(GraphEdge(source=source, target=target))
                    in_degree[target] = in_degree.get(target, 0) + 1

    return edges, in_degree


# ── Graph construction ───────────────────────────────────────────────────────


def build_import_graph(
    parsed_files: Sequence[ParsedFile],
    all_file_paths: Sequence[str],
    entry_points: Sequence[str],
    *,
    max_nodes: int = 25,
) -> ImportGraph:
    """Build the import graph, pruned to the top N nodes by importance.

    Importance ranking:
    1. Entry points
    2. Files with highest in-degree (most imported)
    3. Files with outgoing imports (not isolated)
    """
    edges, in_degree = resolve_imports(parsed_files, all_file_paths)
    entry_set = {_normalize_path(e) for e in entry_points}

    # Collect all files that participate in edges
    edge_files: set[str] = set()
    for e in edges:
        edge_files.add(e.source)
        edge_files.add(e.target)

    # Also include entry points even if they have no edges
    edge_files.update(entry_set & {_normalize_path(p) for p in all_file_paths})

    # Score each file for ranking
    def importance(path: str) -> tuple[int, int, str]:
        is_entry = 0 if path in entry_set else 1
        neg_in_degree = -(in_degree.get(path, 0))
        return (is_entry, neg_in_degree, path)

    ranked = sorted(edge_files, key=importance)
    top_files = set(ranked[:max_nodes])

    # Build node language lookup from parsed files
    lang_map: dict[str, str] = {}
    for pf in parsed_files:
        lang_map[_normalize_path(pf.path)] = pf.language

    nodes = [
        GraphNode(
            id=path,
            path=path,
            language=lang_map.get(path, ""),
            in_degree=in_degree.get(path, 0),
        )
        for path in sorted(top_files)
    ]

    filtered_edges = [
        e for e in edges
        if e.source in top_files and e.target in top_files
    ]

    return ImportGraph(nodes=nodes, edges=filtered_edges)


# ── Mermaid generation ───────────────────────────────────────────────────────


def _mermaid_id(path: str) -> str:
    """Create a Mermaid-safe node ID from a file path."""
    return path.replace("/", "_").replace(".", "_").replace("-", "_")


def generate_mermaid(graph: ImportGraph, entry_points: Sequence[str]) -> str:
    """Generate a Mermaid flowchart string from the import graph."""
    if not graph.nodes:
        return ""

    entry_set = {_normalize_path(e) for e in entry_points}
    lines = ["flowchart LR"]

    # Declare nodes with short labels
    for node in graph.nodes:
        mid = _mermaid_id(node.path)
        label = PurePosixPath(node.path).name
        if node.path in entry_set:
            # Entry points get a stadium shape
            lines.append(f'    {mid}(["{label}"])')
        else:
            lines.append(f'    {mid}["{label}"]')

    # Add edges
    for edge in graph.edges:
        src = _mermaid_id(edge.source)
        tgt = _mermaid_id(edge.target)
        lines.append(f"    {src} --> {tgt}")

    # Style entry points
    entry_ids = [_mermaid_id(n.path) for n in graph.nodes if n.path in entry_set]
    if entry_ids:
        lines.append(f"    style {' '.join(entry_ids)} fill:#f9a825,stroke:#f57f17")

    return "\n".join(lines)
