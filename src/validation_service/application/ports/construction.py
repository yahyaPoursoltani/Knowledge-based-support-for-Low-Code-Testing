"""Application-owned outbound ports for source KG and UKG construction."""

from __future__ import annotations

from typing import Protocol

from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactState,
    Diagnostic,
    RawArtifact,
)
from validation_service.domain.construction import (
    KnowledgeGraphIntegrationResult,
    SourceKnowledgeGraphBuildResult,
)
from validation_service.domain.graph import (
    ModelGraph,
    ScenarioGraph,
    TestGraph,
    UkgVersion,
)


class SourceKnowledgeGraphConstructionPort(Protocol):
    """Outbound boundary for constructing the three source knowledge graphs.

    Implementations must produce source graph records and artifact states
    corresponding to the supplied artifacts and prior diagnostics. The
    application layer does not import concrete ingestion implementations.
    """

    def build(
        self,
        *,
        scope: AnalysisScope,
        bpmn: RawArtifact,
        scenarios: tuple[RawArtifact, ...],
        test_cases: tuple[RawArtifact, ...],
        prior_diagnostics: tuple[Diagnostic, ...] = (),
    ) -> SourceKnowledgeGraphBuildResult: ...


class KnowledgeGraphIntegrationPort(Protocol):
    """Outbound boundary for explicit in-memory UKG construction.

    Implementations must preserve supplied source graphs and artifact states and
    construct the UKG under the supplied version. ``fixture_fingerprint`` is the
    current V0 construction-context contract for explicit fixture integration; it
    is not necessarily the final interface for future automatic integration.
    """

    @property
    def fixture_fingerprint(self) -> str: ...

    def integrate(
        self,
        *,
        model_graph: ModelGraph,
        scenario_graph: ScenarioGraph,
        test_graph: TestGraph,
        artifact_states: tuple[ArtifactState, ...],
        ukg_version: UkgVersion,
    ) -> KnowledgeGraphIntegrationResult: ...


__all__ = [
    "KnowledgeGraphIntegrationPort",
    "SourceKnowledgeGraphConstructionPort",
]
