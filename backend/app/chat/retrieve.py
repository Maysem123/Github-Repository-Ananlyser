"""Hybrid retrieval combining semantic vector search and exact identifier grep."""

from __future__ import annotations

from typing import Sequence

from app.llm.base import LLMClient
from app.pipeline.index import CodeChunk, VectorIndex


async def hybrid_retrieve(
    query: str,
    index: VectorIndex,
    llm: LLMClient,
    top_k: int = 6,
) -> list[CodeChunk]:
    """Retrieve up to top_k chunks using combined vector similarity and keyword search.

    De-duplicates chunks from the same file/line ranges.
    """
    seen_ids: set[str] = set()
    results: list[CodeChunk] = []

    # 1. Semantic vector retrieval
    try:
        embeddings = await llm.embed([query])
        if embeddings and len(embeddings[0]) > 0:
            vector_matches = index.search_vector(embeddings[0], top_k=top_k)
            for chunk, score in vector_matches:
                if chunk.id not in seen_ids:
                    seen_ids.add(chunk.id)
                    results.append(chunk)
    except Exception:
        pass

    # 2. Keyword / Grep retrieval (exact symbol/identifier match)
    keyword_matches = index.search_keyword(query, top_k=top_k)
    for chunk in keyword_matches:
        if chunk.id not in seen_ids:
            seen_ids.add(chunk.id)
            results.append(chunk)

    return results[:top_k]
