"""FastAPI application providing the REST API, SSE event streams, and chat endpoints."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from app.chat.answer import answer_question_stream
from app.config import get_settings
from app.db import get_analysis_by_id, get_job, init_db
from app.llm import create_llm_client
from app.pipeline.clone import validate_github_url
from app.pipeline.index import load_index
from app.queue import INDEX_REGISTRY, broadcaster, runner
from app.schemas import AnalysisResult


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: initialize database tables and background worker
    init_db()
    runner.start()
    yield
    # Shutdown: stop runner
    await runner.stop()


app = FastAPI(
    title="GitHub Repository Analyzer API",
    description="Deterministic and LLM-assisted repository analysis with real-time SSE progress and chat.",
    version="0.1.0",
    lifespan=lifespan,
)

# Enable CORS for React frontend (Vite dev server)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self' http: https: data: blob: 'unsafe-inline' 'unsafe-eval'; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' https: blob: chrome-extension:; "
        "style-src 'self' 'unsafe-inline' https: fonts.googleapis.com; "
        "font-src 'self' https: fonts.gstatic.com data:; "
        "img-src 'self' data: https: blob:; "
        "connect-src 'self' http: https: ws: wss:;"
    )
    return response


# ── Request / Response Schemas ───────────────────────────────────────────────


class AnalyzeRequest(BaseModel):
    url: str = Field(..., description="Public GitHub repository URL (e.g. https://github.com/pallets/click)")


class AnalyzeResponse(BaseModel):
    job_id: str
    status: str
    message: str = ""
    cached: bool = False
    analysis_id: str | None = None


class ChatRequest(BaseModel):
    analysis_id: str
    question: str


# ── API Routes ───────────────────────────────────────────────────────────────


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze_repository_endpoint(payload: AnalyzeRequest):
    """Validate repository URL, check cache, or enqueue a new background analysis job."""
    try:
        normalized_url, owner, repo_name = validate_github_url(payload.url)
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))

    job_id = await runner.enqueue(normalized_url)
    return AnalyzeResponse(
        job_id=job_id,
        status="queued",
        message="Analysis job enqueued successfully.",
    )


@app.get("/api/jobs/{job_id}")
async def get_job_status_endpoint(job_id: str):
    """Retrieve status, stage, and progress of a background analysis job."""
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


@app.get("/api/jobs/{job_id}/events")
async def job_events_stream_endpoint(job_id: str, request: Request):
    """Server-Sent Events (SSE) streaming live progress for the given job."""
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    async def event_generator():
        async for event in broadcaster.subscribe(job_id):
            if await request.is_disconnected():
                break
            yield {
                "event": "message",
                "data": json.dumps(event),
            }

    return EventSourceResponse(event_generator())


@app.get("/api/analyses/{analysis_id}", response_model=AnalysisResult)
async def get_analysis_endpoint(analysis_id: str):
    """Retrieve the full completed analysis JSON for a repository."""
    result = get_analysis_by_id(analysis_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Analysis '{analysis_id}' not found.")
    return result


@app.post("/api/chat")
async def chat_endpoint(payload: ChatRequest):
    """Ask a question about an analyzed repository and receive a streamed answer with citations."""
    analysis = get_analysis_by_id(payload.analysis_id)
    if not analysis:
        raise HTTPException(status_code=404, detail=f"Analysis '{payload.analysis_id}' not found.")

    index = INDEX_REGISTRY.get(payload.analysis_id)
    if not index:
        index = load_index(payload.analysis_id)
        if not index:
            raise HTTPException(
                status_code=409,
                detail="The chat index for this analysis is missing. Run the analysis again to rebuild it.",
            )
        INDEX_REGISTRY[payload.analysis_id] = index

    settings = get_settings()
    llm = create_llm_client(settings)

    async def stream_tokens() -> AsyncIterator[str]:
        try:
            async for token in answer_question_stream(payload.question, index, llm):
                yield token
        finally:
            await llm.close()

    return EventSourceResponse(
        (
            {"data": token}
            async for token in stream_tokens()
        )
    )


# Serve frontend static build if present
FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
FRONTEND_PUBLIC = Path(__file__).resolve().parent.parent.parent / "frontend" / "public"


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    for base in (FRONTEND_DIST, FRONTEND_PUBLIC):
        svg_fav = base / "favicon.svg"
        if svg_fav.exists():
            return FileResponse(svg_fav, media_type="image/svg+xml")
        ico_fav = base / "favicon.ico"
        if ico_fav.exists():
            return FileResponse(ico_fav, media_type="image/x-icon")
    return Response(status_code=204)


@app.get("/.well-known/appspecific/com.chrome.devtools.json", include_in_schema=False)
async def chrome_devtools_appspecific():
    return Response(content="{}", media_type="application/json")


if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")

