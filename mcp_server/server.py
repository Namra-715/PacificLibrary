"""
Pacific Library MCP Server

Role is set at startup via environment variable — immutable per connection.
The calling tool cannot escalate its own permissions.

Usage:
    LIBRARY_ROLE=admin LIBRARY_CLIENT_NAME=claude-desktop python mcp_server/server.py
"""
import os
import sys
import time
import json

# Ensure project root is importable when running as script
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _project_root)


from mcp.server.fastmcp import FastMCP
from mcp_server import store, cache
from mcp_server.search import search as _search
from mcp_server.ingest import parse_file, chunk_text, embed_text, md5

ROLE = os.getenv("LIBRARY_ROLE", "public")
CLIENT_NAME = os.getenv("LIBRARY_CLIENT_NAME", "unknown")

store.init_db()

# Sync library folder to DB on every startup so any filesystem changes
# made while the MCP server was not running are picked up automatically.
# Redirect stdout to stderr during ingest — ingest prints progress lines
# which would corrupt the MCP JSON protocol if written to stdout.
from ingest import ingest as _run_ingest
import io, contextlib
with contextlib.redirect_stdout(sys.stderr):
    _run_ingest()

with contextlib.redirect_stdout(sys.stderr):
    cache.prewarm(_search)

mcp = FastMCP("pacific-library")


@mcp.tool()
def search(query: str, k: int = 4) -> list[dict]:
    """
    Semantic search over the library.
    Returns top-k chunks the current role is permitted to see.
    Each result: {text, filename, similarity, permission, chunk_id}
    Results are cached — repeated queries return instantly.
    """
    start = time.time()

    cached_result = cache.lookup(query, role=ROLE)
    if cached_result:
        retrieval_ms = int((time.time() - start) * 1000)
        store.log_audit(
            client=CLIENT_NAME, role=ROLE, query=query,
            chunks=cached_result, cache_hit=True,
            retrieval_ms=retrieval_ms, method="mcp"
        )
        return cached_result

    chunks = _search(query, role=ROLE, k=k)
    retrieval_ms = int((time.time() - start) * 1000)

    cache.store_cache(query, role=ROLE, chunks=chunks)
    store.log_audit(
        client=CLIENT_NAME, role=ROLE, query=query,
        chunks=chunks, cache_hit=False,
        retrieval_ms=retrieval_ms, method="mcp"
    )

    return chunks


@mcp.tool()
def add_document(filename: str, content: str, permission: str = "public") -> dict:
    """
    Add a document to the library programmatically.
    permission: "public" or "private"
    Returns: {chunk_count, document_id}
    """
    if permission not in ("public", "private"):
        permission = "public"
    if ROLE == "public" and permission == "private":
        raise ValueError("Permission denied: a public-role connection cannot add private documents.")

    import hashlib
    file_hash = hashlib.md5(content.encode()).hexdigest()
    chunks = chunk_text(content)

    doc_id = store.insert_document(
        filename=filename,
        filepath=f"programmatic/{filename}",
        permission=permission,
        file_hash=file_hash,
        chunk_count=len(chunks),
    )

    for i, chunk_text_str in enumerate(chunks):
        embedding = embed_text(chunk_text_str)
        token_estimate = len(chunk_text_str) // 4
        store.insert_chunk(doc_id, filename, i, chunk_text_str, embedding, permission, token_estimate)

    return {"chunk_count": len(chunks), "document_id": doc_id}


@mcp.tool()
def list_documents() -> list[dict]:
    """
    List all documents visible to the current role.
    Returns: [{filename, permission, chunk_count, ingested_at}]
    """
    docs = store.get_all_documents(role=ROLE)
    return [
        {
            "filename": d["filename"],
            "permission": d["permission"],
            "chunk_count": d["chunk_count"],
            "ingested_at": d["ingested_at"],
        }
        for d in docs
    ]


@mcp.tool()
def get_audit_log(limit: int = 50) -> list[dict]:
    """
    Return recent access events.
    Returns: [{timestamp, client, role, query, chunks_returned,
               documents_accessed, cache_hit, retrieval_ms}]
    """
    rows = store.get_recent_audit(limit=limit)
    return [
        {
            "timestamp": r["timestamp"],
            "client": r["client_name"],
            "role": r["role"],
            "query": r["query"],
            "chunks_returned": r["chunks_returned"],
            "documents_accessed": json.loads(r["documents_accessed"]) if r["documents_accessed"] else [],
            "cache_hit": bool(r["cache_hit"]),
            "retrieval_ms": r["retrieval_ms"],
        }
        for r in rows
    ]


if __name__ == "__main__":
    mcp.run()
