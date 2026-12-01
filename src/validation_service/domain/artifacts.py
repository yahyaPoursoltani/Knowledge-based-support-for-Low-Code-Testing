"""Pure artifact, identity, and provenance records.

These records are framework-independent. They do not parse artifacts and do not
contain Neo4j, FastAPI, or parser-specific types.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ArtifactKind(StrEnum):
    """External artifact families accepted by the service."""

    BPMN = "bpmn"
    SCENARIO = "scenario"
    TEST_CASE = "test_case"
    EXECUTION_OBSERVATION = "execution_observation"


class ArtifactProcessingStatus(StrEnum):
    """How far a supplied artifact progressed through processing."""

    SUPPLIED = "supplied"
    PARSED = "parsed"
    GRAPH_REPRESENTED = "graph_represented"
    DIAGNOSTIC_ONLY = "diagnostic_only"
    UNPROCESSED = "unprocessed"


@dataclass(frozen=True, slots=True)
class RawArtifact:
    """A supplied artifact in native raw form, before any graph extraction."""

    kind: ArtifactKind
    artifact_id: str
    revision: str
    content: str


@dataclass(frozen=True, slots=True)
class ExecutionObservation:
    """Optional externally supplied execution information for a test case."""

    observation_id: str
    test_id: str
    test_revision: str
    revision: str
    content: str


@dataclass(frozen=True, slots=True)
class TargetProcessRef:
    """The declared external target process and its authoritative revision."""

    process_id: str
    revision: str


@dataclass(frozen=True, slots=True)
class AnalysisScope:
    """The declared analysis boundary for one request."""

    scope_id: str
    target_process: TargetProcessRef


@dataclass(frozen=True, slots=True)
class ArtifactIdentity:
    """External identity of a supplied artifact."""

    kind: ArtifactKind
    artifact_id: str
    revision: str


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A provenance-aware processing or validation diagnostic.

    Fatal request-envelope errors are returned separately by request validation;
    this record represents non-fatal artifact or analysis diagnostics.
    """

    code: str
    message: str
    artifact_kind: ArtifactKind | None = None
    artifact_id: str | None = None
    revision: str | None = None


@dataclass(frozen=True, slots=True)
class ArtifactState:
    """Internal processing state for one supplied artifact.

    ``external_process_id`` and ``bpmn_internal_process_id`` are only populated
    where meaningful. They are deliberately distinct from ``artifact_id``.
    """

    identity: ArtifactIdentity
    content_hash: str
    status: ArtifactProcessingStatus
    diagnostics: tuple[Diagnostic, ...] = ()
    external_process_id: str | None = None
    bpmn_internal_process_id: str | None = None


@dataclass(frozen=True, slots=True)
class Provenance:
    """Traceability from a graph element back to a supplied artifact."""

    artifact: ArtifactIdentity
    content_hash: str
    external_process_id: str | None = None
    bpmn_internal_process_id: str | None = None
