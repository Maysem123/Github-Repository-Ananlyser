"""Tree-sitter extraction of symbols (functions, classes, methods) and imports.

Supports Python (.py) and JavaScript/TypeScript (.js, .jsx, .ts, .tsx).
Uses tree-sitter 0.26+ API with language-specific grammar packages.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import tree_sitter as ts
import tree_sitter_javascript as tsjs
import tree_sitter_python as tspython
import tree_sitter_typescript as tsts

from app.schemas import ImportInfo, ParsedFile, ParseResult, Symbol

# ── Language setup ───────────────────────────────────────────────────────────

PY_LANG = ts.Language(tspython.language())
JS_LANG = ts.Language(tsjs.language())
TS_LANG = ts.Language(tsts.language_typescript())
TSX_LANG = ts.Language(tsts.language_tsx())

# Extension → tree-sitter Language
_EXT_TO_LANG: dict[str, ts.Language] = {
    ".py": PY_LANG,
    ".js": JS_LANG,
    ".jsx": JS_LANG,
    ".mjs": JS_LANG,
    ".cjs": JS_LANG,
    ".ts": TS_LANG,
    ".tsx": TSX_LANG,
    ".mts": TS_LANG,
    ".cts": TS_LANG,
}

# Parsers are reusable but not thread-safe; fine for single-threaded pipeline
_PARSERS: dict[str, ts.Parser] = {}


def _get_parser(ext: str) -> ts.Parser | None:
    """Get or create a parser for the given file extension."""
    lang = _EXT_TO_LANG.get(ext)
    if lang is None:
        return None
    if ext not in _PARSERS:
        _PARSERS[ext] = ts.Parser(lang)
    return _PARSERS[ext]


def _node_text(node: ts.Node) -> str:
    """Extract text content from a tree-sitter node."""
    return node.text.decode("utf-8", errors="replace") if node.text else ""


# ── Python extraction ───────────────────────────────────────────────────────


def _extract_python_symbols(root: ts.Node, file_path: str) -> list[Symbol]:
    """Extract functions, classes, and methods from a Python AST."""
    symbols: list[Symbol] = []

    def _walk(node: ts.Node, in_class: bool = False) -> None:
        if node.type == "function_definition":
            name_node = node.child_by_field_name("name")
            if name_node:
                symbols.append(Symbol(
                    name=_node_text(name_node),
                    kind="method" if in_class else "function",
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    file=file_path,
                ))
        elif node.type == "class_definition":
            name_node = node.child_by_field_name("name")
            if name_node:
                symbols.append(Symbol(
                    name=_node_text(name_node),
                    kind="class",
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    file=file_path,
                ))
            # Recurse into class body for methods
            body = node.child_by_field_name("body")
            if body:
                for child in body.children:
                    _walk(child, in_class=True)
            return  # Don't recurse again below

        for child in node.children:
            _walk(child, in_class=in_class)

    _walk(root)
    return symbols


def _extract_python_imports(root: ts.Node, file_path: str) -> list[ImportInfo]:
    """Extract import statements from a Python AST.

    Uses tree-sitter field names (module_name, name) and positional analysis
    to correctly distinguish the module from the imported names.
    """
    imports: list[ImportInfo] = []

    for node in root.children:
        if node.type == "import_statement":
            # import os, sys
            for child in node.children:
                if child.type == "dotted_name":
                    imports.append(ImportInfo(
                        module=_node_text(child),
                        names=[],
                        is_relative=False,
                        file=file_path,
                    ))
                elif child.type == "aliased_import":
                    name_node = child.child_by_field_name("name")
                    if name_node:
                        imports.append(ImportInfo(
                            module=_node_text(name_node),
                            names=[],
                            is_relative=False,
                            file=file_path,
                        ))

        elif node.type == "import_from_statement":
            # from X import Y, Z
            # Structure: from <module_name|relative_import> import <name> [, <name>...]
            module_name = ""
            is_relative = False
            names: list[str] = []

            # Phase 1: find the module (before the 'import' keyword)
            seen_import_keyword = False
            for child in node.children:
                if child.type == "import":
                    seen_import_keyword = True
                    continue

                if not seen_import_keyword:
                    # Before 'import' keyword — this is the module part
                    if child.type == "dotted_name":
                        module_name = _node_text(child)
                    elif child.type == "relative_import":
                        is_relative = True
                        for sub in child.children:
                            if sub.type == "dotted_name":
                                module_name = _node_text(sub)
                        if not module_name:
                            # from . import X => dots only
                            prefix = child.child_by_field_name("import_prefix")
                            module_name = _node_text(child).strip()
                else:
                    # After 'import' keyword — these are imported names
                    if child.type == "dotted_name":
                        names.append(_node_text(child))
                    elif child.type == "identifier":
                        names.append(_node_text(child))
                    elif child.type == "aliased_import":
                        name_node = child.child_by_field_name("name")
                        if name_node:
                            names.append(_node_text(name_node))

            imports.append(ImportInfo(
                module=module_name,
                names=names,
                is_relative=is_relative,
                file=file_path,
            ))

    return imports


# ── JS/TS extraction ────────────────────────────────────────────────────────


def _extract_js_symbols(root: ts.Node, file_path: str) -> list[Symbol]:
    """Extract functions, classes, and methods from a JS/TS AST."""
    symbols: list[Symbol] = []

    def _walk(node: ts.Node, in_class: bool = False) -> None:
        node_type = node.type

        # Top-level or nested function declarations
        if node_type in ("function_declaration", "generator_function_declaration"):
            name_node = node.child_by_field_name("name")
            if name_node:
                symbols.append(Symbol(
                    name=_node_text(name_node),
                    kind="method" if in_class else "function",
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    file=file_path,
                ))

        # Variable declarators with arrow functions / function expressions
        elif node_type == "variable_declarator":
            name_node = node.child_by_field_name("name")
            value_node = node.child_by_field_name("value")
            if name_node and value_node and value_node.type in (
                "arrow_function", "function_expression",
                "function", "generator_function",
            ):
                symbols.append(Symbol(
                    name=_node_text(name_node),
                    kind="function",
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    file=file_path,
                ))

        # Class declarations
        elif node_type == "class_declaration":
            name_node = node.child_by_field_name("name")
            if name_node:
                symbols.append(Symbol(
                    name=_node_text(name_node),
                    kind="class",
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    file=file_path,
                ))
            # Recurse into class body for methods
            body_node = node.child_by_field_name("body")
            if body_node:
                for child in body_node.children:
                    _walk(child, in_class=True)
            return

        # Class methods
        elif node_type == "method_definition":
            name_node = node.child_by_field_name("name")
            if name_node:
                symbols.append(Symbol(
                    name=_node_text(name_node),
                    kind="method",
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    file=file_path,
                ))
            return

        # Recurse: unwrap export_statement to find declarations inside
        for child in node.children:
            _walk(child, in_class=in_class)

    _walk(root)
    return symbols


def _extract_js_imports(root: ts.Node, file_path: str) -> list[ImportInfo]:
    """Extract import/require statements from a JS/TS AST."""
    imports: list[ImportInfo] = []

    def _walk(node: ts.Node) -> None:
        if node.type == "import_statement":
            source_node = node.child_by_field_name("source")
            if source_node is None:
                # Fallback: look for string child
                for child in node.children:
                    if child.type == "string":
                        source_node = child
                        break

            module = ""
            if source_node:
                raw = _node_text(source_node)
                module = raw.strip("'\"")

            names: list[str] = []
            for child in node.children:
                if child.type == "import_clause":
                    for sub in child.children:
                        if sub.type == "identifier":
                            names.append(_node_text(sub))
                        elif sub.type == "named_imports":
                            for spec in sub.children:
                                if spec.type == "import_specifier":
                                    name_node = spec.child_by_field_name("name")
                                    if name_node:
                                        names.append(_node_text(name_node))

            imports.append(ImportInfo(
                module=module,
                names=names,
                is_relative=module.startswith("."),
                file=file_path,
            ))

        # CommonJS: require("./something")
        elif node.type == "call_expression":
            func = node.child_by_field_name("function")
            if func and _node_text(func) == "require":
                args = node.child_by_field_name("arguments")
                if args and args.child_count > 0:
                    for child in args.children:
                        if child.type == "string":
                            module = _node_text(child).strip("'\"")
                            imports.append(ImportInfo(
                                module=module,
                                names=[],
                                is_relative=module.startswith("."),
                                file=file_path,
                            ))
                            break

        for child in node.children:
            _walk(child)

    _walk(root)
    return imports


# ── Public API ───────────────────────────────────────────────────────────────


def parse_file(file_path: Path, relative_path: str) -> ParsedFile | None:
    """Parse a single file and extract symbols + imports.

    Returns None if the file extension is not supported.
    """
    ext = file_path.suffix.lower()
    parser = _get_parser(ext)
    if parser is None:
        return None

    try:
        source = file_path.read_bytes()
    except (OSError, PermissionError):
        return None

    tree = parser.parse(source)
    root = tree.root_node

    is_python = ext == ".py"
    if is_python:
        symbols = _extract_python_symbols(root, relative_path)
        imports = _extract_python_imports(root, relative_path)
    else:
        symbols = _extract_js_symbols(root, relative_path)
        imports = _extract_js_imports(root, relative_path)

    lang = "Python" if is_python else ("TypeScript" if ext in (".ts", ".tsx", ".mts", ".cts") else "JavaScript")

    return ParsedFile(
        path=relative_path,
        language=lang,
        symbols=symbols,
        imports=imports,
    )


def parse_repository(
    root_path: Path,
    file_paths: Sequence[Path],
) -> ParseResult:
    """Parse all supported files in the repository.

    Args:
        root_path: Absolute path to the repository root.
        file_paths: Relative paths of files to parse (from scan result).

    Returns:
        ParseResult with per-file symbols and imports.
    """
    root_path = root_path.resolve()
    parsed_files: list[ParsedFile] = []
    warnings: list[str] = []
    total_symbols = 0
    total_imports = 0

    for rel_path in file_paths:
        full_path = root_path / rel_path
        rel_str = str(rel_path).replace("\\", "/")

        result = parse_file(full_path, rel_str)
        if result is None:
            continue

        parsed_files.append(result)
        total_symbols += len(result.symbols)
        total_imports += len(result.imports)

    return ParseResult(
        files=parsed_files,
        total_symbols=total_symbols,
        total_imports=total_imports,
        warnings=warnings,
    )
