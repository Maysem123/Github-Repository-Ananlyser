"""Unit tests for Phase 1: Clone, scan, languages, and tree."""

from pathlib import Path
import pytest

from app.pipeline.clone import validate_github_url, ClonedRepo
from app.pipeline.scan import (
    detect_language,
    count_loc,
    should_skip_directory,
    should_skip_file,
    build_tree,
    scan_repository,
    IGNORE_DIRS,
    IGNORE_EXTENSIONS,
)
from app.schemas import TreeNode


# ── URL Validation Tests ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url, expected_url, expected_owner, expected_repo",
    [
        ("https://github.com/torvalds/linux", "https://github.com/torvalds/linux", "torvalds", "linux"),
        ("https://github.com/pallets/flask.git", "https://github.com/pallets/flask", "pallets", "flask"),
        ("https://github.com/fastapi/fastapi/", "https://github.com/fastapi/fastapi", "fastapi", "fastapi"),
        ("https://github.com/vuejs/core.git/", "https://github.com/vuejs/core", "vuejs", "core"),
        ("https://github.com/some-org/my.repo_name", "https://github.com/some-org/my.repo_name", "some-org", "my.repo_name"),
    ],
)
def test_valid_github_urls(url, expected_url, expected_owner, expected_repo):
    norm_url, owner, repo = validate_github_url(url)
    assert norm_url == expected_url
    assert owner == expected_owner
    assert repo == expected_repo


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "http://github.com/owner/repo",  # not https
        "https://gitlab.com/owner/repo",  # not github
        "https://github.com/owner",  # missing repo
        "https://github.com/owner/repo/extra/path",  # extra path
        "https://github.com/../evil/repo",  # path traversal
        "https://github.com/owner/repo; rm -rf /",  # command injection attempt
        "https://github.com/owner/repo`whoami`",  # command substitution attempt
        "ftp://github.com/owner/repo",
        "file:///etc/passwd",
        12345,
    ],
)
def test_invalid_github_urls(bad_url):
    with pytest.raises(ValueError):
        validate_github_url(bad_url)


# ── Language Detection Tests ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "path_str, expected_language",
    [
        ("app/main.py", "Python"),
        ("src/index.js", "JavaScript"),
        ("src/app.ts", "TypeScript"),
        ("components/Header.jsx", "JavaScript (JSX)"),
        ("components/Button.tsx", "TypeScript (TSX)"),
        ("index.html", "HTML"),
        ("styles.css", "CSS"),
        ("config.json", "JSON"),
        ("deploy.yaml", "YAML"),
        ("README.md", "Markdown"),
        ("Cargo.toml", "TOML"),
        ("Dockerfile", "Dockerfile"),
        ("dockerfile", "Dockerfile"),
        ("Makefile", "Makefile"),
        ("unknown_file.xyz123", "Other"),
    ],
)
def test_detect_language(path_str, expected_language):
    assert detect_language(Path(path_str)) == expected_language


# ── Ignore Rules Tests ───────────────────────────────────────────────────────


def test_should_skip_directory():
    assert should_skip_directory(".git") is True
    assert should_skip_directory("node_modules") is True
    assert should_skip_directory("__pycache__") is True
    assert should_skip_directory(".venv") is True
    assert should_skip_directory("dist") is True
    assert should_skip_directory("src") is False
    assert should_skip_directory("app") is False


def test_should_skip_file(tmp_path: Path):
    # Binary file extension
    bin_file = tmp_path / "app.exe"
    bin_file.write_bytes(b"\x00\x01\x02")
    assert should_skip_file(bin_file, max_file_size_bytes=1024 * 1024) is True

    # Image file
    img_file = tmp_path / "logo.png"
    img_file.write_bytes(b"image")
    assert should_skip_file(img_file, max_file_size_bytes=1024 * 1024) is True

    # Empty file
    empty_file = tmp_path / "empty.py"
    empty_file.write_text("")
    assert should_skip_file(empty_file, max_file_size_bytes=1024 * 1024) is True

    # Normal python file
    valid_py = tmp_path / "script.py"
    valid_py.write_text("print('hello')")
    assert should_skip_file(valid_py, max_file_size_bytes=1024 * 1024) is False

    # Oversized file
    big_file = tmp_path / "big.py"
    big_file.write_bytes(b"a" * 200)
    assert should_skip_file(big_file, max_file_size_bytes=100) is True


# ── LOC Counting Tests ───────────────────────────────────────────────────────


def test_count_loc(tmp_path: Path):
    code_file = tmp_path / "test.py"
    code_file.write_text(
        "import os\n"
        "\n"
        "def foo():\n"
        "    pass\n"
        "\n"
    )
    assert count_loc(code_file) == 3


# ── Tree Generation Tests ────────────────────────────────────────────────────


def test_build_tree(tmp_path: Path):
    paths = {
        "README.md",
        "app/main.py",
        "app/utils/helpers.py",
    }
    tree = build_tree(tmp_path, paths)
    assert tree.type == "dir"
    child_names = {c.name for c in tree.children}
    assert "README.md" in child_names
    assert "app" in child_names

    app_dir = next(c for c in tree.children if c.name == "app")
    assert app_dir.type == "dir"
    app_children = {c.name for c in app_dir.children}
    assert "main.py" in app_children
    assert "utils" in app_children


# ── Repository Scan & Caps Tests ─────────────────────────────────────────────


def test_scan_repository_fixture(tmp_path: Path):
    # Setup test mini repo
    (tmp_path / "app").mkdir()
    (tmp_path / "node_modules").mkdir()  # should be skipped
    (tmp_path / ".git").mkdir()  # should be skipped

    (tmp_path / "README.md").write_text("# Test Repo\nHello world")
    (tmp_path / "app" / "main.py").write_text("import sys\nprint('running')")
    (tmp_path / "app" / "style.css").write_text("body { margin: 0; }")
    (tmp_path / "node_modules" / "bad.js").write_text("console.log('skip me')")

    result = scan_repository(tmp_path, max_files=10)

    # Node modules should be excluded
    scanned_rel_paths = [str(f.path).replace("\\", "/") for f in result.files]
    assert "README.md" in scanned_rel_paths
    assert "app/main.py" in scanned_rel_paths
    assert "app/style.css" in scanned_rel_paths
    assert not any("node_modules" in p for p in scanned_rel_paths)

    # Check language stats
    lang_names = [l.name for l in result.languages]
    assert "Python" in lang_names
    assert "Markdown" in lang_names
    assert "CSS" in lang_names


def test_scan_repository_file_cap(tmp_path: Path):
    # Create 15 files with max_files=5
    for i in range(15):
        (tmp_path / f"file_{i}.py").write_text(f"x = {i}")

    result = scan_repository(tmp_path, max_files=5)
    assert len(result.files) == 5
    assert result.total_files_found == 15
    assert len(result.warnings) > 0
    assert "exceeding cap" in result.warnings[0]


def test_cloned_repo_cleanup(tmp_path: Path):
    dummy_repo_dir = tmp_path / "fake_clone"
    dummy_repo_dir.mkdir()
    (dummy_repo_dir / "file.txt").write_text("data")

    repo = ClonedRepo(
        url="https://github.com/foo/bar",
        owner="foo",
        name="bar",
        commit_sha="123456",
        analyzed_at="2026-01-01T00:00:00Z",
        root_path=dummy_repo_dir,
    )

    assert dummy_repo_dir.exists()
    repo.cleanup()
    assert not dummy_repo_dir.exists()

