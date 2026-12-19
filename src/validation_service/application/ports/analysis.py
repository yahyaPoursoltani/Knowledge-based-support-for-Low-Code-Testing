"""Application-owned outbound ports for read-only analytical querying and stages."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from validation_service.domain.analysis import (
    CandidateRelationship,
    EvidenceCandidate,
    QueryFinding,
    StructuralTraceabilityResult,
    ValidationAssessment,
)
from validation_service.domain.graph import Scenario, UkgGraph

SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME = "scenario_test_correspondence"
SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION = "query-v1"
STRUCTURAL_QUERY_BASIS = "explicit_fixture"


@dataclass(frozen=True, slots=True)
class ScenarioTestCorrespondenceQuery:
    """Logical V0 read-only query request against one explicit UKG version."""

    query_name: str
    query_version: str
    ukg_version_id: str
    basis: str


class AnalyticalQueryError(RuntimeError):
    """Query-level failure or unsupported/inconsistent query request."""


class ReadOnlyAnalyticalQueryPort(Protocol):
    """Application-owned read-only analytical query boundary.

    The in-memory adapter uses the immutable ``UkgGraph`` snapshot as read-only
    execution context. A persisted Neo4j/Cypher adapter implements the same
    signature, anchors its read-only query using ``query.ukg_version_id``, and
    must not perform structural matching over the snapshot; the snapshot is not
    a database dependency and does not require application-layer Neo4j imports.
    """

    def execute(
        self,
        query: ScenarioTestCorrespondenceQuery,
        *,
        ukg: UkgGraph,
    ) -> tuple[QueryFinding, ...]: ...


class CandidateDiscoveryPort(Protocol):
    """Stage seam for candidate discovery."""

    def discover(
        self,
        *,
        ukg: UkgGraph,
    ) -> tuple[CandidateRelationship, ...]: ...


class StructuralTraceabilityPort(Protocol):
    """Stage seam that consumes the read-only query port for one UKG."""

    def analyze(
        self,
        *,
        ukg: UkgGraph,
    ) -> StructuralTraceabilityResult: ...


class ValidationAssessmentPort(Protocol):
    """Stage seam for the scientific assessment boundary."""

    def assess(
        self,
        *,
        scenarios: tuple[Scenario, ...],
        candidates: tuple[CandidateRelationship, ...],
        evidence_candidates: tuple[EvidenceCandidate, ...],
    ) -> tuple[ValidationAssessment, ...]: ...


class AnalysisRunIdGeneratorPort(Protocol):
    """Outbound boundary for minting one independent Analysis Run ID."""

    def next_run_id(self) -> str: ...


__all__ = [
    "AnalysisRunIdGeneratorPort",
    "AnalyticalQueryError",
    "CandidateDiscoveryPort",
    "ReadOnlyAnalyticalQueryPort",
    "SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME",
    "SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION",
    "STRUCTURAL_QUERY_BASIS",
    "ScenarioTestCorrespondenceQuery",
    "StructuralTraceabilityPort",
    "ValidationAssessmentPort",
]
