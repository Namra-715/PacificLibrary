"""
Pacific Library FastAPI Backend

Endpoints:
  GET  /search                  - semantic search with role + k params
  POST /query/agentic           - iterative retrieval LLM answer
  POST /query/agentic/extend    - add 5 more chunks to an existing answer
  GET  /dashboard               - summary stats + live access feed
  GET  /metrics                 - latency percentiles, cache performance
"""
import os
import sys
import time
import json
import threading
from contextlib import asynccontextmanager

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from ingest import ingest as _run_ingest

from google import genai
from fastapi import FastAPI, Query, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from mcp_server import store
from mcp_server import cache
from mcp_server.search import search as _search, search_with_vec as _search_with_vec, embed as _embed
from mcp_server.store import get_all_embeddings as _get_all_embeddings

_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))


def _generate(prompt: str) -> tuple[str, int, int]:
    """Call Gemini and return (text, input_tokens, output_tokens)."""
    response = _client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    text = response.text
    input_tokens = response.usage_metadata.prompt_token_count
    output_tokens = response.usage_metadata.candidates_token_count
    return text, input_tokens, output_tokens

store.init_db()


@asynccontextmanager
async def lifespan(app):
    # ── Startup ──────────────────────────────────────────────────────────────
    stats = _run_ingest()
    if stats["ingested"] > 0 or stats.get("deleted", 0) > 0:
        print(f"[startup] ingested {stats['ingested']} new, deleted {stats.get('deleted', 0)} removed")
    else:
        print(f"[startup] library up to date ({stats['skipped']} files unchanged)")

    cache.prewarm(_search)

    # Start file watcher
    observer = None
    try:
        from watchdog.observers import Observer
        from watchdog.events import FileSystemEventHandler

        class _Handler(FileSystemEventHandler):
            def __init__(self):
                super().__init__()
                self._timer: threading.Timer | None = None
                self._lock = threading.Lock()

            def _schedule(self):
                with self._lock:
                    if self._timer:
                        self._timer.cancel()
                    self._timer = threading.Timer(1.0, self._do_ingest)
                    self._timer.start()

            def _do_ingest(self):
                stats = _run_ingest()
                if stats["ingested"] > 0 or stats.get("deleted", 0) > 0:
                    cache.clear()
                    print(f"[watcher] ingested {stats['ingested']} new, deleted {stats.get('deleted', 0)}, cache cleared")
                elif stats.get("errors", 0) > 0:
                    print(f"[watcher] ingest errors: {stats['errors']}")

            def on_created(self, event):
                if not event.is_directory:
                    self._schedule()

            def on_modified(self, event):
                if not event.is_directory:
                    self._schedule()

            def on_deleted(self, event):
                if not event.is_directory:
                    self._schedule()

        library_path = os.path.abspath(os.getenv("LIBRARY_PATH", "./library"))
        observer = Observer()
        observer.schedule(_Handler(), library_path, recursive=True)
        observer.start()
        print(f"[watcher] watching {library_path}")
    except ImportError:
        print("[watcher] watchdog not installed — auto-ingest disabled (pip install watchdog)")

    yield

    # ── Shutdown ─────────────────────────────────────────────────────────────
    if observer:
        observer.stop()
        observer.join()


app = FastAPI(title="Pacific Library API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request models ──────────────────────────────────────────────────────────

class QueryRequest(BaseModel):
    query: str
    role: str = "public"


# ── Helpers ─────────────────────────────────────────────────────────────────

def format_chunks(chunks: list) -> str:
    parts = []
    for i, c in enumerate(chunks, 1):
        parts.append(f"[Chunk {i} — {c['filename']}]\n{c['text']}")
    return "\n\n".join(parts)


def _get_or_search(query: str, role: str, k: int = 4, exclude_ids: set = None):
    """Check cache first, then do a fresh search (cache-aware)."""
    exclude_ids = exclude_ids or set()
    if not exclude_ids:
        cached = cache.lookup(query, role=role)
        if cached:
            return cached, True
    chunks = _search(query, role=role, k=k, exclude_ids=exclude_ids)
    return chunks, False


# ── GET /search ──────────────────────────────────────────────────────────────

@app.get("/search")
def search_endpoint(
    query: str = Query(...),
    role: str = Query("public"),
    k: int = Query(5),
):
    start = time.time()

    cached_result, cache_hit_type = cache.lookup_with_type(query, role=role)
    if cached_result:
        retrieval_ms = int((time.time() - start) * 1000)
        store.log_audit(
            client="web-search", role=role, query=query,
            chunks=cached_result, cache_hit=True,
            retrieval_ms=retrieval_ms, method="search-ui",
        )
        return {
            "chunks": cached_result[:k],
            "cache_hit": True,
            "cache_hit_type": cache_hit_type,
            "retrieval_ms": retrieval_ms,
            "total_chunks_available": store.count_chunks(role),
            "chunks_returned": min(k, len(cached_result)),
        }

    chunks = _search(query, role=role, k=k)
    retrieval_ms = int((time.time() - start) * 1000)

    cache.store_cache(query, role=role, chunks=chunks)
    store.log_audit(
        client="web-search", role=role, query=query,
        chunks=chunks, cache_hit=False,
        retrieval_ms=retrieval_ms, method="search-ui",
    )

    chunk_cache_hits = sum(1 for c in chunks if c.get("from_chunk_cache"))
    return {
        "chunks": chunks,
        "cache_hit": False,
        "chunk_cache_hits": chunk_cache_hits,
        "retrieval_ms": retrieval_ms,
        "total_chunks_available": store.count_chunks(role),
        "chunks_returned": len(chunks),
    }


# ── POST /query/agentic ──────────────────────────────────────────────────────

@app.post("/query/agentic")
def query_agentic(req: QueryRequest):
    start_total = time.time()

    retrieved_ids: set = set()
    all_chunks: list = []
    rounds: list = []
    total_input_tokens = 0
    total_output_tokens = 0
    total_chunks_available = store.count_chunks(role=req.role)

    retrieval_start = time.time()

    # KNOWN LIMITATION: The agent cannot verify whether unseen chunks
    # would materially change the answer. We mitigate this by:
    # 1. Telling the agent the total chunk count so it knows how much it hasn't seen
    # 2. Using similarity scores so only relevant chunks surface first
    # 3. Hard cap at 10 chunks to prevent infinite loops
    # This is a fundamental open problem in retrieval systems.

    cache_hit = False
    initial_cached = cache.lookup(req.query, role=req.role)
    if initial_cached:
        all_chunks = initial_cached
        retrieved_ids = {c["id"] for c in all_chunks if "id" in c}
        cache_hit = True

    if not cache_hit:
        # Embed query once. Use the embedding cache for scoring — populated
        # from DB on first query, then purely in-memory on every subsequent one.
        query_vec = _embed(req.query, task="retrieval_query")
        all_db_chunks = cache.get_embeddings(req.role)
        if all_db_chunks is None:
            all_db_chunks = _get_all_embeddings(req.role)
            cache.set_embeddings(req.role, all_db_chunks)

        first_round = True
        while True:
            k = 5 if first_round else 2
            new_chunks = _search_with_vec(
                query_vec, all_db_chunks, req.role, k=k, exclude_ids=retrieved_ids
            )
            first_round = False

            if not new_chunks:
                break

            retrieved_ids.update(c["id"] for c in new_chunks)
            all_chunks.extend(new_chunks)

            sufficiency_prompt = f"""Question: {req.query}

Total chunks in library: {total_chunks_available}
Chunks retrieved so far: {len(all_chunks)} of {total_chunks_available}

Context retrieved:
{format_chunks(all_chunks)}

Can you answer the question completely with only the above context?
Reply ONLY with valid JSON (no markdown, no code block):
{{"sufficient": true or false, "missing": "what is still needed or empty string"}}"""

            raw, round_input_tokens, round_output_tokens = _generate(sufficiency_prompt)
            raw = raw.strip()
            # Strip markdown code fences if present
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()

            try:
                decision = json.loads(raw)
            except Exception:
                decision = {"sufficient": False, "missing": "parse error"}

            total_input_tokens += round_input_tokens
            total_output_tokens += round_output_tokens

            round_chunk_cache_hits = sum(1 for c in new_chunks if c.get("from_chunk_cache"))
            rounds.append({
                "round_number": len(rounds) + 1,
                "chunks": new_chunks,
                "chunk_cache_hits": round_chunk_cache_hits,
                "decision": decision,
                "input_tokens": round_input_tokens,
                "output_tokens": round_output_tokens,
            })

            if decision.get("sufficient") or len(all_chunks) >= 15:
                break

    retrieval_ms = int((time.time() - retrieval_start) * 1000)

    if not cache_hit:
        cache.store_cache(req.query, role=req.role, chunks=all_chunks)

    # Compute what full-context (naive) would cost — sum of all chunk token estimates
    _all_embs = cache.get_embeddings(req.role)
    if _all_embs is None:
        _all_embs = _get_all_embeddings(req.role)
        cache.set_embeddings(req.role, _all_embs)
    naive_token_equivalent = sum(c.get("token_estimate") or 0 for c in _all_embs)

    # Final answer
    llm_start = time.time()
    final_prompt = f"""Answer this question using ONLY the provided context.

Question: {req.query}

Context:
{format_chunks(all_chunks)}

Provide a complete, accurate answer based only on the above."""

    final_answer, final_input_tokens, final_output_tokens = _generate(final_prompt)
    llm_ms = int((time.time() - llm_start) * 1000)
    total_ms = int((time.time() - start_total) * 1000)

    total_input_tokens += final_input_tokens
    total_output_tokens += final_output_tokens

    store.log_audit(
        client="web-demo", role=req.role, query=req.query,
        chunks=all_chunks, cache_hit=cache_hit,
        retrieval_ms=retrieval_ms, method="agentic",
    )

    total_chunk_cache_hits = sum(r.get("chunk_cache_hits", 0) for r in rounds)
    return {
        "answer": final_answer,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "retrieval_ms": retrieval_ms,
        "llm_ms": llm_ms,
        "total_ms": total_ms,
        "cache_hit": cache_hit,
        "chunk_cache_hits": total_chunk_cache_hits,
        "rounds": rounds,
        "final_input_tokens": final_input_tokens,
        "final_output_tokens": final_output_tokens,
        "retrieved_chunk_ids": list(retrieved_ids),
        "total_chunks_available": total_chunks_available,
        "naive_token_equivalent": naive_token_equivalent,
    }


# ── POST /query/agentic/extend ───────────────────────────────────────────────

class ExtendRequest(BaseModel):
    query: str
    role: str = "public"
    previous_chunk_ids: list[int] = []


@app.post("/query/agentic/extend")
def query_agentic_extend(req: ExtendRequest):
    start = time.time()

    # Re-fetch the chunks already retrieved so we can include them in the final prompt
    prev_chunks = store.get_chunks_by_ids(req.previous_chunk_ids) if req.previous_chunk_ids else []

    # Embed query and fetch 5 new chunks, excluding already-retrieved ones
    query_vec = _embed(req.query, task="retrieval_query")
    all_db_chunks = cache.get_embeddings(req.role)
    if all_db_chunks is None:
        all_db_chunks = _get_all_embeddings(req.role)
        cache.set_embeddings(req.role, all_db_chunks)

    new_chunks = _search_with_vec(
        query_vec, all_db_chunks, req.role, k=5,
        exclude_ids=set(req.previous_chunk_ids),
    )

    all_chunks = prev_chunks + new_chunks

    llm_start = time.time()
    prompt = f"""Answer this question using ONLY the provided context.

Question: {req.query}

Context:
{format_chunks(all_chunks)}

Provide a complete, accurate answer based only on the above."""

    answer, input_tokens, output_tokens = _generate(prompt)
    llm_ms = int((time.time() - llm_start) * 1000)
    total_ms = int((time.time() - start) * 1000)

    store.log_audit(
        client="web-demo", role=req.role, query=req.query,
        chunks=all_chunks, cache_hit=False,
        retrieval_ms=int((llm_start - start) * 1000), method="agentic-extend",
    )

    return {
        "answer": answer,
        "new_chunks": new_chunks,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "llm_ms": llm_ms,
        "total_ms": total_ms,
    }


# ── POST /ingest ─────────────────────────────────────────────────────────────

@app.post("/ingest")
def ingest_endpoint():
    stats = _run_ingest()
    if stats["ingested"] > 0 or stats.get("deleted", 0) > 0:
        cache.clear()
    return stats


# ── POST /upload ──────────────────────────────────────────────────────────────

ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}

@app.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    permission: str = Form(...),
):
    if permission not in ("public", "private"):
        raise HTTPException(status_code=400, detail="permission must be 'public' or 'private'")

    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{suffix}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    library_path = os.path.abspath(os.getenv("LIBRARY_PATH", "./library"))
    dest_dir = os.path.join(library_path, permission)
    os.makedirs(dest_dir, exist_ok=True)
    dest_path = os.path.join(dest_dir, file.filename)

    contents = await file.read()
    with open(dest_path, "wb") as f:
        f.write(contents)

    # Watcher will auto-ingest, but also trigger immediately so the caller
    # gets confirmation that the file was processed.
    stats = _run_ingest()
    if stats["ingested"] > 0 or stats.get("deleted", 0) > 0:
        cache.clear()

    return {
        "ok": True,
        "filename": file.filename,
        "permission": permission,
        "path": dest_path,
        "ingested": stats["ingested"],
    }


# ── GET /library/files ───────────────────────────────────────────────────────

@app.get("/library/files")
def library_files():
    conn = store.get_conn()
    rows = conn.execute(
        "SELECT id, filename, filepath, permission, chunk_count, ingested_at FROM documents ORDER BY permission, filename"
    ).fetchall()
    conn.close()
    return {"files": [dict(r) for r in rows]}


# ── GET /library/preview ──────────────────────────────────────────────────────

@app.get("/library/preview")
def library_preview(doc_id: int = Query(...)):
    from mcp_server.ingest import parse_file as _parse_file
    conn = store.get_conn()
    row = conn.execute("SELECT filepath, filename FROM documents WHERE id = ?", (doc_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")

    library_root = os.path.abspath(os.getenv("LIBRARY_PATH", "./library"))
    abs_path = os.path.abspath(row["filepath"])
    if not abs_path.startswith(library_root):
        raise HTTPException(status_code=403, detail="Access denied")
    if not os.path.exists(abs_path):
        raise HTTPException(status_code=404, detail="File not found on disk")

    text = _parse_file(abs_path)
    if text is None:
        raise HTTPException(status_code=400, detail="Could not parse file")
    return {"filename": row["filename"], "text": text}


# ── PATCH /library/file ───────────────────────────────────────────────────────

class PermissionUpdate(BaseModel):
    permission: str

@app.patch("/library/file")
def library_update_permission(doc_id: int = Query(...), body: PermissionUpdate = None):
    if body.permission not in ("public", "private"):
        raise HTTPException(status_code=400, detail="permission must be 'public' or 'private'")

    conn = store.get_conn()
    row = conn.execute("SELECT filepath, filename FROM documents WHERE id = ?", (doc_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")

    library_root = os.path.abspath(os.getenv("LIBRARY_PATH", "./library"))
    abs_src = os.path.abspath(row["filepath"])
    if not abs_src.startswith(library_root):
        raise HTTPException(status_code=403, detail="Access denied")

    dest_dir = os.path.join(library_root, body.permission)
    os.makedirs(dest_dir, exist_ok=True)
    abs_dest = os.path.join(dest_dir, row["filename"])

    if abs_src == abs_dest:
        return {"ok": True, "filename": row["filename"], "permission": body.permission}

    import shutil
    shutil.move(abs_src, abs_dest)

    stats = _run_ingest()
    if stats["ingested"] > 0 or stats.get("deleted", 0) > 0:
        cache.clear()

    return {"ok": True, "filename": row["filename"], "permission": body.permission}


# ── DELETE /library/file ──────────────────────────────────────────────────────

@app.delete("/library/file")
def library_delete_file(doc_id: int = Query(...)):
    conn = store.get_conn()
    row = conn.execute("SELECT filepath, filename FROM documents WHERE id = ?", (doc_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Document not found")

    library_root = os.path.abspath(os.getenv("LIBRARY_PATH", "./library"))
    abs_path = os.path.abspath(row["filepath"])
    if not abs_path.startswith(library_root):
        raise HTTPException(status_code=403, detail="Access denied")

    if os.path.exists(abs_path):
        os.remove(abs_path)

    # Sync DB immediately (watcher will also fire but this confirms in the response)
    stats = _run_ingest()
    if stats["ingested"] > 0 or stats.get("deleted", 0) > 0:
        cache.clear()

    return {"ok": True, "filename": row["filename"], "deleted": stats.get("deleted", 0)}


# ── POST /cache/clear ────────────────────────────────────────────────────────

@app.post("/cache/clear")
def clear_cache():
    cache.clear()
    return {"ok": True, "message": "In-memory cache cleared (exact + chunk)."}


# ── GET /dashboard ────────────────────────────────────────────────────────────

@app.get("/dashboard")
def dashboard():
    return store.get_dashboard_data()


# ── POST /dashboard/reset ─────────────────────────────────────────────────────

@app.post("/dashboard/reset")
def dashboard_reset():
    store.clear_audit_log()
    cache.clear()
    return {"ok": True}


# ── GET /metrics ──────────────────────────────────────────────────────────────

@app.get("/metrics")
def metrics():
    return store.get_metrics_data()
