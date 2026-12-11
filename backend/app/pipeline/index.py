"""Code chunking and vector indexing for semantic code search.

Extracts symbol-level chunks for functions, classes, and methods, as well as
file-level chunks for files without symbols, with a token cap per chunk.
Embeddings are computed via nomic-embed-text (or configured embedding model)
and stored in a high-performance SQLite vector index.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

from app.llm.base import LLMClient
from app.pipeline.parse import ParseResult
from app.pipeline.scan import ScanResult

# Maximum characters per chunk (~400-500 tokens)
MAX_CHUNK_CHARS = 1800


@dataclass
class CodeChunk:
    """A semantic chunk of code or documentation."""
    id: str
    file_path: str
    start_line: int
    end_line: int
    symbol_name: str
    content: str
    embedding: list[float] | None = None


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Calculate cosine similarity between two float vectors."""
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        dot += a * b
        norm_a += a * a
        norm_b += b * b
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


INDEX_DIR = Path(__file__).resolve().parent.parent.parent / "indexes"


def index_path(analysis_id: str) -> Path:
    """Return the on-disk location of an analysis's vector index."""
    return INDEX_DIR / f"{analysis_id}.db"


def load_index(analysis_id: str) -> VectorIndex | None:
    """Open a previously saved index from disk, or return None if absent or empty."""
    path = index_path(analysis_id)
    if not path.is_file():
        return None
    index = VectorIndex(db_path=path)
    if index.count() == 0:
        index.close()
        return None
    return index


class VectorIndex:
    """SQLite-backed vector storage with cosine similarity search."""

    def __init__(self, db_path: Path | str = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._create_schema()

    def _create_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    file_path TEXT NOT NULL,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    symbol_name TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding TEXT
                )
                """
            )
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file_path)")

    def add_chunks(self, chunks: Sequence[CodeChunk]) -> None:
        """Batch insert chunks with embeddings."""
        records = [
            (
                c.id,
                c.file_path,
                c.start_line,
                c.end_line,
                c.symbol_name,
                c.content,
                json.dumps(c.embedding) if c.embedding else None,
            )
            for c in chunks
        ]
        with self._conn:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO chunks (id, file_path, start_line, end_line, symbol_name, content, embedding)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                records,
            )

    def search_vector(
        self,
        query_embedding: list[float],
        top_k: int = 6,
    ) -> list[tuple[CodeChunk, float]]:
        """Find the top-K chunks by cosine similarity."""
        cursor = self._conn.cursor()
        cursor.execute("SELECT id, file_path, start_line, end_line, symbol_name, content, embedding FROM chunks WHERE embedding IS NOT NULL")
        rows = cursor.fetchall()

        scored: list[tuple[CodeChunk, float]] = []
        for r_id, fpath, start_l, end_l, sym, content, emb_json in rows:
            emb = json.loads(emb_json)
            score = _cosine_similarity(query_embedding, emb)
            chunk = CodeChunk(
                id=r_id,
                file_path=fpath,
                start_line=start_l,
                end_line=end_l,
                symbol_name=sym,
                content=content,
                embedding=emb,
            )
            scored.append((chunk, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    def search_keyword(
        self,
        query: str,
        top_k: int = 6,
    ) -> list[CodeChunk]:
        """Simple keyword search matching content, symbol_name, or file_path."""
        query_clean = query.strip().lower()
        if not query_clean:
            return []

        cursor = self._conn.cursor()
        cursor.execute("SELECT id, file_path, start_line, end_line, symbol_name, content FROM chunks")
        rows = cursor.fetchall()

        matched: list[tuple[CodeChunk, int]] = []
        words = [w for w in query_clean.split() if len(w) > 2]
        if not words:
            words = [query_clean]

        for r_id, fpath, start_l, end_l, sym, content in rows:
            score = 0
            content_lower = content.lower()
            sym_lower = sym.lower()
            fpath_lower = fpath.lower()

            for w in words:
                if w in sym_lower:
                    score += 5  # Exact symbol match bonus
                if w in fpath_lower:
                    score += 3  # File path match bonus
                if w in content_lower:
                    score += 1

            if score > 0:
                chunk = CodeChunk(
                    id=r_id,
                    file_path=fpath,
                    start_line=start_l,
                    end_line=end_l,
                    symbol_name=sym,
                    content=content,
                )
                matched.append((chunk, score))

        matched.sort(key=lambda x: x[1], reverse=True)
        return [item[0] for item in matched[:top_k]]

    def count(self) -> int:
        cursor = self._conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM chunks")
        return cursor.fetchone()[0]

    def close(self) -> None:
        self._conn.close()


def extract_chunks_from_repo(
    root_path: Path,
    scan_res: ScanResult,
    parse_res: ParseResult,
) -> list[CodeChunk]:
    """Slice repository into symbol-level and file-level code chunks."""
    root_path = root_path.resolve()
    chunks: list[CodeChunk] = []

    # Map of rel_path -> list of symbols
    symbols_by_file: dict[str, list] = {}
    for pf in parse_res.files:
        symbols_by_file[pf.path] = pf.symbols

    for scanned_file in scan_res.files:
        rel_str = str(scanned_file.path).replace("\\", "/")
        full_path = root_path / scanned_file.path

        try:
            content = full_path.read_text(encoding="utf-8", errors="replace")
            lines = content.splitlines()
        except Exception:
            continue

        if not lines:
            continue

        file_symbols = symbols_by_file.get(rel_str, [])

        if file_symbols:
            # Symbol-level chunks
            for sym in file_symbols:
                s_line = max(1, sym.start_line)
                e_line = min(len(lines), sym.end_line)
                chunk_lines = lines[s_line - 1 : e_line]
                chunk_text = "\n".join(chunk_lines)

                # Cap content if symbol is enormous
                if len(chunk_text) > MAX_CHUNK_CHARS:
                    chunk_text = chunk_text[:MAX_CHUNK_CHARS] + "\n... [truncated]"

                chunk_id = f"{rel_str}:{s_line}-{e_line}:{sym.name}"
                chunks.append(
                    CodeChunk(
                        id=chunk_id,
                        file_path=rel_str,
                        start_line=s_line,
                        end_line=e_line,
                        symbol_name=sym.name,
                        content=chunk_text,
                    )
                )
        else:
            # File-level chunks with sliding window of ~60 lines
            step = 50
            window = 60
            for start_idx in range(0, len(lines), step):
                end_idx = min(len(lines), start_idx + window)
                chunk_lines = lines[start_idx:end_idx]
                chunk_text = "\n".join(chunk_lines)

                if len(chunk_text) > MAX_CHUNK_CHARS:
                    chunk_text = chunk_text[:MAX_CHUNK_CHARS] + "\n... [truncated]"

                s_line = start_idx + 1
                e_line = end_idx
                chunk_id = f"{rel_str}:{s_line}-{e_line}"
                chunks.append(
                    CodeChunk(
                        id=chunk_id,
                        file_path=rel_str,
                        start_line=s_line,
                        end_line=e_line,
                        symbol_name=Path(rel_str).name,
                        content=chunk_text,
                    )
                )
                if end_idx >= len(lines):
                    break

    return chunks


async def build_vector_index(
    chunks: list[CodeChunk],
    llm: LLMClient,
    db_path: Path | str = ":memory:",
    batch_size: int = 25,
) -> VectorIndex:
    """Compute embeddings for all chunks in batches and store in SQLite index."""
    index = VectorIndex(db_path=db_path)

    # Process in batches
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i : i + batch_size]
        texts = [f"File: {c.file_path}\nSymbol: {c.symbol_name}\n\n{c.content}" for c in batch]
        try:
            embeddings = await llm.embed(texts)
            for chunk, emb in zip(batch, embeddings):
                chunk.embedding = emb
        except Exception:
            # If embedding fails (e.g. model offline), continue without embeddings
            pass

    index.add_chunks(chunks)
    return index
