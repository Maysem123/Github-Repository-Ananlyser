# GitHub Repository Analyzer: System Architecture & Pipeline Deep Dive

## 1. Executive Summary & Design Philosophy

The **GitHub Repository Analyzer** is a local-first, high-performance web platform and command-line system that produces a comprehensive architectural, technological, and quality overview of any public GitHub repository from a single URL.

### Core Design Principles

1. **Deterministic-First Analysis:**
   Everything that can be computed accurately by static code analysis—file trees, language breakdowns, line counts, abstract syntax trees (ASTs), symbol declarations, internal import graphs, manifest dependencies, and linter findings—is computed deterministically with **zero LLM involvement**. This ensures sub-second to low-single-digit second execution for structural analysis, zero hallucinations, and 100% repeatability.

2. **Strict Untrusted Code Security Model:**
   Public GitHub repositories are treated as **potentially hostile**. The system guarantees that:
   - No code from the analyzed repository is ever executed (no `pip install`, no `npm install`, no test runners, no shell scripts).
   - Build manifests like `setup.py` are inspected statically via Python's Abstract Syntax Tree (`ast.parse`), never run.
   - Linters operate with isolated flags (`--isolated`, `--no-config-lookup`) so malicious repo configuration files cannot hijack execution.
   - File system accesses enforce path traversal guards preventing escape from the clone sandbox.

3. **Targeted, Bounded LLM Augmentation:**
   Large Language Models are employed selectively only for natural-language synthesis: repository purpose summaries, file descriptions for key entry points, structured setup guides, and contextual explanations of static analysis issues. Inputs are strictly bounded (top files ranked by in-degree centrality, context snippets under 150 lines), and prompts strictly forbid guessing (`"If the excerpt does not show it, say 'not shown'"`).

4. **Resource-Conscious Local CPU Execution:**
   The entire stack is designed to run efficiently on commodity, CPU-only laptop hardware (e.g., Intel Core i7, 16–20 GB RAM, zero discrete GPU). Background analysis is serialized through a single-concurrency queue with real-time Server-Sent Events (SSE) streaming updates to a modern React dashboard.

---

## 2. High-Level System Architecture

The following diagram illustrates the end-to-end data flow from repository ingestion to user presentation:

```mermaid
flowchart TD
    subgraph Client ["Client Layer (Browser)"]
        UI["React + Vite + TypeScript Dashboard"]
        SSE_CLIENT["SSE EventSource + Fallback Poller"]
        UI -->|POST /api/analyze| API_GATEWAY
        SSE_CLIENT <-->|GET /api/jobs/:id/events| API_GATEWAY
        UI <-->|POST /api/chat| API_GATEWAY
    end

    subgraph BackendGateway ["FastAPI Gateway & Persistence"]
        API_GATEWAY["FastAPI (app.main)"]
        CACHE_CHECK{"Cache Lookup<br/>(url@commit_sha)"}
        DB[("SQLite Storage<br/>(jobs, analyses, vectors)")]
        QUEUE["Async Job Queue<br/>(Single-Concurrency Runner)"]
        
        API_GATEWAY --> CACHE_CHECK
        CACHE_CHECK -->|Hit| DB
        CACHE_CHECK -->|Miss| QUEUE
    end

    subgraph DeterministicEngine ["Deterministic Pipeline (Sub-Second)"]
        CLONE["1. Safe Shallow Clone<br/>(depth=1, prompt disabled, caps)"]
        SCAN["2. File Scanner & Language Detector<br/>(LOC, ignore filters, binary caps)"]
        PARSE["3. Tree-sitter AST Parser<br/>(Python, JS, TS symbols & imports)"]
        MANIFESTS["4. Manifest & Dependency Parser<br/>(requirements, pyproject, setup.py AST, package.json)"]
        GRAPH["5. Import Graph & Topology<br/>(In-degree ranking, Mermaid flowchart)"]
        LINT["6. Isolated Static Linters<br/>(Ruff, Bandit, ESLint --isolated)"]

        QUEUE --> CLONE --> SCAN --> PARSE --> MANIFESTS --> GRAPH --> LINT
    end

    subgraph LLMEngine ["Targeted LLM Engine (Local Ollama / Remote API)"]
        SUMMARIZE["7. Selective Summarizer<br/>(Top-N files by in-degree, README, Setup Guide)"]
        EXPLAIN["8. Issue Contextualizer<br/>(~20 lines context, suggested fixes)"]
        INDEX["9. Symbol Chunker & Vector Store<br/>(nomic-embed-text, Cosine Similarity)"]
        CHAT["10. Hybrid Retrieval Chat<br/>(Vector + Grep, strict file:line citations)"]

        LINT --> SUMMARIZE --> EXPLAIN --> INDEX
        INDEX -.-> DB
        CHAT <--> INDEX
    end
```

---

## 3. Technology Stack Breakdown

| Layer / Subsystem | Technology | Purpose & Why Chosen |
|---|---|---|
| **Backend Framework** | **FastAPI** (Python 3.11+) | Asynchronous REST endpoints, native Server-Sent Events (`sse-starlette`), OpenAPI schema generation, fast JSON serialization. |
| **Data Validation** | **Pydantic v2** | Strict schema validation, automatic type coercion, structured LLM output guarantees. |
| **AST Parsing** | **Tree-sitter** (`tree-sitter`, `tree-sitter-python`, `tree-sitter-javascript`, `tree-sitter-typescript`) | Incremental, resilient C-binding AST parsing for multi-language symbol (functions, classes, methods) and import extraction. |
| **Python AST Analysis** | Python `ast` standard library | Safe, static inspection of `setup.py` manifests without invoking untrusted Python code. |
| **Manifest Parsing** | Python `tomllib` (3.11+) & standard `json` | Safe native parsing of `pyproject.toml` and `package.json`. |
| **Static Analysis / Linting** | **Ruff**, **Bandit**, **ESLint** | Ultra-fast Python linting (`ruff`), Python AST security scanner (`bandit`), and JavaScript/TypeScript analysis (`eslint`), run with `--isolated`. |
| **Embeddings & Vector Store** | **SQLite + Python Cosine Similarity** with `nomic-embed-text` | Custom lightweight, crash-resilient vector search built on SQLite. Eliminates silent C++ runtime crashes on Windows observed with heavy vector databases. |
| **Local LLM Engine** | **Ollama** (`qwen2.5-coder:3b`) | High-efficiency 3-billion-parameter coding model optimized for local CPU inference, capable of producing fast summaries and structured output without GPU requirements. |
| **Remote LLM Alternative** | **OpenAI-compatible HTTP Client** (`httpx`) | Pluggable remote LLM client supporting any OpenAI-compatible API or cloud provider via environment variables. |
| **Frontend Framework** | **React 18 + Vite 6 + TypeScript** | High-performance reactive UI with instant hot-reloading during development and optimized tree-shaken production bundles. |
| **Diagram Engine** | **Mermaid.js** (v10) | Interactive architecture flowchart rendering running in browser with `antiscript` security level. |
| **Icons & Typography** | **Lucide React**, **Google Fonts** (`Inter`, `JetBrains Mono`) | Clean, modern developer-focused interface. |
| **DevOps & Automation** | **PowerShell** (`scripts/setup.ps1`) | Windows-native setup automation handling venv creation, pip dependencies, npm compilation, and model pulling. |

---

## 4. End-to-End Pipeline Walkthrough (Phases 0 to 10)

### Phase 0: Setup, LLM Abstraction & Benchmark
- **Swappable LLM Interface (`app.llm.base.LLMClient`):** Defines abstract asynchronous methods: `generate()`, `generate_stream()`, `embed()`, and `close()`.
- **Implementations:** `OllamaClient` communicates with local Ollama (`http://localhost:11434`), and `APIClient` provides an OpenAI-compatible remote provider.
- **CPU Profiling Benchmark (`scripts/benchmark.py`):** Measures cold start latency, generation speed (tokens/sec), and embedding throughput on CPU hardware to calibrate maximum summarized file counts ($N=5$).

### Phase 1: Safe Shallow Clone, File Scanner & Hierarchy
- **Safe Clone (`app.pipeline.clone`):** Validates GitHub URLs against strict regex patterns. Clones repositories using `git clone --depth 1` with `GIT_TERMINAL_PROMPT=0`, `GCM_INTERACTIVE=never`, and `GIT_ASKPASS=""` to prevent hanging on authentication prompts. Enforces clone timeouts (60s) and repository disk size caps (50 MB).
- **Scanner & Language Detection (`app.pipeline.scan`):** Traverses the repository while skipping `.git`, `node_modules`, `dist`, `.venv`, and other build artifacts. Detects programming languages by extension mapping, counts non-empty Lines of Code (LOC), classifies binary versus text files, and generates a nested directory tree model.

### Phase 2: AST Parsing & Import Graph Topology
- **Tree-sitter Symbol Extraction (`app.pipeline.parse`):** Initializes grammar parsers for Python, JavaScript, and TypeScript. Queries ASTs to extract functions, classes, and methods with exact starting/ending line boundaries and signatures.
- **Import Graph Resolution (`app.pipeline.graph`):** Resolves internal relative imports (e.g. `from .utils import helper` or `import { foo } from './bar'`), tracking resolution across package modules and `__init__.py`/`index.js` files while ignoring external library packages.
- **Topological In-Degree Ranking:** Computes the in-degree of all internal files to identify the most heavily depended-upon modules.
- **Entry Point Detection:** Automatically flags application entry points (`main.py`, `app.py`, `server.js`, `index.js`, or CLI console scripts declared in manifests).
- **Mermaid Synthesis:** Emits a clean Mermaid flowchart limited to the top 25 nodes ranked by topological centrality.

### Phase 3: Manifests & Dependency Parsing
- **Multi-Ecosystem Manifest Parsers (`app.pipeline.manifests`):**
  - Python: Parses `requirements*.txt`, `pyproject.toml` (via standard library `tomllib`), and `setup.py` (parsed strictly via Python AST `ast.parse`—never executed).
  - Node.js: Parses `package.json` extracting `dependencies`, `devDependencies`, `scripts`, and main entry points.
- **Framework & Tool Detection:** Matches dependencies against known signatures to identify frameworks (FastAPI, Flask, Django, React, Next.js, Express, Vue) and package managers (`pip`, `poetry`, `npm`, `yarn`, `pnpm`).

### Phase 4: Isolated Multi-Tool Static Analysis
- **Execution Sandboxing (`app.pipeline.lint`):** Executes static analysis tools under isolated sandboxing rules:
  - `ruff check --isolated --no-cache` for Python linting and code smells.
  - `bandit -f json -q` for Python security vulnerability scans.
  - `eslint --no-config-lookup` for JavaScript/TypeScript static checks.
- **Schema Normalization:** Maps third-party rule codes and severities into a unified 3-tier severity rating (`high`, `medium`, `low`).
- **Safety Caps & Labeling:** Keeps the top 30 findings sorted by severity. In the UI and schemas, findings are explicitly labeled **"Potential issues"** rather than "bugs" to reflect static analysis characteristics.

### Phase 5: Targeted LLM Summarization & Setup Guide
- **Selective Summarization (`app.pipeline.summarize`):** To avoid prompt bloat and excessive CPU inference latency, only the top files (selected by in-degree centrality, manifests, entry points, and `README`) are summarized.
- **Directory Explanations:** Synthesizes folder roles based on file names and key component summaries without reading every file.
- **Setup Guide Extraction:** Extracts verified setup commands and prerequisites purely from manifest files and `README.md`. Hallucination is strictly forbidden by prompt rules: any unverified configuration returns `"not shown"`.

### Phase 6: Indexing, Hybrid Retrieval & Cited Chat
- **Symbol-Level Chunking (`app.pipeline.index`):** Breaks files down into symbol chunks (functions, classes) with metadata (filepath, start line, end line, symbol name). Non-symbol files are chunked into 150-line bounded slices.
- **Vector Storage:** Chunks are embedded via `nomic-embed-text` and stored in SQLite with normalized cosine similarity search.
- **Hybrid Retrieval (`app.chat.retrieve`):** Combines vector similarity with exact keyword/grep matching across filenames and symbols, de-duplicating results and capping context at 6 relevant chunks.
- **Cited Answering (`app.chat.answer`):** Synthesizes grounded answers citing exact `file:start-end` ranges. If the retrieved context is insufficient, the system responds honestly: `"I could not find this in the repository."`

### Phase 7: FastAPI Backend, Async Jobs, SSE & Cache
- **Database Persistence (`app.db`):** SQLite tables store `jobs` (state, progress, stage, error) and `analyses` (full JSON analysis output keyed by `url@commit_sha`).
- **Single-Concurrency Queue (`app.queue.AnalysisJobRunner`):** Enforces serial processing of repository analysis jobs to prevent CPU starvation on laptops.
- **Real-Time SSE Broadcaster (`app.queue.JobEventBroadcaster`):** Dispatches real-time pipeline events (`clone` $\rightarrow$ `scan` $\rightarrow$ `parse` $\rightarrow$ `manifests` $\rightarrow$ `graph` $\rightarrow$ `lint` $\rightarrow$ `summarize` $\rightarrow$ `explain` $\rightarrow$ `index` $\rightarrow$ `done`) to connected frontend clients.

### Phase 8: Single-Page React Dashboard
- **Component Architecture:**
  - `Navbar`: URL validation, example repository quick pills (`octocat/Spoon-Knife`, `pallets/click`).
  - `ProgressBar`: Real-time pipeline stage indicators with animated progress.
  - `OverviewTab`: High-level purpose, tech stack badges, execution timings, and file summaries.
  - `ArchitectureTab`: Interactive Mermaid flowchart viewer, entry point indicators, and directory role cards.
  - `LanguagesTab`: Visual percentage distribution bar and detailed LOC/file metrics table.
  - `SetupTab`: Prerequisites, step-by-step setup guide, copyable run commands, and manifest dependency tables.
  - `IssuesTab`: Filter by severity, code context display, explanations, and suggested fixes.
  - `ChatTab`: Token-by-token streaming chat interface with interactive `path:start-end` clickable citations.

### Phase 9: Evaluation Harness & Benchmark Suite
- **Automated Verification (`eval/run_eval.py`):** Benchmarks 5 diverse public GitHub repositories (tiny, medium Python, JavaScript, minimal, messy).
- **Validation Criteria:** Checks detected languages, entry points, static analysis counts, chat answer citations, and per-stage latency recording.

### Phase 10: Security Hardening & Windows Optimization
- **Content Security Policy (CSP):** Implements CSP headers allowing `'unsafe-eval'` and `chrome-extension:` schemas to guarantee compatibility with browser extensions and client-side Mermaid rendering.
- **Asset Handling:** Handles `/favicon.ico` and Chrome DevTools `/.well-known/appspecific/com.chrome.devtools.json` endpoints gracefully to eliminate browser console 404 warnings.
- **Windows Reliability:** Replaces problematic native C++ vector libraries with pure SQLite cosine similarity, completely eliminating silent process termination on Windows.

---

## 5. Security & Isolation Guarantees

```mermaid
graph LR
    subgraph UntrustedInput ["Untrusted Public Repo"]
        CODE["Source Code (.py, .js, .ts)"]
        SETUP["setup.py / package.json"]
        CONF[".ruff.toml / .eslintrc"]
    end

    subgraph SecurityShield ["Analysis Sandbox Boundary"]
        NO_EXEC["Zero Execution Policy<br/>(No run, install, or test)"]
        AST_PARSE["Pure Python ast.parse<br/>(setup.py statically inspected)"]
        LINT_ISO["Isolated Linters<br/>(--isolated, --no-config-lookup)"]
        PATH_GUARD["Path Traversal Guard<br/>(resolve() must stay inside clone root)"]
    end

    CODE --> NO_EXEC
    SETUP --> AST_PARSE
    CONF --> LINT_ISO
```

1. **No Code Execution:** Repository code is never executed under any circumstances.
2. **AST Manifest Parsing:** `setup.py` is parsed strictly using Python's built-in `ast` module; `setup()` arguments (`install_requires`, `entry_points`) are extracted by walking AST nodes.
3. **Linter Isolation:** Linters are instructed to ignore in-repo configurations so malicious scripts or hooks inside config files are never triggered.
4. **Path Traversal Guards:** File reading tools (`chat/tools.py`) resolve real filesystem paths and assert that the target path begins with the repository root path.
5. **Deterministic Cleanup:** Cloned temporary directories are created with unique UUIDs and guaranteed to be deleted inside `finally:` blocks even on unexpected exceptions.

---

## 6. Directory Structure Overview

```text
GitHub Repository Analyzer/
├── backend/
│   ├── app/
│   │   ├── chat/              # Retrieval-first QA, hybrid search, sandboxed tools
│   │   ├── llm/               # Abstract LLM client, Ollama implementation, API client
│   │   ├── pipeline/          # Clone, scan, tree-sitter parse, manifests, graph, lint, summarize, index
│   │   ├── prompts/           # Bounded LLM prompt templates
│   │   ├── config.py          # Pydantic environment settings and caps
│   │   ├── db.py              # SQLite jobs and cache storage
│   │   ├── main.py            # FastAPI endpoints, SSE event streams, static mounts
│   │   ├── queue.py           # Background job runner and pub/sub broadcaster
│   │   └── schemas.py         # Complete Pydantic data models
│   ├── tests/                 # 91 unit tests across all phases (Phases 0–7)
│   └── pyproject.toml         # Backend packaging, dependencies, and lint tools
├── frontend/
│   ├── src/
│   │   ├── components/        # Navbar, ProgressBar, Overview, Architecture, Chat, Mermaid, Tree
│   │   ├── App.tsx            # Main application layout, state, SSE connection
│   │   ├── types.ts           # TypeScript interfaces matching backend Pydantic schemas
│   │   └── main.tsx           # React entry point
│   ├── public/                # Favicon and static browser assets
│   ├── dist/                  # Built production bundle served by FastAPI
│   ├── package.json           # Frontend dependencies (React, Vite, Mermaid, Lucide)
│   └── vite.config.ts         # Vite build and proxy configuration
├── eval/
│   ├── repos.yaml             # Benchmark repository test definitions
│   ├── run_eval.py            # Automated evaluation harness script
│   └── results.md             # Benchmark evaluation results and timing metrics
├── scripts/
│   ├── setup.ps1              # Windows PowerShell automated installation script
│   ├── benchmark.py           # Phase 0 hardware calibration script
│   ├── run_deterministic.py   # CLI tool to run deterministic pipeline only
│   └── cli_full_analysis.py   # CLI tool for complete end-to-end analysis
├── README.md                  # Project overview, quickstart, and operational guide
├── PROGRESS.md                # Phase-by-phase development and verification log
└── PROJECT_EXPLANATION.md     # Detailed architecture and technology deep dive (this document)
```
