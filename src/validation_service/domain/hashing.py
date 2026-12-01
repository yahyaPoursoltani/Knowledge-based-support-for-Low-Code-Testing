"""Deterministic artifact/content hashing shared by core and adapters."""

from __future__ import annotations

import hashlib


def sha256_content_hash(content: str) -> str:
    """Return the SHA-256 hex digest of exact UTF-8 artifact content."""
    if not isinstance(content, str):
        raise TypeError("artifact content must be a string")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


__all__ = ["sha256_content_hash"]
