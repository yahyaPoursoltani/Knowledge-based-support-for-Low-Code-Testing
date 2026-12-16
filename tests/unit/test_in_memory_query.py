"""Read-only in-memory analytical query tests."""

from __future__ import annotations

import pytest

from validation_service.analysis.in_memory_query import InMemoryQueryAdapter
from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
    AnalyticalQueryError,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.domain import graph as graph_records
from validation_service.domain.artifacts import ArtifactIdentity, ArtifactKind, Provenance
from validation_service.domain.graph import (
    Assertion,
    IntegrationMapping,
    MappingRelation,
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

SYNTHETIC_UKG_VERSION_ID = "ukg-synthetic"


def _provenance(kind: ArtifactKind, artifact_id: str) -> Provenance:
    return Provenance(
        artifact=ArtifactIdentity(kind, artifact_id, "r1"),
        content_hash=f"hash-{kind.value}-{artifact_id}",
    )


def _scenario_provenance() -> Provenance:
    return _provenance(ArtifactKind.SCENARIO, "scenario-synthetic")


def _test_provenance() -> Provenance:
    return _provenance(ArtifactKind.TEST_CASE, "test-synthetic")


def _model_provenance() -> Provenance:
    return _provenance(ArtifactKind.BPMN, "bpmn-synthetic")


def _mapping(
    mapping_id: str,
    relation: MappingRelation,
    source_element_id: str,
    target_model_element_id: str,
    source_provenance: Provenance,
) -> IntegrationMapping:
    return IntegrationMapping(
        mapping_id=mapping_id,
        relation=relation,
        source_element_id=source_element_id,
        target_model_element_id=target_model_element_id,
        basis=STRUCTURAL_QUERY_BASIS,
        inferred=False,
        provenance=(source_provenance, _model_provenance()),
    )


def _ukg(
    *,
    mappings: tuple[IntegrationMapping, ...] | None = None,
    model_elements: tuple[ModelElement, ...] | None = None,
    scenarios: tuple[Scenario, ...] | None = None,
    test_cases: tuple[graph_records.TestCase, ...] | None = None,
) -> UkgGraph:
    if model_elements is None:
        model_elements = (
            ModelElement(
                "model/activity",
                "userTask",
                "Synthetic activity",
                _model_provenance(),
            ),
            ModelElement(
                "model/outcome",
                "endEvent",
                "Synthetic outcome",
                _model_provenance(),
            ),
        )
    if scenarios is None:
        scenarios = (
            Scenario(
                "S-synthetic",
                "r1",
                "Synthetic scenario",
                (
                    ScenarioStep(
                        "scenario/S-synthetic@r1/step/0",
                        0,
                        ScenarioClause.WHEN,
                        "the synthetic action occurs",
                        _scenario_provenance(),
                    ),
                    ScenarioStep(
                        "scenario/S-synthetic@r1/step/1",
                        1,
                        ScenarioClause.THEN,
                        "the synthetic outcome occurs",
                        _scenario_provenance(),
                    ),
                ),
                _scenario_provenance(),
            ),
        )
    if test_cases is None:
        test_cases = (
            graph_records.TestCase(
                "T-synthetic",
                "r1",
                "Synthetic test",
                (
                        graph_records.TestStep(
                        "test/T-synthetic@r1/step/0",
                        0,
                        "perform synthetic action",
                        _test_provenance(),
                    ),
                ),
                (
                    Assertion(
                        "test/T-synthetic@r1/assertion/0",
                        "synthetic outcome",
                        _test_provenance(),
                    ),
                ),
                _test_provenance(),
            ),
        )
    if mappings is None:
        mappings = (
            _mapping(
                "m-when",
                MappingRelation.EXPRESSES,
                "scenario/S-synthetic@r1/step/0",
                "model/activity",
                _scenario_provenance(),
            ),
            _mapping(
                "m-then",
                MappingRelation.EXPRESSES,
                "scenario/S-synthetic@r1/step/1",
                "model/outcome",
                _scenario_provenance(),
            ),
            _mapping(
                "m-exercises",
                MappingRelation.EXERCISES,
                "test/T-synthetic@r1/step/0",
                "model/activity",
                _test_provenance(),
            ),
            _mapping(
                "m-checks",
                MappingRelation.CHECKS,
                "test/T-synthetic@r1/assertion/0",
                "model/outcome",
                _test_provenance(),
            ),
        )

    process = ProcessModel(
        process_model_id="process-model-synthetic",
        name="Synthetic process",
        external_process_id="synth-process",
        external_process_revision="r1",
        bpmn_artifact_id="bpmn-synthetic",
        bpmn_artifact_revision="r1",
        bpmn_internal_process_id="xml-synthetic",
        elements=model_elements,
        flows=(),
        provenance=_model_provenance(),
    )
    return UkgGraph(
        version=UkgVersion(
            version_id=SYNTHETIC_UKG_VERSION_ID,
            state_key="a" * 64,
            construction_version="construction-test",
            schema_version="schema-test",
        ),
        model_graph=ModelGraph(process),
        scenario_graph=ScenarioGraph(scenarios),
        test_graph=graph_records.TestGraph(test_cases),
        integration_mappings=mappings,
        artifact_states=(),
    )


def _query(
    *,
    name: str = SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    version: str = SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    basis: str = STRUCTURAL_QUERY_BASIS,
    ukg_version_id: str = SYNTHETIC_UKG_VERSION_ID,
) -> ScenarioTestCorrespondenceQuery:
    return ScenarioTestCorrespondenceQuery(
        query_name=name,
        query_version=version,
        ukg_version_id=ukg_version_id,
        basis=basis,
    )


def test_in_memory_query_discovers_required_and_optional_structural_path() -> None:
    ukg = _ukg()

    findings = InMemoryQueryAdapter().execute(_query(), ukg=ukg)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.query_name == SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME
    assert finding.query_version == SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION
    assert finding.ukg_version_id == SYNTHETIC_UKG_VERSION_ID
    assert finding.scenario_id == "S-synthetic"
    assert finding.scenario_revision == "r1"
    assert finding.test_id == "T-synthetic"
    assert finding.test_revision == "r1"
    assert finding.scenario_step_ids == (
        "scenario/S-synthetic@r1/step/0",
        "scenario/S-synthetic@r1/step/1",
    )
    assert finding.model_element_ids == ("model/activity", "model/outcome")
    assert finding.test_step_ids == ("test/T-synthetic@r1/step/0",)
    assert finding.assertion_ids == ("test/T-synthetic@r1/assertion/0",)
    assert finding.mapping_ids == ("m-checks", "m-exercises", "m-then", "m-when")
    assert finding.basis == STRUCTURAL_QUERY_BASIS
    assert finding.provenance
    assert finding.finding_id.startswith("qf-")


def test_query_does_not_include_unmatched_test_assertions() -> None:
    ukg = _ukg()
    test_case = ukg.test_graph.test_cases[0]
    extra_assertion = Assertion(
        "test/T-synthetic@r1/assertion/unmatched",
        "unmatched assertion",
        _test_provenance(),
    )
    test_case = graph_records.TestCase(
        test_case.test_id,
        test_case.revision,
        test_case.name,
        test_case.steps,
        (*test_case.assertions, extra_assertion),
        test_case.provenance,
        test_case.inputs,
        test_case.preconditions,
    )
    ukg = _ukg(test_cases=(test_case,))

    findings = InMemoryQueryAdapter().execute(_query(), ukg=ukg)

    assert findings[0].assertion_ids == ("test/T-synthetic@r1/assertion/0",)


def test_missing_optional_mappings_preserve_required_finding() -> None:
    base_mappings = _ukg().integration_mappings
    without_then = tuple(
        mapping for mapping in base_mappings if mapping.mapping_id != "m-then"
    )
    without_check = tuple(
        mapping for mapping in base_mappings if mapping.mapping_id != "m-checks"
    )

    findings_without_then = InMemoryQueryAdapter().execute(
        _query(), ukg=_ukg(mappings=without_then)
    )
    findings_without_check = InMemoryQueryAdapter().execute(
        _query(), ukg=_ukg(mappings=without_check)
    )

    assert len(findings_without_then) == 1
    assert findings_without_then[0].model_element_ids == ("model/activity",)
    assert findings_without_then[0].assertion_ids == ()
    assert findings_without_then[0].mapping_ids == ("m-exercises", "m-when")

    assert len(findings_without_check) == 1
    assert findings_without_check[0].model_element_ids == (
        "model/activity",
        "model/outcome",
    )
    assert findings_without_check[0].assertion_ids == ()
    assert findings_without_check[0].mapping_ids == (
        "m-exercises",
        "m-then",
        "m-when",
    )


def test_removing_required_mapping_removes_finding() -> None:
    ukg = _ukg()
    without_when = tuple(
        mapping
        for mapping in ukg.integration_mappings
        if mapping.mapping_id != "m-when"
    )
    without_exercise = tuple(
        mapping
        for mapping in ukg.integration_mappings
        if mapping.mapping_id != "m-exercises"
    )

    assert InMemoryQueryAdapter().execute(_query(), ukg=_ukg(mappings=without_when)) == ()
    assert (
        InMemoryQueryAdapter().execute(_query(), ukg=_ukg(mappings=without_exercise))
        == ()
    )


def test_empty_integration_mappings_produce_no_findings() -> None:
    ukg = _ukg(mappings=())

    assert InMemoryQueryAdapter().execute(_query(), ukg=ukg) == ()


def test_query_rejects_ukg_version_mismatch() -> None:
    with pytest.raises(AnalyticalQueryError, match="version"):
        InMemoryQueryAdapter().execute(
            _query(ukg_version_id="ukg-other"),
            ukg=_ukg(),
        )


@pytest.mark.parametrize(
    ("name", "version", "basis"),
    [
        (
            "unknown-query",
            SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
            STRUCTURAL_QUERY_BASIS,
        ),
        (
            SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
            "unknown-version",
            STRUCTURAL_QUERY_BASIS,
        ),
        (
            SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
            SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
            "other-basis",
        ),
    ],
)
def test_query_rejects_unsupported_query_parameters(
    name: str,
    version: str,
    basis: str,
) -> None:
    with pytest.raises(AnalyticalQueryError):
        InMemoryQueryAdapter().execute(
            _query(name=name, version=version, basis=basis),
            ukg=_ukg(),
        )


def test_query_rejects_structurally_inconsistent_ukg() -> None:
    mappings = _ukg().integration_mappings
    bad_mapping = IntegrationMapping(
        mapping_id="m-missing-target",
        relation=MappingRelation.EXPRESSES,
        source_element_id="scenario/S-synthetic@r1/step/0",
        target_model_element_id="model-missing",
        basis=STRUCTURAL_QUERY_BASIS,
        inferred=False,
        provenance=(_scenario_provenance(), _model_provenance()),
    )
    with pytest.raises(AnalyticalQueryError, match="missing target"):
        InMemoryQueryAdapter().execute(
            _query(),
            ukg=_ukg(mappings=(*mappings, bad_mapping)),
        )

    wrong_source_type = IntegrationMapping(
        mapping_id="m-wrong-source",
        relation=MappingRelation.EXPRESSES,
        source_element_id="test/T-synthetic@r1/step/0",
        target_model_element_id="model/activity",
        basis=STRUCTURAL_QUERY_BASIS,
        inferred=False,
        provenance=(_scenario_provenance(), _model_provenance()),
    )
    with pytest.raises(AnalyticalQueryError, match="ScenarioStep"):
        InMemoryQueryAdapter().execute(
            _query(),
            ukg=_ukg(mappings=(*mappings, wrong_source_type)),
        )


def test_query_rejects_incompatible_model_element_type() -> None:
    incompatible_model_elements = (
        ModelElement(
            "model/activity",
            "exclusiveGateway",
            "Not an activity in V0 query semantics",
            _model_provenance(),
        ),
        ModelElement(
            "model/outcome",
            "endEvent",
            "Synthetic outcome",
            _model_provenance(),
        ),
    )

    with pytest.raises(AnalyticalQueryError, match="incompatible activity"):
        InMemoryQueryAdapter().execute(
            _query(),
            ukg=_ukg(model_elements=incompatible_model_elements),
        )


def test_query_does_not_mutate_ukg() -> None:
    ukg = _ukg()
    mappings_before = ukg.integration_mappings
    model_before = ukg.model_graph
    scenario_before = ukg.scenario_graph
    test_before = ukg.test_graph

    findings = InMemoryQueryAdapter().execute(_query(), ukg=ukg)

    assert findings
    assert ukg.integration_mappings == mappings_before
    assert ukg.model_graph is model_before
    assert ukg.scenario_graph is scenario_before
    assert ukg.test_graph is test_before


def test_query_is_deterministic_and_mapping_order_independent() -> None:
    ukg = _ukg()
    reversed_ukg = _ukg(mappings=tuple(reversed(ukg.integration_mappings)))

    first = InMemoryQueryAdapter().execute(_query(), ukg=ukg)
    second = InMemoryQueryAdapter().execute(_query(), ukg=ukg)
    reversed_result = InMemoryQueryAdapter().execute(_query(), ukg=reversed_ukg)

    assert first == second
    assert first == reversed_result
    assert first[0].finding_id == second[0].finding_id


def test_query_supports_multiple_scenarios_and_test_cases() -> None:
    ukg = _ukg()
    base_scenario = ukg.scenario_graph.scenarios[0]
    second_scenario = Scenario(
        "S-synthetic-2",
        "r1",
        "Second synthetic scenario",
        (
            ScenarioStep(
                "scenario/S-synthetic-2@r1/step/0",
                0,
                ScenarioClause.WHEN,
                "second action",
                _scenario_provenance(),
            ),
        ),
        _scenario_provenance(),
    )
    base_test = ukg.test_graph.test_cases[0]
    second_test = graph_records.TestCase(
        "T-synthetic-2",
        "r1",
        "Second synthetic test",
        (
            graph_records.TestStep(
                "test/T-synthetic-2@r1/step/0",
                0,
                "second test action",
                _test_provenance(),
            ),
        ),
        (),
        _test_provenance(),
    )
    mappings = (
        *ukg.integration_mappings,
        _mapping(
            "m-when-2",
            MappingRelation.EXPRESSES,
            "scenario/S-synthetic-2@r1/step/0",
            "model/activity",
            _scenario_provenance(),
        ),
        _mapping(
            "m-exercises-2",
            MappingRelation.EXERCISES,
            "test/T-synthetic-2@r1/step/0",
            "model/activity",
            _test_provenance(),
        ),
    )
    multi_ukg = _ukg(
        scenarios=(base_scenario, second_scenario),
        test_cases=(base_test, second_test),
        mappings=mappings,
    )

    findings = InMemoryQueryAdapter().execute(_query(), ukg=multi_ukg)

    pairs = {(finding.scenario_id, finding.test_id) for finding in findings}
    assert pairs == {
        ("S-synthetic", "T-synthetic"),
        ("S-synthetic", "T-synthetic-2"),
        ("S-synthetic-2", "T-synthetic"),
        ("S-synthetic-2", "T-synthetic-2"),
    }
