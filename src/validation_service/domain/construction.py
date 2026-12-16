"""Shared immutable construction-result records for source KG and UKG workflows.

These records contain domain data only. Concrete ingestion/analysis
implementations create them, and the application layer consumes them through
application-owned ports.
"""

from __future__ import annotations

from dataclasses import dataclass

from validation_service.domain.artifacts import (
    ArtifactIdentity,
    ArtifactState,
    Diagnostic,
)
from validation_service.domain.graph import (
    ModelGraph,
    ScenarioGraph,
    TestGraph,
    UkgGraph,
)


@dataclass(frozen=True, slots=True)
class SourceKnowledgeGraphBuildResult:
    """Three source graphs plus processing inventory and new diagnostics."""

    model_graph: ModelGraph
    scenario_graph: ScenarioGraph
    test_graph: TestGraph
    artifact_states: tuple[ArtifactState, ...]
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True, slots=True)
class KnowledgeGraphIntegrationResult:
    """Result of in-memory UKG integration."""

    ukg: UkgGraph
    unmapped_artifacts: tuple[ArtifactIdentity, ...]
    diagnostics: tuple[Diagnostic, ...]


__all__ = [
    "KnowledgeGraphIntegrationResult",
    "SourceKnowledgeGraphBuildResult",
]
