"""
Run from project root after dropping files into library/public/ or library/private/:

    python ingest.py

Unchanged files (same MD5) are skipped automatically.
"""
import os
import sys
from pathlib import Path

_project_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _project_root)

from mcp_server import store
from mcp_server.ingest import md5, parse_file, chunk_text, embed_text
from mcp_server.store import get_all_document_filepaths, delete_document_by_filepath

LIBRARY_PATH = os.path.join(_project_root, "library")


def ingest():
    store.init_db()

    library_root = Path(LIBRARY_PATH)
    if not library_root.exists():
        print(f"Library path not found: {library_root}")
        sys.exit(1)

    ingested = 0
    skipped = 0
    errors = 0
    deleted = 0

    # Collect all file paths currently on disk
    disk_paths: set[str] = set()
    for permission in ("public", "private"):
        folder = library_root / permission
        if folder.exists():
            for fp in folder.rglob("*"):
                if fp.is_file():
                    disk_paths.add(str(fp))

    # Remove DB entries for files that no longer exist on disk
    for db_path in get_all_document_filepaths():
        if db_path not in disk_paths:
            delete_document_by_filepath(db_path)
            print(f"  ✗ removed {os.path.basename(db_path)} (deleted from disk)")
            deleted += 1

    for permission in ("public", "private"):
        folder = library_root / permission
        if not folder.exists():
            continue

        for filepath in sorted(folder.rglob("*")):
            if not filepath.is_file():
                continue

            filename = filepath.name
            file_hash = md5(str(filepath))

            # Check if already ingested with same hash
            existing = store.get_document_by_hash(file_hash)
            if existing:
                print(f"  ↷ skipped {filename} (unchanged)")
                skipped += 1
                continue

            # Parse
            text = parse_file(str(filepath))
            if text is None:
                errors += 1
                continue

            text = text.strip()
            if not text:
                print(f"  ⚠ empty file: {filename}")
                errors += 1
                continue

            # Chunk
            chunks = chunk_text(text)
            if not chunks:
                print(f"  ⚠ no chunks produced for {filename}")
                errors += 1
                continue

            # Store document record
            doc_id = store.insert_document(
                filename=filename,
                filepath=str(filepath),
                permission=permission,
                file_hash=file_hash,
                chunk_count=len(chunks),
            )

            # Embed and store chunks
            for i, chunk_text_str in enumerate(chunks):
                try:
                    embedding = embed_text(chunk_text_str)
                    token_estimate = len(chunk_text_str) // 4
                    store.insert_chunk(doc_id, filename, i, chunk_text_str, embedding, permission, token_estimate)
                except Exception as e:
                    print(f"  ✗ embed error on {filename} chunk {i}: {e}")
                    errors += 1
                    break

            print(f"  ✓ ingested {filename} → {len(chunks)} chunks ({permission})")
            ingested += 1

    print(f"\nIngested {ingested} new, skipped {skipped} unchanged, deleted {deleted}, {errors} errors")
    return {"ingested": ingested, "skipped": skipped, "deleted": deleted, "errors": errors}


if __name__ == "__main__":
    ingest()
