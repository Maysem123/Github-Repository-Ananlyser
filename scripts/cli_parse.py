"""CLI test: clone a repo, scan, parse, and generate Mermaid diagram."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.pipeline.clone import clone_repository
from app.pipeline.scan import scan_repository
from app.pipeline.parse import parse_repository
from app.pipeline.graph import (
    build_import_graph,
    detect_entry_points,
    generate_mermaid,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Clone, scan, parse and generate import graph")
    parser.add_argument("url", help="Public GitHub repository URL")
    parser.add_argument("--max-files", type=int, default=500)
    args = parser.parse_args()

    print(f"\n[1/4] Cloning: {args.url} ...")
    t0 = time.perf_counter()
    repo = clone_repository(args.url)
    t_clone = time.perf_counter() - t0
    print(f"      Commit: {repo.commit_sha[:10]} ({t_clone:.1f}s)")

    try:
        print(f"\n[2/4] Scanning ...")
        t0 = time.perf_counter()
        scan = scan_repository(repo.root_path, max_files=args.max_files)
        t_scan = time.perf_counter() - t0
        print(f"      {len(scan.files)} files ({t_scan:.1f}s)")

        print(f"\n[3/4] Parsing symbols and imports ...")
        t0 = time.perf_counter()
        file_paths = [f.path for f in scan.files]
        parse_result = parse_repository(repo.root_path, file_paths)
        t_parse = time.perf_counter() - t0
        print(f"      {parse_result.total_symbols} symbols, {parse_result.total_imports} imports ({t_parse:.1f}s)")

        print(f"\n[4/4] Building import graph ...")
        t0 = time.perf_counter()
        all_paths = [str(f.path).replace("\\", "/") for f in scan.files]
        entries = detect_entry_points(all_paths)
        graph = build_import_graph(parse_result.files, all_paths, entries)
        mermaid = generate_mermaid(graph, entries)
        t_graph = time.perf_counter() - t0

        print(f"      {len(graph.nodes)} nodes, {len(graph.edges)} edges ({t_graph:.1f}s)")
        print(f"\n=== Entry Points ===")
        for ep in entries:
            print(f"  → {ep}")

        print(f"\n=== Import Graph (top {len(graph.nodes)} files) ===")
        for node in graph.nodes:
            marker = " ★" if node.path in entries else ""
            print(f"  {node.path} (in-degree: {node.in_degree}){marker}")

        if mermaid:
            print(f"\n=== Mermaid Diagram ===")
            print(mermaid)
        else:
            print("\n  (no import edges detected)")

    finally:
        print(f"\nCleaning up ...")
        repo.cleanup()
        print("Done.")


if __name__ == "__main__":
    main()
