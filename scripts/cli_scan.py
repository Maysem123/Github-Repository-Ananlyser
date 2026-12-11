"""CLI utility to test Phase 1 clone and scan on any public GitHub repository.

Usage:
    python scripts/cli_scan.py https://github.com/owner/repo
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Add backend directory to sys.path so app can be imported
BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.pipeline.clone import clone_repository
from app.pipeline.scan import scan_repository
from app.schemas import TreeNode


def print_tree(node: TreeNode, indent: str = "") -> None:
    """Print the directory tree with pretty branches."""
    prefix = "📁 " if node.type == "dir" else "📄 "
    print(f"{indent}{prefix}{node.name}")
    child_indent = indent + "    "
    for child in node.children:
        print_tree(child, child_indent)


def main() -> None:
    parser = argparse.ArgumentParser(description="Clone and scan a GitHub repository")
    parser.add_argument("url", help="Public GitHub repository URL (e.g. https://github.com/pallets/click)")
    parser.add_argument("--max-files", type=int, default=500, help="Maximum files to analyze (default: 500)")
    args = parser.parse_args()

    print(f"\n[1/3] Validating and cloning: {args.url} ...")
    try:
        repo = clone_repository(args.url)
    except Exception as exc:
        print(f"Error cloning repository: {exc}", file=sys.stderr)
        sys.exit(1)

    try:
        print(f"      Cloned commit: {repo.commit_sha[:10]} at {repo.analyzed_at}")
        if repo.warnings:
            for w in repo.warnings:
                print(f"      [Warning] {w}")

        print(f"\n[2/3] Scanning repository structure and languages ...")
        result = scan_repository(repo.root_path, max_files=args.max_files)

        print(f"\n=== Languages ===")
        print(f"{'Language':<20} {'Files':>8} {'LOC':>10} {'Percentage':>12}")
        print("-" * 52)
        for lang in result.languages:
            print(f"{lang.name:<20} {lang.files:>8} {lang.loc:>10} {lang.percent:>11.1f}%")

        print(f"\nTotal files scanned: {len(result.files)} (total candidate files: {result.total_files_found})")
        if result.warnings:
            for w in result.warnings:
                print(f"[Warning] {w}")

        print(f"\n=== Directory Tree ===")
        print_tree(result.tree)

    finally:
        print(f"\n[3/3] Cleaning up temporary clone directory: {repo.root_path} ...")
        repo.cleanup()
        print("      Cleanup complete.")


if __name__ == "__main__":
    main()

