"""Real Neo4j integration and semantic-parity tests for Step 4B queries."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from validation_service.analysis.in_memory_query import InMemoryQueryAdapter
from validation_service.analysis.knowledge_graph_integration import (
    FixtureArtifactBinding,
    FixtureMappingSpec,
    KnowledgeGraphIntegrator,
)
from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
    AnalyticalQueryError,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.application.ports.persistence import UkgPersistenceOutcome
from validation_service.application.query_semantics import (
    ACTIVITY_MODEL_ELEMENT_TYPES,
    OUTCOME_MODEL_ELEMENT_TYPES,
)
from validation_service.application.request import AnalysisRequest, RawArtifact
from validation_service.application.ukg_identity import build_ukg_version
from validation_service.bootstrap import create_neo4j_application
from validation_service.domain import graph as graph_records
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactIdentity,
    ArtifactKind,
    Provenance,
    TargetProcessRef,
)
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
from validation_service.domain.hashing import sha256_content_hash
from validation_service.infrastructure.config import ConfigurationError, Neo4jSettings
from validation_service.infrastructure.neo4j.connection import Neo4jConnection
from validation_service.infrastructure.neo4j.query_adapter import (
    SCENARIO_TEST_VISUALIZATION_CYPHER,
    Neo4jQueryAdapter,
)
from validation_service.infrastructure.neo4j.schema import initialize_ukg_schema
from validation_service.infrastructure.neo4j.ukg_repository import Neo4jUkgRepository
from validation_service.infrastructure.parsers.bpmn_xml import ElementTreeBpmnParser
from validation_service.infrastructure.parsers.gherkin import LineGherkinParser
from validation_service.infrastructure.parsers.test_json import JsonTestCaseParser
from validation_service.ingestion.source_kg_builder import SourceKnowledgeGraphBuilder

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "data" / "sample" / "loan-approval"
SAMPLE_VERSION_ID = (
    "ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731"
)
BPMN_ID = "loan-bpmn-test-4b"
SCENARIO_ID = "S1-test-4b"
TEST_ID = "T1-test-4b"


def _read(name: str) -> str:
    return (SAMPLE_DIR / name).read_text(encoding="utf-8")


def _provenance(kind: ArtifactKind, artifact_id: str) -> Provenance:
    return Provenance(
        artifact=ArtifactIdentity(kind, artifact_id, "r1"),
        content_hash=f"hash-{kind.value}-{artifact_id}",
    )


def _scenario(
    scenario_id: str,
    steps: tuple[tuple[ScenarioClause, str], ...],
) -> Scenario:
    provenance = _provenance(ArtifactKind.SCENARIO, f"scenario-{scenario_id}")
    return Scenario(
        scenario_id,
        "r1",
        f"Scenario {scenario_id}",
        tuple(
            ScenarioStep(
                f"scenario/{scenario_id}@r1/step/{index}",
                index,
                clause,
                text,
                provenance,
            )
            for index, (clause, text) in enumerate(steps)
        ),
        provenance,
    )


def _test_case(
    test_id: str,
    actions: tuple[str, ...],
    assertions: tuple[str, ...],
) -> graph_records.TestCase:
    provenance = _provenance(ArtifactKind.TEST_CASE, f"test-{test_id}")
    return graph_records.TestCase(
        test_id,
        "r1",
        f"Test {test_id}",
        tuple(
            graph_records.TestStep(
                f"test/{test_id}@r1/step/{index}",
                index,
                action,
                provenance,
            )
            for index, action in enumerate(actions)
        ),
        tuple(
            Assertion(
                f"test/{test_id}@r1/assertion/{index}",
                expression,
                provenance,
            )
            for index, expression in enumerate(assertions)
        ),
        provenance,
    )


def _mapping(
    mapping_id: str,
    relation: MappingRelation,
    source_element_id: str,
    target_model_element_id: str,
) -> IntegrationMapping:
    if relation is MappingRelation.EXPRESSES:
        source_provenance = _provenance(ArtifactKind.SCENARIO, "scenario-test")
    else:
        source_provenance = _provenance(ArtifactKind.TEST_CASE, "test-test")
    return IntegrationMapping(
        mapping_id=mapping_id,
        relation=relation,
        source_element_id=source_element_id,
        target_model_element_id=target_model_element_id,
        basis=STRUCTURAL_QUERY_BASIS,
        inferred=False,
        provenance=(source_provenance, _provenance(ArtifactKind.BPMN, "bpmn-test")),
    )


def _synthetic_ukg(
    *,
    elements: tuple[ModelElement, ...] | None = None,
    scenarios: tuple[Scenario, ...] | None = None,
    test_cases: tuple[graph_records.TestCase, ...] | None = None,
    mappings: tuple[IntegrationMapping, ...] = (),
) -> UkgGraph:
    model_provenance = _provenance(ArtifactKind.BPMN, "bpmn-test")
    if elements is None:
        elements = (
            ModelElement(
                "model/activity",
                "userTask",
                "Activity",
                model_provenance,
            ),
            ModelElement(
                "model/outcome",
                "endEvent",
                "Outcome",
                model_provenance,
            ),
        )
    if scenarios is None:
        scenarios = (
            _scenario(
                "S1",
                (
                    (ScenarioClause.WHEN, "action"),
                    (ScenarioClause.THEN, "outcome"),
                ),
            ),
        )
    if test_cases is None:
        test_cases = (_test_case("T1", ("perform action",), ("outcome expected",)),)
    process = ProcessModel(
        process_model_id="process-model-test-4b",
        name="Test process",
        external_process_id="loan-process",
        external_process_revision="r1",
        bpmn_artifact_id="bpmn-test",
        bpmn_artifact_revision="r1",
        bpmn_internal_process_id="xml-test",
        elements=elements,
        flows=(),
        provenance=model_provenance,
    )
    version_id = f"ukg-test-4b-{uuid4().hex}"
    state_key = f"{uuid4().hex}{uuid4().hex}"
    return UkgGraph(
        version=UkgVersion(
            version_id=version_id,
            state_key=state_key,
            construction_version="test-4b-construction",
            schema_version="test-4b-schema",
        ),
        model_graph=ModelGraph(process),
        scenario_graph=ScenarioGraph(scenarios),
        test_graph=graph_records.TestGraph(test_cases),
        integration_mappings=mappings,
        artifact_states=(),
    )


def _query(ukg: UkgGraph) -> ScenarioTestCorrespondenceQuery:
    return ScenarioTestCorrespondenceQuery(
        query_name=SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
        query_version=SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
        ukg_version_id=ukg.version.version_id,
        basis=STRUCTURAL_QUERY_BASIS,
    )


def _assert_parity(
    connection: Neo4jConnection,
    ukg: UkgGraph,
) -> tuple:
    query = _query(ukg)
    in_memory = InMemoryQueryAdapter().execute(query, ukg=ukg)
    neo4j = Neo4jQueryAdapter(connection).execute(query, ukg=ukg)
    assert neo4j == in_memory
    return neo4j


def _cleanup(connection: Neo4jConnection, *version_ids: str) -> None:
    for version_id in version_ids:
        assert version_id != SAMPLE_VERSION_ID
        with connection.connect().session() as session:
            session.run(
                "MATCH (n {version_id: $version_id}) DETACH DELETE n",
                version_id=version_id,
            ).consume()


def _physical_counts(
    connection: Neo4jConnection,
    version_id: str,
) -> tuple[int, int]:
    with connection.connect().session() as session:
        nodes = session.run(
            "MATCH (n {version_id: $version_id}) RETURN count(n) AS count",
            version_id=version_id,
        ).single()
        relationships = session.run(
            """
            MATCH ()-[r]->()
            WHERE r.version_id = $version_id
            RETURN count(r) AS count
            """,
            version_id=version_id,
        ).single()
    return int(nodes["count"]), int(relationships["count"])


def _sample_request(scope_id: str) -> AnalysisRequest:
    bpmn_content = _read("loan-approval.bpmn")
    scenario_content = _read("scenario.feature")
    test_content = _read("test-case.json")
    return AnalysisRequest(
        scope=AnalysisScope(
            scope_id=scope_id,
            target_process=TargetProcessRef("loan-process", "r1"),
        ),
        bpmn=RawArtifact(ArtifactKind.BPMN, BPMN_ID, "r1", bpmn_content),
        scenarios=(RawArtifact(ArtifactKind.SCENARIO, SCENARIO_ID, "r1", scenario_content),),
        test_cases=(RawArtifact(ArtifactKind.TEST_CASE, TEST_ID, "r1", test_content),),
    )


def _test_fixture_mappings(
    request: AnalysisRequest,
    *,
    include_then: bool = True,
    include_checks: bool = True,
) -> tuple[FixtureMappingSpec, ...]:
    bpmn = FixtureArtifactBinding(
        ArtifactIdentity(ArtifactKind.BPMN, BPMN_ID, "r1"),
        sha256_content_hash(request.bpmn.content),
    )
    scenario = FixtureArtifactBinding(
        ArtifactIdentity(ArtifactKind.SCENARIO, SCENARIO_ID, "r1"),
        sha256_content_hash(request.scenarios[0].content),
    )
    test_case = FixtureArtifactBinding(
        ArtifactIdentity(ArtifactKind.TEST_CASE, TEST_ID, "r1"),
        sha256_content_hash(request.test_cases[0].content),
    )
    specs = [
        FixtureMappingSpec(
            mapping_id="test-4b-when",
            relation=MappingRelation.EXPRESSES,
            source_element_id=f"scenario/{SCENARIO_ID}@r1/step/2",
            target_model_element_id=(
                f"model/{BPMN_ID}@r1/element/check-eligibility"
            ),
            source_artifact=scenario,
            target_artifact=bpmn,
        ),
        FixtureMappingSpec(
            mapping_id="test-4b-exercises",
            relation=MappingRelation.EXERCISES,
            source_element_id=f"test/{TEST_ID}@r1/step/0",
            target_model_element_id=(
                f"model/{BPMN_ID}@r1/element/check-eligibility"
            ),
            source_artifact=test_case,
            target_artifact=bpmn,
        ),
    ]
    if include_then:
        specs.append(
            FixtureMappingSpec(
                mapping_id="test-4b-then",
                relation=MappingRelation.EXPRESSES,
                source_element_id=f"scenario/{SCENARIO_ID}@r1/step/3",
                target_model_element_id=f"model/{BPMN_ID}@r1/element/approved",
                source_artifact=scenario,
                target_artifact=bpmn,
            )
        )
    if include_checks:
        specs.append(
            FixtureMappingSpec(
                mapping_id="test-4b-checks",
                relation=MappingRelation.CHECKS,
                source_element_id=f"test/{TEST_ID}@r1/assertion/0",
                target_model_element_id=f"model/{BPMN_ID}@r1/element/approved",
                source_artifact=test_case,
                target_artifact=bpmn,
            )
        )
    return tuple(specs)


def _constructed_test_ukg(
    *,
    scope_id: str,
    include_then: bool = True,
    include_checks: bool = True,
) -> UkgGraph:
    request = _sample_request(scope_id)
    builder = SourceKnowledgeGraphBuilder(
        bpmn_parser=ElementTreeBpmnParser(),
        gherkin_parser=LineGherkinParser(),
        test_case_parser=JsonTestCaseParser(),
    )
    source = builder.build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
    )
    mappings = _test_fixture_mappings(
        request,
        include_then=include_then,
        include_checks=include_checks,
    )
    integrator = KnowledgeGraphIntegrator(fixture_mappings=mappings)
    version = build_ukg_version(
        request,
        fixture_fingerprint=integrator.fixture_fingerprint,
        construction_version=f"test-4b-{uuid4().hex}",
    )
    return integrator.integrate(
        model_graph=source.model_graph,
        scenario_graph=source.scenario_graph,
        test_graph=source.test_graph,
        artifact_states=source.artifact_states,
        ukg_version=version,
    ).ukg


@pytest.fixture(scope="module")
def connection():
    try:
        settings = Neo4jSettings.from_env()
    except ConfigurationError as exc:
        pytest.skip(str(exc))
    with Neo4jConnection(settings) as conn:
        initialize_ukg_schema(conn)
        yield conn


@pytest.fixture
def repository(connection: Neo4jConnection) -> Neo4jUkgRepository:
    return Neo4jUkgRepository(connection)


def test_positive_optional_match_is_complete_and_parity_verified(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    ukg = _constructed_test_ukg(scope_id=f"test-4b-scope-{uuid4().hex}")
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        before = _physical_counts(connection, version_id)
        assert before == (18, 27)

        findings = _assert_parity(connection, ukg)

        assert len(findings) == 1
        finding = findings[0]
        assert finding.scenario_id == SCENARIO_ID
        assert finding.test_id == TEST_ID
        assert finding.scenario_revision == "r1"
        assert finding.test_revision == "r1"
        assert finding.scenario_step_ids == (
            f"scenario/{SCENARIO_ID}@r1/step/2",
            f"scenario/{SCENARIO_ID}@r1/step/3",
        )
        assert finding.model_element_ids == (
            f"model/{BPMN_ID}@r1/element/check-eligibility",
            f"model/{BPMN_ID}@r1/element/approved",
        )
        assert finding.test_step_ids == (f"test/{TEST_ID}@r1/step/0",)
        assert finding.assertion_ids == (f"test/{TEST_ID}@r1/assertion/0",)
        assert finding.mapping_ids == (
            "test-4b-checks",
            "test-4b-exercises",
            "test-4b-then",
            "test-4b-when",
        )
        assert {
            (
                provenance.artifact.kind.value,
                provenance.artifact.artifact_id,
                provenance.artifact.revision,
            )
            for provenance in finding.provenance
        } == {
            ("bpmn", BPMN_ID, "r1"),
            ("scenario", SCENARIO_ID, "r1"),
            ("test_case", TEST_ID, "r1"),
        }
        assert all(provenance.content_hash for provenance in finding.provenance)
        assert _physical_counts(connection, version_id) == before
    finally:
        _cleanup(connection, version_id)


def test_missing_then_preserves_primary_and_outcome_without_assertion(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    ukg = _constructed_test_ukg(
        scope_id=f"test-4b-scope-{uuid4().hex}",
        include_then=False,
        include_checks=False,
    )
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        findings = _assert_parity(connection, ukg)
        assert len(findings) == 1
        finding = findings[0]
        assert finding.model_element_ids == (
            f"model/{BPMN_ID}@r1/element/check-eligibility",
        )
        assert finding.assertion_ids == ()
        assert finding.mapping_ids == ("test-4b-exercises", "test-4b-when")
    finally:
        _cleanup(connection, version_id)

    ukg = _constructed_test_ukg(
        scope_id=f"test-4b-scope-{uuid4().hex}",
        include_then=True,
        include_checks=False,
    )
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        finding = _assert_parity(connection, ukg)[0]
        assert finding.model_element_ids == (
            f"model/{BPMN_ID}@r1/element/check-eligibility",
            f"model/{BPMN_ID}@r1/element/approved",
        )
        assert finding.scenario_step_ids == (
            f"scenario/{SCENARIO_ID}@r1/step/2",
            f"scenario/{SCENARIO_ID}@r1/step/3",
        )
        assert finding.assertion_ids == ()
        assert finding.mapping_ids == (
            "test-4b-exercises",
            "test-4b-then",
            "test-4b-when",
        )
    finally:
        _cleanup(connection, version_id)


def test_optional_match_excludes_other_test_and_other_outcome_assertions(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    model_provenance = _provenance(ArtifactKind.BPMN, "bpmn-test")
    elements = (
        ModelElement("model/activity", "userTask", "Activity", model_provenance),
        ModelElement("model/outcome-1", "endEvent", "Outcome 1", model_provenance),
        ModelElement("model/outcome-2", "endEvent", "Outcome 2", model_provenance),
    )
    scenario = _scenario(
        "S1",
        (
            (ScenarioClause.WHEN, "action"),
            (ScenarioClause.THEN, "outcome"),
        ),
    )
    test1 = _test_case("T1", ("perform action",), ("wrong outcome", "unmapped"))
    test2 = _test_case("T2", (), ("other test assertion",))
    mappings = (
        _mapping(
            "m-when",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/0",
            "model/activity",
        ),
        _mapping(
            "m-exercises",
            MappingRelation.EXERCISES,
            "test/T1@r1/step/0",
            "model/activity",
        ),
        _mapping(
            "m-then",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/1",
            "model/outcome-1",
        ),
        _mapping(
            "m-wrong-outcome-check",
            MappingRelation.CHECKS,
            "test/T1@r1/assertion/0",
            "model/outcome-2",
        ),
        _mapping(
            "m-other-test-check",
            MappingRelation.CHECKS,
            "test/T2@r1/assertion/0",
            "model/outcome-1",
        ),
    )
    ukg = _synthetic_ukg(
        elements=elements,
        scenarios=(scenario,),
        test_cases=(test1, test2),
        mappings=mappings,
    )
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        findings = _assert_parity(connection, ukg)
        assert len(findings) == 1
        finding = findings[0]
        assert finding.test_id == "T1"
        assert finding.model_element_ids == ("model/activity", "model/outcome-1")
        assert finding.assertion_ids == ()
        assert finding.mapping_ids == ("m-exercises", "m-then", "m-when")
    finally:
        _cleanup(connection, version_id)


def test_missing_primary_mapping_and_no_mappings_return_empty(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    cases = (
        (),
        (
            _mapping(
                "m-then",
                MappingRelation.EXPRESSES,
                "scenario/S1@r1/step/1",
                "model/outcome",
            ),
        ),
        (
            _mapping(
                "m-then",
                MappingRelation.EXPRESSES,
                "scenario/S1@r1/step/1",
                "model/outcome",
            ),
            _mapping(
                "m-exercises",
                MappingRelation.EXERCISES,
                "test/T1@r1/step/0",
                "model/activity",
            ),
        ),
    )
    version_ids = []
    try:
        for mappings in cases:
            ukg = _synthetic_ukg(mappings=mappings)
            version_ids.append(ukg.version.version_id)
            repository.save(ukg)
            assert _assert_parity(connection, ukg) == ()
    finally:
        _cleanup(connection, *version_ids)


def test_multiple_then_and_assertion_matches_preserve_granularity(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    model_provenance = _provenance(ArtifactKind.BPMN, "bpmn-test")
    elements = (
        ModelElement("model/activity", "userTask", "Activity", model_provenance),
        ModelElement("model/outcome-1", "endEvent", "Outcome 1", model_provenance),
        ModelElement("model/outcome-2", "endEvent", "Outcome 2", model_provenance),
    )
    scenario = _scenario(
        "S1",
        (
            (ScenarioClause.WHEN, "first action"),
            (ScenarioClause.WHEN, "second action"),
            (ScenarioClause.THEN, "first outcome"),
            (ScenarioClause.THEN, "second outcome"),
        ),
    )
    test1 = _test_case(
        "T1",
        ("perform action",),
        ("first outcome checked", "second outcome checked"),
    )
    test2 = _test_case("T2", ("perform action",), ("outcome two checked",))
    mappings = (
        _mapping(
            "m-when-1",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/0",
            "model/activity",
        ),
        _mapping(
            "m-when-2",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/1",
            "model/activity",
        ),
        _mapping(
            "m-exercises-1",
            MappingRelation.EXERCISES,
            "test/T1@r1/step/0",
            "model/activity",
        ),
        _mapping(
            "m-exercises-2",
            MappingRelation.EXERCISES,
            "test/T2@r1/step/0",
            "model/activity",
        ),
        _mapping(
            "m-then-1",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/2",
            "model/outcome-1",
        ),
        _mapping(
            "m-then-2",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/3",
            "model/outcome-2",
        ),
        _mapping(
            "m-check-1",
            MappingRelation.CHECKS,
            "test/T1@r1/assertion/0",
            "model/outcome-1",
        ),
        _mapping(
            "m-check-2",
            MappingRelation.CHECKS,
            "test/T1@r1/assertion/1",
            "model/outcome-1",
        ),
        _mapping(
            "m-check-3",
            MappingRelation.CHECKS,
            "test/T2@r1/assertion/0",
            "model/outcome-2",
        ),
    )
    ukg = _synthetic_ukg(
        elements=elements,
        scenarios=(scenario,),
        test_cases=(test1, test2),
        mappings=mappings,
    )
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        findings = _assert_parity(connection, ukg)
        assert len(findings) == 10
        assert len({finding.finding_id for finding in findings}) == 10
        t1_findings = [item for item in findings if item.test_id == "T1"]
        t2_findings = [item for item in findings if item.test_id == "T2"]
        assert len(t1_findings) == 6
        assert len(t2_findings) == 4
        assert sum(
            1
            for item in t1_findings
            if item.assertion_ids == ("test/T1@r1/assertion/0",)
        ) == 2
        assert sum(
            1
            for item in t1_findings
            if item.assertion_ids == ("test/T1@r1/assertion/1",)
        ) == 2
        assert sum(
            1
            for item in t1_findings
            if item.assertion_ids == ()
        ) == 2
        assert all(
            item.assertion_ids == ("test/T2@r1/assertion/0",)
            for item in t2_findings
            if "model/outcome-2" in item.model_element_ids
            and item.assertion_ids
        )
        assert _assert_parity(connection, ukg) == findings
    finally:
        _cleanup(connection, version_id)


def test_version_isolation_prevents_cross_version_query_leakage(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    base_mappings = (
        _mapping(
            "m-when",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/0",
            "model/activity",
        ),
        _mapping(
            "m-exercises",
            MappingRelation.EXERCISES,
            "test/T1@r1/step/0",
            "model/activity",
        ),
    )
    full_mappings = (
        *base_mappings,
        _mapping(
            "m-then",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/1",
            "model/outcome",
        ),
        _mapping(
            "m-checks",
            MappingRelation.CHECKS,
            "test/T1@r1/assertion/0",
            "model/outcome",
        ),
    )
    primary_only = _synthetic_ukg(mappings=base_mappings)
    full = _synthetic_ukg(mappings=full_mappings)
    version_ids = (
        primary_only.version.version_id,
        full.version.version_id,
    )
    try:
        assert version_ids[0] != version_ids[1]
        repository.save(primary_only)
        repository.save(full)

        primary_findings = _assert_parity(connection, primary_only)
        full_findings = _assert_parity(connection, full)

        assert len(primary_findings) == 1
        assert len(full_findings) == 1
        assert primary_findings[0].model_element_ids == ("model/activity",)
        assert primary_findings[0].assertion_ids == ()
        assert primary_findings[0].mapping_ids == ("m-exercises", "m-when")
        assert full_findings[0].model_element_ids == (
            "model/activity",
            "model/outcome",
        )
        assert full_findings[0].assertion_ids == ("test/T1@r1/assertion/0",)
        assert primary_findings[0] != full_findings[0]
    finally:
        _cleanup(connection, *version_ids)


def test_missing_version_raises_explicit_query_error(
    connection: Neo4jConnection,
) -> None:
    ukg = _synthetic_ukg(mappings=())

    with pytest.raises(AnalyticalQueryError, match="does not exist"):
        Neo4jQueryAdapter(connection).execute(_query(ukg), ukg=ukg)


def test_malformed_mapping_properties_report_explicit_query_error(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    mapping = _mapping(
        "m-when",
        MappingRelation.EXPRESSES,
        "scenario/S1@r1/step/0",
        "model/activity",
    )
    ukg = _synthetic_ukg(mappings=(mapping,))
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        with connection.connect().session() as session:
            session.run(
                """
                MATCH ()-[r:EXPRESSES {version_id: $version_id}]->()
                WHERE r.mapping_id = 'm-when'
                SET r.basis = null
                """,
                version_id=version_id,
            ).consume()
        with pytest.raises(AnalyticalQueryError, match="malformed participating mapping"):
            Neo4jQueryAdapter(connection).execute(_query(ukg), ukg=ukg)
    finally:
        _cleanup(connection, version_id)


def test_incompatible_mapping_model_type_raises_explicit_query_error(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    model_provenance = _provenance(ArtifactKind.BPMN, "bpmn-test")
    elements = (
        ModelElement(
            "model/activity",
            "userTask",
            "Activity",
            model_provenance,
        ),
        ModelElement(
            "model/gateway",
            "exclusiveGateway",
            "Gateway",
            model_provenance,
        ),
    )
    mappings = (
        _mapping(
            "m-bad-when",
            MappingRelation.EXPRESSES,
            "scenario/S1@r1/step/0",
            "model/gateway",
        ),
    )
    ukg = _synthetic_ukg(elements=elements, mappings=mappings)
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        query = _query(ukg)
        with pytest.raises(AnalyticalQueryError):
            InMemoryQueryAdapter().execute(query, ukg=ukg)
        with pytest.raises(AnalyticalQueryError, match="incompatible mapping model"):
            Neo4jQueryAdapter(connection).execute(query, ukg=ukg)
    finally:
        _cleanup(connection, version_id)


def test_browser_visualization_query_returns_eight_nodes_and_relationships(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    ukg = _constructed_test_ukg(scope_id=f"test-4b-scope-{uuid4().hex}")
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        before = _physical_counts(connection, version_id)
        with connection.connect().session() as session:
            result = session.run(
                SCENARIO_TEST_VISUALIZATION_CYPHER,
                version_id=version_id,
                basis=STRUCTURAL_QUERY_BASIS,
                activity_types=sorted(ACTIVITY_MODEL_ELEMENT_TYPES),
                outcome_types=sorted(OUTCOME_MODEL_ELEMENT_TYPES),
            )
            rows = list(result)
        assert len(rows) == 1
        values = rows[0].values()
        nodes = [value for value in values if hasattr(value, "labels")]
        relationships = [value for value in values if hasattr(value, "type")]
        assert len(nodes) == 8
        assert len(relationships) == 8
        assert {node["version_id"] for node in nodes} == {version_id}
        assert {relationship["version_id"] for relationship in relationships} == {
            version_id
        }
        assert {label for node in nodes for label in node.labels} == {
            "Scenario",
            "ScenarioStep",
            "ModelElement",
            "TestStep",
            "TestCase",
            "Assertion",
        }
        assert {relationship.type for relationship in relationships} == {
            "HAS_STEP",
            "HAS_ASSERTION",
            "EXPRESSES",
            "EXERCISES",
            "CHECKS",
        }
        assert _physical_counts(connection, version_id) == before
    finally:
        _cleanup(connection, version_id)


def test_analyze_persisted_ukg_end_to_end_is_reused_and_not_assessed(
    connection: Neo4jConnection,
) -> None:
    scope_id = f"test-4b-scope-{uuid4().hex}"
    request = _sample_request(scope_id)
    mappings = _test_fixture_mappings(request)
    application = create_neo4j_application(
        connection=connection,
        fixture_mappings=mappings,
    )
    version_id = None
    try:
        with pytest.raises(RuntimeError, match="in-memory application workflow"):
            application.analyze(request)
        first = application.analyze_persisted_ukg(request)
        version_id = first.ukg_version.version_id
        assert first.persistence_result.outcome is UkgPersistenceOutcome.CREATED
        assert first.persistence_result.diagnostics == ()
        assert first.analysis_result.run_id.startswith("run-")
        assert first.analysis_result.ukg_version_id == version_id
        assert first.analysis_result.candidates == ()
        assert len(first.analysis_result.query_findings) == 1
        assert len(first.analysis_result.structural_findings) == 1
        assert len(first.analysis_result.evidence_candidates) == 1
        assert len(first.analysis_result.assessments) == 1
        assert first.analysis_result.assessments[0].outcome.value == "not_assessed"
        assert first.analysis_result.query_findings[0].mapping_ids == (
            "test-4b-checks",
            "test-4b-exercises",
            "test-4b-then",
            "test-4b-when",
        )
        counts_after_first = _physical_counts(connection, version_id)
        assert counts_after_first == (18, 27)

        second = application.analyze_persisted_ukg(request)
        assert second.persistence_result.outcome is UkgPersistenceOutcome.REUSED
        assert second.analysis_result.run_id != first.analysis_result.run_id
        assert second.analysis_result.query_findings == (
            first.analysis_result.query_findings
        )
        assert second.analysis_result.ukg_version_id == version_id
        assert second.analysis_result.assessments[0].outcome.value == "not_assessed"
        assert _physical_counts(connection, version_id) == counts_after_first
    finally:
        if version_id is not None:
            _cleanup(connection, version_id)
