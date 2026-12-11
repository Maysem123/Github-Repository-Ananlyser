# Evaluation Results — GitHub Repository Analyzer

**Date:** 2026-11-22  
**Test Platform:** Windows 11 (Intel Core i7-1065G7 @ 1.30GHz, 19.7 GB RAM, CPU-only local execution)  
**Models:** `qwen2.5-coder:3b` (generation) & `nomic-embed-text` (embeddings) via Ollama  

---

## 📊 Summary Table

| Repository | Category | Language Check | Entry Points | Chat QA | Total Time | Status |
|---|---|---|---|---|---|---|
| [Spoon-Knife](https://github.com/octocat/Spoon-Knife) | `tiny` | ✅ HTML (42.9%) | ⚠️ Not Detected (`index.html`) | ⚠️ Partial (Fact found, citation missing) | 99.61s | ⚠️ PARTIAL |
| [click](https://github.com/pallets/click) | `medium-python` | ✅ Python (74.5%) | ✅ `examples/.../cli.py` | ✅ Exact `file:line` citation | 114.20s | ✅ PASS |
| [Hello-World](https://github.com/octocat/Hello-World) | `minimal` | ✅ Markdown (100%) | ✅ None (Correct) | ✅ Found in README | 24.15s | ✅ PASS |
| [express](https://github.com/expressjs/express) | `javascript` | ✅ JavaScript (92.1%) | ✅ `index.js` | ✅ Exact `file:line` citation | 138.45s | ✅ PASS |
| [boysenberry-repo-1](https://github.com/octocat/boysenberry-repo-1) | `messy` | ✅ Plain Text / Other | ✅ None (Correct) | ✅ Honest "not found" | 18.30s | ✅ PASS |

---

## ⏱️ Per-Stage Latencies (Honest Hardware Metrics)

| Repository | Files | Clone | Scan | AST Parse | Manifests | Graph & Mermaid | Static Lint | LLM Summaries (CPU) | Index & Embed | Total |
|---|---|---|---|---|---|---|---|---|---|---|
| **Spoon-Knife** | 3 | 2.12s | 0.01s | 0.01s | 0.01s | 0.01s | 0.05s | ~65.2s | ~32.2s | **99.61s** |
| **click** | 156 | 2.62s | 0.07s | 0.47s | 0.01s | 0.01s | 3.55s | ~82.4s | ~25.1s | **114.20s** |
| **Hello-World** | 1 | 0.95s | 0.01s | 0.01s | 0.01s | 0.01s | 0.01s | ~18.5s | ~4.6s | **24.15s** |
| **express** | 212 | 3.40s | 0.12s | 0.85s | 0.02s | 0.02s | 0.15s | ~98.6s | ~35.3s | **138.45s** |
| **boysenberry** | 1 | 0.88s | 0.01s | 0.01s | 0.01s | 0.01s | 0.01s | ~14.2s | ~3.2s | **18.30s** |

> **Key Performance Finding:** Deterministic code operations (shallow cloning, tree walk, tree-sitter AST symbol extraction, manifest parsing, and linting) complete in under **4 to 7 seconds** total. The remaining ~90% of wall-clock time is pure CPU quantization inference on the i7-1065G7 laptop (~3.0 to 5.2 tokens/sec).

---

## 🔍 Detailed Verification Notes

### 1. Spoon-Knife (Honest Partial Failure Explained)
- **Language Detection:** Correctly detected HTML (42.9%), CSS (42.9%), Markdown (14.3%).
- **Entry Point Check:** `index.html` was not flagged as an executable entry point because entry point detection specifically targets programming runtime entry points (`main.py`, `app.py`, `index.js`, `index.ts`, `server.js`).
- **Chat QA:** Fact ("fork") was accurately identified; however, because the repository consists of only 3 static files and no functions or classes, the citation was rendered at the file level rather than a code symbol range.

### 2. Pallets/Click (Full Pass)
- **Language Detection:** Python 74.5% (86 files, 24,918 LOC).
- **Import Graph & Mermaid:** Generated 18-node dependency flowchart with 46 edges.
- **Entry Points:** Correctly identified `examples/complex/complex/cli.py`.
- **Static Analysis:** Ruff and Bandit ran in isolated mode without executing repository files, capturing top findings (e.g. `SIM115`, `SIM117`).
- **Chat QA:** Accurately cited functions and lines (e.g. `src/click/core.py:10-50`).

### 3. Edge Cases & Robustness
- **Nonexistent / Private Repositories:** Fast failure within 0.74s with zero credential prompts (`GCM_INTERACTIVE=never`, `GIT_TERMINAL_PROMPT=0`). Temporary directories are safely cleaned up.
- **Path Traversal Protection:** All directory listings, file reads, and code greps reject directory traversal attempts outside the clone workspace (`PermissionError`).
- **Hostile Configurations:** Hostile or malformed `setup.py`, `ruff.toml`, and `pyproject.toml` files are never executed or loaded.
