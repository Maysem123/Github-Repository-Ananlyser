"""Single-concurrency background job queue, pipeline orchestrator, and SSE broadcaster."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.db import (
    create_job,
    get_cached_analysis_by_key,
    get_job,
    save_analysis,
    update_job,
)
from app.llm import create_llm_client
from app.pipeline.clone import clone_repository, validate_github_url
from app.pipeline.explain import explain_issues
from app.pipeline.graph import build_import_graph, detect_entry_points, generate_mermaid
from app.pipeline.index import VectorIndex, build_vector_index, extract_chunks_from_repo, index_path, load_index
from app.pipeline.lint import run_static_analysis
from app.pipeline.manifests import parse_manifests
from app.pipeline.parse import parse_repository
from app.pipeline.scan import scan_repository
from app.pipeline.summarize import summarize_repository
from app.schemas import (
    AnalysisResult,
    AnalysisStats,
    ArchitectureInfo,
    RepoMetadata,
)

logger = logging.getLogger(__name__)

# Global registry of active vector indices: analysis_id -> VectorIndex
INDEX_REGISTRY: dict[str, VectorIndex] = {}


class JobEventBroadcaster:
    """Pub/sub broadcaster for SSE events per job."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)
        self._history: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def subscribe(self, job_id: str) -> AsyncIterator[dict[str, Any]]:
        q: asyncio.Queue = asyncio.Queue()
        async with self._lock:
            # Replay historical events
            for event in self._history.get(job_id, []):
                await q.put(event)
            self._subscribers[job_id].append(q)

        try:
            while True:
                event = await q.get()
                yield event
                if event.get("status") in ("completed", "failed"):
                    break
        finally:
            async with self._lock:
                if q in self._subscribers.get(job_id, []):
                    self._subscribers[job_id].remove(q)

    async def broadcast(
        self,
        job_id: str,
        stage: str,
        status: str,
        message: str,
        progress: float,
        analysis_id: str | None = None,
        error: str | None = None,
    ) -> None:
        event = {
            "job_id": job_id,
            "stage": stage,
            "status": status,
            "message": message,
            "progress": round(progress, 2),
            "analysis_id": analysis_id,
            "error": error,
        }
        update_job(job_id, status, stage, progress, message, error, analysis_id)

        async with self._lock:
            self._history[job_id].append(event)
            subs = list(self._subscribers.get(job_id, []))
            for q in subs:
                await q.put(event)


broadcaster = JobEventBroadcaster()


class AnalysisJobRunner:
    """Background queue worker enforcing single concurrency on this CPU laptop."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._worker_task: asyncio.Task | None = None

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        if self._worker_task:
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    async def enqueue(self, url: str) -> str:
        job_id = str(uuid.uuid4())
        create_job(job_id, url)
        await self.queue.put((job_id, url))
        return job_id

    async def _worker_loop(self) -> None:
        while True:
            job_id, url = await self.queue.get()
            try:
                await self._run_pipeline(job_id, url)
            except Exception as exc:
                logger.exception(f"Unhandled error processing job {job_id}: {exc}")
                await broadcaster.broadcast(
                    job_id=job_id,
                    stage="failed",
                    status="failed",
                    message=f"Job failed: {exc}",
                    progress=1.0,
                    error=str(exc),
                )
            finally:
                self.queue.task_done()

    async def _run_pipeline(self, job_id: str, url: str) -> None:
        llm = create_llm_client(self.settings)
        t_start = time.perf_counter()

        try:
            # 1. Validation & Clone
            await broadcaster.broadcast(job_id, "clone", "running", "Validating URL and cloning shallow repository...", 0.05)
            normalized_url, owner, repo_name = validate_github_url(url)
            repo = clone_repository(normalized_url, timeout_seconds=self.settings.clone_timeout_seconds)

            try:
                # Check cache by repo + commit_sha
                cache_key = f"{normalized_url}@{repo.commit_sha}"
                cached = get_cached_analysis_by_key(cache_key)
                if cached:
                    cached_id, cached_res = cached
                    # Also build/register in-memory vector index if not present
                    if cached_id not in INDEX_REGISTRY:
                        loaded = load_index(cached_id)
                        if loaded is None:
                            # Index missing on disk: rebuild it from the fresh clone.
                            await broadcaster.broadcast(job_id, "index", "running", "Rebuilding chat index for cached analysis...", 0.5)
                            scan_res = scan_repository(
                                repo.root_path,
                                max_files=self.settings.max_files,
                                max_file_size_mb=self.settings.max_file_size_mb,
                            )
                            parse_res = parse_repository(repo.root_path, [f.path for f in scan_res.files])
                            chunks = extract_chunks_from_repo(repo.root_path, scan_res, parse_res)
                            index_path(cached_id).unlink(missing_ok=True)
                            loaded = await build_vector_index(chunks, llm, db_path=index_path(cached_id))
                        INDEX_REGISTRY[cached_id] = loaded

                    await broadcaster.broadcast(
                        job_id=job_id,
                        stage="done",
                        status="completed",
                        message="Analysis loaded from cache",
                        progress=1.0,
                        analysis_id=cached_id,
                    )
                    return

                # 2. Scan & Languages & Tree
                await broadcaster.broadcast(job_id, "scan", "running", "Scanning files, calculating languages and LOC...", 0.15)
                scan_res = scan_repository(
                    repo.root_path,
                    max_files=self.settings.max_files,
                    max_file_size_mb=self.settings.max_file_size_mb,
                )

                await broadcaster.broadcast(job_id, "languages", "running", "Computing language distribution and tree...", 0.25)

                # 3. Parse Tree-sitter symbols & imports
                await broadcaster.broadcast(job_id, "parse", "running", "Extracting AST symbols and imports...", 0.35)
                file_paths_rel = [f.path for f in scan_res.files]
                parse_res = parse_repository(repo.root_path, file_paths_rel)

                # 4. Manifests & Dependencies
                await broadcaster.broadcast(job_id, "manifests", "running", "Detecting dependencies and frameworks...", 0.45)
                all_rel_paths = [str(f.path).replace("\\", "/") for f in scan_res.files]
                stack, manifest_entries, manifest_warnings = parse_manifests(repo.root_path, all_rel_paths)

                # 5. Graph & Mermaid
                await broadcaster.broadcast(job_id, "graph", "running", "Building import graph and architecture diagram...", 0.55)
                entry_points = detect_entry_points(all_rel_paths, manifest_entries=manifest_entries)
                graph = build_import_graph(parse_res.files, all_rel_paths, entry_points)
                mermaid = generate_mermaid(graph, entry_points)

                # 6. Static Analysis (linting)
                await broadcaster.broadcast(job_id, "lint", "running", "Running isolated static analysis (ruff, bandit)...", 0.65)
                has_python = any(f.language == "Python" for f in scan_res.files)
                has_js = any(f.language in ("JavaScript", "TypeScript") for f in scan_res.files)
                issues, lint_warnings = run_static_analysis(
                    repo.root_path,
                    has_python=has_python,
                    has_javascript=has_js,
                    timeout_seconds=self.settings.linter_timeout_seconds,
                )

                # 7. LLM Summaries (Selective)
                await broadcaster.broadcast(job_id, "summarize", "running", "Generating repository purpose, folder, and file summaries...", 0.78)
                repo_summary, setup_guide, summary_metrics, summary_warnings = await summarize_repository(
                    repo.root_path,
                    llm,
                    scan_res,
                    graph,
                    entry_points,
                    stack,
                    max_summarized_files=self.settings.max_summarized_files,
                )

                # 8. LLM Issue Explanations
                await broadcaster.broadcast(job_id, "explain", "running", "Generating explanations and suggested fixes for findings...", 0.88)
                explained_issues, explain_warnings = await explain_issues(
                    repo.root_path,
                    llm,
                    issues,
                    max_issues_to_explain=self.settings.max_issues_to_explain,
                )

                # 9. Indexing for Chat Retrieval
                await broadcaster.broadcast(job_id, "index", "running", "Chunking symbols and building vector index...", 0.95)
                analysis_id = str(uuid.uuid4())
                chunks = extract_chunks_from_repo(repo.root_path, scan_res, parse_res)
                vector_index = await build_vector_index(chunks, llm, db_path=index_path(analysis_id))

                # 10. Assemble and Save
                duration = round(time.perf_counter() - t_start, 3)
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
                        duration_seconds=duration,
                    ),
                )

                save_analysis(analysis_id, cache_key, result)
                INDEX_REGISTRY[analysis_id] = vector_index

                # 11. Done
                await broadcaster.broadcast(
                    job_id=job_id,
                    stage="done",
                    status="completed",
                    message="Analysis complete!",
                    progress=1.0,
                    analysis_id=analysis_id,
                )

            finally:
                # Always cleanup the clone tempdir
                repo.cleanup()

        except Exception as exc:
            await broadcaster.broadcast(
                job_id=job_id,
                stage="failed",
                status="failed",
                message=f"Analysis failed: {exc}",
                progress=1.0,
                error=str(exc),
            )
        finally:
            await llm.close()


runner = AnalysisJobRunner()
