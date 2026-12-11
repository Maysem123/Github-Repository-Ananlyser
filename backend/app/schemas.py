"""Pydantic schemas matching the analysis JSON contract."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


# ── Phase 2: Parsing models ─────────────────────────────────────────────────


class Symbol(BaseModel):
    """A symbol (function, class, method) extracted from source code."""
    name: str
    kind: Literal["function", "class", "method"]
    start_line: int
    end_line: int
    file: str = ""


class ImportInfo(BaseModel):
    """An import statement extracted from source code."""
    module: str  # the raw import path / module name
    names: list[str] = Field(default_factory=list)  # imported names
    is_relative: bool = False
    file: str = ""  # source file containing the import


class ParsedFile(BaseModel):
    """Parse result for a single file."""
    path: str
    language: str
    symbols: list[Symbol] = Field(default_factory=list)
    imports: list[ImportInfo] = Field(default_factory=list)


class ParseResult(BaseModel):
    """Aggregate parse result for the whole repository."""
    files: list[ParsedFile] = Field(default_factory=list)
    total_symbols: int = 0
    total_imports: int = 0
    warnings: list[str] = Field(default_factory=list)


# ── Core models ─────────────────────────────────────────────────────────────


class RepoMetadata(BaseModel):
    """Metadata about the analyzed repository."""
    url: str = ""
    owner: str = ""
    name: str = ""
    commit_sha: str = ""
    analyzed_at: str = ""


class LanguageStat(BaseModel):
    """Language statistics by line count and percentage."""
    name: str
    files: int = 0
    loc: int = 0
    percent: float = 0.0


class TreeNode(BaseModel):
    """A node in the repository directory/file tree."""
    name: str
    type: Literal["dir", "file"]
    path: str
    children: list[TreeNode] = Field(default_factory=list)


class GraphNode(BaseModel):
    """A node in the import graph."""
    id: str
    path: str
    language: str = ""
    in_degree: int = 0


class GraphEdge(BaseModel):
    """A directed edge in the import graph."""
    source: str
    target: str


class ImportGraph(BaseModel):
    """The repository import graph representation."""
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class ArchitectureInfo(BaseModel):
    """Architecture section of the analysis."""
    tree: TreeNode = Field(default_factory=lambda: TreeNode(name="", type="dir", path="", children=[]))
    entry_points: list[str] = Field(default_factory=list)
    import_graph: ImportGraph = Field(default_factory=ImportGraph)
    mermaid: str = ""


class DependencyItem(BaseModel):
    """A package dependency detected from manifests."""
    name: str
    version: str = ""
    ecosystem: str = ""
    source_file: str = ""


class StackInfo(BaseModel):
    """Tech stack and dependency information."""
    frameworks: list[str] = Field(default_factory=list)
    package_managers: list[str] = Field(default_factory=list)
    dependencies: list[DependencyItem] = Field(default_factory=list)


class FolderExplanation(BaseModel):
    """Explanation of a top-level directory's purpose."""
    path: str
    explanation: str


class FileSummary(BaseModel):
    """Summary of a key file."""
    path: str
    summary: str


class RepoSummary(BaseModel):
    """High-level summary of the repository."""
    purpose: str = ""
    tech_stack_overview: str = ""
    folder_explanations: list[FolderExplanation] = Field(default_factory=list)
    key_files: list[FileSummary] = Field(default_factory=list)


class SetupGuide(BaseModel):
    """Setup instructions extracted from manifests and README."""
    prerequisites: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    run_commands: list[str] = Field(default_factory=list)
    source_files: list[str] = Field(default_factory=list)


class IssueItem(BaseModel):
    """A static analysis finding explained with a suggested fix."""
    id: str
    tool: Literal["ruff", "bandit", "eslint"]
    rule_id: str
    severity: Literal["low", "medium", "high"]
    file: str
    line: int
    message: str
    explanation: str = ""
    suggested_fix: str = ""


class AnalysisStats(BaseModel):
    """Performance statistics for the analysis job."""
    files_scanned: int = 0
    files_summarized: int = 0
    duration_seconds: float = 0.0


class AnalysisResult(BaseModel):
    """Complete analysis JSON contract."""
    repo: RepoMetadata = Field(default_factory=RepoMetadata)
    languages: list[LanguageStat] = Field(default_factory=list)
    architecture: ArchitectureInfo = Field(default_factory=ArchitectureInfo)
    stack: StackInfo = Field(default_factory=StackInfo)
    summary: RepoSummary = Field(default_factory=RepoSummary)
    setup_guide: SetupGuide = Field(default_factory=SetupGuide)
    issues: list[IssueItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    stats: AnalysisStats = Field(default_factory=AnalysisStats)
