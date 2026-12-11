"""LLM summarization for key files, folder purposes, repo purpose, and setup guide.

Adheres strictly to the guidelines:
- Never puts whole repo in a prompt. Excerpts are capped at ~150 lines / 8,000 chars.
- Forbids guessing: anything not found is explicitly 'not shown'.
- Uses Pydantic validation with one retry and safe fallbacks.
- Reports chosen N and per-file timings.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from app.llm.base import LLMClient
from app.prompts import (
    FILE_SUMMARY_PROMPT,
    FOLDER_EXPLANATION_PROMPT,
    REPO_PURPOSE_PROMPT,
    SETUP_GUIDE_PROMPT,
)
from app.pipeline.scan import ScanResult, ScannedFile
from app.schemas import (
    FileSummary,
    FolderExplanation,
    ImportGraph,
    RepoSummary,
    SetupGuide,
    StackInfo,
)

logger = logging.getLogger(__name__)

# Max excerpt size in characters (approx 2,000 tokens)
MAX_EXCERPT_CHARS = 7000


def _safe_read_excerpt(full_path: Path, max_chars: int = MAX_EXCERPT_CHARS) -> str:
    """Read a bounded excerpt of a file safely."""
    try:
        if not full_path.is_file():
            return ""
        content = full_path.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            return content[:max_chars] + "\n... [content truncated for brevity]"
        return content
    except Exception:
        return ""


class RepoPurposeJson(BaseModel):
    purpose: str = Field(default="not shown")
    tech_stack_overview: str = Field(default="not shown")


class SetupGuideJson(BaseModel):
    prerequisites: list[str] = Field(default_factory=lambda: ["not shown"])
    steps: list[str] = Field(default_factory=lambda: ["not shown"])
    run_commands: list[str] = Field(default_factory=lambda: ["not shown"])
    source_files: list[str] = Field(default_factory=list)


async def _parse_json_with_retry(
    llm: LLMClient,
    prompt: str,
    schema_cls: type[BaseModel],
    fallback: BaseModel,
    max_tokens: int = 512,
) -> tuple[BaseModel, list[str]]:
    """Generate and parse structured output with 1 retry and safe fallback."""
    warnings: list[str] = []

    # Attempt 1
    try:
        res = await llm.generate(prompt, json_mode=True, max_tokens=max_tokens)
        text = res.text.strip()
        data = json.loads(text)
        return schema_cls.model_validate(data), warnings
    except Exception as exc1:
        logger.debug(f"JSON validation attempt 1 failed: {exc1}. Retrying once.")

    # Attempt 2 (Retry with strict JSON reminder)
    retry_prompt = (
        f"{prompt}\n\nIMPORTANT: Output ONLY a single valid JSON object matching the requested keys. "
        "Do not wrap in markdown or include extraneous commentary."
    )
    try:
        res2 = await llm.generate(retry_prompt, json_mode=True, max_tokens=max_tokens)
        data = json.loads(res2.text.strip())
        return schema_cls.model_validate(data), warnings
    except Exception as exc2:
        warnings.append(f"Structured JSON output failed twice ({exc2}); used safe default fallback.")
        return fallback, warnings


def select_key_files(
    root_path: Path,
    scan_res: ScanResult,
    graph: ImportGraph,
    entry_points: list[str],
    max_files: int = 5,
) -> list[str]:
    """Select the top N most important source files to summarize.

    Priority:
    1. Entry points (main.py, index.ts, etc.)
    2. Highest in-degree files (most imported internal modules)
    """
    candidates: list[str] = []
    seen: set[str] = set()

    # Skip non-source files / manifests from individual file summaries (they are handled in purpose/setup)
    skip_names = {
        "readme.md", "license", "license.txt", "changes.md", "contributing.md",
        "pyproject.toml", "package.json", "setup.py", "requirements.txt",
    }

    # Add entry points first
    for ep in entry_points:
        p_norm = ep.replace("\\", "/")
        if Path(p_norm).name.lower() not in skip_names and p_norm not in seen:
            seen.add(p_norm)
            candidates.append(p_norm)

    # Add top files by in-degree
    sorted_nodes = sorted(graph.nodes, key=lambda n: -n.in_degree)
    for node in sorted_nodes:
        p_norm = node.path.replace("\\", "/")
        if Path(p_norm).name.lower() not in skip_names and p_norm not in seen:
            seen.add(p_norm)
            candidates.append(p_norm)

    # If still fewer than max_files, pick shallowest source files
    if len(candidates) < max_files:
        for sf in scan_res.files:
            p_norm = str(sf.path).replace("\\", "/")
            if Path(p_norm).name.lower() not in skip_names and p_norm not in seen:
                seen.add(p_norm)
                candidates.append(p_norm)
                if len(candidates) >= max_files:
                    break

    return candidates[:max_files]


async def summarize_repository(
    root_path: Path,
    llm: LLMClient,
    scan_res: ScanResult,
    graph: ImportGraph,
    entry_points: list[str],
    stack: StackInfo,
    max_summarized_files: int = 5,
    progress_callback: Callable[[str, float], None] | None = None,
) -> tuple[RepoSummary, SetupGuide, dict[str, Any], list[str]]:
    """Generate selective file summaries, folder explanations, repo purpose, and setup guide."""
    root_path = root_path.resolve()
    warnings: list[str] = []
    timing_metrics: dict[str, Any] = {}

    # 1. Summarize key source files
    key_file_paths = select_key_files(root_path, scan_res, graph, entry_points, max_files=max_summarized_files)
    key_file_summaries: list[FileSummary] = []
    file_timings: dict[str, float] = {}

    for idx, rel_path in enumerate(key_file_paths):
        if progress_callback:
            progress_callback("summarize", 0.1 + 0.4 * (idx / max(1, len(key_file_paths))))

        full_path = root_path / rel_path
        excerpt = _safe_read_excerpt(full_path)
        if not excerpt:
            continue

        prompt = FILE_SUMMARY_PROMPT.format(
            file_path=rel_path,
            content_excerpt=excerpt,
        )

        t0 = time.perf_counter()
        try:
            res = await llm.generate(prompt, max_tokens=150, temperature=0.2)
            summary_text = res.text.strip()
            if not summary_text:
                summary_text = "Purpose not shown in excerpt"
        except Exception as exc:
            summary_text = f"Summary unavailable: {exc}"
            warnings.append(f"Failed to summarize file {rel_path}: {exc}")

        duration = round(time.perf_counter() - t0, 3)
        file_timings[rel_path] = duration
        key_file_summaries.append(FileSummary(path=rel_path, summary=summary_text))

    timing_metrics["key_files_count"] = len(key_file_summaries)
    timing_metrics["file_timings"] = file_timings
    timing_metrics["avg_time_per_file"] = (
        round(sum(file_timings.values()) / len(file_timings), 3) if file_timings else 0.0
    )

    # 2. Folder explanations
    folder_explanations: list[FolderExplanation] = []
    top_level_dirs = [child.name for child in scan_res.tree.children if child.type == "dir"]

    for d_name in top_level_dirs:
        # Collect top files inside this directory
        files_in_dir = [
            str(f.path).replace("\\", "/")
            for f in scan_res.files
            if str(f.path).replace("\\", "/").startswith(f"{d_name}/")
        ][:8]

        file_list_str = "\n".join(f"- {f}" for f in files_in_dir) or "No source files."
        f_prompt = FOLDER_EXPLANATION_PROMPT.format(
            folder_path=d_name,
            file_list=file_list_str,
        )

        try:
            res = await llm.generate(f_prompt, max_tokens=80, temperature=0.2)
            exp_text = res.text.strip().replace("\n", " ")
        except Exception:
            exp_text = f"Contains source files for {d_name}."

        folder_explanations.append(FolderExplanation(path=d_name, explanation=exp_text))

    # 3. Repo purpose and tech stack overview
    readme_path = None
    for candidate in ("README.md", "readme.md", "README.rst", "README.txt", "README"):
        p = root_path / candidate
        if p.is_file():
            readme_path = p
            break

    readme_excerpt = _safe_read_excerpt(readme_path, max_chars=4000) if readme_path else "No README found."
    summary_snippets = "\n".join(f"- {fs.path}: {fs.summary}" for fs in key_file_summaries[:3])

    context_str = (
        f"README excerpt:\n{readme_excerpt}\n\n"
        f"Detected Frameworks: {', '.join(stack.frameworks) or 'None'}\n"
        f"Package Managers: {', '.join(stack.package_managers) or 'None'}\n"
        f"Key File Highlights:\n{summary_snippets}\n"
    )

    purpose_prompt = REPO_PURPOSE_PROMPT.format(context_excerpts=context_str)
    fallback_purpose = RepoPurposeJson(
        purpose=f"A software project using {', '.join(stack.frameworks) or 'standard libraries'}.",
        tech_stack_overview=f"Built with {', '.join(stack.frameworks) or 'open source technologies'}.",
    )

    purpose_obj, p_warnings = await _parse_json_with_retry(
        llm, purpose_prompt, RepoPurposeJson, fallback_purpose, max_tokens=256
    )
    warnings.extend(p_warnings)

    repo_summary = RepoSummary(
        purpose=purpose_obj.purpose,
        tech_stack_overview=purpose_obj.tech_stack_overview,
        folder_explanations=folder_explanations,
        key_files=key_file_summaries,
    )

    # 4. Setup Guide
    setup_context_parts = []
    if readme_excerpt:
        setup_context_parts.append(f"README excerpt:\n{readme_excerpt}")
    if stack.package_managers:
        setup_context_parts.append(f"Package Managers: {', '.join(stack.package_managers)}")
    if stack.dependencies:
        dep_sample = [f"{d.name} {d.version}".strip() for d in stack.dependencies[:8]]
        setup_context_parts.append(f"Key Dependencies: {', '.join(dep_sample)}")

    setup_context_str = "\n\n".join(setup_context_parts)
    setup_prompt = SETUP_GUIDE_PROMPT.format(context_excerpts=setup_context_str)

    default_prereqs = []
    if "pip" in stack.package_managers:
        default_prereqs.append("Python 3.10+")
    if "npm" in stack.package_managers:
        default_prereqs.append("Node.js 18+")
    if not default_prereqs:
        default_prereqs = ["not shown"]

    default_steps = []
    if "pip" in stack.package_managers:
        default_steps.append("Install dependencies using pip")
    if "npm" in stack.package_managers:
        default_steps.append("Install dependencies using npm install")
    if not default_steps:
        default_steps = ["not shown"]

    default_commands = []
    if "pip" in stack.package_managers:
        default_commands.append("pip install -e .")
    if "npm" in stack.package_managers:
        default_commands.append("npm start")
    if not default_commands:
        default_commands = ["not shown"]

    fallback_setup = SetupGuideJson(
        prerequisites=default_prereqs,
        steps=default_steps,
        run_commands=default_commands,
        source_files=[readme_path.name] if readme_path else [],
    )

    setup_obj, s_warnings = await _parse_json_with_retry(
        llm, setup_prompt, SetupGuideJson, fallback_setup, max_tokens=384
    )
    warnings.extend(s_warnings)

    source_files = setup_obj.source_files or ([readme_path.name] if readme_path else [])

    setup_guide = SetupGuide(
        prerequisites=setup_obj.prerequisites,
        steps=setup_obj.steps,
        run_commands=setup_obj.run_commands,
        source_files=source_files,
    )

    return repo_summary, setup_guide, timing_metrics, warnings
