import numpy as np
import os
from . import store
from .embeddings import embed


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def cosine_similarity_batch(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1)
    query_norm = np.linalg.norm(query_vec)
    if query_norm == 0:
        return np.zeros(len(matrix))
    safe_norms = np.where(norms == 0, 1e-10, norms)
    return (matrix @ query_vec) / (safe_norms * query_norm)


def search_with_vec(
    query_vec: np.ndarray,
    all_chunks: list,
    role: str,
    k: int = 4,
    exclude_ids: set = None,
) -> list:
    """
    Search over pre-loaded chunks using a pre-computed query vector.
    Used by the agentic loop so the query is embedded once and chunks are
    loaded from DB once — each round is pure in-memory cosine similarity.

    Does NOT use the chunk text cache to fill slots — that would corrupt
    ordering by displacing globally higher-scoring chunks. The embedding
    cache is used for scoring; text is fetched only for the top-k results.
    """
    from . import cache as _cache

    exclude_ids = exclude_ids or set()
    candidates = [c for c in all_chunks if c["id"] not in exclude_ids]

    if not candidates:
        return []

    emb_matrix = np.array([c["embedding"] for c in candidates])
    scores = cosine_similarity_batch(query_vec, emb_matrix)
    top_indices = np.argsort(scores)[::-1][:k]

    top_ids = [candidates[i]["id"] for i in top_indices]
    top_scores = {candidates[i]["id"]: float(scores[i]) for i in top_indices}
    emb_lookup = {c["id"]: c["embedding"] for c in candidates}

    # Serve text from chunk cache; fetch only missing IDs from DB
    results = []
    missing_ids = []
    for chunk_id in top_ids:
        cached = _cache._chunk_cache.get(chunk_id)
        if cached:
            results.append({
                "id": cached["id"],
                "text": cached["text"],
                "filename": cached["filename"],
                "permission": cached["permission"],
                "similarity": round(top_scores[chunk_id], 4),
                "token_estimate": cached.get("token_estimate"),
                "chunk_index": cached.get("chunk_index"),
            })
        else:
            missing_ids.append(chunk_id)

    if missing_ids:
        db_chunks = store.get_chunks_by_ids(missing_ids)
        for chunk in db_chunks:
            chunk_with_emb = {**chunk, "embedding": emb_lookup.get(chunk["id"])}
            if chunk_with_emb["embedding"] is not None:
                _cache.store_chunk(chunk["id"], chunk_with_emb)
            results.append({
                "id": chunk["id"],
                "text": chunk["text"],
                "filename": chunk["filename"],
                "permission": chunk["permission"],
                "similarity": round(top_scores[chunk["id"]], 4),
                "token_estimate": chunk.get("token_estimate"),
                "chunk_index": chunk.get("chunk_index"),
            })

    results.sort(key=lambda x: x["similarity"], reverse=True)
    return results


def search(query: str, role: str, k: int = 4, exclude_ids: set = None) -> list:
    """
    Semantic search over chunks visible to role.

    Flow:
    1. Embed query (1 API call, unavoidable).
    2. Score ALL chunk embeddings in memory — embeddings are cached after the
       first query so the DB is never hit again just for scoring.
    3. Identify top-k chunk IDs.
    4. Serve text from the chunk cache where possible.
    5. Fetch only the remaining IDs from the DB.

    This means after the first query the only DB work is fetching text for
    the small number of top-k chunks not already in the text cache.
    """
    from . import cache as _cache

    exclude_ids = exclude_ids or set()
    query_vec = embed(query, task="retrieval_query")

    # ── Step 1: get all embeddings (DB only on first call per role) ─────────
    all_embeddings = _cache.get_embeddings(role)
    if all_embeddings is None:
        all_embeddings = store.get_all_embeddings(role)
        _cache.set_embeddings(role, all_embeddings)

    # ── Step 2: score in memory, find top-k IDs ─────────────────────────────
    candidates = [e for e in all_embeddings if e["id"] not in exclude_ids]
    if not candidates:
        return []

    emb_matrix = np.array([c["embedding"] for c in candidates])
    scores = cosine_similarity_batch(query_vec, emb_matrix)
    top_indices = np.argsort(scores)[::-1][:k]

    top_ids = [candidates[i]["id"] for i in top_indices]
    top_scores = {candidates[i]["id"]: float(scores[i]) for i in top_indices}

    # ── Step 3: serve from chunk text cache, fetch rest from DB ─────────────
    results = []
    missing_ids = []

    for chunk_id in top_ids:
        cached = _cache._chunk_cache.get(chunk_id)
        if cached:
            results.append({
                "id": cached["id"],
                "text": cached["text"],
                "filename": cached["filename"],
                "permission": cached["permission"],
                "similarity": round(top_scores[chunk_id], 4),
                "token_estimate": cached.get("token_estimate"),
                "chunk_index": cached.get("chunk_index"),
                "from_chunk_cache": True,
            })
        else:
            missing_ids.append(chunk_id)

    if missing_ids:
        # Fetch text for uncached chunks; look up their embeddings from the
        # embedding cache so we can fully populate _chunk_cache for next time.
        emb_lookup = {e["id"]: e["embedding"] for e in all_embeddings}
        db_chunks = store.get_chunks_by_ids(missing_ids)
        for chunk in db_chunks:
            chunk_with_emb = {**chunk, "embedding": emb_lookup.get(chunk["id"])}
            if chunk_with_emb["embedding"] is not None:
                _cache.store_chunk(chunk["id"], chunk_with_emb)
            results.append({
                "id": chunk["id"],
                "text": chunk["text"],
                "filename": chunk["filename"],
                "permission": chunk["permission"],
                "similarity": round(top_scores[chunk["id"]], 4),
                "token_estimate": chunk.get("token_estimate"),
                "chunk_index": chunk.get("chunk_index"),
            })

    results.sort(key=lambda x: x["similarity"], reverse=True)
    return results
