"""Retrieval-first question answering with strict citations and tool fallback."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from app.chat.retrieve import hybrid_retrieve
from app.chat.tools import read_file_sandboxed, search_code_sandboxed
from app.llm.base import LLMClient
from app.pipeline.index import CodeChunk, VectorIndex

NOT_FOUND_MESSAGE = "I could not find this in the repository."

CITATION_PATTERN = re.compile(r"[\w./\-]+\.\w+:\d+(?:-\d+)?")

ANSWER_PROMPT = """\
You are an expert code analyst assistant. Answer the user question strictly using the provided context chunks.

Rules:
1. Cite every claim or code detail with the exact format `path:start_line-end_line` (e.g. `src/main.py:10-25`).
2. If the context does not contain enough information to answer the question, state:
   "I could not find this in the repository."
3. Never invent citations, functions, or facts not present in the excerpts.

Context Chunks:
{context_chunks}

Question:
{question}
"""

SECOND_PASS_PROMPT = """\
You are an expert code analyst assistant. In the previous turn, the answer lacked exact file and line citations.
Using the following targeted code search results from the repository, provide a concise answer with exact citations in the format `path:start_line-end_line`.
If the information is still not found, state: "I could not find this in the repository."

Search Results:
{tool_context}

Question:
{question}
"""


def _format_chunks(chunks: list[CodeChunk]) -> str:
    """Format chunks for inclusion in the prompt."""
    if not chunks:
        return "(no relevant chunks found)"
    formatted = []
    for c in chunks:
        header = f"--- File: {c.file_path} (lines {c.start_line}-{c.end_line}) Symbol: {c.symbol_name} ---"
        formatted.append(f"{header}\n{c.content}\n")
    return "\n".join(formatted)


def has_valid_citation(text: str) -> bool:
    """Check if the text contains at least one valid path:line citation."""
    return bool(CITATION_PATTERN.search(text))


async def answer_question(
    question: str,
    index: VectorIndex,
    llm: LLMClient,
    root_path: Path | None = None,
) -> str:
    """Answer question with retrieval-first approach and optional tool second pass."""
    # 1. First Pass: Hybrid Retrieval
    chunks = await hybrid_retrieve(question, index, llm, top_k=6)

    context_str = _format_chunks(chunks)
    prompt = ANSWER_PROMPT.format(context_chunks=context_str, question=question)

    res = await llm.generate(prompt, max_tokens=512, temperature=0.2)
    answer = res.text.strip()

    # If answer says not found or already has valid citations, return it
    if NOT_FOUND_MESSAGE.lower() in answer.lower() or has_valid_citation(answer):
        return answer

    # 2. Second Pass: Targeted code search if root_path is available
    if root_path and root_path.exists():
        tool_results = search_code_sandboxed(question, root_path, max_matches=5)
        if tool_results and not tool_results.startswith("No matches"):
            prompt_2 = SECOND_PASS_PROMPT.format(tool_context=tool_results, question=question)
            res2 = await llm.generate(prompt_2, max_tokens=512, temperature=0.2)
            second_answer = res2.text.strip()
            if has_valid_citation(second_answer) or NOT_FOUND_MESSAGE.lower() in second_answer.lower():
                return second_answer

    return answer


async def answer_question_stream(
    question: str,
    index: VectorIndex,
    llm: LLMClient,
    root_path: Path | None = None,
) -> AsyncIterator[str]:
    """Stream response tokens for interactive chat UI."""
    chunks = await hybrid_retrieve(question, index, llm, top_k=6)
    context_str = _format_chunks(chunks)
    prompt = ANSWER_PROMPT.format(context_chunks=context_str, question=question)

    full_output = []
    async for token in llm.generate_stream(prompt, max_tokens=512, temperature=0.2):
        full_output.append(token)
        yield token
