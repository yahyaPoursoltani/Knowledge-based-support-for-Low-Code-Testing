"""Application orchestration and shared construction-contract tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from validation_service.analysis.fixtures.loan_approval import (
    LOAN_APPROVAL_FIXTURE_MAPPINGS,
)
from validation_service.analysis.in_memory_query import InMemoryQueryAdapter
from validation_service.analysis.knowledge_graph_integration import (
    KnowledgeGraphIntegrationError,
    KnowledgeGraphIntegrator,
)
from validation_service.analysis.knowledge_graph_integration import (
    KnowledgeGraphIntegrationResult as IntegrationModuleResult,
)
from validation_service.analysis.structural_traceability import (
    StructuralTraceabilityStage,
)
from validation_service.analysis.validation_assessment import ValidationAssessmentStage
from validation_service.application.analysis_orchestrator import (
    ANALYSIS_METHOD_VERSION,
    V0_ANALYSIS_LIMITATION,
    AnalysisExecutionMode,
    AnalysisOrchestrator,
    AnalysisWorkflowResult,
    PersistedAnalysisWorkflowResult,
    PersistedUkgResult,
    UkgConstructionResult,
)
from validation_service.application.errors import InvalidAnalysisRequest
from validation_service.application.ports.analysis import (
    AnalyticalQueryError,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.application.ports.persistence import (
    UkgPersistenceError,
    UkgPersistenceOutcome,
    UkgPersistenceResult,
)
from validation_service.application.request import (
    AnalysisRequest,
    RawArtifact,
    verify_analysis_request,
)
from validation_service.application.ukg_identity import build_ukg_version
from validation_service.bootstrap import create_in_memory_application
from validation_service.domain.analysis import (
    AnalysisOutcome,
    AssessmentOutcome,
    StructuralTraceabilityResult,
)
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactKind,
    ArtifactProcessingStatus,
    TargetProcessRef,
)
from validation_service.domain.construction import (
    KnowledgeGraphIntegrationResult,
    SourceKnowledgeGraphBuildResult,
)
from validation_service.infrastructure.parsers.bpmn_xml import ElementTreeBpmnParser
from validation_service.infrastructure.parsers.gherkin import LineGherkinParser
from validation_service.infrastructure.parsers.test_json import JsonTestCaseParser
from validation_service.ingestion.contracts import BpmnParseError
from validation_service.ingestion.source_kg_builder import (
    SourceKnowledgeGraphBuilder,
)
from validation_service.ingestion.source_kg_builder import (
    SourceKnowledgeGraphBuildResult as IngestionModuleResult,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "data" / "sample" / "loan-approval"
EXPECTED_STATE_KEY = (
    "e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731"
)


def _read(name: str) -> str:
    return (SAMPLE_DIR / name).read_text(encoding="utf-8")


def _request(
    *,
    bpmn_content: str | None = None,
    scenario_content: str | None = None,
) -> AnalysisRequest:
    return AnalysisRequest(
        scope=AnalysisScope(
            scope_id="demo-scope-1",
            target_process=TargetProcessRef(process_id="loan-process", revision="r1"),
        ),
        bpmn=RawArtifact(
            kind=ArtifactKind.BPMN,
            artifact_id="loan-bpmn",
            revision="r1",
            content=_read("loan-approval.bpmn") if bpmn_content is None else bpmn_content,
        ),
        scenarios=(
            RawArtifact(
                kind=ArtifactKind.SCENARIO,
                artifact_id="S1",
                revision="r1",
                content=_read("scenario.feature")
                if scenario_content is None
                else scenario_content,
            ),
        ),
        test_cases=(
            RawArtifact(
                kind=ArtifactKind.TEST_CASE,
                artifact_id="T1",
                revision="r1",
                content=_read("test-case.json"),
            ),
        ),
    )


def _source_builder() -> SourceKnowledgeGraphBuilder:
    return SourceKnowledgeGraphBuilder(
        bpmn_parser=ElementTreeBpmnParser(),
        gherkin_parser=LineGherkinParser(),
        test_case_parser=JsonTestCaseParser(),
    )


class _RecordingSourceBuilder:
    def __init__(self, delegate: SourceKnowledgeGraphBuilder, events: list[str]):
        self.delegate = delegate
        self.events = events
        self.calls: list[dict[str, object]] = []

    def build(
        self,
        *,
        scope,
        bpmn,
        scenarios,
        test_cases,
        prior_diagnostics=(),
    ):
        self.events.append("source_build")
        self.calls.append(
            {
                "scope": scope,
                "bpmn": bpmn,
                "scenarios": scenarios,
                "test_cases": test_cases,
                "prior_diagnostics": prior_diagnostics,
            }
        )
        return self.delegate.build(
            scope=scope,
            bpmn=bpmn,
            scenarios=scenarios,
            test_cases=test_cases,
            prior_diagnostics=prior_diagnostics,
        )


class _RecordingIntegrator:
    def __init__(self, delegate: KnowledgeGraphIntegrator, events: list[str]):
        self.delegate = delegate
        self.events = events
        self.calls: list[dict[str, object]] = []

    @property
    def fixture_fingerprint(self) -> str:
        self.events.append("fixture_fingerprint")
        return self.delegate.fixture_fingerprint

    def integrate(
        self,
        *,
        model_graph,
        scenario_graph,
        test_graph,
        artifact_states,
        ukg_version,
    ):
        self.events.append("integrate")
        self.calls.append(
            {
                "model_graph": model_graph,
                "scenario_graph": scenario_graph,
                "test_graph": test_graph,
                "artifact_states": artifact_states,
                "ukg_version": ukg_version,
            }
        )
        return self.delegate.integrate(
            model_graph=model_graph,
            scenario_graph=scenario_graph,
            test_graph=test_graph,
            artifact_states=artifact_states,
            ukg_version=ukg_version,
        )


class _FailingSourceBuilder:
    def build(
        self,
        *,
        scope,
        bpmn,
        scenarios,
        test_cases,
        prior_diagnostics=(),
    ):
        raise BpmnParseError("malformed_bpmn_xml", "synthetic BPMN failure")


class _FailingIntegrator:
    @property
    def fixture_fingerprint(self) -> str:
        return "a" * 64

    def integrate(self, **kwargs):
        raise KnowledgeGraphIntegrationError(("synthetic integration failure",))


def _orchestrator(fixture_mappings=()):
    return AnalysisOrchestrator(
        source_kg_builder=_source_builder(),
        knowledge_graph_integrator=KnowledgeGraphIntegrator(
            fixture_mappings=fixture_mappings,
        ),
    )


def test_construction_result_reexports_preserve_class_identity() -> None:
    assert IngestionModuleResult is SourceKnowledgeGraphBuildResult
    assert IntegrationModuleResult is KnowledgeGraphIntegrationResult


def test_construct_ukg_coordinates_workflow_and_preserves_records() -> None:
    request = _request()
    events: list[str] = []
    source_builder = _RecordingSourceBuilder(_source_builder(), events)
    integration_delegate = KnowledgeGraphIntegrator(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    )
    integrator = _RecordingIntegrator(integration_delegate, events)
    orchestrator = AnalysisOrchestrator(
        source_kg_builder=source_builder,
        knowledge_graph_integrator=integrator,
    )

    result = orchestrator.construct_ukg(request)

    assert isinstance(result, UkgConstructionResult)
    assert events == ["source_build", "fixture_fingerprint", "integrate"]

    assert len(source_builder.calls) == 1
    source_call = source_builder.calls[0]
    assert source_call["scope"] == request.scope
    assert source_call["bpmn"] is request.bpmn
    assert source_call["scenarios"] is request.scenarios
    assert source_call["test_cases"] is request.test_cases
    assert source_call["prior_diagnostics"] == result.input_verification.diagnostics

    assert len(integrator.calls) == 1
    integration_call = integrator.calls[0]
    assert integration_call["model_graph"] is result.source_kg_result.model_graph
    assert integration_call["scenario_graph"] is result.source_kg_result.scenario_graph
    assert integration_call["test_graph"] is result.source_kg_result.test_graph
    assert (
        integration_call["artifact_states"] is result.source_kg_result.artifact_states
    )
    expected_version = build_ukg_version(
        request,
        fixture_fingerprint=integration_delegate.fixture_fingerprint,
    )
    assert integration_call["ukg_version"] == expected_version
    assert result.ukg_version == expected_version
    assert result.ukg is result.integration_result.ukg
    assert result.ukg_version is result.integration_result.ukg.version
    assert len(result.ukg.integration_mappings) == 4
    assert result.ukg_version.state_key == EXPECTED_STATE_KEY
    assert result.input_verification == verify_analysis_request(request)


def test_blocking_input_verification_error_stops_workflow() -> None:
    request = _request(bpmn_content="")
    events: list[str] = []
    source_builder = _RecordingSourceBuilder(_source_builder(), events)
    integrator = _RecordingIntegrator(
        KnowledgeGraphIntegrator(fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS),
        events,
    )
    orchestrator = AnalysisOrchestrator(
        source_kg_builder=source_builder,
        knowledge_graph_integrator=integrator,
    )

    with pytest.raises(InvalidAnalysisRequest) as error:
        orchestrator.construct_ukg(request)

    assert error.value.errors
    assert source_builder.calls == []
    assert integrator.calls == []
    assert events == []


def test_fixture_fingerprint_participates_in_ukg_identity() -> None:
    request = _request()

    configured = _orchestrator(LOAN_APPROVAL_FIXTURE_MAPPINGS).construct_ukg(request)
    unconfigured = _orchestrator(()).construct_ukg(request)

    configured_fingerprint = KnowledgeGraphIntegrator(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    ).fixture_fingerprint
    expected_configured_version = build_ukg_version(
        request,
        fixture_fingerprint=configured_fingerprint,
    )

    assert configured.ukg_version == expected_configured_version
    assert configured.ukg_version.state_key == EXPECTED_STATE_KEY
    assert unconfigured.ukg_version.state_key != configured.ukg_version.state_key
    assert unconfigured.ukg.integration_mappings == ()
    assert len(unconfigured.integration_result.unmapped_artifacts) == 3


def test_source_construction_receives_input_verification_diagnostics() -> None:
    request = _request(scenario_content="")
    events: list[str] = []
    source_builder = _RecordingSourceBuilder(_source_builder(), events)
    orchestrator = AnalysisOrchestrator(
        source_kg_builder=source_builder,
        knowledge_graph_integrator=KnowledgeGraphIntegrator(
            fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
        ),
    )

    result = orchestrator.construct_ukg(request)

    assert [diagnostic.code for diagnostic in result.input_verification.diagnostics] == [
        "missing_artifact_content"
    ]
    assert source_builder.calls[0]["prior_diagnostics"] == (
        result.input_verification.diagnostics
    )


def test_diagnostics_and_unrepresented_artifact_are_preserved() -> None:
    request = _request(scenario_content="")
    result = _orchestrator(LOAN_APPROVAL_FIXTURE_MAPPINGS).construct_ukg(request)

    assert [diagnostic.code for diagnostic in result.input_verification.diagnostics] == [
        "missing_artifact_content"
    ]
    scenario_state = next(
        state
        for state in result.ukg.artifact_states
        if state.identity.kind is ArtifactKind.SCENARIO
    )
    assert scenario_state.status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
    assert [diagnostic.code for diagnostic in scenario_state.diagnostics] == [
        "missing_artifact_content"
    ]
    assert result.source_kg_result.diagnostics == ()
    assert len(result.ukg.integration_mappings) == 2
    assert {diagnostic.code for diagnostic in result.integration_result.diagnostics} == {
        "fixture_mapping_not_applicable"
    }


def test_source_construction_failure_propagates_without_integration() -> None:
    events: list[str] = []
    integrator = _RecordingIntegrator(
        KnowledgeGraphIntegrator(fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS),
        events,
    )
    orchestrator = AnalysisOrchestrator(
        source_kg_builder=_FailingSourceBuilder(),
        knowledge_graph_integrator=integrator,
    )

    with pytest.raises(BpmnParseError, match="synthetic BPMN failure"):
        orchestrator.construct_ukg(_request())

    assert events == []
    assert integrator.calls == []


def test_integration_failure_propagates() -> None:
    orchestrator = AnalysisOrchestrator(
        source_kg_builder=_source_builder(),
        knowledge_graph_integrator=_FailingIntegrator(),
    )

    with pytest.raises(KnowledgeGraphIntegrationError, match="synthetic integration failure"):
        orchestrator.construct_ukg(_request())


def test_in_memory_application_factory_runs_without_neo4j_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    application = create_in_memory_application(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    )

    result = application.construct_ukg(_request())

    assert isinstance(application, AnalysisOrchestrator)
    assert isinstance(result, UkgConstructionResult)
    assert result.ukg_version.state_key == EXPECTED_STATE_KEY


class _FixedRunIdGenerator:
    def __init__(self, run_ids: tuple[str, ...], events: list[str]):
        self._run_ids = iter(run_ids)
        self.events = events

    def next_run_id(self) -> str:
        self.events.append("run_id")
        return next(self._run_ids)


class _RecordingQueryPort:
    def __init__(
        self,
        delegate: InMemoryQueryAdapter,
        events: list[str],
    ):
        self.delegate = delegate
        self.events = events
        self.calls: list[tuple[ScenarioTestCorrespondenceQuery, object]] = []

    def execute(
        self,
        query: ScenarioTestCorrespondenceQuery,
        *,
        ukg,
    ):
        self.events.append("query")
        self.calls.append((query, ukg))
        return self.delegate.execute(query, ukg=ukg)


class _RecordingCandidateDiscovery:
    def __init__(self, events: list[str]):
        self.events = events
        self.calls: list[object] = []

    def discover(self, *, ukg):
        self.events.append("candidate_discovery")
        self.calls.append(ukg)
        return ()


class _RecordingStructuralTraceability:
    def __init__(self, delegate, events: list[str]):
        self.delegate = delegate
        self.events = events
        self.calls: list[object] = []
        self.results = []

    def analyze(self, *, ukg) -> StructuralTraceabilityResult:
        self.events.append("structural_traceability")
        self.calls.append(ukg)
        result = self.delegate.analyze(ukg=ukg)
        self.results.append(result)
        return result


class _RecordingValidationAssessment:
    def __init__(self, delegate, events: list[str]):
        self.delegate = delegate
        self.events = events
        self.calls: list[dict[str, object]] = []

    def assess(
        self,
        *,
        scenarios,
        candidates,
        evidence_candidates,
    ):
        self.events.append("validation_assessment")
        self.calls.append(
            {
                "scenarios": scenarios,
                "candidates": candidates,
                "evidence_candidates": evidence_candidates,
            }
        )
        return self.delegate.assess(
            scenarios=scenarios,
            candidates=candidates,
            evidence_candidates=evidence_candidates,
        )


class _FailingQueryPort:
    def execute(self, query, *, ukg):
        raise AnalyticalQueryError("synthetic query failure")


class _FailingStructuralTraceability:
    def analyze(self, *, ukg):
        raise RuntimeError("synthetic stage failure")


def _full_orchestrator(
    *,
    events: list[str] | None = None,
    fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS,
    run_ids: tuple[str, ...] = ("run-1", "run-2"),
    analysis_method_version: str = ANALYSIS_METHOD_VERSION,
    structural_traceability=None,
    validation_assessment=None,
    ukg_repository=None,
    execution_mode: AnalysisExecutionMode = AnalysisExecutionMode.IN_MEMORY,
):
    events = [] if events is None else events
    query_port = _RecordingQueryPort(InMemoryQueryAdapter(), events)
    structural = structural_traceability or _RecordingStructuralTraceability(
        StructuralTraceabilityStage(query_port=query_port),
        events,
    )
    validation = validation_assessment or _RecordingValidationAssessment(
        ValidationAssessmentStage(),
        events,
    )
    return AnalysisOrchestrator(
        source_kg_builder=_RecordingSourceBuilder(_source_builder(), events),
        knowledge_graph_integrator=_RecordingIntegrator(
            KnowledgeGraphIntegrator(fixture_mappings=fixture_mappings),
            events,
        ),
        candidate_discovery=_RecordingCandidateDiscovery(events),
        structural_traceability=structural,
        validation_assessment=validation,
        run_id_generator=_FixedRunIdGenerator(run_ids, events),
        analysis_method_version=analysis_method_version,
        ukg_repository=ukg_repository,
        execution_mode=execution_mode,
    )


def test_analyze_executes_complete_workflow_in_order() -> None:
    events: list[str] = []
    orchestrator = _full_orchestrator(events=events, run_ids=("run-sequence",))

    result = orchestrator.analyze(_request())

    assert events == [
        "source_build",
        "fixture_fingerprint",
        "integrate",
        "run_id",
        "candidate_discovery",
        "structural_traceability",
        "query",
        "validation_assessment",
    ]
    assert isinstance(result, AnalysisWorkflowResult)
    assert isinstance(result.construction_result, UkgConstructionResult)
    assert result.ukg is result.construction_result.ukg
    assert result.ukg_version is result.construction_result.ukg_version
    analysis_result = result.analysis_result
    assert analysis_result.run_id == "run-sequence"
    assert analysis_result.scope_id == "demo-scope-1"
    assert analysis_result.outcome is AnalysisOutcome.COMPLETED
    assert analysis_result.analysis_method_version == ANALYSIS_METHOD_VERSION
    assert analysis_result.ukg_version_id == (
        "ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731"
    )
    assert analysis_result.ukg_state_key == EXPECTED_STATE_KEY
    assert analysis_result.candidates == ()
    assert len(analysis_result.query_findings) == 1
    assert len(analysis_result.structural_findings) == 1
    assert len(analysis_result.evidence_candidates) == 1
    assert len(analysis_result.assessments) == 1
    assert analysis_result.assessments[0].outcome is AssessmentOutcome.NOT_ASSESSED
    assert analysis_result.assessments[0].candidate_test_ids == ()
    assert analysis_result.assessments[0].evidence_candidate_ids == (
        analysis_result.evidence_candidates[0].evidence_id,
    )
    assert analysis_result.limitations == (V0_ANALYSIS_LIMITATION,)


def test_analyze_blocking_input_error_prevents_all_processing() -> None:
    events: list[str] = []
    orchestrator = _full_orchestrator(events=events)

    with pytest.raises(InvalidAnalysisRequest):
        orchestrator.analyze(_request(bpmn_content=""))

    assert events == []


def test_analyze_query_failure_propagates() -> None:
    structural = _RecordingStructuralTraceability(
        StructuralTraceabilityStage(query_port=_FailingQueryPort()),
        [],
    )
    orchestrator = _full_orchestrator(
        run_ids=("run-query-failure",),
        structural_traceability=structural,
    )

    with pytest.raises(AnalyticalQueryError, match="synthetic query failure"):
        orchestrator.analyze(_request())


def test_analyze_stage_failure_propagates() -> None:
    orchestrator = _full_orchestrator(
        run_ids=("run-stage-failure",),
        structural_traceability=_FailingStructuralTraceability(),
    )

    with pytest.raises(RuntimeError, match="synthetic stage failure"):
        orchestrator.analyze(_request())


def test_analyze_preserves_diagnostics_and_artifact_states() -> None:
    orchestrator = _full_orchestrator(run_ids=("run-diagnostics",))

    result = orchestrator.analyze(_request(scenario_content=""))

    diagnostic_codes = {diagnostic.code for diagnostic in result.analysis_result.diagnostics}
    assert "missing_artifact_content" in diagnostic_codes
    assert "fixture_mapping_not_applicable" in diagnostic_codes
    assert (
        result.analysis_result.artifact_states
        is result.construction_result.source_kg_result.artifact_states
    )
    assert result.analysis_result.candidates == ()
    assert result.analysis_result.query_findings == ()
    assert result.analysis_result.structural_findings == ()
    assert result.analysis_result.evidence_candidates == ()
    assert result.analysis_result.assessments == ()


def test_repeated_analysis_runs_have_distinct_ids_but_same_ukg_identity() -> None:
    orchestrator = _full_orchestrator(run_ids=("run-1", "run-2"))

    first = orchestrator.analyze(_request())
    second = orchestrator.analyze(_request())

    assert first.analysis_result.run_id == "run-1"
    assert second.analysis_result.run_id == "run-2"
    assert first.analysis_result.run_id != second.analysis_result.run_id
    assert first.analysis_result.ukg_state_key == EXPECTED_STATE_KEY
    assert second.analysis_result.ukg_state_key == EXPECTED_STATE_KEY
    assert first.analysis_result.ukg_version_id == second.analysis_result.ukg_version_id
    assert first.analysis_result.query_findings == second.analysis_result.query_findings
    assert first.analysis_result.evidence_candidates == (
        second.analysis_result.evidence_candidates
    )


def test_analysis_method_version_does_not_change_ukg_identity() -> None:
    default_orchestrator = _full_orchestrator(run_ids=("run-default",))
    alternate_orchestrator = _full_orchestrator(
        run_ids=("run-alternate",),
        analysis_method_version="analysis-method-v2",
    )

    default_result = default_orchestrator.analyze(_request())
    alternate_result = alternate_orchestrator.analyze(_request())

    assert default_result.analysis_result.analysis_method_version == (
        ANALYSIS_METHOD_VERSION
    )
    assert alternate_result.analysis_result.analysis_method_version == (
        "analysis-method-v2"
    )
    assert (
        default_result.analysis_result.ukg_state_key
        == alternate_result.analysis_result.ukg_state_key
        == EXPECTED_STATE_KEY
    )
    assert (
        default_result.analysis_result.ukg_version_id
        == alternate_result.analysis_result.ukg_version_id
    )
    assert default_result.analysis_result.query_findings == (
        alternate_result.analysis_result.query_findings
    )


def test_analyze_positive_sample_expected_result_contents() -> None:
    result = create_in_memory_application(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    ).analyze(_request())

    analysis = result.analysis_result
    assert analysis.outcome is AnalysisOutcome.COMPLETED
    assert analysis.run_id.startswith("run-")
    assert analysis.analysis_method_version == ANALYSIS_METHOD_VERSION
    assert analysis.ukg_state_key == EXPECTED_STATE_KEY
    assert analysis.candidates == ()
    assert len(analysis.query_findings) == 1
    assert len(analysis.structural_findings) == 1
    assert len(analysis.evidence_candidates) == 1
    assert len(analysis.assessments) == 1
    query_finding = analysis.query_findings[0]
    assert query_finding.finding_id.startswith("qf-")
    assert query_finding.scenario_id == "S1"
    assert query_finding.scenario_revision == "r1"
    assert query_finding.test_id == "T1"
    assert query_finding.test_revision == "r1"
    assert query_finding.scenario_step_ids == (
        "scenario/S1@r1/step/2",
        "scenario/S1@r1/step/3",
    )
    assert query_finding.model_element_ids == (
        "model/loan-bpmn@r1/element/check-eligibility",
        "model/loan-bpmn@r1/element/approved",
    )
    assert query_finding.test_step_ids == ("test/T1@r1/step/0",)
    assert query_finding.assertion_ids == ("test/T1@r1/assertion/0",)
    assert len(query_finding.mapping_ids) == 4
    assert query_finding.basis == "explicit_fixture"
    evidence = analysis.evidence_candidates[0]
    assert evidence.evidence_id.startswith("evidence-")
    assert evidence.source_finding_ids == (query_finding.finding_id,)
    assert evidence.basis == "explicit_fixture"
    assessment = analysis.assessments[0]
    assert assessment.scenario_id == "S1"
    assert assessment.outcome is AssessmentOutcome.NOT_ASSESSED
    assert assessment.candidate_test_ids == ()
    assert assessment.evidence_candidate_ids == (evidence.evidence_id,)
    assert analysis.diagnostics == ()
    assert analysis.limitations == (V0_ANALYSIS_LIMITATION,)


def test_analyze_without_analytical_dependencies_raises_explicit_error() -> None:
    with pytest.raises(RuntimeError, match="analytical dependencies"):
        _orchestrator().analyze(_request())


class _FakeUkgRepository:
    def __init__(
        self,
        *,
        outcome: UkgPersistenceOutcome = UkgPersistenceOutcome.CREATED,
        error: Exception | None = None,
        stored: dict | None = None,
        events: list[str] | None = None,
    ):
        self.outcome = outcome
        self.error = error
        self.stored = {} if stored is None else dict(stored)
        self.saved: list[object] = []
        self.get_calls: list[str] = []
        self.events = events

    def save(self, ukg) -> UkgPersistenceResult:
        if self.events is not None:
            self.events.append("save")
        self.saved.append(ukg)
        if self.error is not None:
            raise self.error
        self.stored[ukg.version.version_id] = ukg
        return UkgPersistenceResult(
            ukg_version=ukg.version,
            outcome=self.outcome,
        )

    def get(self, version_id: str):
        self.get_calls.append(version_id)
        return self.stored.get(version_id)


def test_construct_and_persist_ukg_uses_existing_construction_once() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository()
    orchestrator = _full_orchestrator(
        events=events,
        run_ids=("run-unused",),
        ukg_repository=repository,
    )

    persisted = orchestrator.construct_and_persist_ukg(_request())

    assert isinstance(persisted, PersistedUkgResult)
    assert persisted.construction_result.ukg is persisted.ukg
    assert persisted.persistence_result.ukg_version == persisted.ukg_version
    assert persisted.persistence_result.outcome is UkgPersistenceOutcome.CREATED
    assert len(repository.saved) == 1
    assert repository.saved[0] is persisted.construction_result.ukg
    assert events == ["source_build", "fixture_fingerprint", "integrate"]
    assert persisted.ukg_version.state_key == EXPECTED_STATE_KEY


def test_construct_and_persist_ukg_preserves_reused_outcome() -> None:
    repository = _FakeUkgRepository(outcome=UkgPersistenceOutcome.REUSED)
    orchestrator = _full_orchestrator(
        run_ids=("run-unused",),
        ukg_repository=repository,
    )

    persisted = orchestrator.construct_and_persist_ukg(_request())

    assert persisted.persistence_result.outcome is UkgPersistenceOutcome.REUSED


def test_get_ukg_delegates_to_repository() -> None:
    request = _request()
    source = _full_orchestrator(run_ids=("run-unused",)).construct_ukg(request)
    repository = _FakeUkgRepository(
        stored={source.ukg.version.version_id: source.ukg}
    )
    orchestrator = _full_orchestrator(
        run_ids=("run-unused",),
        ukg_repository=repository,
    )

    assert orchestrator.get_ukg(source.ukg.version.version_id) is source.ukg
    assert orchestrator.get_ukg("missing-version") is None
    assert repository.get_calls == [
        source.ukg.version.version_id,
        "missing-version",
    ]


def test_persistence_operations_require_repository() -> None:
    orchestrator = _orchestrator()

    with pytest.raises(RuntimeError, match="UKG repository"):
        orchestrator.construct_and_persist_ukg(_request())
    with pytest.raises(RuntimeError, match="UKG repository"):
        orchestrator.get_ukg("ukg-1")


def test_construct_and_persist_ukg_propagates_persistence_failure() -> None:
    repository = _FakeUkgRepository(
        error=UkgPersistenceError("synthetic persistence failure")
    )
    orchestrator = _full_orchestrator(
        run_ids=("run-unused",),
        ukg_repository=repository,
    )

    with pytest.raises(UkgPersistenceError, match="synthetic persistence failure"):
        orchestrator.construct_and_persist_ukg(_request())


def test_analyze_persisted_ukg_runs_persistence_before_query_and_stages() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository(events=events)
    orchestrator = _full_orchestrator(
        events=events,
        run_ids=("run-persisted-1",),
        ukg_repository=repository,
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )

    result = orchestrator.analyze_persisted_ukg(_request())

    assert isinstance(result, PersistedAnalysisWorkflowResult)
    assert isinstance(result.persisted_ukg_result, PersistedUkgResult)
    assert result.construction_result is result.persisted_ukg_result.construction_result
    assert result.persistence_result is result.persisted_ukg_result.persistence_result
    assert result.ukg is result.construction_result.ukg
    assert result.ukg_version is result.construction_result.ukg_version
    assert events == [
        "source_build",
        "fixture_fingerprint",
        "integrate",
        "save",
        "run_id",
        "candidate_discovery",
        "structural_traceability",
        "query",
        "validation_assessment",
    ]
    assert len(repository.saved) == 1
    analysis = result.analysis_result
    assert analysis.run_id == "run-persisted-1"
    assert analysis.ukg_version_id == result.ukg_version.version_id
    assert analysis.candidates == ()
    assert len(analysis.query_findings) == 1
    assert len(analysis.structural_findings) == 1
    assert len(analysis.evidence_candidates) == 1
    assert len(analysis.assessments) == 1
    assert analysis.assessments[0].outcome is AssessmentOutcome.NOT_ASSESSED
    assert analysis.limitations == (V0_ANALYSIS_LIMITATION,)


def test_analyze_persisted_ukg_preserves_reused_outcome() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository(
        outcome=UkgPersistenceOutcome.REUSED,
        events=events,
    )
    orchestrator = _full_orchestrator(
        events=events,
        run_ids=("run-persisted-reused",),
        ukg_repository=repository,
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )

    result = orchestrator.analyze_persisted_ukg(_request())

    assert result.persistence_result.outcome is UkgPersistenceOutcome.REUSED
    assert result.analysis_result.run_id == "run-persisted-reused"


def test_analyze_persisted_ukg_propagates_persistence_failure_before_query() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository(
        error=UkgPersistenceError("synthetic persistence failure"),
        events=events,
    )
    orchestrator = _full_orchestrator(
        events=events,
        run_ids=("run-persisted-failure",),
        ukg_repository=repository,
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )

    with pytest.raises(UkgPersistenceError, match="synthetic persistence failure"):
        orchestrator.analyze_persisted_ukg(_request())

    assert events == [
        "source_build",
        "fixture_fingerprint",
        "integrate",
        "save",
    ]


def test_analyze_persisted_ukg_propagates_query_failure_after_persistence() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository(events=events)
    structural = _RecordingStructuralTraceability(
        StructuralTraceabilityStage(query_port=_FailingQueryPort()),
        events,
    )
    orchestrator = _full_orchestrator(
        events=events,
        run_ids=("run-persisted-query-failure",),
        structural_traceability=structural,
        ukg_repository=repository,
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )

    with pytest.raises(AnalyticalQueryError, match="synthetic query failure"):
        orchestrator.analyze_persisted_ukg(_request())

    assert len(repository.saved) == 1
    assert events == [
        "source_build",
        "fixture_fingerprint",
        "integrate",
        "save",
        "run_id",
        "candidate_discovery",
        "structural_traceability",
    ]


def test_repeated_persisted_analysis_has_distinct_run_ids_and_same_ukg_identity() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository(events=events)
    orchestrator = _full_orchestrator(
        events=events,
        run_ids=("run-persisted-1", "run-persisted-2"),
        ukg_repository=repository,
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )

    first = orchestrator.analyze_persisted_ukg(_request())
    second = orchestrator.analyze_persisted_ukg(_request())

    assert first.analysis_result.run_id == "run-persisted-1"
    assert second.analysis_result.run_id == "run-persisted-2"
    assert first.analysis_result.run_id != second.analysis_result.run_id
    assert first.analysis_result.ukg_version_id == second.analysis_result.ukg_version_id
    assert first.analysis_result.ukg_state_key == EXPECTED_STATE_KEY
    assert len(repository.saved) == 2


def test_neo4j_mode_rejects_in_memory_analyze_before_side_effects() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository(events=events)
    orchestrator = _full_orchestrator(
        events=events,
        ukg_repository=repository,
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )

    with pytest.raises(RuntimeError, match="in-memory application workflow"):
        orchestrator.analyze(_request())

    assert events == []
    assert repository.saved == []


def test_in_memory_mode_rejects_persisted_analysis_before_side_effects() -> None:
    events: list[str] = []
    repository = _FakeUkgRepository(events=events)
    orchestrator = _full_orchestrator(
        events=events,
        ukg_repository=repository,
        execution_mode=AnalysisExecutionMode.IN_MEMORY,
    )

    with pytest.raises(RuntimeError, match="persisted-UKG application workflow"):
        orchestrator.analyze_persisted_ukg(_request())

    assert events == []
    assert repository.saved == []


def test_persisted_analysis_requires_repository_before_construction() -> None:
    events: list[str] = []
    orchestrator = _full_orchestrator(
        events=events,
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )

    with pytest.raises(RuntimeError, match="UKG repository"):
        orchestrator.analyze_persisted_ukg(_request())

    assert events == []
