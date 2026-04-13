"""
Ingest module: parse text from various file types.
Used by both ingest.py (root) and the add_document MCP tool.
"""
import hashlib
import re
import numpy as np
import os
from .embeddings import embed as _embed_local


def md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_file(filepath: str) -> str | None:
    ext = os.path.splitext(filepath)[1].lower()
    if ext in (".txt", ".md"):
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    elif ext == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(filepath)
            return "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as e:
            print(f"  ⚠ Could not parse PDF {filepath}: {e}")
            return None
    elif ext == ".docx":
        try:
            import docx
            doc = docx.Document(filepath)
            return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception as e:
            print(f"  ⚠ Could not parse DOCX {filepath}: {e}")
            return None
    else:
        print(f"  ⚠ Skipping unsupported file type: {filepath}")
        return None


def chunk_text(text: str) -> list[str]:
    """
    Chunk strategy:
    1. Split on double newlines (paragraphs)
    2. If paragraph > 800 chars, split at sentence boundaries
    3. Skip fragments < 20 chars
    Target: ~200 tokens (~800 chars) per chunk
    """
    paragraphs = re.split(r"\n\n+", text)
    chunks = []

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
        if len(para) <= 800:
            if len(para) >= 20:
                chunks.append(para)
        else:
            # Split at sentence boundaries
            sentences = re.split(r"(?<=[.!?])\s+", para)
            current = ""
            for sentence in sentences:
                if len(current) + len(sentence) + 1 <= 800:
                    current = (current + " " + sentence).strip() if current else sentence
                else:
                    if len(current) >= 20:
                        chunks.append(current)
                    current = sentence
            if len(current) >= 20:
                chunks.append(current)

    return chunks


def embed_text(text: str) -> np.ndarray:
    return _embed_local(text)
