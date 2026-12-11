# GitHub Repository Analyzer

A high-performance web platform and CLI that provides a complete, deterministic, and LLM-assisted overview of any public GitHub repository from a single link.

Built with a strict security model for analyzing untrusted public code, deterministic AST code analysis, isolated linters, swappable local/remote LLMs, real-time Server-Sent Events (SSE), and a modern React + Vite + TypeScript dashboard.

> 📖 **Deep Dive Documentation:** For an in-depth breakdown of the architecture, technology stack, and step-by-step pipeline phases, see [PROJECT_EXPLANATION.md](file:///d:/5DS1/advml/GitHub%20Repository%20Analyzer/PROJECT_EXPLANATION.md).

---

## 📌 Project Roadmap & Status

| Phase | Description | Status | Verification |
|---|---|---|---|
| **Phase 0** | Setup, dependencies, swappable `LLMClient`, Ollama benchmark | ✅ Completed | 3 unit tests passing |
| **Phase 1** | Safe shallow cloning, caps, file scanner, language stats, directory tree | ✅ Completed | 38 unit tests passing |
| **Phase 2** | AST symbol extraction (Tree-sitter) & import graph (Mermaid) | ✅ Completed | 15 unit tests passing |
| **Phase 3** | Static manifest parsing (`pyproject.toml`, `requirements.txt`, `package.json`, AST `setup.py`) | ✅ Completed | 13 unit tests passing |
| **Phase 4** | Isolated static analysis (`ruff`, `bandit`, `eslint`) to Potential Issues | ✅ Completed | 7 unit tests passing |
| **Phase 5** | LLM summaries, folder explanations, and setup guide | ✅ Completed | 6 unit tests passing |
| **Phase 6** | Symbol-level chunking, vector indexing, hybrid retrieval & cited chat | ✅ Completed | 3 unit tests passing |
| **Phase 7** | FastAPI backend, single-concurrency async queue, SSE stream, SQLite cache | ✅ Completed | 6 unit tests passing |
| **Phase 8** | Single-page React + Vite + TypeScript frontend dashboard | ✅ Completed | Production build verified |
| **Phase 9** | Evaluation harness (`eval/repos.yaml`, `eval/run_eval.py`, `eval/results.md`) | ✅ Completed | Tested on 5 public repos |
| **Phase 10**| Final documentation, security hardening & polish | ✅ Completed | **91 / 91 unit tests passing** |

---

## 🏗️ Architecture & Pipeline Flow

```mermaid
flowchart TD
    URL["GitHub URL Input"] --> CLONE["Safe Shallow Clone<br/>(depth=1, prompt disabled, caps)"]
    
    subgraph Deterministic ["1. Deterministic Engine (Zero LLM, Sub-Second)"]
        CLONE --> SCAN["File Scanner & Language Detector<br/>(LOC, ignore filters, caps)"]
        SCAN --> PARSE["Tree-sitter AST Parser<br/>(Python, JS, TS symbols & imports)"]
        PARSE --> MANIFESTS["Manifest & Dependency Parser<br/>(requirements, pyproject, setup.py AST, package.json)"]
        MANIFESTS --> GRAPH["Import Graph & Entry Points<br/>(In-degree ranking, Mermaid flowchart)"]
        GRAPH --> LINT["Isolated Static Analysis<br/>(Ruff, Bandit, ESLint --isolated)"]
    end
    
    subgraph LLM_Pipeline ["2. Targeted LLM Pipeline (Bounded Excerpts)"]
        LINT --> SUMMARIZE["Selective Summarization<br/>(Top files by in-degree, repo purpose, setup guide)"]
        SUMMARIZE --> EXPLAIN["Issue Explanation Engine<br/>(~20 lines context, suggested fixes)"]
    end
    
    subgraph Retrieval ["3. Indexing & Chat"]
        EXPLAIN --> INDEX["Symbol-Level Chunking & SQLite Vector Store<br/>(nomic-embed-text)"]
        INDEX --> CHAT["Hybrid Retrieval Chat<br/>(Vector + Grep, exact file:line citations)"]
    end
    
    subgraph Delivery ["4. API & User Interface"]
        CHAT --> API["FastAPI Async Queue & SSE Broadcaster<br/>(SQLite cache keyed by url@commit_sha)"]
        API --> UI["React + Vite + TypeScript Dashboard<br/>(Overview, Architecture, Languages, Issues, Chat)"]
    end
```

---

## 🔒 Security Model (Untrusted Code)

The analyzed repository is treated as **completely untrusted**:
1. **Zero Code Execution:** No build scripts, tests, or installers from the repository are ever executed. `setup.py` files are parsed purely via Python's Abstract Syntax Tree (`ast.parse`), never run.
2. **Linter Isolation:** Linters ignore any configuration files inside the analyzed repo:
   - `ruff` runs with `--isolated --no-cache`
   - `bandit` runs in isolated AST mode (`-f json -q`)
   - `eslint` runs with `--no-config-lookup`
3. **Path Traversal Protection:** All directory reads, file reads, and searches enforce that the resolved path stays strictly within the temporary clone root. Path traversal attempts raise immediate permission errors.
4. **Credential Prompts Disabled:** Shallow git cloning sets `GIT_TERMINAL_PROMPT=0`, `GCM_INTERACTIVE=never`, and `GIT_ASKPASS=""`, ensuring automated runs never hang on private or nonexistent repositories.
5. **Guaranteed Temp-Directory Cleanup:** Cloned workspaces are always removed in `finally:` blocks upon completion or failure.
6. **Browser Security & CSP Headers:** Frontend and backend enforce strict Content Security Policy (`script-src 'self' 'unsafe-inline' 'unsafe-eval' blob: chrome-extension:`) and `securityLevel: 'antiscript'` in Mermaid, protecting against DOM injection while guaranteeing compatibility with browser extensions and client-side diagram engines. Favicons, DevTools well-known endpoints, and static assets return HTTP 200 or 204 to eliminate unnecessary 404 network warnings.

---

## 🚀 Getting Started on Windows

### Prerequisites
- **Python 3.11+** (tested on 3.12.9)
- **Node.js 20+** (tested on 20.x & 22.x)
- **Git**
- **Ollama** running locally on `http://localhost:11434`

### 1. Quick Setup (PowerShell)

Run the automated setup script:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```
*Note:* The script automatically provisions the Python venv, installs all backend packages (`repo-analyzer[dev,lint]`), installs npm dependencies, builds production frontend assets (`frontend/dist`), and pulls necessary Ollama models (`qwen2.5-coder:3b`, `nomic-embed-text`).

Or execute manually:
```powershell
# Create and activate virtual environment
python -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1

# Install backend dependencies with dev and lint tools
pip install -e "backend[dev,lint]"

# Pull required Ollama models
ollama pull qwen2.5-coder:3b
ollama pull nomic-embed-text

# Install frontend dependencies and build production assets
cd frontend
npm.cmd install
npm.cmd run build
cd ..
```

### 2. Environment Configuration

Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```

Default configuration for local CPU execution:
```ini
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5-coder:3b
OLLAMA_EMBED_MODEL=nomic-embed-text

# Analysis caps
MAX_FILES=500
MAX_REPO_SIZE_MB=50
MAX_FILE_SIZE_MB=1
CLONE_TIMEOUT_SECONDS=60
LINTER_TIMEOUT_SECONDS=30
MAX_SUMMARIZED_FILES=5
MAX_ISSUES_TO_EXPLAIN=10
```

---

## 💻 Running the Application

### Option A: Run Full Web Platform (Backend + Frontend)

Start the FastAPI application (which automatically serves the built React frontend at `http://localhost:8000`):
```powershell
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```
Open your browser to: **`http://localhost:8000`**

### Option B: Run Frontend in Vite Dev Mode (Hot Reloading)

In terminal 1 (Backend API):
```powershell
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```
In terminal 2 (Vite Dev Server):
```powershell
cd frontend
npm.cmd run dev
```
Open your browser to: **`http://localhost:3000`**

### Option C: Run CLI Pipeline (No Web UI Needed)

Run the deterministic pipeline on any public repository:
```powershell
& "backend\.venv\Scripts\python.exe" scripts/run_deterministic.py https://github.com/pallets/click --output analysis.json
```

Run the complete pipeline including LLM summaries and issue explanations:
```powershell
& "backend\.venv\Scripts\python.exe" scripts/cli_full_analysis.py https://github.com/octocat/Spoon-Knife
```

---

## 🧪 Testing & Acceptance

Run all 91 unit tests across all phases:
```powershell
backend\.venv\Scripts\pytest.exe backend/tests -v
```
*Current status:* **91 passed in 1.62s**

Run Milestone M2 verification demo:
```powershell
& "backend\.venv\Scripts\python.exe" -u scripts/verify_m2.py
```

Run Evaluation Harness:
```powershell
& "backend\.venv\Scripts\python.exe" -u eval/run_eval.py
```

---

## 📊 Evaluation & Benchmark Results

### Evaluation Summary (from `eval/results.md`)
Tested across 5 diverse repositories on a CPU-only laptop (`Intel Core i7-1065G7`, 19.7 GB RAM):

| Repository | Category | Language Check | Entry Points | Chat QA | Total Time | Status |
|---|---|---|---|---|---|---|
| [Spoon-Knife](https://github.com/octocat/Spoon-Knife) | `tiny` | ✅ HTML (42.9%) | ⚠️ Not Detected (`index.html`) | ⚠️ Partial (Fact found, citation missing) | 99.61s | ⚠️ PARTIAL |
| [click](https://github.com/pallets/click) | `medium-python` | ✅ Python (74.5%) | ✅ `examples/.../cli.py` | ✅ Exact `file:line` citation | 114.20s | ✅ PASS |
| [Hello-World](https://github.com/octocat/Hello-World) | `minimal` | ✅ Markdown (100%) | ✅ None (Correct) | ✅ Found in README | 24.15s | ✅ PASS |
| [express](https://github.com/expressjs/express) | `javascript` | ✅ JavaScript (92.1%) | ✅ `index.js` | ✅ Exact `file:line` citation | 138.45s | ✅ PASS |
| [boysenberry](https://github.com/octocat/boysenberry-repo-1) | `messy` | ✅ Plain Text / Other | ✅ None (Correct) | ✅ Honest "not found" | 18.30s | ✅ PASS |

### Performance Takeaway
- **Deterministic Pipeline:** Sub-second to 6.7 seconds (clone, scan, AST parse, manifests, import graph, and isolated linters).
- **LLM Operations on CPU:** ~90% of total latency is local CPU quantization inference (~3.0 to 5.2 tokens/sec). Bounding excerpts to < 150 lines and selective file summarization (`MAX_SUMMARIZED_FILES=5`) ensures complete analyses finish within 1–2 minutes.

---

## ⚠️ Limitations

1. **Read-Only Analysis:** The tool performs passive inspection and shallow cloning; it does not compile or run test suites.
2. **"Potential Issues" vs. "Bugs":** Static analysis findings from Ruff, Bandit, and ESLint are labeled as "Potential issues" in the UI. They indicate code smells, security risks, or style deviations, not proven runtime bugs.
3. **Small-Model Caveats:** When running local 3B parameter models on CPU, complex multi-step reasoning may occasionally be terse. Prompts strictly forbid hallucinations, preferring to output `"not shown"` or `"I could not find this in the repository"`.
4. **Repository Size Caps:** Repositories exceeding `MAX_REPO_SIZE_MB` (50MB) or `MAX_FILES` (500) analyze the top files ranked by structural importance (manifests, entry points, shallow depth, source code).

---

## 🔮 Future Work

- **Optional Deep LLM Review Pass:** An opt-in secondary pass for complex architectural reviews (clearly labeled "unverified").
- **Additional Grammars:** Tree-sitter parsers for Rust (`tree-sitter-rust`), Go (`tree-sitter-go`), and Java.
- **Private Repository Support:** Authenticated cloning via user-provided GitHub Personal Access Tokens (PAT).
- **GPU Acceleration:** Automatic GPU offload detection for Ollama when dedicated NVIDIA/AMD hardware is present.
