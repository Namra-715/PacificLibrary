import numpy as np
from . import store
from .search import embed, cosine_similarity_batch

# Level 1: in-memory exact cache keyed by "{role}:{query_lower}"
_exact_cache: dict[str, list] = {}

# Level 3: chunk-level cache — stores retrieved chunks (text + embedding)
# so the search path can serve text without a DB round-trip.
# Key: chunk_id (int), Value: chunk dict including numpy embedding
_chunk_cache: dict[int, dict] = {}

# Embedding-only cache — stores ALL chunk embeddings for every role seen.
# Used so similarity scoring never requires a DB load after the first query.
# Key: role str ("public"/"admin"), Value: list of {id, embedding, permission, ...}
_embeddings_cache: dict[str, list] = {}


def _exact_key(query: str, role: str) -> str:
    return f"{role}:{query.strip().lower()}"


def lookup_exact(query: str, role: str) -> list | None:
    return _exact_cache.get(_exact_key(query, role))


def lookup_semantic(query: str, role: str, threshold: float = 0.92) -> list | None:
    query_vec = embed(query, task="retrieval_query")

    cached = store.get_cached_queries(role=role)
    if not cached:
        return None

    cached_vecs = np.array([c["embedding"] for c in cached])
    scores = cosine_similarity_batch(query_vec, cached_vecs)

    best_idx = int(np.argmax(scores))
    if scores[best_idx] >= threshold:
        store.increment_cache_hit(cached[best_idx]["id"])
        chunk_ids = cached[best_idx]["result_chunk_ids"]
        chunks = store.get_chunks_by_ids(chunk_ids)

        # Re-score each chunk against this query using the chunk cache embeddings,
        # then sort descending so the most relevant chunk is first.
        for chunk in chunks:
            cached_chunk = _chunk_cache.get(chunk["id"])
            if cached_chunk is not None:
                emb = cached_chunk["embedding"]
                norm_q = np.linalg.norm(query_vec)
                norm_c = np.linalg.norm(emb)
                if norm_q > 0 and norm_c > 0:
                    chunk["similarity"] = round(float(np.dot(query_vec, emb) / (norm_q * norm_c)), 4)

        chunks.sort(key=lambda x: x.get("similarity", 0), reverse=True)
        return chunks

    return None


def lookup(query: str, role: str) -> list | None:
    # Exact match is free; semantic costs one embed call
    return lookup_exact(query, role) or lookup_semantic(query, role)


def lookup_with_type(query: str, role: str) -> tuple[list | None, str | None]:
    """Returns (chunks, hit_type) where hit_type is 'exact', 'semantic', or None."""
    result = lookup_exact(query, role)
    if result is not None:
        return result, "exact"
    result = lookup_semantic(query, role)
    if result is not None:
        return result, "semantic"
    return None, None


def store_cache(query: str, role: str, chunks: list):
    key = _exact_key(query, role)
    _exact_cache[key] = chunks

    chunk_ids = [c["id"] for c in chunks if "id" in c]
    query_vec = embed(query, task="retrieval_query")
    store.store_cached_query(query, query_vec, role, chunk_ids)


def store_chunk(chunk_id: int, chunk_data: dict):
    """Cache a chunk with its embedding so future queries can reuse it."""
    _chunk_cache[chunk_id] = {
        "id": chunk_data["id"],
        "text": chunk_data["text"],
        "filename": chunk_data["filename"],
        "permission": chunk_data["permission"],
        "embedding": chunk_data["embedding"],  # numpy float32 array
        "token_estimate": chunk_data.get("token_estimate"),
        "chunk_index": chunk_data.get("chunk_index"),
    }


def get_cached_chunk_hits(
    query_vec: np.ndarray,
    role: str,
    k: int,
    exclude_ids: set,
    threshold: float = 0.60,
) -> list:
    """Return up to k cached chunks that score >= threshold for this query.

    A lower threshold than the semantic query cache (0.92) is intentional —
    we want partial reuse across different queries that share relevant chunks.
    """
    exclude_ids = exclude_ids or set()
    eligible = [
        c for c in _chunk_cache.values()
        if c["id"] not in exclude_ids
        and (role == "admin" or c["permission"] == "public")
    ]
    if not eligible:
        return []

    embeddings = np.array([c["embedding"] for c in eligible])
    scores = cosine_similarity_batch(query_vec, embeddings)
    top_indices = np.argsort(scores)[::-1]

    results = []
    for idx in top_indices:
        if scores[idx] < threshold or len(results) >= k:
            break
        chunk = eligible[idx]
        results.append({
            "id": chunk["id"],
            "text": chunk["text"],
            "filename": chunk["filename"],
            "permission": chunk["permission"],
            "similarity": round(float(scores[idx]), 4),
            "token_estimate": chunk["token_estimate"],
            "chunk_index": chunk["chunk_index"],
            "from_chunk_cache": True,
        })

    return results


def get_embeddings(role: str) -> list | None:
    return _embeddings_cache.get(role)


def set_embeddings(role: str, embeddings: list):
    _embeddings_cache[role] = embeddings


def clear():
    """Clear all cache: in-memory (exact, chunk, embeddings) and the persistent SQLite query_cache table."""
    _exact_cache.clear()
    _chunk_cache.clear()
    _embeddings_cache.clear()
    store.clear_query_cache()


def prewarm(search_fn):
    """Pre-load top 10 most-hit queries from audit history into the exact cache."""
    top_queries = store.get_top_queries(limit=10)
    warmed = 0
    for q in top_queries:
        query, role = q["query"], q["role"]
        if not lookup_exact(query, role):
            chunks = search_fn(query, role=role, k=4)
            if chunks:
                key = _exact_key(query, role)
                _exact_cache[key] = chunks
                warmed += 1
    print(f"Pre-warmed {warmed} queries from audit history")
