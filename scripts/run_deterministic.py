"""Run the full deterministic pipeline (Phases 1-4) on a public repo and output analysis.json."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.pipeline.clone import clone_repository
from app.pipeline.scan import scan_repository
from app.pipeline.parse import parse_repository
from app.pipeline.graph import build_import_graph, detect_entry_points, generate_mermaid
from app.pipeline.manifests import parse_manifests
from app.pipeline.lint import run_static_analysis
from app.schemas import (
    AnalysisResult,
    AnalysisStats,
    ArchitectureInfo,
    RepoMetadata,
)


def run_pipeline(url: str, output_path: Path | None = None) -> tuple[AnalysisResult, dict[str, float]]:
    timings: dict[str, float] = {}
    total_start = time.perf_counter()

    # Stage 1: Clone
    t0 = time.perf_counter()
    repo = clone_repository(url)
    timings["clone"] = round(time.perf_counter() - t0, 3)

    try:
        # Stage 2: Scan (languages, LOC, tree)
        t0 = time.perf_counter()
        scan_res = scan_repository(repo.root_path)
        timings["scan"] = round(time.perf_counter() - t0, 3)

        # Stage 3: Parse (Tree-sitter symbols & imports)
        t0 = time.perf_counter()
        file_paths_rel = [f.path for f in scan_res.files]
        parse_res = parse_repository(repo.root_path, file_paths_rel)
        timings["parse"] = round(time.perf_counter() - t0, 3)

        # Stage 4: Manifests & Dependencies
        t0 = time.perf_counter()
        all_rel_paths = [str(f.path).replace("\\", "/") for f in scan_res.files]
        stack, manifest_entries, manifest_warnings = parse_manifests(repo.root_path, all_rel_paths)
        timings["manifests"] = round(time.perf_counter() - t0, 3)

        # Stage 5: Import Graph & Entry Points & Mermaid
        t0 = time.perf_counter()
        entry_points = detect_entry_points(all_rel_paths, manifest_entries=manifest_entries)
        graph = build_import_graph(parse_res.files, all_rel_paths, entry_points)
        mermaid = generate_mermaid(graph, entry_points)
        timings["graph"] = round(time.perf_counter() - t0, 3)

        # Stage 6: Static Analysis (Ruff, Bandit, ESLint)
        t0 = time.perf_counter()
        has_python = any(f.language == "Python" for f in scan_res.files)
        has_js = any(f.language in ("JavaScript", "TypeScript", "JavaScript (JSX)", "TypeScript (TSX)") for f in scan_res.files)
        issues, lint_warnings = run_static_analysis(repo.root_path, has_python=has_python, has_javascript=has_js)
        timings["lint"] = round(time.perf_counter() - t0, 3)

        total_duration = round(time.perf_counter() - total_start, 3)
        timings["total"] = total_duration

        # Assemble full deterministic AnalysisResult
        all_warnings = repo.warnings + scan_res.warnings + parse_res.warnings + manifest_warnings + lint_warnings

        result = AnalysisResult(
            repo=RepoMetadata(
                url=repo.url,
                owner=repo.owner,
                name=repo.name,
                commit_sha=repo.commit_sha,
                analyzed_at=repo.analyzed_at,
            ),
            languages=scan_res.languages,
            architecture=ArchitectureInfo(
                tree=scan_res.tree,
                entry_points=entry_points,
                import_graph=graph,
                mermaid=mermaid,
            ),
            stack=stack,
            issues=issues,
            warnings=all_warnings,
            stats=AnalysisStats(
                files_scanned=len(scan_res.files),
                files_summarized=0,
                duration_seconds=total_duration,
            ),
        )

        if output_path:
            output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

        return result, timings

    finally:
        repo.cleanup()


def main():
    parser = argparse.ArgumentParser(description="Run deterministic analysis pipeline")
    parser.add_argument("url", help="Public GitHub repository URL")
    parser.add_argument("--output", "-o", default="analysis.json", help="Path to write analysis.json")
    args = parser.parse_args()

    out_file = Path(args.output).resolve()
    print(f"Running deterministic pipeline for: {args.url}")
    result, timings = run_pipeline(args.url, out_file)

    print("\n=== Per-Stage Timings ===")
    for stage, sec in timings.items():
        print(f"  {stage:<12}: {sec:>6.3f}s")

    print(f"\nWritten {out_file} ({out_file.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
