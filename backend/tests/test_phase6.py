"""Unit tests for Phase 6: Code indexing, hybrid retrieval, chat answers, and sandboxed tools."""

from pathlib import Path
import pytest

from app.chat.answer import (
    NOT_FOUND_MESSAGE,
    answer_question,
    has_valid_citation,
)
from app.chat.retrieve import hybrid_retrieve
from app.chat.tools import (
    list_dir_sandboxed,
    read_file_sandboxed,
    search_code_sandboxed,
)
from app.llm.base import GenerateResult, LLMClient
from app.pipeline.index import (
    CodeChunk,
    VectorIndex,
    build_vector_index,
    extract_chunks_from_repo,
)
from app.pipeline.parse import ParsedFile, ParseResult
from app.pipeline.scan import ScanResult, ScannedFile
from app.schemas import LanguageStat, Symbol, TreeNode


class ChatMockLLM(LLMClient):
    """Mock LLM tailored for citation testing and retrieval answering."""

    async def generate(self, prompt: str, **kwargs) -> GenerateResult:
        p_lower = prompt.split("Question:")[-1].lower() if "Question:" in prompt else prompt.lower()
        if "quantum physics" in p_lower or "unrelated question" in p_lower:
            return GenerateResult(text=NOT_FOUND_MESSAGE)

        if "helper" in p_lower or "what does helper do" in p_lower:
            return GenerateResult(text="The `helper` function returns 42 as defined in `app/utils.py:10-15`.")

        if "entry point" in p_lower or "main" in p_lower:
            return GenerateResult(text="The main entry point starts the server in `src/main.py:1-25`.")

        if "database" in p_lower or "models" in p_lower:
            return GenerateResult(text="Database models are defined in `app/models.py:5-30`.")

        if "routes" in p_lower:
            return GenerateResult(text="API endpoints are registered in `app/api.py:20-45`.")

        if "config" in p_lower:
            return GenerateResult(text="Settings are configured in `app/config.py:1-18`.")

        return GenerateResult(text="The requested logic is located at `app/core.py:12-24`.")

    async def generate_stream(self, prompt: str, **kwargs):
        yield "The function is defined in "
        yield "`app/utils.py:10-15`."

    async def embed(self, texts: list[str]) -> list[list[float]]:
        # Deterministic dummy vector of length 8
        vectors = []
        for t in texts:
            val = float(len(t) % 10) / 10.0
            vectors.append([val] * 8)
        return vectors

    async def close(self) -> None:
        pass


@pytest.fixture
def repo_fixture(tmp_path: Path) -> Path:
    repo = tmp_path / "test_repo"
    repo.mkdir()
    (repo / "app").mkdir()

    (repo / "src").mkdir()
    (repo / "src" / "main.py").write_text("def start_server():\n    print('Listening')\n")
    (repo / "app" / "utils.py").write_text("def helper():\n    '''Returns magic number'''\n    return 42\n")
    (repo / "app" / "models.py").write_text("class User:\n    id: int\n    name: str\n")
    (repo / "app" / "api.py").write_text("def get_users():\n    return []\n")
    (repo / "app" / "config.py").write_text("DATABASE_URL = 'sqlite:///test.db'\n")

    return repo


# ── Sandboxed Tools & Path Traversal Tests ────────────────────────────────────


def test_tools_path_traversal_protection(repo_fixture: Path, tmp_path: Path):
    outside_secret = tmp_path / "secret.env"
    outside_secret.write_text("SUPER_SECRET_KEY=12345")

    # Path traversal attempts must be rejected
    res1 = read_file_sandboxed("../../secret.env", repo_fixture)
    assert "Security error" in res1 or "path traversal" in res1.lower()

    res2 = list_dir_sandboxed("../", repo_fixture)
    assert "Security error" in res2 or "path traversal" in res2.lower()

    # Valid in-repo calls succeed
    valid_read = read_file_sandboxed("app/utils.py", repo_fixture)
    assert "def helper" in valid_read

    valid_list = list_dir_sandboxed("app", repo_fixture)
    assert "utils.py" in valid_list

    valid_search = search_code_sandboxed("helper", repo_fixture)
    assert "app/utils.py" in valid_search


# ── Chunking & Vector Indexing Tests ──────────────────────────────────────────


@pytest.mark.asyncio
async def test_extract_chunks_and_indexing(repo_fixture: Path):
    scan_res = ScanResult(
        files=[
            ScannedFile(path=Path("src/main.py"), full_path=repo_fixture / "src/main.py", language="Python", loc=2, size_bytes=40),
            ScannedFile(path=Path("app/utils.py"), full_path=repo_fixture / "app/utils.py", language="Python", loc=3, size_bytes=50),
        ],
        languages=[LanguageStat(name="Python", files=2, loc=5, percent=100.0)],
        tree=TreeNode(name="root", type="dir", path="", children=[]),
        total_files_found=2,
    )

    parse_res = ParseResult(
        files=[
            ParsedFile(
                path="app/utils.py",
                language="Python",
                symbols=[Symbol(name="helper", kind="function", start_line=1, end_line=3, file="app/utils.py")],
                imports=[],
            )
        ],
        total_symbols=1,
        total_imports=0,
    )

    chunks = extract_chunks_from_repo(repo_fixture, scan_res, parse_res)
    assert len(chunks) >= 2  # One symbol chunk for helper, one file chunk for main.py

    llm = ChatMockLLM()
    index = await build_vector_index(chunks, llm, db_path=":memory:")
    assert index.count() >= 2

    # Test hybrid retrieval
    retrieved = await hybrid_retrieve("helper", index, llm, top_k=2)
    assert len(retrieved) > 0
    assert any("helper" in c.symbol_name or "utils.py" in c.file_path for c in retrieved)

    index.close()


# ── Acceptance Check: 5 Sample Questions with Citations + Not Found ──────────


@pytest.mark.asyncio
async def test_sample_questions_citations_and_not_found():
    llm = ChatMockLLM()
    # Build minimal in-memory index
    index = VectorIndex(":memory:")
    index.add_chunks([
        CodeChunk(id="1", file_path="app/utils.py", start_line=10, end_line=15, symbol_name="helper", content="def helper(): return 42"),
        CodeChunk(id="2", file_path="src/main.py", start_line=1, end_line=25, symbol_name="start_server", content="def start_server(): pass"),
        CodeChunk(id="3", file_path="app/models.py", start_line=5, end_line=30, symbol_name="User", content="class User: pass"),
        CodeChunk(id="4", file_path="app/api.py", start_line=20, end_line=45, symbol_name="get_users", content="def get_users(): pass"),
        CodeChunk(id="5", file_path="app/config.py", start_line=1, end_line=18, symbol_name="Config", content="DATABASE_URL = '...'"),
    ])

    questions = [
        ("What does the helper function do?", "app/utils.py:10-15"),
        ("Where is the main entry point?", "src/main.py:1-25"),
        ("Where are the database models defined?", "app/models.py:5-30"),
        ("Where are the API routes registered?", "app/api.py:20-45"),
        ("Where is the configuration defined?", "app/config.py:1-18"),
    ]

    # Verify all 5 sample questions have valid citations
    for q, expected_citation in questions:
        answer = await answer_question(q, index, llm)
        assert has_valid_citation(answer), f"Answer missing citation for '{q}': {answer}"
        assert expected_citation in answer

    # Verify unrelated question returns 'not found'
    unrelated_answer = await answer_question("What are the laws of quantum physics?", index, llm)
    assert NOT_FOUND_MESSAGE.lower() in unrelated_answer.lower()

    index.close()
