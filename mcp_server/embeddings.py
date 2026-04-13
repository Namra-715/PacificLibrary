"""
Shared local embedding model using sentence-transformers.
Replaces Gemini embedding API — no API key required for embeddings.
"""
from sentence_transformers import SentenceTransformer
import numpy as np

_model = SentenceTransformer('all-MiniLM-L6-v2')


def embed(text: str, **kwargs) -> np.ndarray:
    """Embed text and return a normalized float32 numpy array."""
    return _model.encode(text, normalize_embeddings=True).astype(np.float32)
