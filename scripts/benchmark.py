"""Benchmark script for Ollama models.

Measures generation tokens/s, time-to-first-token, and embedding throughput.
Run from the project root:  python scripts/benchmark.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx

OLLAMA_URL = "http://localhost:11434"

# ~500-token summarization prompt -------------------------------------------------

SUMMARIZATION_PROMPT = """\
Analyze the following Python code and provide a brief summary of what it does,
its main components, and any notable patterns used.

```python
import os
import json
import logging
from pathlib import Path
from typing import Optional, Dict, List
from dataclasses import dataclass, field
from collections import defaultdict

logger = logging.getLogger(__name__)

@dataclass
class FileInfo:
    path: Path
    language: str
    loc: int = 0
    imports: List[str] = field(default_factory=list)
    classes: List[str] = field(default_factory=list)
    functions: List[str] = field(default_factory=list)

    @property
    def extension(self) -> str:
        return self.path.suffix.lower()

    def is_source_file(self) -> bool:
        return self.extension in {'.py', '.js', '.ts', '.jsx', '.tsx'}

class RepositoryScanner:
    IGNORE_DIRS = {
        '.git', 'node_modules', '__pycache__', 'dist', 'build', '.venv', 'vendor',
    }
    IGNORE_FILES = {'package-lock.json', 'yarn.lock', 'pnpm-lock.yaml'}
    MAX_FILE_SIZE = 1024 * 1024

    def __init__(self, root: Path, max_files: int = 500):
        self.root = root.resolve()
        self.max_files = max_files
        self.files: List[FileInfo] = []
        self._language_stats: Dict[str, int] = defaultdict(int)

    def scan(self) -> List[FileInfo]:
        logger.info(f"Scanning repository at {{self.root}}")
        for item in sorted(self.root.rglob('*')):
            if len(self.files) >= self.max_files:
                logger.warning(f"File cap reached: {{self.max_files}}")
                break
            if self._should_skip(item):
                continue
            if item.is_file() and item.stat().st_size <= self.MAX_FILE_SIZE:
                info = self._analyze_file(item)
                if info:
                    self.files.append(info)
                    self._language_stats[info.language] += 1
        return self.files

    def _should_skip(self, path: Path) -> bool:
        parts = path.relative_to(self.root).parts
        return any(p in self.IGNORE_DIRS for p in parts)

    def _analyze_file(self, path: Path) -> Optional[FileInfo]:
        ext_map = {{'.py': 'Python', '.js': 'JavaScript', '.ts': 'TypeScript'}}
        lang = ext_map.get(path.suffix.lower(), 'Other')
        try:
            loc = len(path.read_text(encoding='utf-8', errors='ignore').splitlines())
        except Exception:
            loc = 0
        return FileInfo(path=path.relative_to(self.root), language=lang, loc=loc)

    def get_language_stats(self) -> Dict[str, int]:
        return dict(sorted(self._language_stats.items(), key=lambda x: -x[1]))

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Scan a repository')
    parser.add_argument('path', type=Path, help='Path to repository')
    args = parser.parse_args()
    scanner = RepositoryScanner(args.path)
    files = scanner.scan()
    stats = scanner.get_language_stats()
    print(f"Scanned {{len(files)}} files")
    for lang, count in stats.items():
        print(f"  {{lang}}: {{count}} files")

if __name__ == '__main__':
    main()
```

Provide a 3-4 sentence summary.\
"""

# 100 synthetic chunks for embedding benchmark -----------------------------------

SAMPLE_CHUNKS = [
    f"def function_{i}(x: int, y: int) -> int:\n"
    f"    '''Compute result for case {i}.'''\n"
    f"    result = x * {i} + y\n"
    f"    return result\n"
    for i in range(100)
]


# ── helpers ──────────────────────────────────────────────────────────────────


async def check_ollama() -> bool:
    """Return True if the Ollama server is reachable."""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{OLLAMA_URL}/api/tags", timeout=5.0)
            return resp.status_code == 200
    except Exception:
        return False


async def available_models() -> list[str]:
    """Return the list of model names currently pulled in Ollama."""
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{OLLAMA_URL}/api/tags", timeout=5.0)
            if resp.status_code == 200:
                return [m["name"] for m in resp.json().get("models", [])]
    except Exception:
        pass
    return []


def model_available(name: str, pulled: list[str]) -> bool:
    """Check whether *name* matches any pulled model (prefix match)."""
    return any(name in m or m.startswith(name.split(":")[0]) for m in pulled)


# ── benchmarks ───────────────────────────────────────────────────────────────


async def benchmark_generate(model: str) -> dict:
    """Benchmark text generation (streaming) for one model."""
    print(f"  [{model}] warming up (loading into RAM)...")

    async with httpx.AsyncClient(timeout=httpx.Timeout(600.0)) as client:
        # warm-up: force model load
        await client.post(
            f"{OLLAMA_URL}/api/generate",
            json={"model": model, "prompt": "Hi", "stream": False,
                  "options": {"num_predict": 1}},
        )

        print(f"  [{model}] generating (~256 tokens)...")
        payload = {
            "model": model,
            "prompt": SUMMARIZATION_PROMPT,
            "stream": True,
            "options": {"num_predict": 256, "temperature": 0.3},
        }

        start = time.perf_counter()
        ttft: float | None = None
        full_response = ""
        eval_count = 0
        eval_duration_ns = 0
        prompt_eval_count = 0

        async with client.stream(
            "POST", f"{OLLAMA_URL}/api/generate", json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                token = data.get("response", "")
                if token and ttft is None:
                    ttft = time.perf_counter() - start
                full_response += token
                if data.get("done", False):
                    eval_count = data.get("eval_count", 0)
                    eval_duration_ns = data.get("eval_duration", 0)
                    prompt_eval_count = data.get("prompt_eval_count", 0)

        total = time.perf_counter() - start
        eval_s = eval_duration_ns / 1e9 if eval_duration_ns else total
        tok_s = eval_count / eval_s if eval_s > 0 else 0.0

        return {
            "model": model, "type": "generate",
            "ttft_s": ttft or 0.0, "total_s": total,
            "prompt_tokens": prompt_eval_count,
            "completion_tokens": eval_count,
            "tokens_per_sec": tok_s,
            "preview": (full_response[:120] + "...") if len(full_response) > 120 else full_response,
        }


async def benchmark_embed(model: str, chunks: list[str]) -> dict:
    """Benchmark embedding throughput for one model."""
    print(f"  [{model}] warming up...")

    async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as client:
        # warm-up
        await client.post(
            f"{OLLAMA_URL}/api/embed",
            json={"model": model, "input": ["hello"]},
        )

        print(f"  [{model}] embedding {len(chunks)} chunks...")
        batch_size = 25
        all_embeddings: list[list[float]] = []
        start = time.perf_counter()

        for i in range(0, len(chunks), batch_size):
            batch = chunks[i : i + batch_size]
            resp = await client.post(
                f"{OLLAMA_URL}/api/embed",
                json={"model": model, "input": batch},
            )
            resp.raise_for_status()
            all_embeddings.extend(resp.json().get("embeddings", []))

        total = time.perf_counter() - start
        ch_s = len(chunks) / total if total > 0 else 0.0
        dim = len(all_embeddings[0]) if all_embeddings else 0

        return {
            "model": model, "type": "embed",
            "total_s": total, "chunks": len(chunks),
            "chunks_per_sec": ch_s, "dimension": dim,
        }


# ── output ───────────────────────────────────────────────────────────────────


def print_results(results: list[dict]) -> None:
    """Print a formatted benchmark table and recommendation."""
    gen = [r for r in results if r["type"] == "generate"]
    emb = [r for r in results if r["type"] == "embed"]

    print()
    print("=" * 76)
    print("  BENCHMARK RESULTS")
    print("=" * 76)

    if gen:
        print()
        print(f"  {'Model':<24} {'TTFT (s)':>9} {'Total (s)':>10} "
              f"{'Tokens':>7} {'Tok/s':>7}")
        print("  " + "-" * 60)
        for r in gen:
            print(f"  {r['model']:<24} {r['ttft_s']:>9.2f} {r['total_s']:>10.2f} "
                  f"{r['completion_tokens']:>7} {r['tokens_per_sec']:>7.1f}")

    if emb:
        print()
        print(f"  {'Model':<24} {'Total (s)':>10} {'Chunks':>7} "
              f"{'Ch/s':>7} {'Dim':>5}")
        print("  " + "-" * 56)
        for r in emb:
            print(f"  {r['model']:<24} {r['total_s']:>10.2f} {r['chunks']:>7} "
                  f"{r['chunks_per_sec']:>7.1f} {r['dimension']:>5}")

    print()
    print("=" * 76)

    if len(gen) >= 2:
        best = max(gen, key=lambda r: r["tokens_per_sec"])
        other = min(gen, key=lambda r: r["tokens_per_sec"])
        print()
        print(f"  Highest throughput : {best['model']}  "
              f"({best['tokens_per_sec']:.1f} tok/s)")
        print(f"  Other              : {other['model']}  "
              f"({other['tokens_per_sec']:.1f} tok/s)")

        if best["model"] == "qwen2.5-coder:3b" and best["tokens_per_sec"] >= 3.0:
            print("\n  → Recommendation: qwen2.5-coder:3b  (acceptable throughput)")
        elif best["model"] == "qwen2.5-coder:1.5b":
            print("\n  → Recommendation: qwen2.5-coder:1.5b  (3b too slow on this HW)")
        else:
            print(f"\n  → Recommendation: {best['model']}")
    elif len(gen) == 1:
        r = gen[0]
        print(f"\n  Only model tested: {r['model']}  ({r['tokens_per_sec']:.1f} tok/s)")

    print()


# ── main ─────────────────────────────────────────────────────────────────────


async def main() -> None:
    print()
    print("=== GitHub Repository Analyzer — Model Benchmark ===")
    print()

    if not await check_ollama():
        print(f"ERROR: Ollama is not reachable at {OLLAMA_URL}")
        print("Start Ollama and try again.")
        sys.exit(1)

    pulled = await available_models()
    print(f"Pulled models: {pulled}")
    print()

    gen_models = [m for m in ["qwen2.5-coder:3b", "qwen2.5-coder:1.5b"]
                  if model_available(m, pulled)]
    emb_models = [m for m in ["nomic-embed-text"]
                  if model_available(m, pulled)]

    for missing in ({"qwen2.5-coder:3b", "qwen2.5-coder:1.5b"} - set(gen_models)):
        print(f"  SKIP {missing} — not pulled (ollama pull {missing})")
    for missing in ({"nomic-embed-text"} - set(emb_models)):
        print(f"  SKIP {missing} — not pulled (ollama pull {missing})")

    if not gen_models and not emb_models:
        print("\nERROR: No models available to benchmark.")
        sys.exit(1)

    results: list[dict] = []

    for model in gen_models:
        try:
            r = await benchmark_generate(model)
            results.append(r)
            print(f"  [{model}] done — {r['tokens_per_sec']:.1f} tok/s")
        except Exception as exc:
            print(f"  [{model}] ERROR: {exc}")
        print()

    for model in emb_models:
        try:
            r = await benchmark_embed(model, SAMPLE_CHUNKS)
            results.append(r)
            print(f"  [{model}] done — {r['chunks_per_sec']:.1f} ch/s")
        except Exception as exc:
            print(f"  [{model}] ERROR: {exc}")
        print()

    print_results(results)


if __name__ == "__main__":
    asyncio.run(main())

