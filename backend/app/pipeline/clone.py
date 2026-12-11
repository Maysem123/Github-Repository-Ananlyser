"""Safe cloning and URL validation for untrusted public GitHub repositories."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# Match standard public GitHub repository URLs only
# Examples:
#   https://github.com/owner/repo
#   https://github.com/owner/repo.git
#   https://github.com/owner/repo/
GITHUB_URL_PATTERN = re.compile(
    r"^https://github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)


@dataclass
class ClonedRepo:
    """Represents a cloned repository in a temporary directory."""
    url: str
    owner: str
    name: str
    commit_sha: str
    analyzed_at: str
    root_path: Path
    warnings: list[str] = field(default_factory=list)

    def cleanup(self) -> None:
        """Safely remove the temporary directory and all contents."""
        if self.root_path.exists():
            shutil.rmtree(self.root_path, onerror=_on_rmtree_error)


def _on_rmtree_error(func, path, exc_info):
    """Error handler for shutil.rmtree on Windows (handles read-only git files)."""
    try:
        os.chmod(path, 0o777)
        func(path)
    except Exception:
        pass


def validate_github_url(url: str) -> tuple[str, str, str]:
    """Validate that the input is a well-formed public GitHub repo URL.

    Returns:
        tuple of (normalized_url, owner, repo_name)

    Raises:
        ValueError: if the URL does not strictly match the GitHub pattern.
    """
    if not isinstance(url, str):
        raise ValueError("URL must be a string")

    clean_url = url.strip()
    match = GITHUB_URL_PATTERN.match(clean_url)
    if not match:
        raise ValueError(
            f"Invalid GitHub URL: {url!r}. Only 'https://github.com/<owner>/<repo>' is accepted."
        )

    owner = match.group("owner")
    repo = match.group("repo")

    # Disallow malicious names or dot-segments
    if owner in (".", "..") or repo in (".", ".."):
        raise ValueError("Invalid owner or repo name")

    normalized_url = f"https://github.com/{owner}/{repo}"
    return normalized_url, owner, repo


def clone_repository(
    url: str,
    *,
    timeout_seconds: int = 60,
    max_size_mb: int = 50,
    custom_temp_dir: Path | None = None,
) -> ClonedRepo:
    """Shallow-clone a public GitHub repository safely into a temporary directory.

    Constraints:
    - Never uses shell=True
    - Sets GIT_TERMINAL_PROMPT=0 so git never prompts interactively for credentials
    - Enforces timeout
    - Checks repository size cap

    Returns:
        ClonedRepo instance. Caller must call .cleanup() when done.
    """
    normalized_url, owner, repo_name = validate_github_url(url)

    temp_dir = Path(tempfile.mkdtemp(prefix="repo_clone_", dir=custom_temp_dir))
    warnings: list[str] = []

    try:
        # Clone with depth=1 and single-branch
        cmd = [
            "git",
            "clone",
            "--depth",
            "1",
            "--single-branch",
            normalized_url,
            str(temp_dir),
        ]

        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"
        env["GIT_ASKPASS"] = ""

        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout_seconds,
            env=env,
            check=False,
        )

        if res.returncode != 0:
            error_msg = res.stderr.strip() or res.stdout.strip() or f"git clone exited with code {res.returncode}"
            raise RuntimeError(f"Failed to clone repository: {error_msg}")

        # Get latest commit SHA
        sha_cmd = ["git", "-C", str(temp_dir), "rev-parse", "HEAD"]
        sha_res = subprocess.run(
            sha_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
            check=False,
        )
        commit_sha = sha_res.stdout.strip() if sha_res.returncode == 0 else ""

        # Check total directory size
        total_bytes = sum(
            f.stat().st_size
            for f in temp_dir.rglob("*")
            if f.is_file() and not f.is_symlink()
        )
        size_mb = total_bytes / (1024 * 1024)
        if size_mb > max_size_mb:
            warnings.append(
                f"Repository size ({size_mb:.1f} MB) exceeds cap ({max_size_mb} MB). Only top files will be analyzed."
            )

        analyzed_at = datetime.now(timezone.utc).isoformat()

        return ClonedRepo(
            url=normalized_url,
            owner=owner,
            name=repo_name,
            commit_sha=commit_sha,
            analyzed_at=analyzed_at,
            root_path=temp_dir,
            warnings=warnings,
        )

    except Exception:
        # Clean up immediately if cloning or inspection failed
        if temp_dir.exists():
            shutil.rmtree(temp_dir, onerror=_on_rmtree_error)
        raise

