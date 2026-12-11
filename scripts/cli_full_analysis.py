"""CLI runner for full end-to-end repository analysis including LLM summarization and explanations."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.llm import create_llm_client
from app.pipeline.clone import clone_repository
from app.pipeline.scan import scan_repository
from app.pipeline.parse import parse_repository
from app.pipeline.graph import build_import_graph, detect_entry_points, generate_mermaid
from app.pipeline.manifests import parse_manifests
from app.pipeline.lint import run_static_analysis
from app.pipeline.summarize import summarize_repository
from app.pipeline.explain import explain_issues
from app.schemas import (
    AnalysisResult,
    AnalysisStats,
    ArchitectureInfo,
    RepoMetadata,
)


async def analyze_repo(url: str, output_path: Path | None = None) -> tuple[AnalysisResult, dict[str, float]]:
    settings = get_settings()
    llm = create_llm_client(settings)
    timings: dict[str, float] = {}
    total_start = time.perf_counter()

    try:
        # 1. Clone
        print(f"[1/8] Cloning {url}...")
        t0 = time.perf_counter()
        repo = clone_repository(url, timeout_seconds=settings.clone_timeout_seconds)
        timings["clone"] = round(time.perf_counter() - t0, 3)

        try:
            # 2. Scan
            print(f"[2/8] Scanning file tree and languages...")
            t0 = time.perf_counter()
            scan_res = scan_repository(repo.root_path, max_files=settings.max_files)
            timings["scan"] = round(time.perf_counter() - t0, 3)

            # 3. Parse symbols & imports
            print(f"[3/8] Parsing symbols and imports...")
            t0 = time.perf_counter()
            file_paths_rel = [f.path for f in scan_res.files]
            parse_res = parse_repository(repo.root_path, file_paths_rel)
            timings["parse"] = round(time.perf_counter() - t0, 3)

            # 4. Manifests
            print(f"[4/8] Parsing manifests...")
            t0 = time.perf_counter()
            all_rel_paths = [str(f.path).replace("\\", "/") for f in scan_res.files]
            stack, manifest_entries, manifest_warnings = parse_manifests(repo.root_path, all_rel_paths)
            timings["manifests"] = round(time.perf_counter() - t0, 3)

            # 5. Graph & Mermaid
            print(f"[5/8] Building import graph...")
            t0 = time.perf_counter()
            entry_points = detect_entry_points(all_rel_paths, manifest_entries=manifest_entries)
            graph = build_import_graph(parse_res.files, all_rel_paths, entry_points)
            mermaid = generate_mermaid(graph, entry_points)
            timings["graph"] = round(time.perf_counter() - t0, 3)

            # 6. Static Analysis (linting)
            print(f"[6/8] Running static analysis (ruff, bandit)...")
            t0 = time.perf_counter()
            has_python = any(f.language == "Python" for f in scan_res.files)
            has_js = any(f.language in ("JavaScript", "TypeScript") for f in scan_res.files)
            issues, lint_warnings = run_static_analysis(
                repo.root_path,
                has_python=has_python,
                has_javascript=has_js,
                timeout_seconds=settings.linter_timeout_seconds,
            )
            timings["lint"] = round(time.perf_counter() - t0, 3)

            # 7. LLM Summaries (Repo purpose, key files, folders, setup guide)
            print(f"[7/8] Generating LLM summaries with {settings.ollama_model} (max files: {settings.max_summarized_files})...")
            t0 = time.perf_counter()
            repo_summary, setup_guide, summary_metrics, summary_warnings = await summarize_repository(
                repo.root_path,
                llm,
                scan_res,
                graph,
                entry_points,
                stack,
                max_summarized_files=settings.max_summarized_files,
            )
            timings["summarize"] = round(time.perf_counter() - t0, 3)
            print(f"      Summarized {summary_metrics.get('key_files_count', 0)} key files (avg {summary_metrics.get('avg_time_per_file', 0)}s/file)")

            # 8. LLM Issue Explanations
            print(f"[8/8] Explaining potential issues (max issues: {settings.max_issues_to_explain})...")
            t0 = time.perf_counter()
            explained_issues, explain_warnings = await explain_issues(
                repo.root_path,
                llm,
                issues,
                max_issues_to_explain=settings.max_issues_to_explain,
            )
            timings["explain"] = round(time.perf_counter() - t0, 3)

            total_duration = round(time.perf_counter() - total_start, 3)
            timings["total"] = total_duration

            all_warnings = (
                repo.warnings
                + scan_res.warnings
                + parse_res.warnings
                + manifest_warnings
                + lint_warnings
                + summary_warnings
                + explain_warnings
            )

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
                summary=repo_summary,
                setup_guide=setup_guide,
                issues=explained_issues,
                warnings=all_warnings,
                stats=AnalysisStats(
                    files_scanned=len(scan_res.files),
                    files_summarized=len(repo_summary.key_files),
                    duration_seconds=total_duration,
                ),
            )

            if output_path:
                output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

            return result, timings

        finally:
            repo.cleanup()

    finally:
        await llm.close()


def main():
    parser = argparse.ArgumentParser(description="Run complete analysis pipeline with LLM")
    parser.add_argument("url", help="Public GitHub repository URL")
    parser.add_argument("--output", "-o", default="analysis_full.json", help="Path to write analysis_full.json")
    args = parser.parse_args()

    out_file = Path(args.output).resolve()
    print(f"Starting complete repository analysis for: {args.url}\n")
    result, timings = asyncio.run(analyze_repo(args.url, out_file))

    print("\n=== Stage Timings ===")
    for stage, sec in timings.items():
        print(f"  {stage:<12}: {sec:>6.3f}s")

    print(f"\nWritten full analysis to {out_file} ({out_file.stat().st_size} bytes)")
    print(f"\nRepo Purpose: {result.summary.purpose}")
    print(f"Tech Stack Overview: {result.summary.tech_stack_overview}")


if __name__ == "__main__":
    main()
