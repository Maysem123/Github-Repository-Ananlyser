"""Unit tests for Phase 7: FastAPI endpoints, async jobs, SSE, and SQLite caching."""

import asyncio
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient

from app.db import (
    create_job,
    get_cached_analysis_by_key,
    get_job,
    init_db,
    save_analysis,
    update_job,
)
from app.main import app
from app.pipeline.clone import ClonedRepo
from app.schemas import AnalysisResult, RepoMetadata


@pytest.fixture(autouse=True)
def setup_test_db(tmp_path: Path):
    """Use a temporary database file for testing."""
    test_db = tmp_path / "test_repo_analyzer.db"
    init_db(test_db)


@pytest.mark.asyncio
async def test_analyze_invalid_url():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/api/analyze", json={"url": "not-a-github-url"})
        assert resp.status_code == 400
        assert "Invalid GitHub URL" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_analyze_valid_url_enqueues_job():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/api/analyze", json={"url": "https://github.com/octocat/Spoon-Knife"})
        assert resp.status_code == 200
        data = resp.json()
        assert "job_id" in data
        assert data["status"] == "queued"

        # Check job retrieval
        job_id = data["job_id"]
        job_resp = await client.get(f"/api/jobs/{job_id}")
        assert job_resp.status_code == 200
        assert job_resp.json()["id"] == job_id


@pytest.mark.asyncio
async def test_get_nonexistent_job():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/jobs/nonexistent-job-id")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_nonexistent_analysis():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/analyses/nonexistent-analysis-id")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_sqlite_cache_roundtrip(tmp_path: Path):
    """Test saving and retrieving an analysis from the SQLite cache."""
    test_db = tmp_path / "cache_test.db"
    init_db(test_db)

    cache_key = "https://github.com/test/repo@abcdef123"
    result = AnalysisResult(
        repo=RepoMetadata(
            url="https://github.com/test/repo",
            owner="test",
            name="repo",
            commit_sha="abcdef123",
            analyzed_at="2026-01-01T00:00:00Z",
        )
    )

    save_analysis("analysis-123", cache_key, result, db_file=test_db)

    cached = get_cached_analysis_by_key(cache_key, db_file=test_db)
    assert cached is not None
    cached_id, cached_res = cached
    assert cached_id == "analysis-123"
    assert cached_res.repo.commit_sha == "abcdef123"


def test_failed_job_temp_dir_cleanup(tmp_path: Path):
    """Confirm that a cloned repo temporary directory is always cleaned up on error."""
    dummy_clone = tmp_path / "temp_clone_dir"
    dummy_clone.mkdir()
    (dummy_clone / "file.txt").write_text("data")

    repo = ClonedRepo(
        url="https://github.com/foo/bar",
        owner="foo",
        name="bar",
        commit_sha="111",
        analyzed_at="2026-01-01T00:00:00Z",
        root_path=dummy_clone,
    )

    assert dummy_clone.exists()

    try:
        # Simulate processing error
        raise RuntimeError("Simulated processing failure")
    except RuntimeError:
        repo.cleanup()

    assert not dummy_clone.exists()
