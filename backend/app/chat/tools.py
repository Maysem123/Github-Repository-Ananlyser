"""Sandboxed file and search tools for retrieval chat.

Enforces strict security rules:
- Rejects path traversal: resolved paths MUST remain strictly inside the clone root.
- Read-only operations only.
"""

from __future__ import annotations

import os
import re
from pathlib import Path


def _verify_safe_path(requested_path: str | Path, root_path: Path) -> Path:
    """Validate that the requested path resolves within root_path.

    Raises:
        PermissionError: If path attempts to escape root_path (path traversal).
    """
    root_resolved = root_path.resolve()
    target = (root_resolved / requested_path).resolve()

    try:
        target.relative_to(root_resolved)
    except ValueError:
        raise PermissionError(f"Access denied: path traversal attempt for '{requested_path}'")

    return target


def read_file_sandboxed(
    rel_path: str,
    root_path: Path,
    start_line: int = 1,
    end_line: int = 150,
) -> str:
    """Read a slice of lines from a file safely inside root_path.

    Returns line-numbered content string or error message.
    """
    try:
        safe_path = _verify_safe_path(rel_path, root_path)
        if not safe_path.is_file():
            return f"Error: File '{rel_path}' not found."

        content = safe_path.read_text(encoding="utf-8", errors="replace")
        lines = content.splitlines()

        start = max(1, start_line)
        end = min(len(lines), end_line)

        output = [f"{i:4d} | {lines[i - 1]}" for i in range(start, end + 1)]
        return "\n".join(output) if output else "(empty file slice)"
    except PermissionError as pe:
        return f"Security error: {pe}"
    except Exception as exc:
        return f"Error reading '{rel_path}': {exc}"


def list_dir_sandboxed(
    rel_path: str,
    root_path: Path,
    max_entries: int = 100,
) -> str:
    """List directory contents safely inside root_path."""
    try:
        safe_path = _verify_safe_path(rel_path, root_path)
        if not safe_path.is_dir():
            return f"Error: '{rel_path}' is not a directory."

        entries = []
        for item in sorted(safe_path.iterdir()):
            if item.name.startswith(".git") or item.name == "__pycache__":
                continue
            prefix = "[DIR] " if item.is_dir() else "[FILE]"
            entries.append(f"{prefix} {item.name}")
            if len(entries) >= max_entries:
                entries.append("... [truncated]")
                break

        return "\n".join(entries) if entries else "(empty directory)"
    except PermissionError as pe:
        return f"Security error: {pe}"
    except Exception as exc:
        return f"Error listing '{rel_path}': {exc}"


def search_code_sandboxed(
    query: str,
    root_path: Path,
    max_matches: int = 25,
) -> str:
    """Search for literal keyword or pattern in repository source files."""
    root_resolved = root_path.resolve()
    matches = []

    # Simple case-insensitive literal match
    query_lower = query.lower().strip()
    if not query_lower:
        return "Error: search query cannot be empty."

    ignore_dirs = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}

    for dirpath, dirnames, filenames in os.walk(root_resolved):
        dirnames[:] = [d for d in dirnames if d not in ignore_dirs and not d.startswith(".")]

        for fname in filenames:
            f_path = Path(dirpath) / fname
            if f_path.suffix.lower() in {".pyc", ".png", ".jpg", ".exe", ".zip", ".tar", ".bin", ".db"}:
                continue

            try:
                rel_f = str(f_path.relative_to(root_resolved)).replace("\\", "/")
                content = f_path.read_text(encoding="utf-8", errors="replace")

                for line_idx, line in enumerate(content.splitlines(), start=1):
                    if query_lower in line.lower():
                        matches.append(f"{rel_f}:{line_idx}: {line.strip()[:120]}")
                        if len(matches) >= max_matches:
                            return "\n".join(matches)
            except Exception:
                continue

    return "\n".join(matches) if matches else f"No matches found for '{query}'."
