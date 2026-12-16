"""Application-level errors for input verification and orchestration boundaries."""

from __future__ import annotations


class InvalidAnalysisRequest(ValueError):
    """Fatal request-envelope or required-identity input-verification failure."""

    def __init__(self, errors: tuple[str, ...]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))
