"""In-memory fixture integration and UKG construction tests."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from validation_service.analysis.fixtures.loan_approval import (
    BPMN_LOAN_R1,
    LOAN_APPROVAL_FIXTURE_MAPPINGS,
    SCENARIO_S1_R1,
)
from validation_service.analysis.knowledge_graph_integration import (
    EXPLICIT_FIXTURE_BASIS,
    FIXTURE_ARTIFACT_NOT_REPRESENTED,
    FIXTURE_MAPPING_NOT_APPLICABLE,
    FixtureArtifactBinding,
    FixtureMappingSpec,
    KnowledgeGraphIntegrationError,
    KnowledgeGraphIntegrator,
    compute_fixture_fingerprint,
)
from validation_service.application.request import AnalysisRequest, RawArtifact
from validation_service.application.ukg_identity import build_ukg_version
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactKind,
    ArtifactProcessingStatus,
    TargetProcessRef,
)
from validation_service.domain.graph import MappingRelation
from validation_service.domain.hashing import sha256_content_hash
from validation_service.infrastructure.parsers.bpmn_xml import ElementTreeBpmnParser
from validation_service.infrastructure.parsers.gherkin import LineGherkinParser
from validation_service.infrastructure.parsers.test_json import JsonTestCaseParser
from validation_service.ingestion.source_kg_builder import SourceKnowledgeGraphBuilder

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "data" / "sample" / "loan-approval"


def _read(name: str) -> str:
    return (SAMPLE_DIR / name).read_text(encoding="utf-8")


def _request(
    *,
    bpmn_content: str | None = None,
    scenario_content: str | None = None,
    test_content: str | None = None,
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
                content=_read("test-case.json") if test_content is None else test_content,
            ),
        ),
    )


def _source_result(request: AnalysisRequest):
    builder = SourceKnowledgeGraphBuilder(
        bpmn_parser=ElementTreeBpmnParser(),
        gherkin_parser=LineGherkinParser(),
        test_case_parser=JsonTestCaseParser(),
    )
    return builder.build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
    )


def _integrate(
    *,
    request: AnalysisRequest | None = None,
    fixture_mappings: tuple[FixtureMappingSpec, ...] = LOAN_APPROVAL_FIXTURE_MAPPINGS,
):
    request = request or _request()
    source_result = _source_result(request)
    integrator = KnowledgeGraphIntegrator(fixture_mappings=fixture_mappings)
    version = build_ukg_version(
        request,
        fixture_fingerprint=integrator.fixture_fingerprint,
    )
    result = integrator.integrate(
        model_graph=source_result.model_graph,
        scenario_graph=source_result.scenario_graph,
        test_graph=source_result.test_graph,
        artifact_states=source_result.artifact_states,
        ukg_version=version,
    )
    return result, source_result, integrator, version


def _integrate_with_version(
    *,
    request: AnalysisRequest,
    integrator: KnowledgeGraphIntegrator,
    ukg_version,
):
    source_result = _source_result(request)
    return integrator.integrate(
        model_graph=source_result.model_graph,
        scenario_graph=source_result.scenario_graph,
        test_graph=source_result.test_graph,
        artifact_states=source_result.artifact_states,
        ukg_version=ukg_version,
    )


def _source_steps(source_result):
    return {
        step.step_id: step
        for scenario in source_result.scenario_graph.scenarios
        for step in scenario.steps
    }


def _test_steps(source_result):
    return {
        step.step_id: step
        for test_case in source_result.test_graph.test_cases
        for step in test_case.steps
    }


def _assertions(source_result):
    return {
        assertion.assertion_id: assertion
        for test_case in source_result.test_graph.test_cases
        for assertion in test_case.assertions
    }


def _model_elements(source_result):
    return {
        element.element_id: element
        for element in source_result.model_graph.process_model.elements
    }


def test_integrates_three_source_graphs_into_ukg() -> None:
    result, source_result, _, _ = _integrate()

    ukg = result.ukg
    assert ukg.version.schema_version == "ukg-schema-v0"
    assert len(ukg.integration_mappings) == 4
    assert result.unmapped_artifacts == ()
    assert result.diagnostics == ()
    assert ukg.model_graph is source_result.model_graph
    assert ukg.scenario_graph is source_result.scenario_graph
    assert ukg.test_graph is source_result.test_graph
    assert ukg.artifact_states is source_result.artifact_states


def test_loan_approval_fixture_creates_expected_mappings() -> None:
    result, source_result, _, _ = _integrate()
    source_steps = _source_steps(source_result)
    test_steps = _test_steps(source_result)
    assertions = _assertions(source_result)
    model_elements = _model_elements(source_result)

    expected = {
        "fixture-loan-approval-s1-when-eligibility-check": (
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/2",
            "model/loan-bpmn@r1/element/check-eligibility",
        ),
        "fixture-loan-approval-t1-step-eligibility-check": (
            MappingRelation.EXERCISES,
            "test/T1@r1/step/0",
            "model/loan-bpmn@r1/element/check-eligibility",
        ),
        "fixture-loan-approval-s1-then-approved": (
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/3",
            "model/loan-bpmn@r1/element/approved",
        ),
        "fixture-loan-approval-t1-assertion-approved": (
            MappingRelation.CHECKS,
            "test/T1@r1/assertion/0",
            "model/loan-bpmn@r1/element/approved",
        ),
    }
    actual = {
        mapping.mapping_id: (
            mapping.relation,
            mapping.source_element_id,
            mapping.target_model_element_id,
        )
        for mapping in result.ukg.integration_mappings
    }
    assert actual == expected

    by_id = {mapping.mapping_id: mapping for mapping in result.ukg.integration_mappings}
    scenario_when = by_id["fixture-loan-approval-s1-when-eligibility-check"]
    assert scenario_when.provenance == (
        source_steps["scenario/S1@r1/step/2"].provenance,
        model_elements[
            "model/loan-bpmn@r1/element/check-eligibility"
        ].provenance,
    )
    test_step = by_id["fixture-loan-approval-t1-step-eligibility-check"]
    assert test_step.provenance == (
        test_steps["test/T1@r1/step/0"].provenance,
        model_elements[
            "model/loan-bpmn@r1/element/check-eligibility"
        ].provenance,
    )
    scenario_then = by_id["fixture-loan-approval-s1-then-approved"]
    assert scenario_then.provenance == (
        source_steps["scenario/S1@r1/step/3"].provenance,
        model_elements["model/loan-bpmn@r1/element/approved"].provenance,
    )
    assertion = by_id["fixture-loan-approval-t1-assertion-approved"]
    assert assertion.provenance == (
        assertions["test/T1@r1/assertion/0"].provenance,
        model_elements["model/loan-bpmn@r1/element/approved"].provenance,
    )

    for mapping in result.ukg.integration_mappings:
        assert mapping.basis == EXPLICIT_FIXTURE_BASIS
        assert mapping.inferred is False
        assert len(mapping.provenance) == 2
        assert all(provenance.content_hash for provenance in mapping.provenance)
        assert all(
            provenance.artifact.kind in {ArtifactKind.BPMN, ArtifactKind.SCENARIO}
            if mapping.relation is MappingRelation.EXPRESSES
            else provenance.artifact.kind
            in {ArtifactKind.BPMN, ArtifactKind.TEST_CASE}
            for provenance in mapping.provenance
        )


def test_integration_preserves_source_graph_records_and_order() -> None:
    result, source_result, _, _ = _integrate()
    ukg = result.ukg

    assert ukg.model_graph.process_model.elements == (
        source_result.model_graph.process_model.elements
    )
    assert ukg.model_graph.process_model.flows == (
        source_result.model_graph.process_model.flows
    )
    assert ukg.scenario_graph.scenarios == source_result.scenario_graph.scenarios
    assert ukg.test_graph.test_cases == source_result.test_graph.test_cases
    assert [step.text for step in ukg.scenario_graph.scenarios[0].steps] == [
        "an eligible applicant",
        "the applicant submits a loan application",
        "the eligibility check is completed",
        "the loan is approved",
    ]
    assert [step.action for step in ukg.test_graph.test_cases[0].steps] == [
        "complete eligibility check",
        "submit loan application",
    ]


def test_integration_preserves_artifact_states_and_hashes() -> None:
    result, source_result, _, _ = _integrate()
    assert result.ukg.artifact_states == source_result.artifact_states
    assert source_result.artifact_states[0].content_hash == (
        "8a46d32cedcfe778cdfe6848d01c4eb3dc0de842873590ce2f0c06492cccc7c5"
    )
    scenario_state = next(
        state
        for state in result.ukg.artifact_states
        if state.identity.kind is ArtifactKind.SCENARIO
    )
    assert scenario_state.identity.artifact_id == "S1"
    assert scenario_state.identity.revision == "r1"
    assert scenario_state.status is ArtifactProcessingStatus.GRAPH_REPRESENTED


def test_mapping_relations_are_only_explicit_fixture_relations() -> None:
    result, _, _, _ = _integrate()
    assert {
        mapping.relation for mapping in result.ukg.integration_mappings
    } == {
        MappingRelation.EXPRESSES,
        MappingRelation.EXERCISES,
        MappingRelation.CHECKS,
    }
    assert not hasattr(result.ukg, "validated")
    assert all(not hasattr(mapping, "validated") for mapping in result.ukg.integration_mappings)


def test_invalid_mapping_source_endpoint_raises() -> None:
    invalid = replace(
        LOAN_APPROVAL_FIXTURE_MAPPINGS[0],
        mapping_id="invalid-source-endpoint",
        source_element_id="scenario/S1@r1/step/999",
    )
    with pytest.raises(KnowledgeGraphIntegrationError, match="source element"):
        _integrate(fixture_mappings=(invalid,))


def test_invalid_mapping_target_endpoint_raises() -> None:
    invalid = replace(
        LOAN_APPROVAL_FIXTURE_MAPPINGS[0],
        mapping_id="invalid-target-endpoint",
        target_model_element_id="model/loan-bpmn@r1/element/missing",
    )
    with pytest.raises(KnowledgeGraphIntegrationError, match="target model element"):
        _integrate(fixture_mappings=(invalid,))


def test_relation_source_type_mismatch_raises() -> None:
    invalid = replace(
        LOAN_APPROVAL_FIXTURE_MAPPINGS[0],
        mapping_id="wrong-source-type",
        source_element_id="test/T1@r1/step/0",
    )
    with pytest.raises(KnowledgeGraphIntegrationError, match="not a ScenarioStep"):
        _integrate(fixture_mappings=(invalid,))


def test_duplicate_mapping_ids_raise() -> None:
    duplicate = LOAN_APPROVAL_FIXTURE_MAPPINGS[0]
    with pytest.raises(KnowledgeGraphIntegrationError, match="duplicate mapping_id"):
        _integrate(fixture_mappings=(duplicate, duplicate))


def test_stale_fixture_mapping_is_diagnostic_and_skipped() -> None:
    modified_scenario = _read("scenario.feature").replace(
        "an eligible applicant", "a different applicant"
    )
    request = _request(scenario_content=modified_scenario)
    result, source_result, _, _ = _integrate(
        request=request,
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS,
    )

    mapping_ids = {mapping.mapping_id for mapping in result.ukg.integration_mappings}
    assert mapping_ids == {
        "fixture-loan-approval-t1-step-eligibility-check",
        "fixture-loan-approval-t1-assertion-approved",
    }
    assert {diagnostic.code for diagnostic in result.diagnostics} == {
        FIXTURE_MAPPING_NOT_APPLICABLE
    }
    assert len(result.diagnostics) == 2
    scenario_state = next(
        state
        for state in source_result.artifact_states
        if state.identity.kind is ArtifactKind.SCENARIO
    )
    assert scenario_state.content_hash != SCENARIO_S1_R1.content_hash
    assert result.ukg.artifact_states is source_result.artifact_states
    assert all(
        mapping.source_element_id != "scenario/S1@r1/step/2"
        for mapping in result.ukg.integration_mappings
    )


def test_unmapped_represented_artifacts_are_retained_and_reported() -> None:
    result, source_result, _, _ = _integrate(fixture_mappings=())
    assert result.ukg.integration_mappings == ()
    represented = {
        state.identity
        for state in source_result.artifact_states
        if state.status is ArtifactProcessingStatus.GRAPH_REPRESENTED
    }
    assert set(result.unmapped_artifacts) == represented
    assert result.ukg.artifact_states is source_result.artifact_states
    assert result.diagnostics == ()


def test_integration_is_deterministic_and_fixture_order_independent() -> None:
    first, _, _, _ = _integrate()
    second, _, _, _ = _integrate()
    reversed_result, _, _, _ = _integrate(
        fixture_mappings=tuple(reversed(LOAN_APPROVAL_FIXTURE_MAPPINGS))
    )

    assert first == second
    assert first == reversed_result
    assert compute_fixture_fingerprint(
        LOAN_APPROVAL_FIXTURE_MAPPINGS
    ) == compute_fixture_fingerprint(tuple(reversed(LOAN_APPROVAL_FIXTURE_MAPPINGS)))
    assert compute_fixture_fingerprint(LOAN_APPROVAL_FIXTURE_MAPPINGS) == (
        "fe5f7b45647b4a5b195d338c33d18799860ec1e6dca626e7d266ee86fed371f3"
    )
    assert all(
        len(compute_fixture_fingerprint((mapping,))) == 64
        for mapping in LOAN_APPROVAL_FIXTURE_MAPPINGS
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mapping_id", "fixture-loan-approval-renamed"),
        ("relation", MappingRelation.CHECKS),
        ("source_element_id", "scenario/S1@r1/step/3"),
        ("target_model_element_id", "model/loan-bpmn@r1/element/approved"),
        (
            "source_artifact",
            replace(SCENARIO_S1_R1, content_hash="b" * 64),
        ),
        (
            "target_artifact",
            replace(BPMN_LOAN_R1, content_hash="c" * 64),
        ),
    ],
)
def test_fixture_fingerprint_includes_each_declaration_field(
    field: str,
    value: object,
) -> None:
    base_mapping = LOAN_APPROVAL_FIXTURE_MAPPINGS[0]
    changed_mapping = replace(base_mapping, **{field: value})
    assert compute_fixture_fingerprint((base_mapping,)) != compute_fixture_fingerprint(
        (changed_mapping,)
    )


def test_fixture_and_content_changes_change_ukg_identity() -> None:
    request = _request()
    integrator = KnowledgeGraphIntegrator(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    )
    base_version = build_ukg_version(
        request, fixture_fingerprint=integrator.fixture_fingerprint
    )

    changed_integrator = KnowledgeGraphIntegrator(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS[:1]
    )
    changed_fixture_version = build_ukg_version(
        request, fixture_fingerprint=changed_integrator.fixture_fingerprint
    )
    assert changed_fixture_version.construction_version != (
        base_version.construction_version
    )
    assert changed_fixture_version.state_key != base_version.state_key
    assert changed_fixture_version.version_id != base_version.version_id

    changed_request = _request(
        scenario_content=_read("scenario.feature").replace(
            "an eligible applicant", "a different applicant"
        )
    )
    changed_content_version = build_ukg_version(
        changed_request, fixture_fingerprint=integrator.fixture_fingerprint
    )
    assert changed_content_version.state_key != base_version.state_key
    assert changed_content_version.version_id != base_version.version_id


def test_integrate_rejects_fixture_fingerprint_mismatch() -> None:
    request = _request()
    configured_integrator = KnowledgeGraphIntegrator(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    )
    version = build_ukg_version(
        request, fixture_fingerprint=configured_integrator.fixture_fingerprint
    )
    different_integrator = KnowledgeGraphIntegrator(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS[:1]
    )
    with pytest.raises(KnowledgeGraphIntegrationError, match="fixture fingerprint"):
        _integrate_with_version(
            request=request,
            integrator=different_integrator,
            ukg_version=version,
        )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("schema_version", "ukg-schema-other", "schema metadata"),
        ("construction_version", "not-canonical", "construction version"),
        ("state_key", "not-a-sha256", "state_key"),
        ("version_id", "ukg-wrong", "version_id"),
    ],
)
def test_integrate_rejects_inconsistent_version_metadata(
    field: str,
    value: str,
    message: str,
) -> None:
    request = _request()
    integrator = KnowledgeGraphIntegrator(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    )
    version = build_ukg_version(
        request, fixture_fingerprint=integrator.fixture_fingerprint
    )
    bad_version = replace(version, **{field: value})
    with pytest.raises(KnowledgeGraphIntegrationError, match=message):
        _integrate_with_version(
            request=request,
            integrator=integrator,
            ukg_version=bad_version,
        )


def test_diagnostic_only_fixture_artifact_is_reported_not_mapped() -> None:
    malformed_scenario = "not a scenario"
    request = _request(scenario_content=malformed_scenario)
    binding = FixtureArtifactBinding(
        identity=SCENARIO_S1_R1.identity,
        content_hash=sha256_content_hash(malformed_scenario),
    )
    fixture = FixtureMappingSpec(
        mapping_id="fixture-targets-diagnostic-only-scenario",
        relation=MappingRelation.EXPRESSES,
        source_element_id="scenario/S1@r1/step/2",
        target_model_element_id="model/loan-bpmn@r1/element/check-eligibility",
        source_artifact=binding,
        target_artifact=BPMN_LOAN_R1,
    )
    result, source_result, _, _ = _integrate(
        request=request,
        fixture_mappings=(fixture,),
    )

    assert result.ukg.integration_mappings == ()
    assert [diagnostic.code for diagnostic in result.diagnostics] == [
        FIXTURE_ARTIFACT_NOT_REPRESENTED
    ]
    scenario_state = next(
        state
        for state in source_result.artifact_states
        if state.identity.kind is ArtifactKind.SCENARIO
    )
    assert scenario_state.status is ArtifactProcessingStatus.DIAGNOSTIC_ONLY
    assert result.ukg.artifact_states is source_result.artifact_states


def test_integration_produces_no_validation_relationships() -> None:
    result, _, _, _ = _integrate()
    relations = {
        mapping.relation.value for mapping in result.ukg.integration_mappings
    }
    assert relations == {"expresses", "exercises", "checks"}
    assert "validates" not in relations
    assert not hasattr(result.ukg, "validation_relationships")
    assert not hasattr(result.ukg, "mbtt")


@pytest.mark.parametrize(
    ("fixture_mappings", "message"),
    [
        ((object(),), "FixtureMappingSpec"),
        (
            (
                replace(
                    LOAN_APPROVAL_FIXTURE_MAPPINGS[0],
                    relation="not-a-relation",
                ),
            ),
            "relation must be a MappingRelation",
        ),
        (
            (
                replace(
                    LOAN_APPROVAL_FIXTURE_MAPPINGS[0],
                    source_artifact=object(),
                ),
            ),
            "FixtureArtifactBinding",
        ),
    ],
)
def test_malformed_fixture_declarations_raise_integration_error(
    fixture_mappings,
    message: str,
) -> None:
    integrator = KnowledgeGraphIntegrator(fixture_mappings=fixture_mappings)

    with pytest.raises(KnowledgeGraphIntegrationError, match=message):
        _ = integrator.fixture_fingerprint
    with pytest.raises(KnowledgeGraphIntegrationError, match=message):
        compute_fixture_fingerprint(fixture_mappings)


def test_integrate_checks_malformed_declarations_before_fingerprint() -> None:
    request = _request()
    source_result = _source_result(request)
    integrator = KnowledgeGraphIntegrator(fixture_mappings=(object(),))
    version = build_ukg_version(request, fixture_fingerprint="a" * 64)

    with pytest.raises(KnowledgeGraphIntegrationError, match="FixtureMappingSpec"):
        integrator.integrate(
            model_graph=source_result.model_graph,
            scenario_graph=source_result.scenario_graph,
            test_graph=source_result.test_graph,
            artifact_states=source_result.artifact_states,
            ukg_version=version,
        )
