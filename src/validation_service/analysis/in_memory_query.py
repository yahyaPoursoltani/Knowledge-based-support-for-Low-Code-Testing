"""Limited read-only analytical query implementation over one constructed UKG.

This module implements the predefined V0 Scenario-Test structural correspondence
query using immutable domain graph records. It does not interpret Cypher, mutate
the UKG, persist data, or perform scientific validation.
"""

from __future__ import annotations

import hashlib
import json

from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
    AnalyticalQueryError,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.domain.analysis import QueryFinding
from validation_service.domain.artifacts import Provenance
from validation_service.domain.graph import (
    Assertion,
    IntegrationMapping,
    MappingRelation,
    ModelElement,
    Scenario,
    ScenarioClause,
    ScenarioStep,
    TestCase,
    TestStep,
    UkgGraph,
)

# Explicit V0 type qualification based on the existing supported BPMN subset.
ACTIVITY_MODEL_ELEMENT_TYPES = frozenset(
    {
        "task",
        "userTask",
        "serviceTask",
        "scriptTask",
        "businessRuleTask",
        "manualTask",
        "sendTask",
        "receiveTask",
        "callActivity",
        "subProcess",
        "transaction",
    }
)
OUTCOME_MODEL_ELEMENT_TYPES = frozenset(
    {
        "endEvent",
        "intermediateThrowEvent",
    }
)


def _provenance_key(provenance: Provenance) -> tuple[str, str, str, str, str, str]:
    artifact = provenance.artifact
    return (
        artifact.kind.value,
        artifact.artifact_id,
        artifact.revision,
        provenance.content_hash,
        provenance.external_process_id or "",
        provenance.bpmn_internal_process_id or "",
    )


def _unique_sorted_provenance(
    provenances: list[Provenance] | tuple[Provenance, ...],
) -> tuple[Provenance, ...]:
    return tuple(sorted(set(provenances), key=_provenance_key))


def _finding_id(
    *,
    query: ScenarioTestCorrespondenceQuery,
    scenario: Scenario,
    test_case: TestCase,
    scenario_step_ids: tuple[str, ...],
    model_element_ids: tuple[str, ...],
    test_step_ids: tuple[str, ...],
    assertion_ids: tuple[str, ...],
    mapping_ids: tuple[str, ...],
) -> str:
    payload = {
        "query_name": query.query_name,
        "query_version": query.query_version,
        "ukg_version_id": query.ukg_version_id,
        "basis": query.basis,
        "scenario_id": scenario.scenario_id,
        "scenario_revision": scenario.revision,
        "test_id": test_case.test_id,
        "test_revision": test_case.revision,
        "scenario_step_ids": list(scenario_step_ids),
        "model_element_ids": list(model_element_ids),
        "test_step_ids": list(test_step_ids),
        "assertion_ids": list(assertion_ids),
        "mapping_ids": list(mapping_ids),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"qf-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"


def _unique_in_order(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _finding_sort_key(finding: QueryFinding) -> tuple[object, ...]:
    return (
        finding.scenario_id,
        finding.scenario_revision,
        finding.test_id,
        finding.test_revision,
        finding.scenario_step_ids,
        finding.model_element_ids,
        finding.test_step_ids,
        finding.assertion_ids,
        finding.mapping_ids,
        finding.finding_id,
    )


class InMemoryQueryAdapter:
    """Execute one predefined read-only structural query over an in-memory UKG."""

    def execute(
        self,
        query: ScenarioTestCorrespondenceQuery,
        *,
        ukg: UkgGraph,
    ) -> tuple[QueryFinding, ...]:
        if not isinstance(query, ScenarioTestCorrespondenceQuery):
            raise AnalyticalQueryError("query must be a ScenarioTestCorrespondenceQuery")
        if not isinstance(ukg, UkgGraph):
            raise AnalyticalQueryError("ukg must be a UkgGraph")
        if query.query_name != SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME:
            raise AnalyticalQueryError(
                f"unsupported analytical query name {query.query_name!r}"
            )
        if query.query_version != SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION:
            raise AnalyticalQueryError(
                f"unsupported analytical query version {query.query_version!r}"
            )
        if query.basis != STRUCTURAL_QUERY_BASIS:
            raise AnalyticalQueryError(
                f"unsupported analytical query basis {query.basis!r}"
            )
        if query.ukg_version_id != ukg.version.version_id:
            raise AnalyticalQueryError(
                "query UKG version id does not match the supplied UKG snapshot"
            )

        model_elements = self._index_model_elements(ukg)
        scenario_steps = self._index_scenarios(ukg)
        test_steps, assertions = self._index_tests(ukg)

        expressions_by_activity: dict[
            str, list[tuple[Scenario, ScenarioStep, IntegrationMapping, ModelElement]]
        ] = {}
        exercises_by_activity: dict[
            str, list[tuple[TestCase, TestStep, IntegrationMapping, ModelElement]]
        ] = {}
        then_expressions_by_scenario: dict[
            tuple[str, str],
            list[tuple[ScenarioStep, ModelElement, IntegrationMapping]],
        ] = {}
        checks_by_test_outcome: dict[
            tuple[str, str, str],
            list[tuple[Assertion, IntegrationMapping]],
        ] = {}

        seen_mapping_ids: set[str] = set()
        for mapping in ukg.integration_mappings:
            if not isinstance(mapping, IntegrationMapping):
                raise AnalyticalQueryError(
                    "integration_mappings contains a non-IntegrationMapping record"
                )
            if mapping.mapping_id in seen_mapping_ids:
                raise AnalyticalQueryError(
                    f"ambiguous duplicate mapping id {mapping.mapping_id!r}"
                )
            seen_mapping_ids.add(mapping.mapping_id)

            if not isinstance(mapping.relation, MappingRelation):
                raise AnalyticalQueryError(
                    f"mapping {mapping.mapping_id!r} has an invalid relation type"
                )
            if mapping.basis != query.basis:
                continue

            target = model_elements.get(mapping.target_model_element_id)
            if target is None:
                raise AnalyticalQueryError(
                    f"mapping {mapping.mapping_id!r} references missing target "
                    f"model element {mapping.target_model_element_id!r}"
                )

            if mapping.relation is MappingRelation.EXPRESSES:
                source = scenario_steps.get(mapping.source_element_id)
                if source is None:
                    raise AnalyticalQueryError(
                        f"mapping {mapping.mapping_id!r} does not reference a ScenarioStep"
                    )
                scenario, step = source
                if step.clause is ScenarioClause.WHEN:
                    if target.element_type not in ACTIVITY_MODEL_ELEMENT_TYPES:
                        raise AnalyticalQueryError(
                            f"mapping {mapping.mapping_id!r} targets incompatible "
                            f"activity model element type {target.element_type!r}"
                        )
                    expressions_by_activity.setdefault(target.element_id, []).append(
                        (scenario, step, mapping, target)
                    )
                elif step.clause is ScenarioClause.THEN:
                    if target.element_type not in OUTCOME_MODEL_ELEMENT_TYPES:
                        raise AnalyticalQueryError(
                            f"mapping {mapping.mapping_id!r} targets incompatible "
                            f"outcome model element type {target.element_type!r}"
                        )
                    then_expressions_by_scenario.setdefault(
                        (scenario.scenario_id, scenario.revision), []
                    ).append((step, target, mapping))
            elif mapping.relation is MappingRelation.EXERCISES:
                source = test_steps.get(mapping.source_element_id)
                if source is None:
                    raise AnalyticalQueryError(
                        f"mapping {mapping.mapping_id!r} does not reference a TestStep"
                    )
                test_case, test_step = source
                if target.element_type not in ACTIVITY_MODEL_ELEMENT_TYPES:
                    raise AnalyticalQueryError(
                        f"mapping {mapping.mapping_id!r} targets incompatible "
                        f"activity model element type {target.element_type!r}"
                    )
                exercises_by_activity.setdefault(target.element_id, []).append(
                    (test_case, test_step, mapping, target)
                )
            else:
                source = assertions.get(mapping.source_element_id)
                if source is None:
                    raise AnalyticalQueryError(
                        f"mapping {mapping.mapping_id!r} does not reference an Assertion"
                    )
                test_case, assertion = source
                if target.element_type not in OUTCOME_MODEL_ELEMENT_TYPES:
                    raise AnalyticalQueryError(
                        f"mapping {mapping.mapping_id!r} targets incompatible "
                        f"outcome model element type {target.element_type!r}"
                    )
                checks_by_test_outcome.setdefault(
                    (test_case.test_id, test_case.revision, target.element_id), []
                ).append((assertion, mapping))

        if not expressions_by_activity or not exercises_by_activity:
            return ()

        findings_by_id: dict[str, QueryFinding] = {}
        for activity_id in sorted(
            set(expressions_by_activity) & set(exercises_by_activity)
        ):
            for scenario, when_step, when_mapping, activity in expressions_by_activity[
                activity_id
            ]:
                for test_case, test_step, exercise_mapping, _ in exercises_by_activity[
                    activity_id
                ]:
                    scenario_key = (scenario.scenario_id, scenario.revision)
                    then_options = then_expressions_by_scenario.get(scenario_key)
                    if not then_options:
                        optional_then_options: list[
                            tuple[
                                ScenarioStep | None,
                                ModelElement | None,
                                IntegrationMapping | None,
                            ]
                        ] = [(None, None, None)]
                    else:
                        optional_then_options = list(then_options)

                    for then_step, outcome, then_mapping in optional_then_options:
                        if outcome is None:
                            optional_assertions: list[
                                tuple[Assertion | None, IntegrationMapping | None]
                            ] = [(None, None)]
                        else:
                            matched_assertions = checks_by_test_outcome.get(
                                (
                                    test_case.test_id,
                                    test_case.revision,
                                    outcome.element_id,
                                ),
                                [],
                            )
                            optional_assertions = list(matched_assertions) or [
                                (None, None)
                            ]

                        for assertion, assertion_mapping in optional_assertions:
                            mapping_ids = tuple(
                                sorted(
                                    {
                                        when_mapping.mapping_id,
                                        exercise_mapping.mapping_id,
                                        *(
                                            (then_mapping.mapping_id,)
                                            if then_mapping is not None
                                            else ()
                                        ),
                                        *(
                                            (assertion_mapping.mapping_id,)
                                            if assertion_mapping is not None
                                            else ()
                                        ),
                                    }
                                )
                            )
                            provenance = _unique_sorted_provenance(
                                (
                                    *when_mapping.provenance,
                                    *exercise_mapping.provenance,
                                    *(
                                        then_mapping.provenance
                                        if then_mapping is not None
                                        else ()
                                    ),
                                    *(
                                        assertion_mapping.provenance
                                        if assertion_mapping is not None
                                        else ()
                                    ),
                                )
                            )
                            scenario_step_ids = _unique_in_order(
                                [
                                    when_step.step_id,
                                    *(
                                        (then_step.step_id,)
                                        if then_step is not None
                                        else ()
                                    ),
                                ]
                            )
                            model_element_ids = _unique_in_order(
                                [
                                    activity.element_id,
                                    *(
                                        (outcome.element_id,)
                                        if outcome is not None
                                        else ()
                                    ),
                                ]
                            )
                            test_step_ids = (test_step.step_id,)
                            assertion_ids = (
                                (assertion.assertion_id,)
                                if assertion is not None
                                else ()
                            )
                            finding_id = _finding_id(
                                query=query,
                                scenario=scenario,
                                test_case=test_case,
                                scenario_step_ids=scenario_step_ids,
                                model_element_ids=model_element_ids,
                                test_step_ids=test_step_ids,
                                assertion_ids=assertion_ids,
                                mapping_ids=mapping_ids,
                            )
                            findings_by_id.setdefault(
                                finding_id,
                                QueryFinding(
                                    finding_id=finding_id,
                                    query_name=query.query_name,
                                    query_version=query.query_version,
                                    ukg_version_id=query.ukg_version_id,
                                    scenario_id=scenario.scenario_id,
                                    test_id=test_case.test_id,
                                    scenario_step_ids=scenario_step_ids,
                                    model_element_ids=model_element_ids,
                                    test_step_ids=test_step_ids,
                                    assertion_ids=assertion_ids,
                                    mapping_ids=mapping_ids,
                                    provenance=provenance,
                                    scenario_revision=scenario.revision,
                                    test_revision=test_case.revision,
                                    basis=query.basis,
                                ),
                            )

        return tuple(sorted(findings_by_id.values(), key=_finding_sort_key))

    @staticmethod
    def _index_model_elements(ukg: UkgGraph) -> dict[str, ModelElement]:
        elements: dict[str, ModelElement] = {}
        for element in ukg.model_graph.process_model.elements:
            if element.element_id in elements:
                raise AnalyticalQueryError(
                    f"ambiguous duplicate model element id {element.element_id!r}"
                )
            elements[element.element_id] = element
        return elements

    @staticmethod
    def _index_scenarios(
        ukg: UkgGraph,
    ) -> dict[str, tuple[Scenario, ScenarioStep]]:
        scenarios_by_key: set[tuple[str, str]] = set()
        scenario_steps: dict[str, tuple[Scenario, ScenarioStep]] = {}
        for scenario in ukg.scenario_graph.scenarios:
            key = (scenario.scenario_id, scenario.revision)
            if key in scenarios_by_key:
                raise AnalyticalQueryError(
                    f"ambiguous duplicate scenario identity "
                    f"{scenario.scenario_id}@{scenario.revision}"
                )
            scenarios_by_key.add(key)
            for step in scenario.steps:
                if step.step_id in scenario_steps:
                    raise AnalyticalQueryError(
                        f"ambiguous duplicate scenario step id {step.step_id!r}"
                    )
                scenario_steps[step.step_id] = (scenario, step)
        return scenario_steps

    @staticmethod
    def _index_tests(
        ukg: UkgGraph,
    ) -> tuple[
        dict[str, tuple[TestCase, TestStep]],
        dict[str, tuple[TestCase, Assertion]],
    ]:
        test_cases_by_key: dict[tuple[str, str], TestCase] = {}
        test_steps: dict[str, tuple[TestCase, TestStep]] = {}
        assertions: dict[str, tuple[TestCase, Assertion]] = {}
        for test_case in ukg.test_graph.test_cases:
            key = (test_case.test_id, test_case.revision)
            if key in test_cases_by_key:
                raise AnalyticalQueryError(
                    f"ambiguous duplicate test case identity "
                    f"{test_case.test_id}@{test_case.revision}"
                )
            test_cases_by_key[key] = test_case
            for step in test_case.steps:
                if step.step_id in test_steps:
                    raise AnalyticalQueryError(
                        f"ambiguous duplicate test step id {step.step_id!r}"
                    )
                test_steps[step.step_id] = (test_case, step)
            for assertion in test_case.assertions:
                if assertion.assertion_id in assertions:
                    raise AnalyticalQueryError(
                        f"ambiguous duplicate assertion id {assertion.assertion_id!r}"
                    )
                assertions[assertion.assertion_id] = (test_case, assertion)
        return test_steps, assertions


__all__ = [
    "ACTIVITY_MODEL_ELEMENT_TYPES",
    "OUTCOME_MODEL_ELEMENT_TYPES",
    "InMemoryQueryAdapter",
]
