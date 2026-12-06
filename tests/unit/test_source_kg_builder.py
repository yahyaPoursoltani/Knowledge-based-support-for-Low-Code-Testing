"""Source KG construction and artifact-processing visibility tests."""

from __future__ import annotations

import pytest

from validation_service.application.request import (
    AnalysisRequest,
    ExecutionObservation,
    RawArtifact,
    validate_analysis_request,
)
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactKind,
    ArtifactProcessingStatus,
    TargetProcessRef,
)
from validation_service.infrastructure.parsers.bpmn_xml import ElementTreeBpmnParser
from validation_service.infrastructure.parsers.execution_observation import (
    JsonExecutionObservationParser,
)
from validation_service.infrastructure.parsers.gherkin import LineGherkinParser
from validation_service.infrastructure.parsers.test_json import JsonTestCaseParser
from validation_service.ingestion.contracts import BpmnParseError
from validation_service.ingestion.source_kg_builder import SourceKnowledgeGraphBuilder

BPMN_XML = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">
  <bpmn:process id="xml-process-1" name="Loan application">
    <bpmn:startEvent id="start" name="Start"/>
    <bpmn:userTask id="task-1" name="Check eligibility"/>
    <bpmn:endEvent id="end-1" name="Approved"/>
    <bpmn:sequenceFlow id="flow-1" sourceRef="start" targetRef="task-1"/>
    <bpmn:sequenceFlow id="flow-2" sourceRef="task-1" targetRef="end-1"/>
  </bpmn:process>
</bpmn:definitions>
"""
GHERKIN = """Scenario: Eligible applicant approved
  Given an eligible applicant
  When they apply
  Then the loan is approved
"""
TEST_JSON = '{"name": "Eligibility", "steps": ["apply"], "assertions": ["approved"]}'


def _source_kg_builder() -> SourceKnowledgeGraphBuilder:
    return SourceKnowledgeGraphBuilder(
        bpmn_parser=ElementTreeBpmnParser(),
        gherkin_parser=LineGherkinParser(),
        test_case_parser=JsonTestCaseParser(),
        observation_parser=JsonExecutionObservationParser(),
    )


def _request(
    *,
    scenarios: tuple[RawArtifact, ...] | None = None,
    test_cases: tuple[RawArtifact, ...] | None = None,
    observations: tuple[ExecutionObservation, ...] = (),
    bpmn_content: str = BPMN_XML,
) -> AnalysisRequest:
    return AnalysisRequest(
        scope=AnalysisScope("scope-1", TargetProcessRef("process-1", "r1")),
        bpmn=RawArtifact(ArtifactKind.BPMN, "bpmn-1", "r1", bpmn_content),
        scenarios=scenarios
        if scenarios is not None
        else (RawArtifact(ArtifactKind.SCENARIO, "S1", "r1", GHERKIN),),
        test_cases=test_cases
        if test_cases is not None
        else (RawArtifact(ArtifactKind.TEST_CASE, "T1", "r1", TEST_JSON),),
        execution_observations=observations,
    )


def _build(request: AnalysisRequest):
    validation = validate_analysis_request(request)
    validation.require_valid()
    return _source_kg_builder().build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
        observations=request.execution_observations,
        prior_diagnostics=validation.diagnostics,
    )


def test_source_kg_build_builds_all_three_source_graphs_and_inventory() -> None:
    observation = ExecutionObservation(
        "O1", "T1", "r1", "r1", '{"outcome": "passed"}'
    )
    result = _build(_request(observations=(observation,)))

    assert result.model_graph.process_model.bpmn_internal_process_id == "xml-process-1"
    assert len(result.scenario_graph.scenarios) == 1
    assert len(result.test_graph.test_cases) == 1
    execution = result.test_graph.test_cases[0].executions[0]
    assert execution.test_revision == "r1"
    assert execution.observation_revision == "r1"
    assert execution.outcome == "passed"
    assert execution.content == '{"outcome": "passed"}'
    assert {state.identity.kind for state in result.artifact_states} == {
        ArtifactKind.BPMN,
        ArtifactKind.SCENARIO,
        ArtifactKind.TEST_CASE,
        ArtifactKind.EXECUTION_OBSERVATION,
    }
    assert all(
        state.status is ArtifactProcessingStatus.GRAPH_REPRESENTED
        for state in result.artifact_states
    )
    assert result.diagnostics == ()


def test_observation_revision_mismatch_is_not_associated_and_not_duplicated() -> None:
    observation = ExecutionObservation(
        "O1", "T1", "r2", "r1", '{"outcome": "passed"}'
    )
    request = _request(observations=(observation,))
    validation = validate_analysis_request(request)

    result = _source_kg_builder().build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
        observations=request.execution_observations,
        prior_diagnostics=validation.diagnostics,
    )

    assert result.test_graph.test_cases[0].executions == ()
    observation_state = next(
        state
        for state in result.artifact_states
        if state.identity.kind is ArtifactKind.EXECUTION_OBSERVATION
    )
    assert observation_state.status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
    assert [diagnostic.code for diagnostic in observation_state.diagnostics] == [
        "execution_observation_test_revision_mismatch"
    ]
    assert result.diagnostics == ()  # validation diagnostic is not duplicated


def test_malformed_scenario_is_diagnostic_only_while_valid_scenario_survives() -> None:
    result = _build(
        _request(
            scenarios=(
                RawArtifact(ArtifactKind.SCENARIO, "S1", "r1", GHERKIN),
                RawArtifact(
                    ArtifactKind.SCENARIO,
                    "S2",
                    "r1",
                    "Scenario Outline: unsupported\n Given <x>",
                ),
            )
        )
    )

    assert [scenario.scenario_id for scenario in result.scenario_graph.scenarios] == [
        "S1"
    ]
    states = {state.identity.artifact_id: state for state in result.artifact_states}
    assert states["S2"].status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "unsupported_scenario_outline"
    ]


def test_empty_scenario_content_uses_existing_validation_diagnostic() -> None:
    request = _request(
        scenarios=(RawArtifact(ArtifactKind.SCENARIO, "S1", "r1", ""),)
    )
    validation = validate_analysis_request(request)
    assert validation.is_valid
    assert [diagnostic.code for diagnostic in validation.diagnostics] == [
        "missing_artifact_content"
    ]

    result = _source_kg_builder().build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
        observations=request.execution_observations,
        prior_diagnostics=validation.diagnostics,
    )

    assert result.scenario_graph.scenarios == ()
    state = next(
        state
        for state in result.artifact_states
        if state.identity.kind is ArtifactKind.SCENARIO
    )
    assert state.status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
    assert [diagnostic.code for diagnostic in state.diagnostics] == [
        "missing_artifact_content"
    ]
    assert result.diagnostics == ()


def test_malformed_test_is_diagnostic_only() -> None:
    result = _build(
        _request(
            test_cases=(
                RawArtifact(ArtifactKind.TEST_CASE, "T1", "r1", "not-json"),
            )
        )
    )

    assert result.test_graph.test_cases == ()
    state = next(
        state
        for state in result.artifact_states
        if state.identity.kind is ArtifactKind.TEST_CASE
    )
    assert state.status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "malformed_test_json"
    ]


def test_observation_for_unrepresented_test_is_diagnostic_only() -> None:
    request = _request(
        test_cases=(RawArtifact(ArtifactKind.TEST_CASE, "T1", "r1", ""),),
        observations=(
            ExecutionObservation("O1", "T1", "r1", "r1", '{"outcome": "passed"}'),
        ),
    )
    validation = validate_analysis_request(request)

    result = _source_kg_builder().build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
        observations=request.execution_observations,
        prior_diagnostics=validation.diagnostics,
    )

    assert result.test_graph.test_cases == ()
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "test_case_not_graph_represented"
    ]


def test_malformed_observation_payload_is_diagnostic_only() -> None:
    request = _request(
        observations=(
            ExecutionObservation("O1", "T1", "r1", "r1", "not-json"),
        )
    )

    result = _build(request)

    assert result.test_graph.test_cases[0].executions == ()
    state = next(
        state
        for state in result.artifact_states
        if state.identity.kind is ArtifactKind.EXECUTION_OBSERVATION
    )
    assert state.status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        "malformed_execution_json"
    ]


def test_duplicate_observation_is_visible_and_not_associated() -> None:
    observations = (
        ExecutionObservation("O1", "T1", "r1", "r1", '{"value": 1}'),
        ExecutionObservation("O1", "T1", "r1", "r1", '{"value": 2}'),
    )
    request = _request(observations=observations)
    validation = validate_analysis_request(request)

    result = _source_kg_builder().build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
        observations=request.execution_observations,
        prior_diagnostics=validation.diagnostics,
    )

    observation_states = [
        state
        for state in result.artifact_states
        if state.identity.kind is ArtifactKind.EXECUTION_OBSERVATION
    ]
    assert len(observation_states) == 2
    assert all(
        state.status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
        for state in observation_states
    )
    assert result.test_graph.test_cases[0].executions == ()
    assert result.diagnostics == ()


def test_source_kg_build_is_collection_order_independent() -> None:
    scenario_a = RawArtifact(
        ArtifactKind.SCENARIO, "S1", "r1", "Scenario: A\n Given x"
    )
    scenario_b = RawArtifact(
        ArtifactKind.SCENARIO, "S2", "r1", "Scenario: B\n Given y"
    )
    test_a = RawArtifact(
        ArtifactKind.TEST_CASE, "T1", "r1", '{"name": "A", "assertions": ["x"]}'
    )
    test_b = RawArtifact(
        ArtifactKind.TEST_CASE, "T2", "r1", '{"name": "B", "assertions": ["y"]}'
    )
    first = _build(
        _request(
            scenarios=(scenario_a, scenario_b),
            test_cases=(test_a, test_b),
        )
    )
    second = _build(
        _request(
            scenarios=(scenario_b, scenario_a),
            test_cases=(test_b, test_a),
        )
    )

    assert first == second


def test_bpmn_failure_is_fatal_for_source_kg_build() -> None:
    with pytest.raises(BpmnParseError):
        _build(_request(bpmn_content="<not-xml"))
    with pytest.raises(BpmnParseError):
        _build(
            _request(
                bpmn_content=(
                    "<definitions><process id='p1'/><process id='p2'/></definitions>"
                )
            )
        )

