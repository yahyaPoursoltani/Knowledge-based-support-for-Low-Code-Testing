"""Deterministic extraction tests for the three source graph parsers."""

from __future__ import annotations

import pytest

from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactKind,
    ExecutionObservation,
    RawArtifact,
    TargetProcessRef,
)
from validation_service.infrastructure.parsers.bpmn_xml import ElementTreeBpmnParser
from validation_service.infrastructure.parsers.execution_observation import (
    JsonExecutionObservationParser,
)
from validation_service.infrastructure.parsers.gherkin import LineGherkinParser
from validation_service.infrastructure.parsers.test_json import JsonTestCaseParser
from validation_service.ingestion import identities as graph_ids
from validation_service.ingestion.contracts import ArtifactParseError, BpmnParseError

BPMN_XML = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">
  <bpmn:process id="xml-process-1" name="Loan application">
    <bpmn:startEvent id="start" name="Start"/>
    <bpmn:userTask id="task-1" name="Check eligibility"/>
    <bpmn:exclusiveGateway id="gateway-1" name="Eligible?"/>
    <bpmn:endEvent id="end-1" name="Approved"/>
    <bpmn:sequenceFlow id="flow-1" sourceRef="start" targetRef="task-1"/>
    <bpmn:sequenceFlow id="flow-2" sourceRef="task-1" targetRef="gateway-1"/>
    <bpmn:sequenceFlow id="flow-3" sourceRef="gateway-1" targetRef="end-1">
      <bpmn:conditionExpression>eligible == true</bpmn:conditionExpression>
    </bpmn:sequenceFlow>
  </bpmn:process>
</bpmn:definitions>
"""

GHERKIN = """Feature: Loan application
Scenario: Eligible applicant approved
  Given an eligible applicant
  When they apply
  And they submit documents
  Then the loan is approved
  But no manual review is needed
"""

TEST_JSON = """{
  "name": "Eligibility and approval",
  "steps": ["complete eligibility", {"id": "local-step-1", "action": "submit"}],
  "assertions": ["outcome is approved", {"id": "local-a1", "expression": "approved"}],
  "inputs": ["applicant=eligible"],
  "preconditions": ["customer is active"]
}
"""


def _scope() -> AnalysisScope:
    return AnalysisScope("scope-1", TargetProcessRef("process-1", "r1"))


def _artifact(kind: ArtifactKind, artifact_id: str, content: str) -> RawArtifact:
    return RawArtifact(kind, artifact_id, "r1", content)


def test_bpmn_extracts_process_elements_flows_and_provenance() -> None:
    graph = ElementTreeBpmnParser().parse(
        _artifact(ArtifactKind.BPMN, "bpmn-artifact-1", BPMN_XML), _scope()
    )
    process = graph.process_model

    assert process.external_process_id == "process-1"
    assert process.external_process_revision == "r1"
    assert process.bpmn_artifact_id == "bpmn-artifact-1"
    assert process.bpmn_artifact_revision == "r1"
    assert process.bpmn_internal_process_id == "xml-process-1"
    assert len({process.external_process_id, process.bpmn_artifact_id}) == 2

    by_local_id = {element.source_local_id: element for element in process.elements}
    assert set(by_local_id) == {"start", "task-1", "gateway-1", "end-1"}
    assert by_local_id["task-1"].element_type == "userTask"
    assert by_local_id["gateway-1"].element_type == "exclusiveGateway"
    assert by_local_id["end-1"].provenance.bpmn_internal_process_id == "xml-process-1"
    assert by_local_id["task-1"].element_id != "task-1"

    flows = {flow.source_local_id: flow for flow in process.flows}
    assert flows["flow-1"].source_element_id == by_local_id["start"].element_id
    assert flows["flow-1"].target_element_id == by_local_id["task-1"].element_id
    assert flows["flow-2"].target_element_id == by_local_id["gateway-1"].element_id
    assert flows["flow-3"].target_element_id == by_local_id["end-1"].element_id
    assert flows["flow-3"].condition == "eligible == true"


def test_bpmn_rejects_malformed_missing_and_multiple_processes() -> None:
    parser = ElementTreeBpmnParser()

    with pytest.raises(BpmnParseError):
        parser.parse(_artifact(ArtifactKind.BPMN, "b", "<not-xml"), _scope())
    with pytest.raises(BpmnParseError):
        parser.parse(
            _artifact(ArtifactKind.BPMN, "b", "<definitions/>"), _scope()
        )
    with pytest.raises(BpmnParseError):
        parser.parse(
            _artifact(
                ArtifactKind.BPMN,
                "b",
                (
                    "<definitions><process id='p1'/><process id='p2'/>"
                    "</definitions>"
                ),
            ),
            _scope(),
        )


def test_bpmn_rejects_flow_to_unsupported_endpoint() -> None:
    xml = """<definitions>
      <process id="p1">
        <task id="task-1"/>
        <sequenceFlow id="f1" sourceRef="task-1" targetRef="missing"/>
      </process>
    </definitions>"""

    with pytest.raises(BpmnParseError, match="unsupported or missing"):
        ElementTreeBpmnParser().parse(
            _artifact(ArtifactKind.BPMN, "b", xml), _scope()
        )


def test_bpmn_rejects_duplicate_element_or_flow_ids() -> None:
    duplicate_element = """<definitions>
      <process id="p1"><task id="same"/><task id="same"/></process>
    </definitions>"""
    duplicate_flow = """<definitions>
      <process id="p1">
        <task id="t"/><endEvent id="e"/>
        <sequenceFlow id="same" sourceRef="t" targetRef="e"/>
        <sequenceFlow id="same" sourceRef="t" targetRef="e"/>
      </process>
    </definitions>"""

    with pytest.raises(BpmnParseError, match="duplicate BPMN element"):
        ElementTreeBpmnParser().parse(
            _artifact(ArtifactKind.BPMN, "b", duplicate_element), _scope()
        )
    with pytest.raises(BpmnParseError, match="duplicate BPMN flow"):
        ElementTreeBpmnParser().parse(
            _artifact(ArtifactKind.BPMN, "b", duplicate_flow), _scope()
        )


def test_gherkin_preserves_steps_and_and_but_continuation() -> None:
    scenario = LineGherkinParser().parse(
        _artifact(ArtifactKind.SCENARIO, "S1", GHERKIN)
    )

    assert scenario.scenario_id == "S1"
    assert scenario.name == "Eligible applicant approved"
    assert [step.text for step in scenario.steps] == [
        "an eligible applicant",
        "they apply",
        "they submit documents",
        "the loan is approved",
        "no manual review is needed",
    ]
    assert [step.clause.value for step in scenario.steps] == [
        "given",
        "when",
        "when",
        "then",
        "then",
    ]
    assert [step.position for step in scenario.steps] == [0, 1, 2, 3, 4]
    assert len({step.step_id for step in scenario.steps}) == 5
    assert scenario.steps[0].provenance.artifact.artifact_id == "S1"


def test_gherkin_rejects_outline_and_malformed_snippets() -> None:
    parser = LineGherkinParser()

    with pytest.raises(ArtifactParseError) as outline:
        parser.parse(
            _artifact(
                ArtifactKind.SCENARIO,
                "S1",
                "Scenario Outline: outline\n Given <x>\n Then <y>\n Examples:\n |x|y|",
            )
        )
    assert outline.value.code == "unsupported_scenario_outline"

    with pytest.raises(ArtifactParseError):
        parser.parse(_artifact(ArtifactKind.SCENARIO, "S1", "Given orphan"))
    with pytest.raises(ArtifactParseError):
        parser.parse(_artifact(ArtifactKind.SCENARIO, "S1", "Scenario: A\nScenario: B"))


def test_test_json_preserves_steps_assertions_inputs_and_preconditions() -> None:
    test_case = JsonTestCaseParser().parse(
        _artifact(ArtifactKind.TEST_CASE, "T1", TEST_JSON)
    )

    assert test_case.test_id == "T1"
    assert test_case.revision == "r1"
    assert test_case.name == "Eligibility and approval"
    assert [step.action for step in test_case.steps] == [
        "complete eligibility",
        "submit",
    ]
    assert [assertion.expression for assertion in test_case.assertions] == [
        "outcome is approved",
        "approved",
    ]
    assert test_case.steps[1].source_local_id == "local-step-1"
    assert test_case.assertions[1].source_local_id == "local-a1"
    assert test_case.inputs == ("applicant=eligible",)
    assert test_case.preconditions == ("customer is active",)
    assert test_case.executions == ()
    assert len({step.step_id for step in test_case.steps}) == 2
    assert len({assertion.assertion_id for assertion in test_case.assertions}) == 2


def test_test_json_rejects_malformed_definitions() -> None:
    parser = JsonTestCaseParser()

    with pytest.raises(ArtifactParseError):
        parser.parse(_artifact(ArtifactKind.TEST_CASE, "T1", "not-json"))
    with pytest.raises(ArtifactParseError):
        parser.parse(_artifact(ArtifactKind.TEST_CASE, "T1", '{"steps": []}'))
    with pytest.raises(ArtifactParseError):
        parser.parse(
            _artifact(ArtifactKind.TEST_CASE, "T1", '{"name": "T", "steps": [3]}')
        )


def test_execution_observation_outcome_extraction() -> None:
    parser = JsonExecutionObservationParser()

    assert (
        parser.parse(ExecutionObservation("O1", "T1", "r1", "r1", '{"outcome":"passed"}'))
        == "passed"
    )
    assert parser.parse(ExecutionObservation("O1", "T1", "r1", "r1", "{}")) is None
    with pytest.raises(ArtifactParseError):
        parser.parse(ExecutionObservation("O1", "T1", "r1", "r1", "not-json"))


def test_graph_element_identities_do_not_collide_across_scenarios_or_tests() -> None:
    scenario_parser = LineGherkinParser()
    first = scenario_parser.parse(
        _artifact(ArtifactKind.SCENARIO, "S1", "Scenario: A\n Given x")
    )
    second = scenario_parser.parse(
        _artifact(ArtifactKind.SCENARIO, "S2", "Scenario: B\n Given x")
    )
    assert first.steps[0].step_id != second.steps[0].step_id

    test_parser = JsonTestCaseParser()
    first_test = test_parser.parse(
        _artifact(
            ArtifactKind.TEST_CASE,
            "T1",
            '{"name": "A", "assertions": ["x"]}',
        )
    )
    second_test = test_parser.parse(
        _artifact(
            ArtifactKind.TEST_CASE,
            "T2",
            '{"name": "B", "assertions": ["x"]}',
        )
    )
    assert first_test.assertions[0].assertion_id != second_test.assertions[0].assertion_id
    assert first_test.assertions[0].assertion_id != first.steps[0].step_id


def test_graph_element_identity_includes_artifact_kind_revision_and_local_position() -> None:
    assert graph_ids.model_element_id("b", "r1", "e") != graph_ids.model_element_id(
        "b", "r2", "e"
    )
    assert graph_ids.scenario_step_id("S", "r1", 0) != graph_ids.scenario_step_id(
        "S", "r2", 0
    )
    assert graph_ids.scenario_step_id("S", "r1", 0) != graph_ids.test_step_id(
        "S", "r1", 0
    )
    assert graph_ids.assertion_id("T", "r1", 0) != graph_ids.test_step_id(
        "T", "r1", 0
    )
    assert graph_ids.execution_id("T", "r1", "O", "r1") != graph_ids.execution_id(
        "T", "r2", "O", "r1"
    )
    assert graph_ids.execution_id("T", "r1", "O", "r1") != graph_ids.execution_id(
        "T", "r1", "O", "r2"
    )
