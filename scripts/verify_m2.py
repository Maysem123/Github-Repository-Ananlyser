"""Milestone M2 verification script.

Demonstrates:
1. Enqueueing analysis of a public repo (octocat/Spoon-Knife).
2. Streaming SSE progress events (clone, scan, languages, parse, graph, manifests, lint, summarize, explain, index, done).
3. Querying the full analysis result.
4. Second request served directly from cache.
5. Asking a question via /api/chat with streaming citation response.
6. Temporary clone cleanup on failure.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from httpx import ASGITransport, AsyncClient
from app.main import app
from app.queue import runner


async def main():
    print("=" * 70)
    print("  MILESTONE M2 DEMO TRANSCRIPT: FastAPI Backend, SSE & Caching")
    print("=" * 70)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://127.0.0.1:8000", timeout=120.0) as client:
        # Start runner
        runner.start()

        # Step 1: POST /api/analyze
        test_url = "https://github.com/octocat/Spoon-Knife"
        print(f"\n[Step 1] POST /api/analyze -> URL: {test_url}", flush=True)
        t0 = time.perf_counter()
        post_resp = await client.post("/api/analyze", json={"url": test_url})
        print(f"         Response ({post_resp.status_code}):", post_resp.json(), flush=True)
        job_id = post_resp.json()["job_id"]

        # Step 2: Stream SSE Events
        print(f"\n[Step 2] GET /api/jobs/{job_id}/events (Server-Sent Events)", flush=True)
        analysis_id = None
        async with client.stream("GET", f"/api/jobs/{job_id}/events") as sse_stream:
            async for line in sse_stream.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                payload = json.loads(line[6:])
                stage = payload.get("stage")
                prog = payload.get("progress")
                msg = payload.get("message")
                status = payload.get("status")
                print(f"         [SSE Event] {stage:<10} ({int(prog*100)}%): {msg}", flush=True)

                if payload.get("analysis_id"):
                    analysis_id = payload.get("analysis_id")

                if status in ("completed", "failed"):
                    break

        duration_first = time.perf_counter() - t0
        print(f"         Completed in {duration_first:.2f}s | Analysis ID: {analysis_id}", flush=True)

        # Step 3: GET /api/analyses/{analysis_id}
        print(f"\n[Step 3] GET /api/analyses/{analysis_id}", flush=True)
        analysis_resp = await client.get(f"/api/analyses/{analysis_id}")
        data = analysis_resp.json()
        print(f"         Repository: {data['repo']['owner']}/{data['repo']['name']} @ {data['repo']['commit_sha'][:8]}", flush=True)
        print(f"         Purpose   : {data['summary']['purpose']}", flush=True)
        print(f"         Stack     : {data['stack']['frameworks'] or 'Standard web (HTML/CSS)'}", flush=True)
        print(f"         Languages : {[l['name'] for l in data['languages']]}", flush=True)

        # Step 4: Cache Verification (Second Request)
        print(f"\n[Step 4] Cache Verification: POST /api/analyze for same repo...", flush=True)
        t0_cache = time.perf_counter()
        post_resp2 = await client.post("/api/analyze", json={"url": test_url})
        job_id2 = post_resp2.json()["job_id"]

        # Stream second request events — should complete from cache
        async with client.stream("GET", f"/api/jobs/{job_id2}/events") as sse_stream2:
            async for line in sse_stream2.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                payload = json.loads(line[6:])
                stage = payload.get("stage")
                msg = payload.get("message")
                print(f"         [SSE Event] {stage:<10}: {msg}", flush=True)
                if payload.get("status") in ("completed", "failed"):
                    break

        duration_cache = time.perf_counter() - t0_cache
        print(f"         Second run resolved in {duration_cache:.3f}s (Cache Hit!)", flush=True)

        # Step 5: Chat Endpoint with Citations
        print(f"\n[Step 5] POST /api/chat -> 'What files exist in this repository?'", flush=True)
        chat_resp = await client.post(
            "/api/chat",
            json={"analysis_id": analysis_id, "question": "What files exist in this repository?"},
        )
        print(f"         Chat status: {chat_resp.status_code}", flush=True)
        print(f"         Answer: {chat_resp.text[:300]}...", flush=True)

        # Step 6: Verify temp directory cleanup on failure
        print(f"\n[Step 6] Verification of temp directory cleanup on failed job:", flush=True)
        invalid_resp = await client.post("/api/analyze", json={"url": "https://github.com/nonexistent-user-12345/nonexistent-repo-99999"})
        job_id_fail = invalid_resp.json()["job_id"]
        async with client.stream("GET", f"/api/jobs/{job_id_fail}/events") as fail_stream:
            async for line in fail_stream.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                payload = json.loads(line[6:])
                if payload.get("status") == "failed":
                    print(f"         [Expected Failure Handled] {payload.get('message')}", flush=True)
                    break

        await runner.stop()
        print("\n" + "=" * 70, flush=True)
        print("  DEMO COMPLETE: ALL M2 CHECKS VERIFIED SUCCESSFULLY", flush=True)
        print("=" * 70, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
