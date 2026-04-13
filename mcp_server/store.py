import sqlite3
import json
import numpy as np
import os
from datetime import datetime, date

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join(_project_root, "library.db"))


def get_conn():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY,
            filename TEXT NOT NULL,
            filepath TEXT NOT NULL,
            permission TEXT NOT NULL,
            file_hash TEXT NOT NULL,
            chunk_count INTEGER,
            ingested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY,
            document_id INTEGER REFERENCES documents(id),
            filename TEXT NOT NULL,
            chunk_index INTEGER NOT NULL,
            text TEXT NOT NULL,
            embedding BLOB NOT NULL,
            permission TEXT NOT NULL,
            token_estimate INTEGER
        );

        CREATE TABLE IF NOT EXISTS query_cache (
            id INTEGER PRIMARY KEY,
            query_text TEXT NOT NULL,
            query_embedding BLOB NOT NULL,
            role TEXT NOT NULL,
            result_chunk_ids TEXT NOT NULL,
            hit_count INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_hit_at TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            client_name TEXT NOT NULL,
            role TEXT NOT NULL,
            query TEXT NOT NULL,
            chunks_returned INTEGER,
            documents_accessed TEXT,
            cache_hit BOOLEAN DEFAULT FALSE,
            retrieval_ms INTEGER,
            method TEXT
        );
    """)
    conn.commit()
    conn.close()


def get_all_document_filepaths() -> list[str]:
    conn = get_conn()
    rows = conn.execute("SELECT filepath FROM documents").fetchall()
    conn.close()
    return [r[0] for r in rows]


def delete_document_by_filepath(filepath: str):
    conn = get_conn()
    conn.execute(
        "DELETE FROM chunks WHERE document_id IN (SELECT id FROM documents WHERE filepath = ?)",
        (filepath,)
    )
    conn.execute("DELETE FROM documents WHERE filepath = ?", (filepath,))
    conn.commit()
    conn.close()


def get_document_by_hash(file_hash: str):
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM documents WHERE file_hash = ?", (file_hash,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def insert_document(filename, filepath, permission, file_hash, chunk_count):
    conn = get_conn()
    cur = conn.cursor()
    # Remove old entry for this filepath if it exists (file changed)
    cur.execute("DELETE FROM chunks WHERE document_id IN (SELECT id FROM documents WHERE filepath = ?)", (filepath,))
    cur.execute("DELETE FROM documents WHERE filepath = ?", (filepath,))
    cur.execute(
        "INSERT INTO documents (filename, filepath, permission, file_hash, chunk_count) VALUES (?, ?, ?, ?, ?)",
        (filename, filepath, permission, file_hash, chunk_count)
    )
    doc_id = cur.lastrowid
    conn.commit()
    conn.close()
    return doc_id


def insert_chunk(document_id, filename, chunk_index, text, embedding: np.ndarray, permission, token_estimate):
    conn = get_conn()
    conn.execute(
        "INSERT INTO chunks (document_id, filename, chunk_index, text, embedding, permission, token_estimate) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (document_id, filename, chunk_index, text, embedding.tobytes(), permission, token_estimate)
    )
    conn.commit()
    conn.close()


def get_all_embeddings(role: str) -> list:
    """Load only the fields needed for similarity scoring — no text, no token data."""
    conn = get_conn()
    if role == "admin":
        rows = conn.execute("SELECT id, embedding, permission, filename, token_estimate, chunk_index FROM chunks").fetchall()
    else:
        rows = conn.execute("SELECT id, embedding, permission, filename, token_estimate, chunk_index FROM chunks WHERE permission = 'public'").fetchall()
    conn.close()
    result = []
    for row in rows:
        r = dict(row)
        r["embedding"] = np.frombuffer(r["embedding"], dtype=np.float32)
        result.append(r)
    return result


def get_all_chunks(role: str):
    conn = get_conn()
    if role == "admin":
        rows = conn.execute("SELECT * FROM chunks").fetchall()
    else:
        rows = conn.execute("SELECT * FROM chunks WHERE permission = 'public'").fetchall()
    conn.close()
    result = []
    for row in rows:
        r = dict(row)
        r["embedding"] = np.frombuffer(r["embedding"], dtype=np.float32)
        result.append(r)
    return result


def count_chunks(role: str) -> int:
    conn = get_conn()
    if role == "admin":
        count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    else:
        count = conn.execute("SELECT COUNT(*) FROM chunks WHERE permission = 'public'").fetchone()[0]
    conn.close()
    return count


def get_chunks_by_ids(chunk_ids: list):
    if not chunk_ids:
        return []
    conn = get_conn()
    placeholders = ",".join("?" * len(chunk_ids))
    rows = conn.execute(
        f"SELECT * FROM chunks WHERE id IN ({placeholders})", chunk_ids
    ).fetchall()
    conn.close()
    result = []
    for row in rows:
        r = dict(row)
        r.pop("embedding", None)
        result.append(r)
    return result


def get_cached_queries(role: str):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM query_cache WHERE role = ?", (role,)
    ).fetchall()
    conn.close()
    result = []
    for row in rows:
        r = dict(row)
        r["embedding"] = np.frombuffer(r["query_embedding"], dtype=np.float32)
        r["result_chunk_ids"] = json.loads(r["result_chunk_ids"])
        result.append(r)
    return result


def store_cached_query(query_text, query_embedding: np.ndarray, role, chunk_ids: list):
    conn = get_conn()
    conn.execute(
        "INSERT INTO query_cache (query_text, query_embedding, role, result_chunk_ids) VALUES (?, ?, ?, ?)",
        (query_text, query_embedding.tobytes(), role, json.dumps(chunk_ids))
    )
    conn.commit()
    conn.close()


def increment_cache_hit(cache_id: int):
    conn = get_conn()
    conn.execute(
        "UPDATE query_cache SET hit_count = hit_count + 1, last_hit_at = CURRENT_TIMESTAMP WHERE id = ?",
        (cache_id,)
    )
    conn.commit()
    conn.close()


def log_audit(client, role, query, chunks, cache_hit, retrieval_ms, method):
    docs = list({c["filename"] for c in chunks}) if chunks else []
    conn = get_conn()
    conn.execute(
        """INSERT INTO audit_log (client_name, role, query, chunks_returned, documents_accessed, cache_hit, retrieval_ms, method)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (client, role, query, len(chunks) if chunks else 0, json.dumps(docs), cache_hit, retrieval_ms, method)
    )
    conn.commit()
    conn.close()


def clear_query_cache():
    conn = get_conn()
    conn.execute("DELETE FROM query_cache")
    conn.commit()
    conn.close()


def clear_audit_log():
    conn = get_conn()
    conn.execute("DELETE FROM audit_log")
    conn.commit()
    conn.close()


def get_top_queries(limit=10):
    conn = get_conn()
    rows = conn.execute(
        """SELECT query, role, COUNT(*) as cnt FROM audit_log
           GROUP BY query, role ORDER BY cnt DESC LIMIT ?""",
        (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_all_documents(role: str):
    conn = get_conn()
    if role == "admin":
        rows = conn.execute("SELECT * FROM documents ORDER BY ingested_at DESC").fetchall()
    else:
        rows = conn.execute("SELECT * FROM documents WHERE permission = 'public' ORDER BY ingested_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_recent_audit(limit=50):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_dashboard_data():
    conn = get_conn()
    today = date.today().isoformat()

    total_today = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE DATE(timestamp) = ?", (today,)
    ).fetchone()[0]

    tools = conn.execute(
        "SELECT DISTINCT client_name FROM audit_log WHERE DATE(timestamp) = ?", (today,)
    ).fetchall()
    tools_connected = [r[0] for r in tools]

    docs_today = conn.execute(
        "SELECT COUNT(DISTINCT value) FROM audit_log, json_each(documents_accessed) WHERE DATE(timestamp) = ?", (today,)
    ).fetchone()[0]

    cache_rows = conn.execute(
        "SELECT cache_hit FROM audit_log WHERE DATE(timestamp) = ?", (today,)
    ).fetchall()
    total_cache = len(cache_rows)
    hits = sum(1 for r in cache_rows if r[0])
    hit_rate = round(hits / total_cache, 2) if total_cache > 0 else 0.0

    cached_ms = conn.execute(
        "SELECT AVG(retrieval_ms) FROM audit_log WHERE cache_hit = 1 AND DATE(timestamp) = ?", (today,)
    ).fetchone()[0]
    uncached_ms = conn.execute(
        "SELECT AVG(retrieval_ms) FROM audit_log WHERE cache_hit = 0 AND DATE(timestamp) = ?", (today,)
    ).fetchone()[0]

    recent = conn.execute(
        "SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT 50"
    ).fetchall()

    doc_access = conn.execute(
        """SELECT value as filename, COUNT(*) as access_count
           FROM audit_log, json_each(documents_accessed)
           GROUP BY value ORDER BY access_count DESC"""
    ).fetchall()

    tool_stats = conn.execute(
        """SELECT client_name, role, COUNT(*) as query_count, MAX(timestamp) as last_seen
           FROM audit_log GROUP BY client_name, role"""
    ).fetchall()

    cache_stats = conn.execute(
        "SELECT COUNT(*) as total, SUM(hit_count) as total_hits FROM query_cache"
    ).fetchone()

    top_cached = conn.execute(
        "SELECT query_text, hit_count FROM query_cache ORDER BY hit_count DESC LIMIT 10"
    ).fetchall()

    conn.close()

    return {
        "summary": {
            "total_queries_today": total_today,
            "tools_connected": tools_connected,
            "documents_accessed_today": docs_today,
            "cache_hit_rate_today": hit_rate,
            "avg_retrieval_ms_cached": round(cached_ms) if cached_ms else 0,
            "avg_retrieval_ms_uncached": round(uncached_ms) if uncached_ms else 0,
        },
        "recent_queries": [dict(r) for r in recent],
        "document_access_counts": [dict(r) for r in doc_access],
        "tool_stats": [dict(r) for r in tool_stats],
        "cache_stats": {
            "total_cached_queries": cache_stats[0] if cache_stats else 0,
            "total_hits": cache_stats[1] if cache_stats and cache_stats[1] else 0,
            "top_cached": [{"query": r[0], "hits": r[1]} for r in top_cached],
        },
    }


def get_metrics_data():
    conn = get_conn()
    today = date.today().isoformat()

    def percentile(values, p):
        if not values:
            return 0
        sorted_vals = sorted(values)
        idx = int(len(sorted_vals) * p / 100)
        return sorted_vals[min(idx, len(sorted_vals) - 1)]

    cached_latencies = [r[0] for r in conn.execute(
        "SELECT retrieval_ms FROM audit_log WHERE cache_hit = 1 AND retrieval_ms IS NOT NULL"
    ).fetchall()]
    uncached_latencies = [r[0] for r in conn.execute(
        "SELECT retrieval_ms FROM audit_log WHERE cache_hit = 0 AND retrieval_ms IS NOT NULL"
    ).fetchall()]

    cached_p50 = percentile(cached_latencies, 50)
    cached_p95 = percentile(cached_latencies, 95)
    uncached_p50 = percentile(uncached_latencies, 50)
    uncached_p95 = percentile(uncached_latencies, 95)
    speedup = round(uncached_p50 / cached_p50) if cached_p50 > 0 and uncached_p50 > 0 else 0

    hits_today = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE cache_hit = 1 AND DATE(timestamp) = ?", (today,)
    ).fetchone()[0]
    misses_today = conn.execute(
        "SELECT COUNT(*) FROM audit_log WHERE cache_hit = 0 AND DATE(timestamp) = ?", (today,)
    ).fetchone()[0]
    total_today = hits_today + misses_today
    hit_rate = round(hits_today / total_today, 2) if total_today > 0 else 0.0

    conn.close()

    return {
        "retrieval_latency": {
            "cached_p50_ms": cached_p50,
            "cached_p95_ms": cached_p95,
            "uncached_p50_ms": uncached_p50,
            "uncached_p95_ms": uncached_p95,
            "speedup_factor": speedup,
        },
        "cache_performance": {
            "hit_rate": hit_rate,
            "hits_today": hits_today,
            "misses_today": misses_today,
            "api_calls_saved": hits_today,
        },
    }
