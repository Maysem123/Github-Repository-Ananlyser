"""Unit tests for Phase 5: LLM summarization, setup guide, and issue explanation."""

import json
from pathlib import Path
from typing import Any
import pytest

from app.llm.base import GenerateResult, LLMClient
from app.pipeline.explain import explain_issues, _extract_code_context
from app.pipeline.summarize import (
    RepoPurposeJson,
    SetupGuideJson,
    _parse_json_with_retry,
    _safe_read_excerpt,
    select_key_files,
    summarize_repository,
)
from app.pipeline.scan import ScanResult, ScannedFile
from app.schemas import (
    ImportGraph,
    GraphNode,
    IssueItem,
    LanguageStat,
    StackInfo,
    TreeNode,
)


class MockLLM(LLMClient):
    """Deterministic mock LLM for fast unit testing."""

    def __init__(self, json_responses: dict[str, str] | None = None) -> None:
        self.json_responses = json_responses or {}
        self.call_count = 0

    async def generate(
        self,
        prompt: str,
        *,
        system: str = "",
        max_tokens: int = 1024,
        temperature: float = 0.3,
        json_mode: bool = False,
    ) -> GenerateResult:
        self.call_count += 1
        if json_mode:
            if "purpose" in prompt.lower():
                return GenerateResult(
                    text=json.dumps({
                        "purpose": "A utility library for CLI building.",
                        "tech_stack_overview": "Python standard library and click.",
                    })
                )
            if "prerequisites" in prompt.lower():
                return GenerateResult(
                    text=json.dumps({
                        "prerequisites": ["Python 3.11+"],
                        "steps": ["pip install -r requirements.txt"],
                        "run_commands": ["python main.py"],
                        "source_files": ["README.md"],
                    })
                )
            if "potential issue" in prompt.lower() or "suggested_fix" in prompt.lower():
                return GenerateResult(
                    text=json.dumps({
                        "explanation": "Evaluating untrusted input can execute arbitrary code.",
                        "suggested_fix": "Use ast.literal_eval or parse explicitly.",
                    })
                )
            return GenerateResult(text='{"result": "ok"}')

        # Normal text generation
        if "folder" in prompt.lower():
            return GenerateResult(text="Contains core utility logic.")
        return GenerateResult(text="This file defines the primary entry point and configuration.")

    async def generate_stream(self, prompt: str, **kwargs):
        yield "mock response"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]

    async def close(self) -> None:
        pass


def test_safe_read_excerpt(tmp_path: Path):
    f = tmp_path / "sample.txt"
    f.write_text("a" * 1000)
    excerpt = _safe_read_excerpt(f, max_chars=100)
    assert len(excerpt) > 100
    assert "... [content truncated" in excerpt

    # Nonexistent file returns empty string
    assert _safe_read_excerpt(tmp_path / "missing.txt") == ""


def test_select_key_files(tmp_path: Path):
    scan_res = ScanResult(
        files=[
            ScannedFile(path=Path("main.py"), full_path=tmp_path / "main.py", language="Python", loc=50, size_bytes=500),
            ScannedFile(path=Path("app/core.py"), full_path=tmp_path / "app/core.py", language="Python", loc=100, size_bytes=1000),
            ScannedFile(path=Path("app/utils.py"), full_path=tmp_path / "app/utils.py", language="Python", loc=30, size_bytes=300),
            ScannedFile(path=Path("README.md"), full_path=tmp_path / "README.md", language="Markdown", loc=20, size_bytes=200),
        ],
        languages=[LanguageStat(name="Python", files=3, loc=180, percent=100.0)],
        tree=TreeNode(name="root", type="dir", path="", children=[]),
        total_files_found=4,
    )

    graph = ImportGraph(
        nodes=[
            GraphNode(id="app/utils.py", path="app/utils.py", language="Python", in_degree=5),
            GraphNode(id="app/core.py", path="app/core.py", language="Python", in_degree=2),
        ],
        edges=[],
    )

    entry_points = ["main.py"]
    chosen = select_key_files(tmp_path, scan_res, graph, entry_points, max_files=2)

    assert "main.py" in chosen  # Entry point prioritized
    assert "app/utils.py" in chosen  # Highest in-degree prioritized
    assert "README.md" not in chosen  # Markdown excluded from file summaries


@pytest.mark.asyncio
async def test_parse_json_with_retry_success():
    llm = MockLLM()
    res, warnings = await _parse_json_with_retry(
        llm,
        "purpose prompt",
        RepoPurposeJson,
        RepoPurposeJson(),
    )
    assert isinstance(res, RepoPurposeJson)
    assert "utility library" in res.purpose
    assert len(warnings) == 0


@pytest.mark.asyncio
async def test_parse_json_with_retry_fallback():
    class BrokenLLM(MockLLM):
        async def generate(self, prompt: str, **kwargs) -> GenerateResult:
            return GenerateResult(text="not valid json at all")

    llm = BrokenLLM()
    fallback = RepoPurposeJson(purpose="fallback purpose", tech_stack_overview="fallback stack")
    res, warnings = await _parse_json_with_retry(
        llm,
        "purpose prompt",
        RepoPurposeJson,
        fallback,
    )
    assert res.purpose == "fallback purpose"
    assert len(warnings) > 0


@pytest.mark.asyncio
async def test_summarize_repository(tmp_path: Path):
    (tmp_path / "README.md").write_text("# My Project\nA tool for scanning code.")
    (tmp_path / "main.py").write_text("import sys\nprint('starting')")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "utils.py").write_text("def helper(): pass")

    scan_res = ScanResult(
        files=[
            ScannedFile(path=Path("main.py"), full_path=tmp_path / "main.py", language="Python", loc=2, size_bytes=30),
            ScannedFile(path=Path("app/utils.py"), full_path=tmp_path / "app/utils.py", language="Python", loc=1, size_bytes=20),
        ],
        languages=[LanguageStat(name="Python", files=2, loc=3, percent=100.0)],
        tree=TreeNode(
            name="root",
            type="dir",
            path="",
            children=[
                TreeNode(name="app", type="dir", path="app", children=[]),
                TreeNode(name="main.py", type="file", path="main.py", children=[]),
            ],
        ),
        total_files_found=2,
    )

    graph = ImportGraph(nodes=[GraphNode(id="main.py", path="main.py", language="Python", in_degree=0)], edges=[])
    stack = StackInfo(frameworks=["FastAPI"], package_managers=["pip"], dependencies=[])

    llm = MockLLM()
    summary, setup_guide, metrics, warnings = await summarize_repository(
        tmp_path,
        llm,
        scan_res,
        graph,
        entry_points=["main.py"],
        stack=stack,
        max_summarized_files=3,
    )

    assert summary.purpose != ""
    assert len(summary.key_files) > 0
    assert len(summary.folder_explanations) > 0
    assert summary.folder_explanations[0].path == "app"

    assert len(setup_guide.steps) > 0
    assert len(setup_guide.prerequisites) > 0
    assert metrics["key_files_count"] > 0


@pytest.mark.asyncio
async def test_explain_issues(tmp_path: Path):
    vuln_file = tmp_path / "vuln.py"
    vuln_file.write_text("x = 1\ny = eval('1+1')\n")

    issues = [
        IssueItem(
            id="ruff-vuln.py:2-S307",
            tool="ruff",
            rule_id="S307",
            severity="high",
            file="vuln.py",
            line=2,
            message="Use of possibly insecure function - consider using safer alternatives",
        )
    ]

    llm = MockLLM()
    updated, warnings = await explain_issues(tmp_path, llm, issues, max_issues_to_explain=5)

    assert len(updated) == 1
    assert "evaluating untrusted input" in updated[0].explanation.lower()
    assert "literal_eval" in updated[0].suggested_fix.lower()
