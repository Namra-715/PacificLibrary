def filter_chunks(chunks: list, role: str) -> list:
    """Filter chunks based on role permissions.
    - public: can only see public chunks
    - admin: can see all chunks
    """
    if role == "admin":
        return chunks
    return [c for c in chunks if c.get("permission") == "public"]


def can_access(permission: str, role: str) -> bool:
    if role == "admin":
        return True
    return permission == "public"
