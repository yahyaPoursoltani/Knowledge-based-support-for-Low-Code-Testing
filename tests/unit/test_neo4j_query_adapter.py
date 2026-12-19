"""Unit tests for the read-only Neo4j analytical query adapter."""

from __future__ import annotations

import pytest
from neo4j.exceptions import DriverError

from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
    AnalyticalQueryError,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.application.query_semantics import query_finding_id
from validation_service.domain import graph as graph_records
from validation_service.domain.artifacts import ArtifactIdentity, ArtifactKind, Provenance
from validation_service.domain.graph import (
    Assertion,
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
from validation_service.infrastructure.neo4j.query_adapter import (
    INCOMPATIBLE_MAPPING_TYPES_CYPHER,
    MALFORMED_MAPPING_PROPERTIES_CYPHER,
    SCENARIO_TEST_CORRESPONDENCE_CYPHER,
    UKG_VERSION_EXISTS_CYPHER,
    Neo4jQueryAdapter,
)
from validation_service.infrastructure.neo4j.ukg_serialization import provenance_to_json

VERSION_ID = "ukg-adapter-unit-test"


def _provenance(kind: ArtifactKind, artifact_id: str) -> Provenance:
    return Provenance(
        artifact=ArtifactIdentity(kind, artifact_id, "r1"),
        content_hash=f"hash-{kind.value}-{artifact_id}",
    )


def _ukg(version_id: str = VERSION_ID) -> UkgGraph:
    model_provenance = _provenance(ArtifactKind.BPMN, "bpmn-unit")
    scenario_provenance = _provenance(ArtifactKind.SCENARIO, "scenario-unit")
    test_provenance = _provenance(ArtifactKind.TEST_CASE, "test-unit")
    process = ProcessModel(
        process_model_id="process-unit",
        name="Unit process",
        external_process_id="unit-process",
        external_process_revision="r1",
        bpmn_artifact_id="bpmn-unit",
        bpmn_artifact_revision="r1",
        bpmn_internal_process_id="xml-unit",
        elements=(
            ModelElement("model/activity", "userTask", "Activity", model_provenance),
            ModelElement("model/outcome", "endEvent", "Outcome", model_provenance),
        ),
        flows=(),
        provenance=model_provenance,
    )
    scenario = Scenario(
        "S-unit",
        "r1",
        "Unit scenario",
        (
            ScenarioStep(
                "scenario/S-unit@r1/step/2",
                0,
                ScenarioClause.WHEN,
                "action",
                scenario_provenance,
            ),
            ScenarioStep(
                "scenario/S-unit@r1/step/3",
                1,
                ScenarioClause.THEN,
                "outcome",
                scenario_provenance,
            ),
        ),
        scenario_provenance,
    )
    test_case = graph_records.TestCase(
        "T-unit",
        "r1",
        "Unit test",
        (
            graph_records.TestStep(
                "test/T-unit@r1/step/0",
                0,
                "perform action",
                test_provenance,
            ),
        ),
        (
            Assertion(
                "test/T-unit@r1/assertion/0",
                "outcome expected",
                test_provenance,
            ),
        ),
        test_provenance,
    )
    return UkgGraph(
        version=UkgVersion(
            version_id=version_id,
            state_key="a" * 64,
            construction_version="construction-unit",
            schema_version="schema-unit",
        ),
        model_graph=ModelGraph(process),
        scenario_graph=ScenarioGraph((scenario,)),
        test_graph=graph_records.TestGraph((test_case,)),
        integration_mappings=(),
        artifact_states=(),
    )


def _query(
    *,
    name: str = SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    version: str = SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    basis: str = STRUCTURAL_QUERY_BASIS,
    ukg_version_id: str = VERSION_ID,
) -> ScenarioTestCorrespondenceQuery:
    return ScenarioTestCorrespondenceQuery(
        query_name=name,
        query_version=version,
        ukg_version_id=ukg_version_id,
        basis=basis,
    )


def _row(
    *,
    scenario_id: str = "S-unit",
    scenario_revision: str = "r1",
    test_id: str = "T-unit",
    test_revision: str = "r1",
    when_step_id: str = "scenario/S-unit@r1/step/2",
    then_step_id: str | None = "scenario/S-unit@r1/step/3",
    activity_element_id: str = "model/activity",
    outcome_element_id: str | None = "model/outcome",
    test_step_id: str = "test/T-unit@r1/step/0",
    assertion_id: str | None = "test/T-unit@r1/assertion/0",
    when_mapping_id: str = "m-when",
    exercise_mapping_id: str = "m-exercise",
    then_mapping_id: str | None = "m-then",
    assertion_mapping_id: str | None = "m-assert",
    basis: str = STRUCTURAL_QUERY_BASIS,
) -> dict[str, object]:
    scenario_provenance = _provenance(ArtifactKind.SCENARIO, "scenario-unit")
    model_provenance = _provenance(ArtifactKind.BPMN, "bpmn-unit")
    test_provenance = _provenance(ArtifactKind.TEST_CASE, "test-unit")
    when_json = provenance_to_json((scenario_provenance, model_provenance))
    exercise_json = provenance_to_json((test_provenance, model_provenance))
    then_json = provenance_to_json((scenario_provenance, model_provenance))
    assertion_json = provenance_to_json((test_provenance, model_provenance))
    return {
        "scenario_id": scenario_id,
        "scenario_revision": scenario_revision,
        "test_id": test_id,
        "test_revision": test_revision,
        "when_step_id": when_step_id,
        "then_step_id": then_step_id,
        "activity_element_id": activity_element_id,
        "outcome_element_id": outcome_element_id,
        "test_step_id": test_step_id,
        "assertion_id": assertion_id,
        "when_mapping_id": when_mapping_id,
        "exercise_mapping_id": exercise_mapping_id,
        "then_mapping_id": then_mapping_id,
        "assertion_mapping_id": assertion_mapping_id,
        "when_basis": basis,
        "exercise_basis": basis,
        "then_basis": basis if then_mapping_id is not None else None,
        "assertion_basis": basis if assertion_mapping_id is not None else None,
        "when_inferred": False,
        "exercise_inferred": False,
        "then_inferred": False if then_mapping_id is not None else None,
        "assertion_inferred": False if assertion_mapping_id is not None else None,
        "when_provenance_json": when_json,
        "exercise_provenance_json": exercise_json,
        "then_provenance_json": then_json if then_mapping_id is not None else None,
        "assertion_provenance_json": (
            assertion_json if assertion_mapping_id is not None else None
        ),
    }


class _FakeResult:
    def __init__(self, rows: list[dict[str, object]]) -> None:
        self._rows = list(rows)

    def single(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class _FakeTransaction:
    def __init__(
        self,
        *,
        version_exists: bool = True,
        malformed_rows: list[dict[str, object]] | None = None,
        incompatible_rows: list[dict[str, object]] | None = None,
        records: list[dict[str, object]] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.version_exists = version_exists
        self.malformed_rows = malformed_rows or []
        self.incompatible_rows = incompatible_rows or []
        self.records = records or []
        self.error = error
        self.queries: list[tuple[str, dict[str, object]]] = []

    def run(self, query: str, **parameters):
        self.queries.append((query, dict(parameters)))
        if self.error is not None:
            raise self.error
        if query == UKG_VERSION_EXISTS_CYPHER:
            rows = (
                [{"version_id": parameters["ukg_version_id"]}]
                if self.version_exists
                else []
            )
            return _FakeResult(rows)
        if query == MALFORMED_MAPPING_PROPERTIES_CYPHER:
            return _FakeResult(self.malformed_rows)
        if query == INCOMPATIBLE_MAPPING_TYPES_CYPHER:
            return _FakeResult(self.incompatible_rows)
        if query == SCENARIO_TEST_CORRESPONDENCE_CYPHER:
            return _FakeResult(self.records)
        raise AssertionError(f"unexpected Cypher query: {query!r}")


class _FakeSession:
    def __init__(self, transaction: _FakeTransaction) -> None:
        self.transaction = transaction
        self.read_calls: list[tuple[object, tuple[object, ...]]] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None

    def execute_read(self, function, *args):
        self.read_calls.append((function, args))
        return function(self.transaction, *args)


class _FakeDriver:
    def __init__(self, session: _FakeSession) -> None:
        self._session = session

    def session(self):
        return self._session


class _FakeConnection:
    def __init__(self, transaction: _FakeTransaction) -> None:
        self.session = _FakeSession(transaction)
        self.driver = _FakeDriver(self.session)
        self.connect_calls = 0

    def connect(self):
        self.connect_calls += 1
        return self.driver


def _adapter(transaction: _FakeTransaction) -> tuple[Neo4jQueryAdapter, _FakeConnection]:
    connection = _FakeConnection(transaction)
    return Neo4jQueryAdapter(connection), connection


def test_adapter_rejects_unsupported_query_parameters_before_connecting() -> None:
    transaction = _FakeTransaction()
    adapter, connection = _adapter(transaction)

    with pytest.raises(AnalyticalQueryError):
        adapter.execute(_query(name="other"), ukg=_ukg())
    with pytest.raises(AnalyticalQueryError):
        adapter.execute(_query(version="other"), ukg=_ukg())
    with pytest.raises(AnalyticalQueryError):
        adapter.execute(_query(basis="other"), ukg=_ukg())
    with pytest.raises(AnalyticalQueryError):
        adapter.execute(_query(ukg_version_id="other-version"), ukg=_ukg())

    assert connection.connect_calls == 0
    assert transaction.queries == []


def test_adapter_rejects_nonexistent_version_before_analytical_query() -> None:
    transaction = _FakeTransaction(version_exists=False)
    adapter, _ = _adapter(transaction)

    with pytest.raises(AnalyticalQueryError, match="does not exist"):
        adapter.execute(_query(), ukg=_ukg())

    assert [query for query, _ in transaction.queries] == [UKG_VERSION_EXISTS_CYPHER]


def test_adapter_transforms_complete_optional_row_into_query_finding() -> None:
    transaction = _FakeTransaction(records=[_row()])
    adapter, connection = _adapter(transaction)
    query = _query()
    ukg = _ukg()  # deliberately has no in-memory integration mappings

    findings = adapter.execute(query, ukg=ukg)

    assert connection.connect_calls == 1
    assert len(connection.session.read_calls) == 1
    assert [query_text for query_text, _ in transaction.queries] == [
        UKG_VERSION_EXISTS_CYPHER,
        MALFORMED_MAPPING_PROPERTIES_CYPHER,
        INCOMPATIBLE_MAPPING_TYPES_CYPHER,
        SCENARIO_TEST_CORRESPONDENCE_CYPHER,
    ]
    analytical_query, parameters = transaction.queries[-1]
    assert analytical_query == SCENARIO_TEST_CORRESPONDENCE_CYPHER
    assert VERSION_ID not in analytical_query
    assert parameters["ukg_version_id"] == VERSION_ID
    assert parameters["basis"] == STRUCTURAL_QUERY_BASIS

    assert len(findings) == 1
    finding = findings[0]
    expected_mapping_ids = ("m-assert", "m-exercise", "m-then", "m-when")
    expected_steps = (
        "scenario/S-unit@r1/step/2",
        "scenario/S-unit@r1/step/3",
    )
    expected_elements = ("model/activity", "model/outcome")
    assert finding == type(finding)(
        finding_id=query_finding_id(
            query=query,
            scenario_id="S-unit",
            scenario_revision="r1",
            test_id="T-unit",
            test_revision="r1",
            scenario_step_ids=expected_steps,
            model_element_ids=expected_elements,
            test_step_ids=("test/T-unit@r1/step/0",),
            assertion_ids=("test/T-unit@r1/assertion/0",),
            mapping_ids=expected_mapping_ids,
        ),
        query_name=SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
        query_version=SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
        ukg_version_id=VERSION_ID,
        scenario_id="S-unit",
        test_id="T-unit",
        scenario_step_ids=expected_steps,
        model_element_ids=expected_elements,
        test_step_ids=("test/T-unit@r1/step/0",),
        assertion_ids=("test/T-unit@r1/assertion/0",),
        mapping_ids=expected_mapping_ids,
        provenance=(
            _provenance(ArtifactKind.BPMN, "bpmn-unit"),
            _provenance(ArtifactKind.SCENARIO, "scenario-unit"),
            _provenance(ArtifactKind.TEST_CASE, "test-unit"),
        ),
        scenario_revision="r1",
        test_revision="r1",
        basis=STRUCTURAL_QUERY_BASIS,
    )


def test_adapter_preserves_primary_finding_when_then_is_absent() -> None:
    row = _row(
        then_step_id=None,
        outcome_element_id=None,
        then_mapping_id=None,
        assertion_id=None,
        assertion_mapping_id=None,
    )
    transaction = _FakeTransaction(records=[row])
    adapter, _ = _adapter(transaction)

    finding = adapter.execute(_query(), ukg=_ukg())[0]

    assert finding.scenario_step_ids == ("scenario/S-unit@r1/step/2",)
    assert finding.model_element_ids == ("model/activity",)
    assert finding.assertion_ids == ()
    assert finding.mapping_ids == ("m-exercise", "m-when")


def test_adapter_keeps_outcome_when_assertion_is_absent() -> None:
    row = _row(assertion_id=None, assertion_mapping_id=None)
    transaction = _FakeTransaction(records=[row])
    adapter, _ = _adapter(transaction)

    finding = adapter.execute(_query(), ukg=_ukg())[0]

    assert finding.scenario_step_ids == (
        "scenario/S-unit@r1/step/2",
        "scenario/S-unit@r1/step/3",
    )
    assert finding.model_element_ids == ("model/activity", "model/outcome")
    assert finding.assertion_ids == ()
    assert finding.mapping_ids == ("m-exercise", "m-then", "m-when")


def test_adapter_deduplicates_and_sorts_findings_deterministically() -> None:
    first = _row(test_id="T-a", test_step_id="test/T-a@r1/step/0")
    second = _row(test_id="T-b", test_step_id="test/T-b@r1/step/0")
    transaction = _FakeTransaction(records=[second, first, dict(second)])
    adapter, _ = _adapter(transaction)

    findings = adapter.execute(_query(), ukg=_ukg())

    assert [finding.test_id for finding in findings] == ["T-a", "T-b"]
    assert adapter.execute(_query(), ukg=_ukg()) == findings


@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (
            lambda row: row.pop("scenario_id"),
            "missing field",
        ),
        (
            lambda row: row.__setitem__("when_basis", "other"),
            "basis",
        ),
        (
            lambda row: row.__setitem__("when_inferred", "false"),
            "boolean",
        ),
        (
            lambda row: row.__setitem__("when_provenance_json", "not-json"),
            "malformed",
        ),
        (
            lambda row: row.__setitem__("then_step_id", None),
            "inconsistent optional outcome",
        ),
        (
            lambda row: row.__setitem__("assertion_mapping_id", None),
            "missing its mapping",
        ),
    ],
)
def test_adapter_rejects_inconsistent_records(mutator, message: str) -> None:
    row = _row()
    mutator(row)
    transaction = _FakeTransaction(records=[row])
    adapter, _ = _adapter(transaction)

    with pytest.raises(AnalyticalQueryError, match=message):
        adapter.execute(_query(), ukg=_ukg())


def test_adapter_rejects_malformed_mapping_properties_row() -> None:
    transaction = _FakeTransaction(
        malformed_rows=[{"relation": "EXPRESSES", "mapping_id": "<missing>"}]
    )
    adapter, _ = _adapter(transaction)

    with pytest.raises(AnalyticalQueryError, match="malformed participating mapping"):
        adapter.execute(_query(), ukg=_ukg())


def test_adapter_rejects_incompatible_mapping_type_row() -> None:
    transaction = _FakeTransaction(
        incompatible_rows=[
            {
                "relation": "EXPRESSES",
                "mapping_id": "m-bad",
                "target_type": "exclusiveGateway",
            }
        ]
    )
    adapter, _ = _adapter(transaction)

    with pytest.raises(AnalyticalQueryError, match="incompatible mapping model types"):
        adapter.execute(_query(), ukg=_ukg())


def test_adapter_wraps_driver_failure_without_returning_empty_findings() -> None:
    transaction = _FakeTransaction(error=DriverError("database unavailable"))
    adapter, _ = _adapter(transaction)

    with pytest.raises(AnalyticalQueryError, match="Neo4j analytical query failed") as info:
        adapter.execute(_query(), ukg=_ukg())

    assert isinstance(info.value.__cause__, DriverError)


def test_adapter_returns_empty_tuple_for_valid_version_with_no_matches() -> None:
    transaction = _FakeTransaction(records=[])
    adapter, _ = _adapter(transaction)

    assert adapter.execute(_query(), ukg=_ukg()) == ()
