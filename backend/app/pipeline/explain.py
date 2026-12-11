"""LLM explanations and suggested fixes for static analysis issues.

Adheres strictly to the guidelines:
- Issues are labeled "Potential issues", never "bugs".
- Only explains up to max_issues_to_explain using LLM to respect laptop CPU speed.
- Generates explanations and suggested fixes in batches with progress callback.
- Safe Pydantic validation with 1 retry and fallback.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field

from app.llm.base import LLMClient
from app.prompts import ISSUE_EXPLANATION_PROMPT
from app.schemas import IssueItem

logger = logging.getLogger(__name__)


class IssueExplanationJson(BaseModel):
    explanation: str = Field(default="Context not shown in excerpt")
    suggested_fix: str = Field(default="Review the highlighted code according to recommended guidelines.")


def _extract_code_context(full_path: Path, target_line: int, window: int = 10) -> str:
    """Extract ~20 lines around target_line with 1-based line numbers."""
    try:
        if not full_path.is_file():
            return "File not found"
        lines = full_path.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, target_line - window)
        end = min(len(lines), target_line + window)

        numbered = [f"{i:4d} | {lines[i - 1]}" for i in range(start, end + 1)]
        return "\n".join(numbered)
    except Exception:
        return "Unable to read code context"


async def explain_issues(
    root_path: Path,
    llm: LLMClient,
    issues: list[IssueItem],
    max_issues_to_explain: int = 10,
    progress_callback: Callable[[str, float], None] | None = None,
) -> tuple[list[IssueItem], list[str]]:
    """Enrich issues with explanations and suggested fixes using the LLM.

    The first `max_issues_to_explain` get detailed LLM explanations with code context.
    Remaining issues receive concise deterministic explanations to preserve CPU time.
    """
    root_path = root_path.resolve()
    updated_issues: list[IssueItem] = []
    warnings: list[str] = []

    total_to_process = min(len(issues), max_issues_to_explain)

    for idx, issue in enumerate(issues):
        if idx >= max_issues_to_explain:
            # Deterministic concise fallback for remaining issues
            issue_copy = issue.model_copy(update={
                "explanation": f"Potential issue detected by {issue.tool}: {issue.message}",
                "suggested_fix": f"Address finding according to {issue.tool} rule {issue.rule_id}.",
            })
            updated_issues.append(issue_copy)
            continue

        if progress_callback:
            progress_callback("explain", (idx / max(1, total_to_process)))

        full_file_path = (root_path / issue.file).resolve()
        # Security check: verify path is inside root_path
        try:
            full_file_path.relative_to(root_path)
        except ValueError:
            warnings.append(f"Security: rejected traversal file in issue: {issue.file}")
            updated_issues.append(issue)
            continue

        code_context = _extract_code_context(full_file_path, issue.line, window=10)

        prompt = ISSUE_EXPLANATION_PROMPT.format(
            tool=issue.tool,
            rule_id=issue.rule_id,
            message=issue.message,
            file=issue.file,
            line=issue.line,
            code_context=code_context,
        )

        fallback = IssueExplanationJson(
            explanation=f"Potential issue flagged by {issue.tool} ({issue.rule_id}): {issue.message}",
            suggested_fix=f"Refactor line {issue.line} in {issue.file} following standard best practices.",
        )

        explanation_str = fallback.explanation
        fix_str = fallback.suggested_fix

        # Attempt 1
        try:
            res = await llm.generate(prompt, json_mode=True, max_tokens=256, temperature=0.2)
            parsed = json.loads(res.text.strip())
            obj = IssueExplanationJson.model_validate(parsed)
            explanation_str = obj.explanation
            fix_str = obj.suggested_fix
        except Exception:
            # Attempt 2 retry
            try:
                res2 = await llm.generate(
                    prompt + "\nReturn ONLY valid JSON with keys 'explanation' and 'suggested_fix'.",
                    json_mode=True,
                    max_tokens=256,
                    temperature=0.2,
                )
                parsed2 = json.loads(res2.text.strip())
                obj2 = IssueExplanationJson.model_validate(parsed2)
                explanation_str = obj2.explanation
                fix_str = obj2.suggested_fix
            except Exception:
                warnings.append(f"LLM explanation fallback used for {issue.id}")

        issue_copy = issue.model_copy(update={
            "explanation": explanation_str,
            "suggested_fix": fix_str,
        })
        updated_issues.append(issue_copy)

    return updated_issues, warnings
