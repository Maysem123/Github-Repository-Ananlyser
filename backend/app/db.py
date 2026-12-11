"""SQLite storage for analysis jobs, cache, and vector store metadata."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.schemas import AnalysisResult

DB_PATH = Path(__file__).resolve().parent.parent / "repo_analyzer.db"


def get_db_connection(db_file: Path | str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_file), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_file: Path | str = DB_PATH) -> None:
    """Create the SQLite database schema if not exists."""
    with get_db_connection(db_file) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                status TEXT NOT NULL,
                stage TEXT NOT NULL,
                progress REAL NOT NULL,
                message TEXT NOT NULL,
                error TEXT,
                analysis_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                cache_key TEXT UNIQUE NOT NULL,
                url TEXT NOT NULL,
                owner TEXT NOT NULL,
                name TEXT NOT NULL,
                commit_sha TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_analyses_cache_key ON analyses(cache_key)")


# Initialize default database schema at module load
init_db(DB_PATH)


def create_job(
    job_id: str,
    url: str,
    db_file: Path | str = DB_PATH,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    record = {
        "id": job_id,
        "url": url,
        "status": "queued",
        "stage": "queued",
        "progress": 0.0,
        "message": "Job queued for processing",
        "error": None,
        "analysis_id": None,
        "created_at": now,
        "updated_at": now,
    }
    with get_db_connection(db_file) as conn:
        conn.execute(
            """
            INSERT INTO jobs (id, url, status, stage, progress, message, error, analysis_id, created_at, updated_at)
            VALUES (:id, :url, :status, :stage, :progress, :message, :error, :analysis_id, :created_at, :updated_at)
            """,
            record,
        )
    return record


def update_job(
    job_id: str,
    status: str,
    stage: str,
    progress: float,
    message: str,
    error: str | None = None,
    analysis_id: str | None = None,
    db_file: Path | str = DB_PATH,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_db_connection(db_file) as conn:
        conn.execute(
            """
            UPDATE jobs
            SET status = ?, stage = ?, progress = ?, message = ?, error = ?, analysis_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, stage, progress, message, error, analysis_id, now, job_id),
        )


def get_job(job_id: str, db_file: Path | str = DB_PATH) -> dict[str, Any] | None:
    with get_db_connection(db_file) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None


def get_cached_analysis_by_key(
    cache_key: str,
    db_file: Path | str = DB_PATH,
) -> tuple[str, AnalysisResult] | None:
    """Return (analysis_id, AnalysisResult) if cached, else None."""
    with get_db_connection(db_file) as conn:
        row = conn.execute("SELECT id, data FROM analyses WHERE cache_key = ?", (cache_key,)).fetchone()
        if not row:
            return None
        analysis_id = row["id"]
        data_json = row["data"]
        result = AnalysisResult.model_validate_json(data_json)
        return analysis_id, result


def save_analysis(
    analysis_id: str,
    cache_key: str,
    result: AnalysisResult,
    db_file: Path | str = DB_PATH,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    data_json = result.model_dump_json()
    with get_db_connection(db_file) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO analyses (id, cache_key, url, owner, name, commit_sha, data, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                cache_key,
                result.repo.url,
                result.repo.owner,
                result.repo.name,
                result.repo.commit_sha,
                data_json,
                now,
            ),
        )


def get_analysis_by_id(
    analysis_id: str,
    db_file: Path | str = DB_PATH,
) -> AnalysisResult | None:
    with get_db_connection(db_file) as conn:
        row = conn.execute("SELECT data FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if not row:
            return None
        return AnalysisResult.model_validate_json(row["data"])
