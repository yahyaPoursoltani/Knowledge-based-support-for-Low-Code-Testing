"""Shared application orchestration for the current in-memory UKG workflow."""

from __future__ import annotations

from dataclasses import dataclass

from validation_service.application.ports.analysis import (
    AnalysisRunIdGeneratorPort,
    CandidateDiscoveryPort,
    StructuralTraceabilityPort,
    ValidationAssessmentPort,
)
from validation_service.application.ports.construction import (
    KnowledgeGraphIntegrationPort,
    SourceKnowledgeGraphConstructionPort,
)
from validation_service.application.ports.persistence import (
    UkgPersistenceResult,
    UkgRepositoryPort,
)
from validation_service.application.request import (
    AnalysisRequest,
    RequestVerification,
    verify_analysis_request,
)
from validation_service.application.ukg_identity import build_ukg_version
from validation_service.domain.analysis import (
    AnalysisOutcome,
    AnalysisResult,
)
from validation_service.domain.artifacts import Diagnostic
from validation_service.domain.construction import (
    KnowledgeGraphIntegrationResult,
    SourceKnowledgeGraphBuildResult,
)
from validation_service.domain.graph import UkgGraph, UkgVersion

ANALYSIS_METHOD_VERSION = "analysis-method-v1"
V0_ANALYSIS_LIMITATION = (
    "V0 performs limited in-memory structural analysis only; candidate discovery "
    "is an empty placeholder, evidence sufficiency is not assessed, and "
    "requirements validation is not established."
)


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


@dataclass(frozen=True, slots=True)
class AnalysisWorkflowResult:
    """Application result containing construction and analysis outputs."""

    construction_result: UkgConstructionResult
    analysis_result: AnalysisResult

    @property
    def ukg(self) -> UkgGraph:
        return self.construction_result.ukg

    @property
    def ukg_version(self) -> UkgVersion:
        return self.construction_result.ukg_version


@dataclass(frozen=True, slots=True)
class PersistedUkgResult:
    """Application result of constructing and persisting an immutable UKG."""

    construction_result: UkgConstructionResult
    persistence_result: UkgPersistenceResult

    @property
    def ukg(self) -> UkgGraph:
        return self.construction_result.ukg

    @property
    def ukg_version(self) -> UkgVersion:
        return self.construction_result.ukg_version


def _combined_diagnostics(
    construction_result: UkgConstructionResult,
) -> tuple[Diagnostic, ...]:
    diagnostics = [
        *construction_result.input_verification.diagnostics,
        *construction_result.source_kg_result.diagnostics,
        *construction_result.integration_result.diagnostics,
    ]
    unique = {
        (
            diagnostic.code,
            diagnostic.artifact_kind.value if diagnostic.artifact_kind else "",
            diagnostic.artifact_id or "",
            diagnostic.revision or "",
            diagnostic.message,
        ): diagnostic
        for diagnostic in diagnostics
    }
    return tuple(unique[key] for key in sorted(unique))


class AnalysisOrchestrator:
    """Coordinate Input Verification, source KG construction, and UKG integration."""

    def __init__(
        self,
        *,
        source_kg_builder: SourceKnowledgeGraphConstructionPort,
        knowledge_graph_integrator: KnowledgeGraphIntegrationPort,
        candidate_discovery: CandidateDiscoveryPort | None = None,
        structural_traceability: StructuralTraceabilityPort | None = None,
        validation_assessment: ValidationAssessmentPort | None = None,
        run_id_generator: AnalysisRunIdGeneratorPort | None = None,
        analysis_method_version: str = ANALYSIS_METHOD_VERSION,
        ukg_repository: UkgRepositoryPort | None = None,
    ) -> None:
        if not isinstance(analysis_method_version, str) or (
            not analysis_method_version.strip()
        ):
            raise ValueError("analysis_method_version must be a non-empty string")
        self._source_kg_builder = source_kg_builder
        self._knowledge_graph_integrator = knowledge_graph_integrator
        self._candidate_discovery = candidate_discovery
        self._structural_traceability = structural_traceability
        self._validation_assessment = validation_assessment
        self._run_id_generator = run_id_generator
        self._analysis_method_version = analysis_method_version
        self._ukg_repository = ukg_repository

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

    def analyze(self, request: AnalysisRequest) -> AnalysisWorkflowResult:
        """Construct a UKG, run the V0 stages, and build an AnalysisResult."""
        if (
            self._candidate_discovery is None
            or self._structural_traceability is None
            or self._validation_assessment is None
            or self._run_id_generator is None
        ):
            raise RuntimeError("analytical dependencies are not configured")

        construction_result = self.construct_ukg(request)
        run_id = self._run_id_generator.next_run_id()

        candidates = self._candidate_discovery.discover(
            ukg=construction_result.ukg,
        )

        structural_result = self._structural_traceability.analyze(
            ukg=construction_result.ukg,
        )

        assessments = self._validation_assessment.assess(
            scenarios=construction_result.ukg.scenario_graph.scenarios,
            candidates=candidates,
            evidence_candidates=structural_result.evidence_candidates,
        )

        analysis_result = AnalysisResult(
            run_id=run_id,
            scope_id=request.scope.scope_id,
            outcome=AnalysisOutcome.COMPLETED,
            analysis_method_version=self._analysis_method_version,
            ukg_version_id=construction_result.ukg_version.version_id,
            ukg_state_key=construction_result.ukg_version.state_key,
            candidates=candidates,
            structural_findings=structural_result.structural_findings,
            query_findings=structural_result.query_findings,
            evidence_candidates=structural_result.evidence_candidates,
            assessments=assessments,
            diagnostics=_combined_diagnostics(construction_result),
            limitations=(V0_ANALYSIS_LIMITATION,),
            artifact_states=construction_result.source_kg_result.artifact_states,
        )

        return AnalysisWorkflowResult(
            construction_result=construction_result,
            analysis_result=analysis_result,
        )

    def construct_and_persist_ukg(
        self,
        request: AnalysisRequest,
    ) -> PersistedUkgResult:
        """Construct one UKG and persist it as an immutable version."""
        if self._ukg_repository is None:
            raise RuntimeError("UKG repository is not configured")
        construction_result = self.construct_ukg(request)
        persistence_result = self._ukg_repository.save(construction_result.ukg)
        return PersistedUkgResult(
            construction_result=construction_result,
            persistence_result=persistence_result,
        )

    def get_ukg(self, version_id: str) -> UkgGraph | None:
        """Retrieve a persisted UKG version by its version ID."""
        if self._ukg_repository is None:
            raise RuntimeError("UKG repository is not configured")
        return self._ukg_repository.get(version_id)


__all__ = [
    "ANALYSIS_METHOD_VERSION",
    "AnalysisOrchestrator",
    "AnalysisWorkflowResult",
    "PersistedUkgResult",
    "UkgConstructionResult",
    "V0_ANALYSIS_LIMITATION",
]
