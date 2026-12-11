"""File walk, ignore filtering, language detection, LOC counting, and tree construction."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.schemas import LanguageStat, TreeNode

# Directories to unconditionally skip
IGNORE_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "out",
    "target",
    ".venv",
    "venv",
    "env",
    "vendor",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".coverage",
    "coverage",
    "htmlcov",
    ".next",
    ".nuxt",
    ".turbo",
    ".cache",
}

# Binary and non-source extensions to skip
IGNORE_EXTENSIONS = {
    # Binaries / compiled
    ".exe", ".dll", ".so", ".dylib", ".bin", ".pyc", ".pyd", ".o", ".a", ".class",
    # Archives
    ".zip", ".tar", ".gz", ".7z", ".rar", ".bz2", ".xz", ".iso",
    # Images / media
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".svg", ".bmp", ".tiff",
    ".mp3", ".mp4", ".wav", ".avi", ".mov", ".flv", ".webm",
    # Fonts
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    # Documents / data
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".db", ".sqlite", ".sqlite3", ".parquet", ".pkl", ".pickle", ".feather",
    # Keys & Certs
    ".pem", ".crt", ".key", ".p12", ".pfx",
}

# Lockfiles: skipped from source summaries, though scanned for dependencies
LOCKFILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "composer.lock",
    "cargo.lock",
    "Gemfile.lock",
}

# Extension to language mapping
EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript (JSX)",
    ".ts": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".tsx": "TypeScript (TSX)",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sass": "Sass",
    ".less": "Less",
    ".json": "JSON",
    ".jsonc": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".xml": "XML",
    ".md": "Markdown",
    ".markdown": "Markdown",
    ".rst": "reStructuredText",
    ".txt": "Plain Text",
    ".sh": "Shell",
    ".bash": "Shell",
    ".zsh": "Shell",
    ".ps1": "PowerShell",
    ".psm1": "PowerShell",
    ".rs": "Rust",
    ".go": "Go",
    ".c": "C",
    ".h": "C/C++ Header",
    ".cpp": "C++",
    ".hpp": "C/C++ Header",
    ".cc": "C++",
    ".cxx": "C++",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".scala": "Scala",
    ".swift": "Swift",
    ".rb": "Ruby",
    ".php": "PHP",
    ".sql": "SQL",
    ".graphql": "GraphQL",
    ".gql": "GraphQL",
    ".proto": "Protocol Buffers",
    ".lua": "Lua",
    ".r": "R",
    ".dart": "Dart",
    ".vue": "Vue",
    ".svelte": "Svelte",
}

# Special filename mappings
FILENAME_LANGUAGE_MAP: dict[str, str] = {
    "dockerfile": "Dockerfile",
    "containerfile": "Dockerfile",
    "makefile": "Makefile",
    "cmakelists.txt": "CMake",
    "vagrantfile": "Ruby",
    "gemfile": "Ruby",
    "rakefile": "Ruby",
}


@dataclass
class ScannedFile:
    """Metadata for an individual scanned source file."""
    path: Path  # relative path from root
    full_path: Path
    language: str
    loc: int
    size_bytes: int


@dataclass
class ScanResult:
    """Result of scanning a repository workspace."""
    files: list[ScannedFile]
    languages: list[LanguageStat]
    tree: TreeNode
    total_files_found: int
    warnings: list[str] = field(default_factory=list)


def detect_language(path: Path) -> str:
    """Detect programming/markup language from filename or extension."""
    filename_lower = path.name.lower()
    if filename_lower in FILENAME_LANGUAGE_MAP:
        return FILENAME_LANGUAGE_MAP[filename_lower]

    suffix = path.suffix.lower()
    return EXTENSION_LANGUAGE_MAP.get(suffix, "Other")


def count_loc(file_path: Path) -> int:
    """Count non-empty lines of code in a file safely."""
    try:
        content = file_path.read_text(encoding="utf-8", errors="replace")
        lines = content.splitlines()
        # Count non-whitespace lines
        return sum(1 for line in lines if line.strip())
    except Exception:
        return 0


def should_skip_directory(dir_name: str) -> bool:
    """Check if a directory name should be ignored."""
    return dir_name in IGNORE_DIRS or dir_name.startswith(".")


def should_skip_file(file_path: Path, max_file_size_bytes: int) -> bool:
    """Check if a file should be skipped based on extension, symlink, or size."""
    if file_path.is_symlink():
        return True

    suffix = file_path.suffix.lower()
    if suffix in IGNORE_EXTENSIONS:
        return True

    try:
        size = file_path.stat().st_size
        if size > max_file_size_bytes or size == 0:
            return True
    except OSError:
        return True

    return False


def build_tree(root_dir: Path, valid_relative_paths: set[str]) -> TreeNode:
    """Build a nested TreeNode structure for files that were kept."""
    root_node = TreeNode(
        name=root_dir.name or "root",
        type="dir",
        path="",
        children=[],
    )

    # Helper mapping of normalized relative directory string -> TreeNode
    dir_nodes: dict[str, TreeNode] = {"": root_node}

    # Sort all paths for deterministic tree ordering
    sorted_paths = sorted(valid_relative_paths)

    for rel_str in sorted_paths:
        parts = Path(rel_str).parts
        # Ensure parent directories exist in dir_nodes
        current_rel = ""
        for i, part in enumerate(parts[:-1]):
            parent_rel = current_rel
            current_rel = str(Path(current_rel) / part).replace("\\", "/") if current_rel else part
            if current_rel not in dir_nodes:
                new_dir = TreeNode(
                    name=part,
                    type="dir",
                    path=current_rel,
                    children=[],
                )
                dir_nodes[current_rel] = new_dir
                dir_nodes[parent_rel].children.append(new_dir)

        # Add the file node
        parent_rel = str(Path(rel_str).parent).replace("\\", "/")
        if parent_rel == ".":
            parent_rel = ""
        file_node = TreeNode(
            name=parts[-1],
            type="file",
            path=rel_str,
            children=[],
        )
        dir_nodes[parent_rel].children.append(file_node)

    return root_node


def scan_repository(
    root_path: Path,
    *,
    max_files: int = 500,
    max_file_size_mb: int = 1,
) -> ScanResult:
    """Walk files, apply ignore rules, detect languages, compute LOC, and build directory tree.

    Caps:
    - If valid source files exceed max_files, rank by priority (manifests, entry points,
      shallow depth, source code over assets) and analyze the top N.
    """
    max_file_size_bytes = max_file_size_mb * 1024 * 1024
    root_path = root_path.resolve()
    warnings: list[str] = []

    all_candidate_files: list[tuple[Path, int]] = []  # (rel_path, depth)

    # Walk repository using os.walk to prune ignored directories early
    for current_root, dirs, files in os.walk(root_path):
        current_path = Path(current_root)
        # Prune ignored directories in-place
        dirs[:] = [d for d in dirs if not should_skip_directory(d)]

        for filename in files:
            file_full = current_path / filename
            if should_skip_file(file_full, max_file_size_bytes):
                continue
            try:
                rel_path = file_full.relative_to(root_path)
                all_candidate_files.append((rel_path, len(rel_path.parts)))
            except ValueError:
                continue

    total_found = len(all_candidate_files)

    # Apply file count cap if necessary
    if total_found > max_files:
        warnings.append(
            f"Repository contains {total_found} source files, exceeding cap of {max_files}. "
            f"Analyzing the top {max_files} files by importance."
        )

        def file_importance_key(item: tuple[Path, int]) -> tuple[int, int, str]:
            p, depth = item
            name_lower = p.name.lower()
            # Priority 0: Critical manifests / entry points
            if name_lower in ("readme.md", "pyproject.toml", "package.json", "requirements.txt",
                              "setup.py", "main.py", "app.py", "index.js", "index.ts"):
                prio = 0
            # Priority 1: Other source code at lower depths
            elif p.suffix.lower() in (".py", ".js", ".ts", ".jsx", ".tsx", ".rs", ".go", ".c", ".cpp"):
                prio = 1
            # Priority 2: Config / text
            elif p.suffix.lower() in (".json", ".yaml", ".yml", ".toml", ".md", ".html"):
                prio = 2
            else:
                prio = 3
            return (prio, depth, str(p))

        all_candidate_files.sort(key=file_importance_key)
        all_candidate_files = all_candidate_files[:max_files]

    # Process kept files: detect language and count LOC
    scanned_files: list[ScannedFile] = []
    lang_loc: dict[str, int] = {}
    lang_files: dict[str, int] = {}
    kept_rel_paths: set[str] = set()

    for rel_path, _ in all_candidate_files:
        full_path = root_path / rel_path
        language = detect_language(rel_path)
        loc = count_loc(full_path)
        size = full_path.stat().st_size

        scanned = ScannedFile(
            path=rel_path,
            full_path=full_path,
            language=language,
            loc=loc,
            size_bytes=size,
        )
        scanned_files.append(scanned)

        # Track stats
        lang_loc[language] = lang_loc.get(language, 0) + loc
        lang_files[language] = lang_files.get(language, 0) + 1
        kept_rel_paths.add(str(rel_path).replace("\\", "/"))

    # Compute language stats and percentages
    total_loc = sum(lang_loc.values())
    languages: list[LanguageStat] = []

    for lang, count in lang_files.items():
        loc = lang_loc.get(lang, 0)
        percent = round((loc / total_loc * 100.0) if total_loc > 0 else (count / len(scanned_files) * 100.0), 2)
        languages.append(
            LanguageStat(
                name=lang,
                files=count,
                loc=loc,
                percent=percent,
            )
        )

    # Sort languages by LOC descending
    languages.sort(key=lambda s: (-s.loc, -s.files, s.name))

    # Build nested tree
    tree = build_tree(root_path, kept_rel_paths)

    return ScanResult(
        files=scanned_files,
        languages=languages,
        tree=tree,
        total_files_found=total_found,
        warnings=warnings,
    )
