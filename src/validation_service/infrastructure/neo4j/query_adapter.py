"""Read-only Neo4j/Cypher implementation of the V0 analytical query port."""

from __future__ import annotations

from typing import Any

from neo4j import Transaction
from neo4j.exceptions import DriverError, Neo4jError

from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
    AnalyticalQueryError,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.application.query_semantics import (
    ACTIVITY_MODEL_ELEMENT_TYPES,
    OUTCOME_MODEL_ELEMENT_TYPES,
    query_finding_id,
    query_finding_sort_key,
    unique_in_order,
    unique_sorted_provenance,
)
from validation_service.domain.analysis import QueryFinding
from validation_service.domain.graph import UkgGraph
from validation_service.infrastructure.neo4j.connection import Neo4jConnection
from validation_service.infrastructure.neo4j.ukg_serialization import (
    provenance_from_json,
)

UKG_VERSION_EXISTS_CYPHER = """
MATCH (root:UkgVersion {version_id: $ukg_version_id})
RETURN root.version_id AS version_id
"""

MALFORMED_MAPPING_PROPERTIES_CYPHER = """
MATCH ()-[mapping]->()
WHERE mapping.version_id = $ukg_version_id
  AND type(mapping) IN ['EXPRESSES', 'EXERCISES', 'CHECKS']
  AND (
      mapping.mapping_id IS NULL
      OR NOT (valueType(mapping.mapping_id) STARTS WITH 'STRING')
      OR mapping.mapping_id = ''
      OR mapping.basis IS NULL
      OR NOT (valueType(mapping.basis) STARTS WITH 'STRING')
      OR mapping.basis = ''
      OR mapping.inferred IS NULL
      OR NOT (valueType(mapping.inferred) STARTS WITH 'BOOLEAN')
      OR mapping.provenance_json IS NULL
      OR NOT (valueType(mapping.provenance_json) STARTS WITH 'STRING')
      OR mapping.provenance_json = ''
  )
RETURN type(mapping) AS relation,
       coalesce(mapping.mapping_id, '<missing>') AS mapping_id
ORDER BY relation, mapping_id
"""

INCOMPATIBLE_MAPPING_TYPES_CYPHER = """
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_SCENARIO {version_id: $ukg_version_id}]
  ->(scenario:Scenario {version_id: $ukg_version_id})
MATCH (scenario)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(step:ScenarioStep {version_id: $ukg_version_id})
MATCH (step)-[mapping:EXPRESSES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(element:ModelElement {version_id: $ukg_version_id})
WHERE (step.clause = 'when'
       AND NOT (element.element_type IN $activity_element_types))
   OR (step.clause = 'then'
       AND NOT (element.element_type IN $outcome_element_types))
RETURN mapping.mapping_id AS mapping_id,
       'EXPRESSES' AS relation,
       step.step_id AS source_id,
       element.element_id AS target_id,
       element.element_type AS target_type
UNION ALL
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_TEST {version_id: $ukg_version_id}]
  ->(test_case:TestCase {version_id: $ukg_version_id})
MATCH (test_case)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(step:TestStep {version_id: $ukg_version_id})
MATCH (step)-[mapping:EXERCISES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(element:ModelElement {version_id: $ukg_version_id})
WHERE NOT (element.element_type IN $activity_element_types)
RETURN mapping.mapping_id AS mapping_id,
       'EXERCISES' AS relation,
       step.step_id AS source_id,
       element.element_id AS target_id,
       element.element_type AS target_type
UNION ALL
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_TEST {version_id: $ukg_version_id}]
  ->(test_case:TestCase {version_id: $ukg_version_id})
MATCH (test_case)-[:HAS_ASSERTION {version_id: $ukg_version_id}]
  ->(assertion:Assertion {version_id: $ukg_version_id})
MATCH (assertion)-[mapping:CHECKS {
  version_id: $ukg_version_id,
  basis: $basis
}]->(element:ModelElement {version_id: $ukg_version_id})
WHERE NOT (element.element_type IN $outcome_element_types)
RETURN mapping.mapping_id AS mapping_id,
       'CHECKS' AS relation,
       assertion.assertion_id AS source_id,
       element.element_id AS target_id,
       element.element_type AS target_type
"""

SCENARIO_TEST_CORRESPONDENCE_CYPHER = """
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_MODEL {version_id: $ukg_version_id}]
  ->(process:ProcessModel {version_id: $ukg_version_id})
MATCH (root)-[:HAS_SCENARIO {version_id: $ukg_version_id}]
  ->(scenario:Scenario {version_id: $ukg_version_id})
MATCH (scenario)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(when_step:ScenarioStep {version_id: $ukg_version_id, clause: 'when'})
MATCH (when_step)-[when_mapping:EXPRESSES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(activity:ModelElement {version_id: $ukg_version_id})
WHERE activity.element_type IN $activity_element_types
MATCH (process)-[:HAS_ELEMENT {version_id: $ukg_version_id}]->(activity)
MATCH (root)-[:HAS_TEST {version_id: $ukg_version_id}]
  ->(test_case:TestCase {version_id: $ukg_version_id})
MATCH (test_case)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(test_step:TestStep {version_id: $ukg_version_id})
MATCH (test_step)-[exercise_mapping:EXERCISES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(activity)
OPTIONAL MATCH (scenario)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(then_step:ScenarioStep {version_id: $ukg_version_id, clause: 'then'})
  -[then_mapping:EXPRESSES {
    version_id: $ukg_version_id,
    basis: $basis
  }]->(outcome:ModelElement {version_id: $ukg_version_id})
  <-[:HAS_ELEMENT {version_id: $ukg_version_id}]-(process)
WHERE outcome.element_type IN $outcome_element_types
OPTIONAL MATCH (test_case)-[:HAS_ASSERTION {version_id: $ukg_version_id}]
  ->(assertion:Assertion {version_id: $ukg_version_id})
  -[assertion_mapping:CHECKS {
    version_id: $ukg_version_id,
    basis: $basis
  }]->(outcome)
RETURN
  scenario.scenario_id AS scenario_id,
  scenario.revision AS scenario_revision,
  test_case.test_id AS test_id,
  test_case.revision AS test_revision,
  when_step.step_id AS when_step_id,
  then_step.step_id AS then_step_id,
  activity.element_id AS activity_element_id,
  outcome.element_id AS outcome_element_id,
  test_step.step_id AS test_step_id,
  assertion.assertion_id AS assertion_id,
  when_mapping.mapping_id AS when_mapping_id,
  exercise_mapping.mapping_id AS exercise_mapping_id,
  then_mapping.mapping_id AS then_mapping_id,
  assertion_mapping.mapping_id AS assertion_mapping_id,
  when_mapping.basis AS when_basis,
  exercise_mapping.basis AS exercise_basis,
  then_mapping.basis AS then_basis,
  assertion_mapping.basis AS assertion_basis,
  when_mapping.inferred AS when_inferred,
  exercise_mapping.inferred AS exercise_inferred,
  then_mapping.inferred AS then_inferred,
  assertion_mapping.inferred AS assertion_inferred,
  when_mapping.provenance_json AS when_provenance_json,
  exercise_mapping.provenance_json AS exercise_provenance_json,
  then_mapping.provenance_json AS then_provenance_json,
  assertion_mapping.provenance_json AS assertion_provenance_json
ORDER BY
  scenario_id,
  scenario_revision,
  test_id,
  test_revision,
  when_step_id,
  activity_element_id,
  test_step_id,
  then_step_id,
  outcome_element_id,
  assertion_id,
  when_mapping_id,
  exercise_mapping_id,
  then_mapping_id,
  assertion_mapping_id
"""

SCENARIO_TEST_VISUALIZATION_CYPHER = """
MATCH (root:UkgVersion {version_id: $version_id})
MATCH (root)-[:HAS_MODEL {version_id: $version_id}]
  ->(process:ProcessModel {version_id: $version_id})
MATCH (root)-[:HAS_SCENARIO {version_id: $version_id}]
  ->(scenario:Scenario {version_id: $version_id})
MATCH (root)-[:HAS_TEST {version_id: $version_id}]
  ->(test_case:TestCase {version_id: $version_id})
MATCH (scenario)-[scenario_when_has_step:HAS_STEP {version_id: $version_id}]
  ->(when_step:ScenarioStep {version_id: $version_id, clause: 'when'})
MATCH (when_step)-[when_mapping:EXPRESSES {
  version_id: $version_id,
  basis: $basis
}]->(activity:ModelElement {version_id: $version_id})
WHERE activity.element_type IN $activity_types
MATCH (process)-[:HAS_ELEMENT {version_id: $version_id}]->(activity)
MATCH (test_case)-[test_case_has_step:HAS_STEP {version_id: $version_id}]
  ->(test_step:TestStep {version_id: $version_id})
MATCH (test_step)-[exercise_mapping:EXERCISES {
  version_id: $version_id,
  basis: $basis
}]->(activity)
OPTIONAL MATCH (scenario)-[scenario_then_has_step:HAS_STEP {
  version_id: $version_id
}]->(then_step:ScenarioStep {version_id: $version_id, clause: 'then'})
  -[then_mapping:EXPRESSES {
    version_id: $version_id,
    basis: $basis
  }]->(outcome:ModelElement {version_id: $version_id})
  <-[:HAS_ELEMENT {version_id: $version_id}]-(process)
WHERE outcome.element_type IN $outcome_types
OPTIONAL MATCH (test_case)-[test_case_has_assertion:HAS_ASSERTION {
  version_id: $version_id
}]->(assertion:Assertion {version_id: $version_id})
  -[assertion_mapping:CHECKS {
    version_id: $version_id,
    basis: $basis
  }]->(outcome)
RETURN scenario,
       scenario_when_has_step,
       when_step,
       when_mapping,
       activity,
       exercise_mapping,
       test_step,
       test_case_has_step,
       test_case,
       scenario_then_has_step,
       then_step,
       then_mapping,
       outcome,
       assertion_mapping,
       assertion,
       test_case_has_assertion
ORDER BY
  scenario.scenario_id,
  when_step.position,
  activity.position,
  test_case.test_id,
  test_step.position,
  then_step.position,
  outcome.position,
  assertion.position
"""


def _row_value(row: Any, key: str) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError, TypeError) as exc:
        raise AnalyticalQueryError(
            f"invalid Neo4j query result: missing field {key!r}"
        ) from exc


def _require_text(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AnalyticalQueryError(
            f"invalid Neo4j query result: {label} must be non-empty text"
        )
    return value


def _optional_text(value: object, *, label: str) -> str | None:
    if value is None:
        return None
    return _require_text(value, label=label)


def _require_bool(value: object, *, label: str) -> bool:
    if not isinstance(value, bool):
        raise AnalyticalQueryError(
            f"invalid Neo4j query result: {label} must be a boolean"
        )
    return value


def _require_provenance_json(value: object, *, label: str) -> tuple[Any, ...]:
    text = _require_text(value, label=label)
    try:
        return provenance_from_json(text)
    except ValueError as exc:
        raise AnalyticalQueryError(
            f"invalid Neo4j query result: malformed {label}"
        ) from exc


class Neo4jQueryAdapter:
    """Execute the predefined read-only structural query against a persisted UKG."""

    def __init__(self, connection: Neo4jConnection) -> None:
        self._connection = connection

    def execute(
        self,
        query: ScenarioTestCorrespondenceQuery,
        *,
        ukg: UkgGraph,
    ) -> tuple[QueryFinding, ...]:
        self._validate_query(query, ukg)
        try:
            with self._connection.connect().session() as session:
                return session.execute_read(self._execute_read_tx, query)
        except AnalyticalQueryError:
            raise
        except (Neo4jError, DriverError) as exc:
            raise AnalyticalQueryError(
                f"Neo4j analytical query failed: {exc}"
            ) from exc

    @staticmethod
    def _validate_query(
        query: ScenarioTestCorrespondenceQuery,
        ukg: UkgGraph,
    ) -> None:
        if not isinstance(query, ScenarioTestCorrespondenceQuery):
            raise AnalyticalQueryError(
                "query must be a ScenarioTestCorrespondenceQuery"
            )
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
        if not isinstance(query.ukg_version_id, str) or not (
            query.ukg_version_id.strip()
        ):
            raise AnalyticalQueryError("query UKG version id must be non-empty")
        if query.ukg_version_id != ukg.version.version_id:
            raise AnalyticalQueryError(
                "query UKG version id does not match the supplied UKG snapshot"
            )

    @staticmethod
    def _query_parameters(
        query: ScenarioTestCorrespondenceQuery,
    ) -> dict[str, object]:
        return {
            "ukg_version_id": query.ukg_version_id,
            "basis": query.basis,
            "activity_element_types": sorted(ACTIVITY_MODEL_ELEMENT_TYPES),
            "outcome_element_types": sorted(OUTCOME_MODEL_ELEMENT_TYPES),
        }

    def _execute_read_tx(
        self,
        tx: Transaction,
        query: ScenarioTestCorrespondenceQuery,
    ) -> tuple[QueryFinding, ...]:
        parameters = self._query_parameters(query)

        root_record = tx.run(
            UKG_VERSION_EXISTS_CYPHER,
            ukg_version_id=query.ukg_version_id,
        ).single()
        if root_record is None or root_record["version_id"] != query.ukg_version_id:
            raise AnalyticalQueryError(
                f"UKG version {query.ukg_version_id!r} does not exist"
            )

        malformed_rows = list(
            tx.run(
                MALFORMED_MAPPING_PROPERTIES_CYPHER,
                ukg_version_id=query.ukg_version_id,
            )
        )
        if malformed_rows:
            details = tuple(
                f"{row['relation']}:{row['mapping_id']}" for row in malformed_rows
            )
            raise AnalyticalQueryError(
                f"stored UKG graph has malformed participating mapping properties: {details}"
            )

        incompatible_rows = list(
            tx.run(
                INCOMPATIBLE_MAPPING_TYPES_CYPHER,
                **parameters,
            )
        )
        if incompatible_rows:
            details = tuple(
                f"{row['relation']}:{row['mapping_id']}:{row['target_type']}"
                for row in incompatible_rows
            )
            raise AnalyticalQueryError(
                "stored UKG graph contains incompatible mapping model types: "
                f"{details}"
            )

        records = list(
            tx.run(
                SCENARIO_TEST_CORRESPONDENCE_CYPHER,
                **parameters,
            )
        )
        return self._transform_records(query, records)

    def _transform_records(
        self,
        query: ScenarioTestCorrespondenceQuery,
        records: list[Any],
    ) -> tuple[QueryFinding, ...]:
        findings_by_id: dict[str, QueryFinding] = {}
        for row in records:
            try:
                finding = self._row_to_finding(query, row)
            except AnalyticalQueryError:
                raise
            except (KeyError, TypeError, ValueError) as exc:
                raise AnalyticalQueryError(
                    f"invalid Neo4j query result: {exc}"
                ) from exc
            findings_by_id.setdefault(finding.finding_id, finding)
        return tuple(sorted(findings_by_id.values(), key=query_finding_sort_key))

    @staticmethod
    def _row_to_finding(
        query: ScenarioTestCorrespondenceQuery,
        row: Any,
    ) -> QueryFinding:
        scenario_id = _require_text(
            _row_value(row, "scenario_id"), label="scenario_id"
        )
        scenario_revision = _require_text(
            _row_value(row, "scenario_revision"), label="scenario_revision"
        )
        test_id = _require_text(_row_value(row, "test_id"), label="test_id")
        test_revision = _require_text(
            _row_value(row, "test_revision"), label="test_revision"
        )
        when_step_id = _require_text(
            _row_value(row, "when_step_id"), label="when_step_id"
        )
        activity_element_id = _require_text(
            _row_value(row, "activity_element_id"), label="activity_element_id"
        )
        test_step_id = _require_text(
            _row_value(row, "test_step_id"), label="test_step_id"
        )
        when_mapping_id = _require_text(
            _row_value(row, "when_mapping_id"), label="when_mapping_id"
        )
        exercise_mapping_id = _require_text(
            _row_value(row, "exercise_mapping_id"), label="exercise_mapping_id"
        )
        when_basis = _require_text(
            _row_value(row, "when_basis"), label="when_basis"
        )
        exercise_basis = _require_text(
            _row_value(row, "exercise_basis"), label="exercise_basis"
        )
        if when_basis != query.basis or exercise_basis != query.basis:
            raise AnalyticalQueryError(
                "invalid Neo4j query result: mapping basis does not match query basis"
            )
        _require_bool(_row_value(row, "when_inferred"), label="when_inferred")
        _require_bool(
            _row_value(row, "exercise_inferred"), label="exercise_inferred"
        )
        when_provenance = _require_provenance_json(
            _row_value(row, "when_provenance_json"), label="when_provenance_json"
        )
        exercise_provenance = _require_provenance_json(
            _row_value(row, "exercise_provenance_json"),
            label="exercise_provenance_json",
        )

        then_step_id = _optional_text(
            _row_value(row, "then_step_id"), label="then_step_id"
        )
        outcome_element_id = _optional_text(
            _row_value(row, "outcome_element_id"), label="outcome_element_id"
        )
        then_mapping_id = _optional_text(
            _row_value(row, "then_mapping_id"), label="then_mapping_id"
        )
        then_basis = _optional_text(
            _row_value(row, "then_basis"), label="then_basis"
        )
        then_inferred_raw = _row_value(row, "then_inferred")
        then_provenance_json = _row_value(row, "then_provenance_json")

        assertion_id = _optional_text(
            _row_value(row, "assertion_id"), label="assertion_id"
        )
        assertion_mapping_id = _optional_text(
            _row_value(row, "assertion_mapping_id"), label="assertion_mapping_id"
        )
        assertion_basis = _optional_text(
            _row_value(row, "assertion_basis"), label="assertion_basis"
        )
        assertion_inferred_raw = _row_value(row, "assertion_inferred")
        assertion_provenance_json = _row_value(row, "assertion_provenance_json")

        then_provenance: tuple[Any, ...] = ()
        assertion_provenance: tuple[Any, ...] = ()
        if then_step_id is None:
            if any(
                value is not None
                for value in (
                    outcome_element_id,
                    then_mapping_id,
                    then_basis,
                    then_inferred_raw,
                    then_provenance_json,
                    assertion_id,
                    assertion_mapping_id,
                    assertion_basis,
                    assertion_inferred_raw,
                    assertion_provenance_json,
                )
            ):
                raise AnalyticalQueryError(
                    "invalid Neo4j query result: inconsistent optional outcome fields"
                )
        else:
            if outcome_element_id is None or then_mapping_id is None:
                raise AnalyticalQueryError(
                    "invalid Neo4j query result: incomplete optional outcome match"
                )
            if then_basis != query.basis:
                raise AnalyticalQueryError(
                    "invalid Neo4j query result: outcome mapping basis does not match query basis"
                )
            _require_bool(then_inferred_raw, label="then_inferred")
            then_provenance = _require_provenance_json(
                then_provenance_json, label="then_provenance_json"
            )
            if assertion_id is None:
                if any(
                    value is not None
                    for value in (
                        assertion_mapping_id,
                        assertion_basis,
                        assertion_inferred_raw,
                        assertion_provenance_json,
                    )
                ):
                    raise AnalyticalQueryError(
                        "invalid Neo4j query result: inconsistent optional assertion fields"
                    )
            else:
                if assertion_mapping_id is None:
                    raise AnalyticalQueryError(
                        "invalid Neo4j query result: assertion is missing its mapping"
                    )
                if assertion_basis != query.basis:
                    raise AnalyticalQueryError(
                        "invalid Neo4j query result: assertion mapping basis "
                        "does not match query basis"
                    )
                _require_bool(
                    assertion_inferred_raw, label="assertion_inferred"
                )
                assertion_provenance = _require_provenance_json(
                    assertion_provenance_json,
                    label="assertion_provenance_json",
                )

        mapping_ids = tuple(
            sorted(
                {
                    when_mapping_id,
                    exercise_mapping_id,
                    *((then_mapping_id,) if then_mapping_id is not None else ()),
                    *(
                        (assertion_mapping_id,)
                        if assertion_mapping_id is not None
                        else ()
                    ),
                }
            )
        )
        provenance = unique_sorted_provenance(
            (
                *when_provenance,
                *exercise_provenance,
                *then_provenance,
                *assertion_provenance,
            )
        )
        scenario_step_ids = unique_in_order(
            [
                when_step_id,
                *((then_step_id,) if then_step_id is not None else ()),
            ]
        )
        model_element_ids = unique_in_order(
            [
                activity_element_id,
                *(
                    (outcome_element_id,)
                    if outcome_element_id is not None
                    else ()
                ),
            ]
        )
        finding_id = query_finding_id(
            query=query,
            scenario_id=scenario_id,
            scenario_revision=scenario_revision,
            test_id=test_id,
            test_revision=test_revision,
            scenario_step_ids=scenario_step_ids,
            model_element_ids=model_element_ids,
            test_step_ids=(test_step_id,),
            assertion_ids=((assertion_id,) if assertion_id is not None else ()),
            mapping_ids=mapping_ids,
        )
        return QueryFinding(
            finding_id=finding_id,
            query_name=query.query_name,
            query_version=query.query_version,
            ukg_version_id=query.ukg_version_id,
            scenario_id=scenario_id,
            test_id=test_id,
            scenario_step_ids=scenario_step_ids,
            model_element_ids=model_element_ids,
            test_step_ids=(test_step_id,),
            assertion_ids=((assertion_id,) if assertion_id is not None else ()),
            mapping_ids=mapping_ids,
            provenance=provenance,
            scenario_revision=scenario_revision,
            test_revision=test_revision,
            basis=query.basis,
        )


__all__ = [
    "INCOMPATIBLE_MAPPING_TYPES_CYPHER",
    "MALFORMED_MAPPING_PROPERTIES_CYPHER",
    "Neo4jQueryAdapter",
    "SCENARIO_TEST_CORRESPONDENCE_CYPHER",
    "SCENARIO_TEST_VISUALIZATION_CYPHER",
    "UKG_VERSION_EXISTS_CYPHER",
]
