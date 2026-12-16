"""Shared application orchestration for the current in-memory UKG workflow."""

from __future__ import annotations

from dataclasses import dataclass

from validation_service.application.ports.construction import (
    KnowledgeGraphIntegrationPort,
    SourceKnowledgeGraphConstructionPort,
)
from validation_service.application.request import (
    AnalysisRequest,
    RequestVerification,
    verify_analysis_request,
)
from validation_service.application.ukg_identity import build_ukg_version
from validation_service.domain.construction import (
    KnowledgeGraphIntegrationResult,
    SourceKnowledgeGraphBuildResult,
)
from validation_service.domain.graph import UkgGraph, UkgVersion


@dataclass(frozen=True, slots=True)
class UkgConstructionResult:
    """Intermediate application result of the in-memory construction workflow.

    This is not a completed scientific Analysis Result; it ends at UKG
    construction and preserves the existing verification and construction
    records used to produce it.
    """

    input_verification: RequestVerification
    source_kg_result: SourceKnowledgeGraphBuildResult
    integration_result: KnowledgeGraphIntegrationResult

    @property
    def ukg(self) -> UkgGraph:
        return self.integration_result.ukg

    @property
    def ukg_version(self) -> UkgVersion:
        return self.integration_result.ukg.version


class AnalysisOrchestrator:
    """Coordinate Input Verification, source KG construction, and UKG integration."""

    def __init__(
        self,
        *,
        source_kg_builder: SourceKnowledgeGraphConstructionPort,
        knowledge_graph_integrator: KnowledgeGraphIntegrationPort,
    ) -> None:
        self._source_kg_builder = source_kg_builder
        self._knowledge_graph_integrator = knowledge_graph_integrator

    def construct_ukg(self, request: AnalysisRequest) -> UkgConstructionResult:
        """Construct an integrated UKG from one verified Analysis Request."""
        input_verification = verify_analysis_request(request)
        input_verification.require_verified()

        source_kg_result = self._source_kg_builder.build(
            scope=request.scope,
            bpmn=request.bpmn,
            scenarios=request.scenarios,
            test_cases=request.test_cases,
            prior_diagnostics=input_verification.diagnostics,
        )

        fixture_fingerprint = (
            self._knowledge_graph_integrator.fixture_fingerprint
        )

        ukg_version = build_ukg_version(
            request,
            fixture_fingerprint=fixture_fingerprint,
        )

        integration_result = self._knowledge_graph_integrator.integrate(
            model_graph=source_kg_result.model_graph,
            scenario_graph=source_kg_result.scenario_graph,
            test_graph=source_kg_result.test_graph,
            artifact_states=source_kg_result.artifact_states,
            ukg_version=ukg_version,
        )

        return UkgConstructionResult(
            input_verification=input_verification,
            source_kg_result=source_kg_result,
            integration_result=integration_result,
        )


__all__ = ["AnalysisOrchestrator", "UkgConstructionResult"]
