"""Analytical stage contract and behavior tests."""

from __future__ import annotations

from validation_service.analysis.candidate_discovery import CandidateDiscoveryStage
from validation_service.analysis.structural_traceability import (
    EVIDENCE_DESCRIPTION,
    StructuralTraceabilityStage,
)
from validation_service.analysis.validation_assessment import (
    NOT_ASSESSED_EXPLANATION,
    ValidationAssessmentStage,
)
from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
    AnalyticalQueryError,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.domain import graph as graph_records
from validation_service.domain.analysis import (
    AssessmentOutcome,
    CandidateRelationship,
    EvidenceCandidate,
    QueryFinding,
)
from validation_service.domain.artifacts import ArtifactIdentity, ArtifactKind, Provenance
from validation_service.domain.graph import (
    ModelElement,
    ModelGraph,
    ProcessModel,
    Scenario,
    ScenarioClause,
    ScenarioGraph,
    ScenarioStep,
    UkgGraph,
    UkgVersion,
)

UKG_VERSION_ID = "ukg-stage-test"


def _provenance(kind: ArtifactKind, artifact_id: str) -> Provenance:
    return Provenance(
        artifact=ArtifactIdentity(kind, artifact_id, "r1"),
        content_hash=f"hash-{artifact_id}",
    )


def _ukg() -> UkgGraph:
    scenario_provenance = _provenance(ArtifactKind.SCENARIO, "S-stage")
    test_provenance = _provenance(ArtifactKind.TEST_CASE, "T-stage")
    bpmn_provenance = _provenance(ArtifactKind.BPMN, "bpmn-stage")
    scenario = Scenario(
        "S-stage",
        "r1",
        "Stage scenario",
        (
            ScenarioStep(
                "scenario/S-stage@r1/step/0",
                0,
                ScenarioClause.WHEN,
                "action",
                scenario_provenance,
            ),
        ),
        scenario_provenance,
    )
    test_case = graph_records.TestCase(
        "T-stage",
        "r1",
        "Stage test",
        (),
        (),
        test_provenance,
    )
    process = ProcessModel(
        "process-stage",
        "Stage process",
        "process-1",
        "r1",
        "bpmn-stage",
        "r1",
        "xml-stage",
        (
            ModelElement(
                "model/activity",
                "userTask",
                "Activity",
                bpmn_provenance,
            ),
        ),
        (),
        bpmn_provenance,
    )
    return UkgGraph(
        version=UkgVersion(
            UKG_VERSION_ID,
            "b" * 64,
            "construction-test",
            "schema-test",
        ),
        model_graph=ModelGraph(process),
        scenario_graph=ScenarioGraph((scenario,)),
        test_graph=graph_records.TestGraph((test_case,)),
        integration_mappings=(),
        artifact_states=(),
    )


def _query_finding(
    *,
    finding_id: str = "finding-1",
    scenario_revision: str = "r1",
    test_revision: str = "r1",
    basis: str = STRUCTURAL_QUERY_BASIS,
    mapping_ids: tuple[str, ...] = ("m1",),
) -> QueryFinding:
    return QueryFinding(
        finding_id=finding_id,
        query_name=SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
        query_version=SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
        ukg_version_id=UKG_VERSION_ID,
        scenario_id="S-stage",
        test_id="T-stage",
        scenario_step_ids=("scenario/S-stage@r1/step/0",),
        model_element_ids=("model/activity",),
        test_step_ids=(),
        assertion_ids=(),
        mapping_ids=mapping_ids,
        provenance=(
            _provenance(ArtifactKind.SCENARIO, "S-stage"),
            _provenance(ArtifactKind.BPMN, "bpmn-stage"),
        ),
        scenario_revision=scenario_revision,
        test_revision=test_revision,
        basis=basis,
    )


class _RecordingQueryPort:
    def __init__(self, findings: tuple[QueryFinding, ...]):
        self._findings = findings
        self.calls: list[tuple[ScenarioTestCorrespondenceQuery, UkgGraph]] = []

    def execute(
        self,
        query: ScenarioTestCorrespondenceQuery,
        *,
        ukg: UkgGraph,
    ) -> tuple[QueryFinding, ...]:
        self.calls.append((query, ukg))
        return self._findings


def test_candidate_discovery_is_an_empty_v0_placeholder() -> None:
    assert CandidateDiscoveryStage().discover(ukg=_ukg()) == ()


def test_structural_traceability_consumes_query_port_once_and_derives_evidence() -> None:
    ukg = _ukg()
    findings = (
        _query_finding(finding_id="finding-a", mapping_ids=("m1",)),
        _query_finding(finding_id="finding-b", mapping_ids=("m2",)),
    )
    query_port = _RecordingQueryPort(findings)
    stage = StructuralTraceabilityStage(query_port=query_port)

    result = stage.analyze(ukg=ukg)

    assert len(query_port.calls) == 1
    query, supplied_ukg = query_port.calls[0]
    assert query.query_name == SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME
    assert query.query_version == SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION
    assert query.ukg_version_id == UKG_VERSION_ID
    assert query.basis == STRUCTURAL_QUERY_BASIS
    assert supplied_ukg is ukg
    assert result.query_findings == findings
    assert len(result.structural_findings) == 2
    assert result.structural_findings[0].scenario_id == "S-stage"
    assert result.structural_findings[0].model_element_ids == ("model/activity",)
    assert result.structural_findings[0].basis == STRUCTURAL_QUERY_BASIS
    assert len(result.evidence_candidates) == 1
    evidence = result.evidence_candidates[0]
    assert evidence.scenario_id == "S-stage"
    assert evidence.scenario_revision == "r1"
    assert evidence.test_id == "T-stage"
    assert evidence.test_revision == "r1"
    assert evidence.source_finding_ids == ("finding-a", "finding-b")
    assert evidence.basis == STRUCTURAL_QUERY_BASIS
    assert evidence.description == EVIDENCE_DESCRIPTION
    assert evidence.provenance
    assert evidence.evidence_id.startswith("evidence-")


def test_structural_traceability_empty_findings_remain_empty() -> None:
    query_port = _RecordingQueryPort(())
    result = StructuralTraceabilityStage(query_port=query_port).analyze(ukg=_ukg())

    assert query_port.calls
    assert result.query_findings == ()
    assert result.structural_findings == ()
    assert result.evidence_candidates == ()


def test_structural_traceability_rejects_missing_finding_revision_metadata() -> None:
    findings = (_query_finding(scenario_revision=""),)
    query_port = _RecordingQueryPort(findings)

    try:
        StructuralTraceabilityStage(query_port=query_port).analyze(ukg=_ukg())
    except AnalyticalQueryError as error:
        assert "revision" in str(error)
    else:
        raise AssertionError("expected AnalyticalQueryError")


def test_validation_assessment_is_not_assessed_and_preserves_outputs() -> None:
    ukg = _ukg()
    candidate = CandidateRelationship(
        scenario_id="S-stage",
        scenario_revision="r1",
        test_id="T-stage",
        test_revision="r1",
        basis=STRUCTURAL_QUERY_BASIS,
        provenance=(_provenance(ArtifactKind.SCENARIO, "S-stage"),),
    )
    evidence = EvidenceCandidate(
        evidence_id="evidence-1",
        scenario_id="S-stage",
        scenario_revision="r1",
        test_id="T-stage",
        test_revision="r1",
        source_finding_ids=("finding-1",),
        basis=STRUCTURAL_QUERY_BASIS,
        description="provisional",
        provenance=(),
    )

    assessments = ValidationAssessmentStage().assess(
        scenarios=ukg.scenario_graph.scenarios,
        candidates=(candidate,),
        evidence_candidates=(evidence,),
    )

    assert len(assessments) == 1
    assessment = assessments[0]
    assert assessment.scenario_id == "S-stage"
    assert assessment.scenario_revision == "r1"
    assert assessment.outcome is AssessmentOutcome.NOT_ASSESSED
    assert assessment.candidate_test_ids == ("T-stage",)
    assert assessment.evidence_candidate_ids == ("evidence-1",)
    assert assessment.explanation == NOT_ASSESSED_EXPLANATION


def test_validation_assessment_does_not_invent_candidates() -> None:
    ukg = _ukg()
    evidence = EvidenceCandidate(
        evidence_id="evidence-1",
        scenario_id="S-stage",
        scenario_revision="r1",
        test_id="T-stage",
        test_revision="r1",
        source_finding_ids=("finding-1",),
        basis=STRUCTURAL_QUERY_BASIS,
        description="provisional",
        provenance=(),
    )

    assessments = ValidationAssessmentStage().assess(
        scenarios=ukg.scenario_graph.scenarios,
        candidates=(),
        evidence_candidates=(evidence,),
    )

    assert len(assessments) == 1
    assert assessments[0].outcome is AssessmentOutcome.NOT_ASSESSED
    assert assessments[0].candidate_test_ids == ()
    assert assessments[0].evidence_candidate_ids == ("evidence-1",)
