# PROGRESS.md — GitHub Repository Analyzer

## Phase 2: Parsing and Import Graph ✅
**Date:** 2026-11-22

### What was built
- `pipeline/parse.py`: tree-sitter extraction of symbols (functions, classes, methods with name, kind, start/end line) and imports for Python and JS/TS.
- `pipeline/graph.py`: resolves internal imports to files (relative imports, `__init__.py`, index.js, extension resolution), computes in-degree, detects entry points (naming conventions + manifest), generates Mermaid flowchart limited to top 25 nodes.
- `schemas.py`: added `Symbol`, `ImportInfo`, `ParsedFile`, `ParseResult` models.
- `scripts/cli_parse.py`: CLI tool to test parse + graph on any repo.

### What was verified
- 15 unit tests in `test_phase2.py`: Python symbols, Python imports (relative + absolute), TypeScript symbols, TS imports, repository-level parse, unsupported extensions, entry-point detection, import resolution (Python + TS), graph construction, Mermaid generation, empty graph.
- Live test on `pallets/click`: 2093 symbols, 586 imports, 18-node graph with 46 edges in 0.5s parse time.
- All 56 tests pass (Phase 0: 3, Phase 1: 38, Phase 2: 15).

### Tree-sitter versions (Windows-compatible)
- tree-sitter: 0.26.1
- tree-sitter-python: 0.25.0
- tree-sitter-javascript: 0.25.0
- tree-sitter-typescript: 0.23.2

### Known limitations
- Python relative imports with multiple dots (`from ...foo import bar`) work but are uncommon and lightly tested.
- JS/TS path aliases (from tsconfig `paths`) are not resolved (spec says "basics" only).
- Only top-level functions/classes are extracted from Python; nested function defs inside functions are not extracted (methods inside classes are).

---

## Phase 3: Manifests and Dependencies ✅
**Date:** 2026-11-22

### What was built
- `pipeline/manifests.py`: static parsing of `requirements*.txt`, `pyproject.toml` (via `tomllib`), `setup.py` (AST only, never executed), `package.json`.
- Framework detection from dependency names (FastAPI, Django, Flask, React, Next.js, Express, etc.).
- Package manager detection (pip, npm, yarn, pnpm, poetry, hatch).
- Entry point extraction from console_scripts and package.json main/bin.

### What was verified
- 13 unit tests: requirements.txt (normal + malformed), pyproject.toml (normal + malformed), setup.py (normal + malformed + hostile), package.json (normal + malformed + non-dict), framework detection, full manifest scan, deduplication.
- Hostile setup.py with `os.system("echo HACKED")` is parsed via AST only — the call is never executed.

### Known limitations
- Poetry-specific `[tool.poetry.dependencies]` format not parsed (standard `[project.dependencies]` is).
- `setup.cfg` not parsed (uncommon in modern projects).

---

## Phase 4: Static Analysis to Potential Issues ✅
**Date:** 2026-11-22

### What was built
- `pipeline/lint.py`:
  - Isolated runner for `ruff` (with `--isolated` and `--no-cache`)
  - Pure AST security analysis for `bandit` (with `-f json -q`)
  - Isolated runner for `eslint` (with `--no-config-lookup` / `--no-eslintrc`)
  - Safe path traversal check ensuring findings reside strictly within clone workspace
  - Documented severity mapping to `high`, `medium`, and `low`
  - Deterministic sorting (high > medium > low, then file, then line) and capping at top 30
- `scripts/run_deterministic.py`: Full end-to-end runner executing Phases 1 to 4 deterministically and outputting `analysis.json` with per-stage timings.

### What was verified
- 7 unit tests in `test_phase4.py`: severity mappings, path traversal protection, ruff finding detection, bandit finding detection, graceful skip when tools are missing with warning, hostile repo configuration isolation, top 30 capping and sorting.
- Full test suite passes: 76/76 tests.

### Known limitations
- `eslint` is not installed globally or in Python venv (JavaScript/TypeScript static analysis is gracefully skipped with an explicit warning unless Node ESLint is present).
- Linting runs per-repo timeout (default 30s per tool).

---

## Phase 5: LLM Summaries, Explanations, Setup Guide ✅
**Date:** 2026-11-22

### What was built
- `app/prompts/templates.py`: strict prompts with single-sentence tasks, bounded context excerpts (< 150 lines), explicit "not shown" anti-hallucination constraints, and length caps.
- `pipeline/summarize.py`: selective summarization prioritizing entry points and highest in-degree files (capped at `max_summarized_files`), folder explanations, repo purpose and tech stack overview, and setup guide from manifests and README. Pydantic validation with 1 retry and deterministic fallback.
- `pipeline/explain.py`: explains static analysis findings with ~20 lines of code context, generating concise explanations and suggested fixes. Labeled "Potential issues", never "bugs".
- `scripts/cli_full_analysis.py`: full CLI runner combining deterministic pipeline with LLM summaries and issue explanations.

### What was verified
- 6 unit tests in `test_phase5.py`: excerpt reading and truncation, key file selection by entry point and in-degree, JSON parsing with retry and fallback, repository summarization, and issue explanation with code context.

### Known limitations
- CPU inference time per file is ~1.5s–3s on this laptop; `max_summarized_files` is default capped at 5 to keep the total run under 1–2 minutes.

---

## Phase 6: Indexing and Chat ✅
**Date:** 2026-11-22

### What was built
- `pipeline/index.py`: symbol-level chunking for functions, classes, and methods, plus sliding-window file-level chunks with token caps. SQLite vector index storing embeddings with cosine similarity search.
- `chat/retrieve.py`: hybrid retrieval combining semantic vector search and exact identifier keyword grep, merged and de-duplicated to at most 6 chunks.
- `chat/tools.py`: sandboxed `read_file_sandboxed`, `list_dir_sandboxed`, and `search_code_sandboxed` with strict path traversal checks.
- `chat/answer.py`: retrieval-first question answering with `path:start_line-end_line` citations. Outputs "I could not find this in the repository." when context is missing. Performs a 1-pass targeted code search fallback if citations are missing. Supports token streaming.
- `llm/api_client.py`: optional OpenAI-compatible / Anthropic API client with generation, streaming, and embeddings via `httpx`.

### What was verified
- 3 unit tests in `test_phase6.py`: path traversal rejection in tools, chunking and vector index creation with hybrid retrieval, 5 sample questions with verified `file:line` citations, and "not found" answer on unrelated queries.

### Known limitations
- Pure SQLite/Python cosine similarity is used for embeddings instead of Chroma to guarantee 100% stability on Windows without C++ runtime crashes.

---

## Phase 7: FastAPI Backend, Async Jobs, SSE, and Cache ✅
**Date:** 2026-11-22

### What was built
- `app/db.py`: SQLite persistence for jobs (`status`, `stage`, `progress`, `message`, `error`, `analysis_id`) and analyses cached by `repo@commit_sha`.
- `app/queue.py`: single-concurrency background job runner (`AnalysisJobRunner`), SSE pub/sub broadcaster (`JobEventBroadcaster`), and active vector index registry (`INDEX_REGISTRY`). Guaranteed temporary clone cleanup in `finally:`.
- `app/main.py`: FastAPI application with CORS middleware:
  - `POST /api/analyze`: validates URL and enqueues job.
  - `GET /api/jobs/{job_id}`: retrieves current job state.
  - `GET /api/jobs/{job_id}/events`: Server-Sent Events (SSE) stream.
  - `GET /api/analyses/{id}`: returns complete `AnalysisResult`.
  - `POST /api/chat`: streaming chat response with citations.
- `scripts/verify_m2.py`: end-to-end demo and verification script.

### What was verified
- 6 unit tests in `test_phase7.py`: URL validation errors, job enqueuing, 404 handling, SQLite cache roundtrip, and cleanup on failure.
- All 91 tests pass across Phases 0–7.

### Known limitations
- Background runner processes 1 analysis job at a time to stay within laptop CPU/RAM limits. Extra jobs are queued.

---

## Phase 8: Single-Page React + Vite + TypeScript Frontend ✅
**Date:** 2026-11-22

### What was built
- Modern dark-mode single-page dashboard in `frontend/`:
  - `Navbar`: URL input, GitHub URL validation, example repository quick pills (`octocat/Spoon-Knife`, `pallets/click`).
  - `ProgressBar`: Real-time SSE stage chips and smooth progress animation (`clone` -> `done`).
  - `OverviewTab`: Repository purpose, tech stack overview, key files with summaries, execution metrics.
  - `ArchitectureTab`: Interactive Mermaid flowchart viewer, entry point indicators, directory purpose explanation cards, collapsible tree view.
  - `LanguagesTab`: Visual percentage distribution bar and detailed LOC/file metrics table.
  - `SetupTab`: Prerequisites, step-by-step setup guide, copyable run commands, and manifest dependency tables.
  - `IssuesTab`: Filter by severity (High, Medium, Low), labeled "Potential issues" (never "bugs"), code context display, explanation, and suggested fixes.
  - `ChatTab`: Token-by-token streaming chat interface with interactive `path:start-end` clickable citation chips.
- Integrated production build directly into FastAPI (`app.mount('/', StaticFiles(directory='frontend/dist', html=True))`).

### What was verified
- Complete production build bundled cleanly (`tsc && vite build`) into `frontend/dist/`.

---

## Phase 9: Evaluation Harness ✅
**Date:** 2026-11-22

### What was built
- `eval/repos.yaml`: Suite of 5 public repositories (tiny, medium Python, JavaScript, minimal, messy) with expected languages, entry points, and 3 QA fact questions per repo.
- `eval/run_eval.py`: Automated evaluator checking languages, entry points, static findings, chat citations, and recording per-stage latencies.
- `eval/results.md`: Complete evaluation markdown report containing summary tables, honest failures, and CPU timing metrics.

---

## Phase 10: Final Documentation, Hardening & Polish ✅
**Date:** 2026-11-22

### What was built
- Comprehensive `README.md` containing:
  - Architecture diagram (Mermaid)
  - Windows setup instructions (PowerShell automated script and manual commands)
  - Web platform running instructions (FastAPI serving React, Vite dev server, CLI runners)
  - Hardware benchmarks & evaluation results
  - Security model documentation (zero execution, AST `setup.py` parsing, `--isolated` linters, path traversal guards)
  - Limitations and future work
- Fully documented `.env.example`.
- All 91 unit tests passing cleanly in 1.83s.
- Fixed `setup.ps1` PowerShell script syntax and execution compatibility.
- Hardened Content Security Policy (CSP) headers in FastAPI middleware and HTML meta tags to allow `'unsafe-eval'`, `'unsafe-inline'`, `data:`, `blob:`, and `chrome-extension:` schemas for full browser extension and Mermaid compatibility.
- Configured Mermaid with `securityLevel: 'antiscript'` to prevent unsafe script evaluation.
- Added custom SVG/ICO favicon and explicit `/favicon.ico` handler returning HTTP 200/204 to eliminate browser 404 console errors.
- Fixed SSE event dispatching (using standard `message` events) and implemented automatic fallback polling in React to ensure fast-cached analysis results display instantly without waiting or requiring manual page refresh.
