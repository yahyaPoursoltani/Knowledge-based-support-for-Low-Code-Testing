"""Application-owned UKG persistence contracts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from validation_service.domain.artifacts import Diagnostic
from validation_service.domain.graph import UkgGraph, UkgVersion


class UkgPersistenceOutcome(StrEnum):
    """Whether a UKG version was newly stored or already existed."""

    CREATED = "created"
    REUSED = "reused"


@dataclass(frozen=True, slots=True)
class UkgPersistenceResult:
    """Result of persisting one immutable UKG version."""

    ukg_version: UkgVersion
    outcome: UkgPersistenceOutcome
    diagnostics: tuple[Diagnostic, ...] = ()


class UkgPersistenceError(RuntimeError):
    """Explicit UKG persistence, conflict, or retrieval integrity failure."""


class UkgRepositoryPort(Protocol):
    """Application-owned repository boundary for immutable versioned UKGs."""

    def save(self, ukg: UkgGraph) -> UkgPersistenceResult: ...

    def get(self, version_id: str) -> UkgGraph | None: ...


__all__ = [
    "UkgPersistenceError",
    "UkgPersistenceOutcome",
    "UkgPersistenceResult",
    "UkgRepositoryPort",
]
