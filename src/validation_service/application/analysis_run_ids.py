"""Service-owned Analysis Run ID generation."""

from __future__ import annotations

from uuid import uuid4


class UuidAnalysisRunIdGenerator:
    """Mint an independent Analysis Run ID using UUID4."""

    def next_run_id(self) -> str:
        return f"run-{uuid4()}"


__all__ = ["UuidAnalysisRunIdGenerator"]
