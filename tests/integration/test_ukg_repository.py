"""Real Neo4j integration tests for versioned UKG persistence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest

from validation_service.analysis.knowledge_graph_integration import (
    FixtureArtifactBinding,
    FixtureMappingSpec,
    KnowledgeGraphIntegrator,
)
from validation_service.application.ports.persistence import (
    UkgPersistenceError,
    UkgPersistenceOutcome,
)
from validation_service.application.request import AnalysisRequest, RawArtifact
from validation_service.application.ukg_identity import build_ukg_version
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactIdentity,
    ArtifactKind,
    TargetProcessRef,
)
from validation_service.domain.graph import MappingRelation, UkgGraph
from validation_service.domain.hashing import sha256_content_hash
from validation_service.infrastructure.config import ConfigurationError, Neo4jSettings
from validation_service.infrastructure.neo4j.connection import Neo4jConnection
from validation_service.infrastructure.neo4j.schema import initialize_ukg_schema
from validation_service.infrastructure.neo4j.ukg_repository import Neo4jUkgRepository
from validation_service.infrastructure.neo4j.ukg_serialization import version_local_key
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


def _read(name: str) -> str:
    return (SAMPLE_DIR / name).read_text(encoding="utf-8")


def _sample_request() -> AnalysisRequest:
    return AnalysisRequest(
        scope=AnalysisScope(
            "scope-4a-test",
            TargetProcessRef("loan-process", "r1"),
        ),
        bpmn=RawArtifact(
            ArtifactKind.BPMN,
            "loan-bpmn-test-4a",
            "r1",
            _read("loan-approval.bpmn"),
        ),
        scenarios=(
            RawArtifact(
                ArtifactKind.SCENARIO,
                "S1-test-4a",
                "r1",
                _read("scenario.feature"),
            ),
        ),
        test_cases=(
            RawArtifact(
                ArtifactKind.TEST_CASE,
                "T1-test-4a",
                "r1",
                _read("test-case.json"),
            ),
        ),
    )


def _test_fixture_mappings() -> tuple[FixtureMappingSpec, ...]:
    bpmn = FixtureArtifactBinding(
        ArtifactIdentity(ArtifactKind.BPMN, "loan-bpmn-test-4a", "r1"),
        sha256_content_hash(_read("loan-approval.bpmn")),
    )
    scenario = FixtureArtifactBinding(
        ArtifactIdentity(ArtifactKind.SCENARIO, "S1-test-4a", "r1"),
        sha256_content_hash(_read("scenario.feature")),
    )
    test_case = FixtureArtifactBinding(
        ArtifactIdentity(ArtifactKind.TEST_CASE, "T1-test-4a", "r1"),
        sha256_content_hash(_read("test-case.json")),
    )
    return (
        FixtureMappingSpec(
            mapping_id="test-4a-when",
            relation=MappingRelation.EXPRESSES,
            source_element_id="scenario/S1-test-4a@r1/step/2",
            target_model_element_id=(
                "model/loan-bpmn-test-4a@r1/element/check-eligibility"
            ),
            source_artifact=scenario,
            target_artifact=bpmn,
        ),
        FixtureMappingSpec(
            mapping_id="test-4a-exercises",
            relation=MappingRelation.EXERCISES,
            source_element_id="test/T1-test-4a@r1/step/0",
            target_model_element_id=(
                "model/loan-bpmn-test-4a@r1/element/check-eligibility"
            ),
            source_artifact=test_case,
            target_artifact=bpmn,
        ),
        FixtureMappingSpec(
            mapping_id="test-4a-then",
            relation=MappingRelation.EXPRESSES,
            source_element_id="scenario/S1-test-4a@r1/step/3",
            target_model_element_id=(
                "model/loan-bpmn-test-4a@r1/element/approved"
            ),
            source_artifact=scenario,
            target_artifact=bpmn,
        ),
        FixtureMappingSpec(
            mapping_id="test-4a-checks",
            relation=MappingRelation.CHECKS,
            source_element_id="test/T1-test-4a@r1/assertion/0",
            target_model_element_id=(
                "model/loan-bpmn-test-4a@r1/element/approved"
            ),
            source_artifact=test_case,
            target_artifact=bpmn,
        ),
    )


def _test_ukg(construction_version: str | None = None) -> UkgGraph:
    request = _sample_request()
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
    integrator = KnowledgeGraphIntegrator(fixture_mappings=_test_fixture_mappings())
    version = build_ukg_version(
        request,
        fixture_fingerprint=integrator.fixture_fingerprint,
        construction_version=construction_version or f"test-4a-{uuid4()}",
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


def _cleanup(connection: Neo4jConnection, *version_ids: str) -> None:
    for version_id in version_ids:
        assert version_id != SAMPLE_VERSION_ID
        with connection.connect().session() as session:
            session.run(
                "MATCH (n {version_id: $version_id}) DETACH DELETE n",
                version_id=version_id,
            ).consume()


def _physical_counts(connection: Neo4jConnection, version_id: str) -> tuple[int, int]:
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


def test_schema_initialization_is_idempotent(connection: Neo4jConnection) -> None:
    initialize_ukg_schema(connection)
    initialize_ukg_schema(connection)


def test_persist_retrieve_and_round_trip_positive_ukg(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    ukg = _test_ukg()
    version_id = ukg.version.version_id
    try:
        saved = repository.save(ukg)
        assert saved.outcome is UkgPersistenceOutcome.CREATED
        assert repository.save(ukg).outcome is UkgPersistenceOutcome.REUSED
        assert _physical_counts(connection, version_id) == (18, 27)
        assert repository.get(version_id) == ukg
    finally:
        _cleanup(connection, version_id)


def test_versions_are_isolated_and_historical_graph_remains_immutable(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    first = _test_ukg()
    second = _test_ukg()
    try:
        assert first.version.version_id != second.version.version_id
        assert first.model_graph.process_model.elements[0].element_id == (
            second.model_graph.process_model.elements[0].element_id
        )
        repository.save(first)
        repository.save(second)
        assert repository.get(first.version.version_id) == first
        assert repository.get(second.version.version_id) == second
        assert _physical_counts(connection, first.version.version_id) == (18, 27)
        assert _physical_counts(connection, second.version.version_id) == (18, 27)
    finally:
        _cleanup(connection, first.version.version_id, second.version.version_id)


def test_missing_version_and_conflicting_content(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    assert repository.get("missing-ukg-version-4a") is None

    ukg = _test_ukg()
    try:
        repository.save(ukg)
        process = ukg.model_graph.process_model
        changed_process = replace(
            process,
            elements=(
                replace(process.elements[0], name="Conflicting name"),
                *process.elements[1:],
            ),
        )
        conflicting = replace(
            ukg,
            model_graph=replace(ukg.model_graph, process_model=changed_process),
        )
        with pytest.raises(UkgPersistenceError):
            repository.save(conflicting)
        assert repository.get(ukg.version.version_id) == ukg
    finally:
        _cleanup(connection, ukg.version.version_id)


def test_corruption_detection_after_step_or_mapping_deletion(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    ukg = _test_ukg()
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        step_id = ukg.scenario_graph.scenarios[0].steps[0].step_id
        with connection.connect().session() as session:
            session.run(
                """
                MATCH (s:ScenarioStep {version_id: $version_id, step_id: $step_id})
                DETACH DELETE s
                """,
                version_id=version_id,
                step_id=step_id,
            ).consume()
        with pytest.raises(UkgPersistenceError):
            repository.get(version_id)
    finally:
        _cleanup(connection, version_id)

    ukg = _test_ukg()
    version_id = ukg.version.version_id
    try:
        repository.save(ukg)
        with connection.connect().session() as session:
            session.run(
                """
                MATCH ()-[r:EXPRESSES {version_id: $version_id}]->()
                WITH r LIMIT 1
                DELETE r
                """,
                version_id=version_id,
            ).consume()
        with pytest.raises(UkgPersistenceError):
            repository.get(version_id)
    finally:
        _cleanup(connection, version_id)


def test_rollback_after_constraint_failure(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    ukg = _test_ukg()
    version_id = ukg.version.version_id
    first_element = ukg.model_graph.process_model.elements[0]
    element_key = version_local_key(
        version_id,
        "ModelElement",
        first_element.element_id,
    )
    try:
        with connection.connect().session() as session:
            session.run(
                """
                CREATE (n:ModelElement {
                    version_id: $version_id,
                    version_local_key: $element_key
                })
                """,
                version_id=version_id,
                element_key=element_key,
            ).consume()
        with pytest.raises(UkgPersistenceError):
            repository.save(ukg)
        assert repository.get(version_id) is None
    finally:
        with connection.connect().session() as session:
            session.run(
                "MATCH (n {version_id: $version_id}) DETACH DELETE n",
                version_id=version_id,
            ).consume()


def test_concurrent_persistence_creates_and_reuses_without_duplicates(
    connection: Neo4jConnection,
    repository: Neo4jUkgRepository,
) -> None:
    ukg = _test_ukg()
    version_id = ukg.version.version_id
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(repository.save, ukg) for _ in range(2)]
            outcomes = {future.result().outcome for future in futures}
        assert outcomes == {
            UkgPersistenceOutcome.CREATED,
            UkgPersistenceOutcome.REUSED,
        }
        assert _physical_counts(connection, version_id) == (18, 27)
        assert repository.get(version_id) == ukg
    finally:
        _cleanup(connection, version_id)
