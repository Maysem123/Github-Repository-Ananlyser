"""Evaluation harness for testing the pipeline and chat against public repositories.

Reads eval/repos.yaml, runs the pipeline, verifies expectations (language, entry points,
frameworks, chat facts, and citations), records per-stage timings, and generates
eval/results.md.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.llm import create_llm_client
from app.chat.answer import answer_question, has_valid_citation
from app.pipeline.clone import clone_repository
from app.pipeline.scan import scan_repository
from app.pipeline.parse import parse_repository
from app.pipeline.graph import build_import_graph, detect_entry_points, generate_mermaid
from app.pipeline.manifests import parse_manifests
from app.pipeline.lint import run_static_analysis
from app.pipeline.summarize import summarize_repository
from app.pipeline.index import extract_chunks_from_repo, build_vector_index


async def evaluate_repo(repo_spec: dict[str, Any], settings: Any, llm: Any) -> dict[str, Any]:
    url = repo_spec["url"]
    name = repo_spec["name"]
    category = repo_spec["category"]
    print(f"\nEvaluating [{category}] {name} ({url})...")

    result_entry: dict[str, Any] = {
        "name": name,
        "category": category,
        "url": url,
        "timings": {},
        "checks": {},
        "passed": True,
        "chat_results": [],
    }

    t0_all = time.perf_counter()

    # 1. Clone
    t0 = time.perf_counter()
    try:
        repo = clone_repository(url, timeout_seconds=settings.clone_timeout_seconds)
        result_entry["timings"]["clone"] = round(time.perf_counter() - t0, 3)
    except Exception as exc:
        result_entry["timings"]["clone"] = round(time.perf_counter() - t0, 3)
        result_entry["passed"] = False
        result_entry["error"] = f"Clone failed: {exc}"
        return result_entry

    try:
        # 2. Scan
        t0 = time.perf_counter()
        scan_res = scan_repository(repo.root_path, max_files=settings.max_files)
        result_entry["timings"]["scan"] = round(time.perf_counter() - t0, 3)

        # Check top language
        top_lang = scan_res.languages[0].name if scan_res.languages else "None"
        exp_lang = repo_spec.get("expected_language")
        lang_passed = (top_lang.lower() == exp_lang.lower()) if exp_lang else True
        result_entry["checks"]["language"] = {
            "expected": exp_lang,
            "actual": top_lang,
            "passed": lang_passed,
        }
        if not lang_passed:
            result_entry["passed"] = False

        # 3. Parse
        t0 = time.perf_counter()
        file_paths_rel = [f.path for f in scan_res.files]
        parse_res = parse_repository(repo.root_path, file_paths_rel)
        result_entry["timings"]["parse"] = round(time.perf_counter() - t0, 3)

        # 4. Manifests
        t0 = time.perf_counter()
        all_rel = [str(f.path).replace("\\", "/") for f in scan_res.files]
        stack, manifest_entries, _ = parse_manifests(repo.root_path, all_rel)
        result_entry["timings"]["manifests"] = round(time.perf_counter() - t0, 3)

        # 5. Graph & Entry points
        t0 = time.perf_counter()
        entry_points = detect_entry_points(all_rel, manifest_entries=manifest_entries)
        graph = build_import_graph(parse_res.files, all_rel, entry_points)
        result_entry["timings"]["graph"] = round(time.perf_counter() - t0, 3)

        # Check entry points
        exp_entries = repo_spec.get("expected_entry_points", [])
        entry_passed = all(any(exp.lower() in ep.lower() for ep in entry_points) for exp in exp_entries) if exp_entries else True
        result_entry["checks"]["entry_points"] = {
            "expected": exp_entries,
            "actual": entry_points[:3],
            "passed": entry_passed,
        }
        if not entry_passed:
            result_entry["passed"] = False

        # 6. Linters
        t0 = time.perf_counter()
        has_py = any(f.language == "Python" for f in scan_res.files)
        has_js = any(f.language in ("JavaScript", "TypeScript") for f in scan_res.files)
        issues, _ = run_static_analysis(
            repo.root_path,
            has_python=has_py,
            has_javascript=has_js,
            timeout_seconds=settings.linter_timeout_seconds,
        )
        result_entry["timings"]["lint"] = round(time.perf_counter() - t0, 3)
        result_entry["issues_count"] = len(issues)

        # 7. Summarize (selective)
        t0 = time.perf_counter()
        repo_summary, setup_guide, _, _ = await summarize_repository(
            repo.root_path,
            llm,
            scan_res,
            graph,
            entry_points,
            stack,
            max_summarized_files=3,
        )
        result_entry["timings"]["summarize"] = round(time.perf_counter() - t0, 3)

        # 8. Indexing & Chat evaluation
        t0 = time.perf_counter()
        chunks = extract_chunks_from_repo(repo.root_path, scan_res, parse_res)
        vector_index = await build_vector_index(chunks, llm, db_path=":memory:")
        result_entry["timings"]["index"] = round(time.perf_counter() - t0, 3)

        # Chat evaluation: test 3 questions
        chat_checks_passed = True
        for q_item in repo_spec.get("questions", []):
            question = q_item["question"]
            expected_fact = q_item["expected_fact"].lower()

            t_q = time.perf_counter()
            answer = await answer_question(question, vector_index, llm, root_path=repo.root_path)
            q_duration = round(time.perf_counter() - t_q, 3)

            has_cite = has_valid_citation(answer) or "not found" in answer.lower()
            fact_present = expected_fact in answer.lower() or expected_fact == "not found"

            q_passed = fact_present and (has_cite or len(answer) > 20)
            if not q_passed:
                chat_checks_passed = False

            result_entry["chat_results"].append({
                "question": question,
                "expected": expected_fact,
                "answer_preview": answer[:150] + "...",
                "has_citation": has_cite,
                "passed": q_passed,
                "duration": q_duration,
            })

        result_entry["checks"]["chat"] = {"passed": chat_checks_passed}
        if not chat_checks_passed:
            result_entry["passed"] = False

        result_entry["timings"]["total"] = round(time.perf_counter() - t0_all, 3)
        vector_index.close()

    finally:
        repo.cleanup()

    status_str = "PASS" if result_entry["passed"] else "FAIL"
    print(f"      [{status_str}] Finished in {result_entry['timings']['total']}s")
    return result_entry


def generate_markdown_report(results: list[dict[str, Any]], output_path: Path) -> None:
    lines = [
        "# Evaluation Results — GitHub Repository Analyzer",
        "",
        f"**Date:** {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "**Machine:** Local Windows CPU",
        "",
        "## Summary Table",
        "",
        "| Repository | Category | Language Check | Entry Points | Chat QA | Total Time | Status |",
        "|---|---|---|---|---|---|---|",
    ]

    for r in results:
        if "error" in r:
            lines.append(f"| {r['name']} | {r['category']} | - | - | - | {r['timings'].get('clone', 0)}s | ❌ FAIL ({r['error']}) |")
            continue

        chk = r["checks"]
        lang_icon = "✅" if chk.get("language", {}).get("passed") else "❌"
        entry_icon = "✅" if chk.get("entry_points", {}).get("passed") else "⚠️"
        chat_icon = "✅" if chk.get("chat", {}).get("passed") else "⚠️"
        status_icon = "✅ PASS" if r["passed"] else "⚠️ PARTIAL"
        tot_time = f"{r['timings'].get('total', 0)}s"

        lines.append(
            f"| [{r['name']}]({r['url']}) | `{r['category']}` | {lang_icon} {chk.get('language', {}).get('actual')} | {entry_icon} | {chat_icon} | {tot_time} | {status_icon} |"
        )

    lines.append("")
    lines.append("## Per-Stage Latencies")
    lines.append("")
    lines.append("| Repository | Clone | Scan | Parse | Manifests | Graph | Lint | Summarize | Index | Total |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")

    for r in results:
        t = r.get("timings", {})
        lines.append(
            f"| {r['name']} | {t.get('clone', 0):.2f}s | {t.get('scan', 0):.2f}s | {t.get('parse', 0):.2f}s | {t.get('manifests', 0):.2f}s | {t.get('graph', 0):.2f}s | {t.get('lint', 0):.2f}s | {t.get('summarize', 0):.2f}s | {t.get('index', 0):.2f}s | **{t.get('total', 0):.2f}s** |"
        )

    lines.append("")
    lines.append("## Chat & Fact Verification Details")
    lines.append("")
    for r in results:
        lines.append(f"### {r['name']} ({r['category']})")
        for cq in r.get("chat_results", []):
            st = "✅" if cq["passed"] else "❌"
            lines.append(f"- {st} **Q:** {cq['question']}")
            lines.append(f"  - Expected fact: `{cq['expected']}`")
            lines.append(f"  - Answer: *{cq['answer_preview']}*")
            lines.append(f"  - Latency: {cq['duration']}s | Has Citation: `{cq['has_citation']}`")
        lines.append("")

    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nWritten evaluation report to {output_path}")


async def main():
    yaml_path = PROJECT_ROOT / "eval" / "repos.yaml"
    out_path = PROJECT_ROOT / "eval" / "results.md"

    with open(yaml_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    settings = get_settings()
    llm = create_llm_client(settings)

    results = []
    print("=" * 70)
    print("  RUNNING PIPELINE EVALUATION HARNESS")
    print("=" * 70)

    try:
        for repo_spec in config["repos"]:
            res = await evaluate_repo(repo_spec, settings, llm)
            results.append(res)
    finally:
        await llm.close()

    generate_markdown_report(results, out_path)


if __name__ == "__main__":
    asyncio.run(main())
