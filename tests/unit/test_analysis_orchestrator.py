"""Application orchestration and shared construction-contract tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from validation_service.analysis.fixtures.loan_approval import (
    LOAN_APPROVAL_FIXTURE_MAPPINGS,
)
from validation_service.analysis.knowledge_graph_integration import (
    KnowledgeGraphIntegrationError,
    KnowledgeGraphIntegrator,
)
from validation_service.analysis.knowledge_graph_integration import (
    KnowledgeGraphIntegrationResult as IntegrationModuleResult,
)
from validation_service.application.analysis_orchestrator import (
    AnalysisOrchestrator,
    UkgConstructionResult,
)
from validation_service.application.errors import InvalidAnalysisRequest
from validation_service.application.request import (
    AnalysisRequest,
    RawArtifact,
    verify_analysis_request,
)
from validation_service.application.ukg_identity import build_ukg_version
from validation_service.bootstrap import create_in_memory_application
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
