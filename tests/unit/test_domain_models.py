"""Domain graph and analysis record invariants."""

from dataclasses import FrozenInstanceError

import pytest

from validation_service.domain import graph as graph_records
from validation_service.domain.analysis import (
    AnalysisOutcome,
    AnalysisResult,
    AssessmentOutcome,
    CandidateRelationship,
    EvidenceCandidate,
    QueryFinding,
    StructuralFinding,
    ValidationAssessment,
)
from validation_service.domain.artifacts import (
    ArtifactIdentity,
    ArtifactKind,
    ArtifactProcessingStatus,
    ArtifactState,
    Provenance,
)
from validation_service.domain.graph import (
    Assertion,
    IntegrationMapping,
    MappingRelation,
    ModelElement,
    ModelFlow,
    ModelGraph,
    ProcessModel,
    Scenario,
    ScenarioClause,
    ScenarioGraph,
    ScenarioStep,
    UkgGraph,
    UkgVersion,
)


def _provenance(kind: ArtifactKind, artifact_id: str) -> Provenance:
    return Provenance(
        artifact=ArtifactIdentity(kind, artifact_id, "r1"),
        content_hash=f"hash-{artifact_id}",
    )


def _graphs() -> tuple[
    ModelGraph, ScenarioGraph, graph_records.TestGraph, IntegrationMapping
]:
    bpmn_provenance = _provenance(ArtifactKind.BPMN, "bpmn-1")
    scenario_provenance = _provenance(ArtifactKind.SCENARIO, "S1")
    test_provenance = _provenance(ArtifactKind.TEST_CASE, "T1")

    task = ModelElement("task-1", "task", "Check eligibility", bpmn_provenance)
    approved = ModelElement("end-1", "end_event", "Approved", bpmn_provenance)
    process = ProcessModel(
        process_model_id="process-model-1",
        name="Loan application",
        external_process_id="process-1",
        external_process_revision="r1",
        bpmn_artifact_id="bpmn-1",
        bpmn_artifact_revision="r1",
        bpmn_internal_process_id="xml-process-1",
        elements=(task, approved),
        flows=(ModelFlow("flow-1", "task-1", "end-1", None, bpmn_provenance),),
        provenance=bpmn_provenance,
    )
    model_graph = ModelGraph(process)

    steps = (
        ScenarioStep(
            "S1-given", 0, ScenarioClause.GIVEN, "an eligible applicant", scenario_provenance
        ),
        ScenarioStep("S1-when", 1, ScenarioClause.WHEN, "they apply", scenario_provenance),
        ScenarioStep("S1-then", 2, ScenarioClause.THEN, "approved", scenario_provenance),
    )
    scenario_graph = ScenarioGraph(
        (
            Scenario(
                "S1",
                "r1",
                "Eligible applicant approved",
                steps,
                scenario_provenance,
            ),
        )
    )

    assertion = Assertion("A1", "outcome is approved", test_provenance)
    execution = graph_records.TestExecution(
        "E1",
        "T1",
        "r1",
        "r1",
        "passed",
        '{"outcome": "passed"}',
        test_provenance,
        "E1",
    )
    test_case = graph_records.TestCase(
        test_id="T1",
        revision="r1",
        name="Eligibility and approval",
        steps=(
            graph_records.TestStep("T1-step", 0, "complete eligibility", test_provenance),
        ),
        assertions=(assertion,),
        executions=(execution,),
        provenance=test_provenance,
    )
    test_graph = graph_records.TestGraph((test_case,))

    mapping = IntegrationMapping(
        mapping_id="m1",
        relation=MappingRelation.EXPRESSES,
        source_element_id="S1-when",
        target_model_element_id="task-1",
        basis="explicit_fixture",
        inferred=False,
        provenance=(scenario_provenance, bpmn_provenance),
    )
    return model_graph, scenario_graph, test_graph, mapping


def _artifact_states() -> tuple[ArtifactState, ...]:
    return tuple(
        ArtifactState(
            identity=ArtifactIdentity(kind, artifact_id, "r1"),
            content_hash=f"hash-{artifact_id}",
            status=ArtifactProcessingStatus.GRAPH_REPRESENTED,
        )
        for kind, artifact_id in (
            (ArtifactKind.BPMN, "bpmn-1"),
            (ArtifactKind.SCENARIO, "S1"),
            (ArtifactKind.TEST_CASE, "T1"),
        )
    )


def test_source_graphs_and_integrated_ukg_are_distinct() -> None:
    model_graph, scenario_graph, test_graph, mapping = _graphs()
    ukg = UkgGraph(
        version=UkgVersion("ukg-1", "state-1", "construction-v1", "v0"),
        model_graph=model_graph,
        scenario_graph=scenario_graph,
        test_graph=test_graph,
        integration_mappings=(mapping,),
        artifact_states=_artifact_states(),
    )

    assert isinstance(ukg.model_graph, ModelGraph)
    assert isinstance(ukg.scenario_graph, ScenarioGraph)
    assert isinstance(ukg.test_graph, graph_records.TestGraph)
    assert ukg.model_graph is model_graph
    assert ukg.scenario_graph is scenario_graph
    assert ukg.test_graph is test_graph
    assert ukg.integration_mappings[0].basis == "explicit_fixture"
    assert ukg.integration_mappings[0].inferred is False


def test_external_process_bpmn_artifact_and_internal_process_ids_are_distinct() -> None:
    model_graph, _, _, _ = _graphs()
    process = model_graph.process_model

    assert process.external_process_id == "process-1"
    assert process.bpmn_artifact_id == "bpmn-1"
    assert process.bpmn_internal_process_id == "xml-process-1"
    assert len({process.external_process_id, process.bpmn_artifact_id}) == 2


def test_source_provenance_is_preserved_on_graph_elements() -> None:
    model_graph, scenario_graph, test_graph, mapping = _graphs()

    assert model_graph.process_model.elements[0].provenance.artifact.artifact_id == "bpmn-1"
    assert scenario_graph.scenarios[0].steps[0].provenance.artifact.kind is ArtifactKind.SCENARIO
    assert test_graph.test_cases[0].assertions[0].provenance.artifact.artifact_id == "T1"
    assert {provenance.artifact.kind for provenance in mapping.provenance} == {
        ArtifactKind.SCENARIO,
        ArtifactKind.BPMN,
    }


def test_query_finding_empty_and_assessment_not_assessed_are_distinct() -> None:
    finding = QueryFinding(
        finding_id="finding-1",
        query_name="scenario_test_correspondence",
        query_version="q1",
        ukg_version_id="ukg-1",
        scenario_id="S1",
        test_id="T1",
        scenario_step_ids=(),
        model_element_ids=(),
        test_step_ids=(),
        assertion_ids=(),
        mapping_ids=(),
        provenance=(),
    )
    assessment = ValidationAssessment(
        scenario_id="S1",
        scenario_revision="r1",
        outcome=AssessmentOutcome.NOT_ASSESSED,
        candidate_test_ids=(),
        evidence_candidate_ids=(),
        explanation="No semantic validation was performed.",
    )
    result = AnalysisResult(
        run_id="run-1",
        scope_id="scope-1",
        outcome=AnalysisOutcome.COMPLETED,
        analysis_method_version="method-v1",
        ukg_version_id="ukg-1",
        query_findings=(finding,),
        assessments=(assessment,),
    )

    assert finding.scenario_step_ids == ()
    assert assessment.outcome is AssessmentOutcome.NOT_ASSESSED
    assert result.outcome is AnalysisOutcome.COMPLETED
    assert result.assessments[0].outcome is AssessmentOutcome.NOT_ASSESSED
    assert not hasattr(finding, "validated")
    assert not hasattr(result, "validated")
    assert not hasattr(result, "mbtt")


def test_candidates_findings_evidence_and_assessments_remain_distinct() -> None:
    finding = QueryFinding(
        finding_id="finding-1",
        query_name="scenario_test_correspondence",
        query_version="q1",
        ukg_version_id="ukg-1",
        scenario_id="S1",
        test_id="T1",
        scenario_step_ids=("S1-when",),
        model_element_ids=("task-1",),
        test_step_ids=("T1-step",),
        assertion_ids=("A1",),
        mapping_ids=("m1",),
        provenance=(),
    )
    candidate = CandidateRelationship("S1", "r1", "T1", "r1", "explicit_fixture")
    structural = StructuralFinding(
        "S1",
        "r1",
        "T1",
        "r1",
        ("task-1",),
        ("m1",),
        "explicit_fixture",
        (),
    )
    evidence = EvidenceCandidate(
        evidence_id="evidence-1",
        scenario_id="S1",
        scenario_revision="r1",
        test_id="T1",
        test_revision="r1",
        source_finding_ids=("finding-1",),
        basis="explicit_fixture",
        description="A structural graph path was found.",
        provenance=(),
    )
    assessment = ValidationAssessment(
        "S1",
        "r1",
        AssessmentOutcome.NOT_ASSESSED,
        ("T1",),
        ("evidence-1",),
        "Evidence sufficiency is not assessed in V0.",
    )
    result = AnalysisResult(
        run_id="run-1",
        scope_id="scope-1",
        outcome=AnalysisOutcome.COMPLETED,
        analysis_method_version="method-v1",
        candidates=(candidate,),
        structural_findings=(structural,),
        query_findings=(finding,),
        evidence_candidates=(evidence,),
        assessments=(assessment,),
    )

    assert result.candidates[0].basis == "explicit_fixture"
    assert result.structural_findings[0].model_element_ids == ("task-1",)
    assert result.evidence_candidates[0].source_finding_ids == ("finding-1",)
    assert result.assessments[0].outcome is AssessmentOutcome.NOT_ASSESSED


def test_records_and_nested_collections_are_immutable() -> None:
    model_graph, scenario_graph, test_graph, mapping = _graphs()
    ukg = UkgGraph(
        version=UkgVersion("ukg-1", "state-1", "construction-v1", "v0"),
        model_graph=model_graph,
        scenario_graph=scenario_graph,
        test_graph=test_graph,
        integration_mappings=(mapping,),
        artifact_states=_artifact_states(),
    )
    assessment = ValidationAssessment(
        "S1",
        "r1",
        AssessmentOutcome.NOT_ASSESSED,
        (),
        (),
        "not assessed",
    )
    result = AnalysisResult(
        run_id="run-1",
        scope_id="scope-1",
        outcome=AnalysisOutcome.COMPLETED,
        analysis_method_version="method-v1",
        assessments=(assessment,),
    )

    with pytest.raises(FrozenInstanceError):
        ukg.scenario_graph = scenario_graph  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        result.assessments = ()  # type: ignore[misc]
    with pytest.raises(AttributeError):
        ukg.integration_mappings.append(mapping)  # type: ignore[attr-defined]
