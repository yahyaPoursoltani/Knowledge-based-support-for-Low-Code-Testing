"""Neo4j persistence and retrieval for immutable versioned UKGs."""

from __future__ import annotations

from typing import Any

from neo4j import Transaction
from neo4j.exceptions import ConstraintError, Neo4jError

from validation_service.application.ports.persistence import (
    UkgPersistenceError,
    UkgPersistenceOutcome,
    UkgPersistenceResult,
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
    TestCase,
    TestGraph,
    TestStep,
    UkgGraph,
    UkgVersion,
)
from validation_service.infrastructure.neo4j.connection import Neo4jConnection
from validation_service.infrastructure.neo4j.ukg_serialization import (
    compute_ukg_domain_digest,
    diagnostics_from_json,
    diagnostics_to_json,
    provenance_from_json,
    provenance_from_properties,
    provenance_to_json,
    provenance_to_properties,
    relationship_key,
    version_local_key,
)

_NODE_LABELS = frozenset(
    {
        "UkgVersion",
        "ProcessModel",
        "ModelElement",
        "Scenario",
        "ScenarioStep",
        "TestCase",
        "TestStep",
        "Assertion",
        "Artifact",
    }
)
_RELATIONSHIP_ENDPOINTS: dict[str, set[tuple[str, str]]] = {
    "HAS_MODEL": {("UkgVersion", "ProcessModel")},
    "HAS_SCENARIO": {("UkgVersion", "Scenario")},
    "HAS_TEST": {("UkgVersion", "TestCase")},
    "HAS_ARTIFACT": {("UkgVersion", "Artifact")},
    "HAS_ELEMENT": {("ProcessModel", "ModelElement")},
    "HAS_STEP": {
        ("Scenario", "ScenarioStep"),
        ("TestCase", "TestStep"),
    },
    "HAS_ASSERTION": {("TestCase", "Assertion")},
    "FLOWS_TO": {("ModelElement", "ModelElement")},
    "EXPRESSES": {("ScenarioStep", "ModelElement")},
    "EXERCISES": {("TestStep", "ModelElement")},
    "CHECKS": {("Assertion", "ModelElement")},
    "REPRESENTS_PROCESS": {("Artifact", "ProcessModel")},
    "REPRESENTS_SCENARIO": {("Artifact", "Scenario")},
    "REPRESENTS_TEST": {("Artifact", "TestCase")},
}
_MAPPING_RELATION_TYPES = {
    "EXPRESSES": MappingRelation.EXPRESSES,
    "EXERCISES": MappingRelation.EXERCISES,
    "CHECKS": MappingRelation.CHECKS,
}
_REPRESENTATION_RELATION_TYPES = frozenset(
    {"REPRESENTS_PROCESS", "REPRESENTS_SCENARIO", "REPRESENTS_TEST"}
)


def _require_text(value: object, *, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise UkgPersistenceError(f"stored UKG graph has invalid {label}")
    return value


def _require_int(value: object, *, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise UkgPersistenceError(f"stored UKG graph has invalid {label}")
    return value


def _optional_text(value: object, *, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise UkgPersistenceError(f"stored UKG graph has invalid {label}")
    return value


def _optional_string_list(value: object, *, label: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(item, str) for item in value
    ):
        raise UkgPersistenceError(f"stored UKG graph has invalid {label}")
    return tuple(value)


def _node_map_key(label: str, properties: dict[str, Any]) -> str:
    if label == "UkgVersion":
        return _require_text(properties.get("version_id"), label="UkgVersion.version_id")
    return _require_text(
        properties.get("version_local_key"),
        label=f"{label}.version_local_key",
    )


def _validate_domain_ukg(ukg: UkgGraph) -> None:
    if not isinstance(ukg, UkgGraph):
        raise UkgPersistenceError("ukg must be a UkgGraph")

    process = ukg.model_graph.process_model
    model_element_ids = {element.element_id for element in process.elements}
    if len(model_element_ids) != len(process.elements):
        raise UkgPersistenceError("duplicate model element identity in UKG")
    for flow in process.flows:
        if (
            flow.source_element_id not in model_element_ids
            or flow.target_element_id not in model_element_ids
        ):
            raise UkgPersistenceError(
                f"flow {flow.flow_id!r} references a missing model element"
            )
    if len({flow.flow_id for flow in process.flows}) != len(process.flows):
        raise UkgPersistenceError("duplicate model flow identity in UKG")

    scenario_keys: set[tuple[str, str]] = set()
    scenario_step_ids: set[str] = set()
    for scenario in ukg.scenario_graph.scenarios:
        key = (scenario.scenario_id, scenario.revision)
        if key in scenario_keys:
            raise UkgPersistenceError("duplicate scenario identity in UKG")
        scenario_keys.add(key)
        for step in scenario.steps:
            if step.step_id in scenario_step_ids:
                raise UkgPersistenceError("duplicate scenario step identity in UKG")
            scenario_step_ids.add(step.step_id)

    test_keys: set[tuple[str, str]] = set()
    test_step_ids: set[str] = set()
    assertion_ids: set[str] = set()
    for test_case in ukg.test_graph.test_cases:
        key = (test_case.test_id, test_case.revision)
        if key in test_keys:
            raise UkgPersistenceError("duplicate test case identity in UKG")
        test_keys.add(key)
        for step in test_case.steps:
            if step.step_id in test_step_ids:
                raise UkgPersistenceError("duplicate test step identity in UKG")
            test_step_ids.add(step.step_id)
        for assertion in test_case.assertions:
            if assertion.assertion_id in assertion_ids:
                raise UkgPersistenceError("duplicate assertion identity in UKG")
            assertion_ids.add(assertion.assertion_id)

    mapping_ids: set[str] = set()
    for mapping in ukg.integration_mappings:
        if mapping.mapping_id in mapping_ids:
            raise UkgPersistenceError("duplicate integration mapping identity in UKG")
        mapping_ids.add(mapping.mapping_id)
        if mapping.relation is MappingRelation.EXPRESSES:
            source_ids = scenario_step_ids
        elif mapping.relation is MappingRelation.EXERCISES:
            source_ids = test_step_ids
        elif mapping.relation is MappingRelation.CHECKS:
            source_ids = assertion_ids
        else:
            raise UkgPersistenceError("unsupported integration mapping relation")
        if mapping.source_element_id not in source_ids:
            raise UkgPersistenceError(
                f"mapping {mapping.mapping_id!r} references a missing source element"
            )
        if mapping.target_model_element_id not in model_element_ids:
            raise UkgPersistenceError(
                f"mapping {mapping.mapping_id!r} references a missing model element"
            )

    state_keys: set[tuple[ArtifactIdentity, str]] = set()
    for state in ukg.artifact_states:
        key = (state.identity, state.content_hash)
        if key in state_keys:
            raise UkgPersistenceError("duplicate artifact state identity in UKG")
        state_keys.add(key)


def _artifact_key(version_id: str, state: ArtifactState) -> str:
    identity = state.identity
    return version_local_key(
        version_id,
        "Artifact",
        identity.kind.value,
        identity.artifact_id,
        identity.revision,
        state.content_hash,
    )


def _artifact_key_for_provenance(
    version_id: str,
    ukg: UkgGraph,
    provenance: Provenance,
) -> str | None:
    for state in ukg.artifact_states:
        if state.identity == provenance.artifact and (
            state.content_hash == provenance.content_hash
        ):
            return _artifact_key(version_id, state)
    return None


def _model_element_key(version_id: str, element_id: str) -> str:
    return version_local_key(version_id, "ModelElement", element_id)


def _scenario_step_key(version_id: str, step_id: str) -> str:
    return version_local_key(version_id, "ScenarioStep", step_id)


def _test_step_key(version_id: str, step_id: str) -> str:
    return version_local_key(version_id, "TestStep", step_id)


def _test_case_key(version_id: str, test_id: str, revision: str) -> str:
    return version_local_key(version_id, "TestCase", test_id, revision)


def _assertion_key(version_id: str, assertion_id: str) -> str:
    return version_local_key(version_id, "Assertion", assertion_id)


def _process_model_key(version_id: str, process_model_id: str) -> str:
    return version_local_key(version_id, "ProcessModel", process_model_id)


def _scenario_key(version_id: str, scenario_id: str, revision: str) -> str:
    return version_local_key(version_id, "Scenario", scenario_id, revision)


def _process_model_properties(version_id: str, model: ProcessModel) -> dict[str, object]:
    properties: dict[str, object] = {
        "version_local_key": _process_model_key(version_id, model.process_model_id),
        "version_id": version_id,
        "process_model_id": model.process_model_id,
        "name": model.name,
        "external_process_id": model.external_process_id,
        "external_process_revision": model.external_process_revision,
        "bpmn_artifact_id": model.bpmn_artifact_id,
        "bpmn_artifact_revision": model.bpmn_artifact_revision,
        **provenance_to_properties(model.provenance),
    }
    if model.bpmn_internal_process_id is not None:
        properties["bpmn_internal_process_id"] = model.bpmn_internal_process_id
    return properties


def _model_element_properties(
    version_id: str,
    element: ModelElement,
    position: int,
) -> dict[str, object]:
    properties: dict[str, object] = {
        "version_local_key": _model_element_key(version_id, element.element_id),
        "version_id": version_id,
        "element_id": element.element_id,
        "element_type": element.element_type,
        "name": element.name,
        "position": position,
        **provenance_to_properties(element.provenance),
    }
    if element.source_local_id is not None:
        properties["source_local_id"] = element.source_local_id
    return properties


def _model_flow_properties(
    version_id: str,
    flow: ModelFlow,
    position: int,
) -> dict[str, object]:
    properties: dict[str, object] = {
        "version_id": version_id,
        "flow_key": relationship_key(
            version_id,
            "FLOWS_TO",
            flow.source_element_id,
            flow.target_element_id,
            flow.flow_id,
        ),
        "flow_id": flow.flow_id,
        "source_element_id": flow.source_element_id,
        "target_element_id": flow.target_element_id,
        "position": position,
        **provenance_to_properties(flow.provenance),
    }
    if flow.condition is not None:
        properties["condition"] = flow.condition
    if flow.source_local_id is not None:
        properties["source_local_id"] = flow.source_local_id
    return properties


def _scenario_properties(
    version_id: str,
    scenario: Scenario,
    position: int,
) -> dict[str, object]:
    return {
        "version_local_key": _scenario_key(
            version_id, scenario.scenario_id, scenario.revision
        ),
        "version_id": version_id,
        "scenario_id": scenario.scenario_id,
        "revision": scenario.revision,
        "name": scenario.name,
        "position": position,
        **provenance_to_properties(scenario.provenance),
    }


def _scenario_step_properties(
    version_id: str,
    step: ScenarioStep,
) -> dict[str, object]:
    return {
        "version_local_key": _scenario_step_key(version_id, step.step_id),
        "version_id": version_id,
        "step_id": step.step_id,
        "position": step.position,
        "clause": step.clause.value,
        "text": step.text,
        **provenance_to_properties(step.provenance),
    }


def _test_case_properties(
    version_id: str,
    test_case: TestCase,
    position: int,
) -> dict[str, object]:
    return {
        "version_local_key": _test_case_key(
            version_id, test_case.test_id, test_case.revision
        ),
        "version_id": version_id,
        "test_id": test_case.test_id,
        "revision": test_case.revision,
        "name": test_case.name,
        "position": position,
        "inputs": list(test_case.inputs),
        "preconditions": list(test_case.preconditions),
        **provenance_to_properties(test_case.provenance),
    }


def _test_step_properties(
    version_id: str,
    step: TestStep,
) -> dict[str, object]:
    properties: dict[str, object] = {
        "version_local_key": _test_step_key(version_id, step.step_id),
        "version_id": version_id,
        "step_id": step.step_id,
        "position": step.position,
        "action": step.action,
        **provenance_to_properties(step.provenance),
    }
    if step.source_local_id is not None:
        properties["source_local_id"] = step.source_local_id
    return properties


def _assertion_properties(
    version_id: str,
    assertion: Assertion,
    position: int,
) -> dict[str, object]:
    properties: dict[str, object] = {
        "version_local_key": _assertion_key(version_id, assertion.assertion_id),
        "version_id": version_id,
        "assertion_id": assertion.assertion_id,
        "expression": assertion.expression,
        "position": position,
        **provenance_to_properties(assertion.provenance),
    }
    if assertion.source_local_id is not None:
        properties["source_local_id"] = assertion.source_local_id
    return properties


def _artifact_properties(
    version_id: str,
    state: ArtifactState,
    position: int,
) -> dict[str, object]:
    identity = state.identity
    properties: dict[str, object] = {
        "version_local_key": _artifact_key(version_id, state),
        "version_id": version_id,
        "kind": identity.kind.value,
        "artifact_id": identity.artifact_id,
        "revision": identity.revision,
        "content_hash": state.content_hash,
        "status": state.status.value,
        "position": position,
        "diagnostics_json": diagnostics_to_json(state.diagnostics),
    }
    if state.external_process_id is not None:
        properties["external_process_id"] = state.external_process_id
    if state.bpmn_internal_process_id is not None:
        properties["bpmn_internal_process_id"] = state.bpmn_internal_process_id
    if state.diagnostics:
        properties["diagnostic_codes"] = [diagnostic.code for diagnostic in state.diagnostics]
    return properties


class Neo4jUkgRepository:
    """Persist and reconstruct immutable version-local UKGs in Neo4j."""

    def __init__(self, connection: Neo4jConnection) -> None:
        self._connection = connection

    def save(self, ukg: UkgGraph) -> UkgPersistenceResult:
        _validate_domain_ukg(ukg)
        try:
            with self._connection.connect().session() as session:
                return session.execute_write(self._save_transaction, ukg)
        except ConstraintError as exc:
            return self._recover_after_constraint(ukg, exc)
        except UkgPersistenceError:
            raise
        except Neo4jError as exc:
            raise UkgPersistenceError(f"Neo4j UKG persistence failed: {exc}") from exc

    def get(self, version_id: str) -> UkgGraph | None:
        try:
            with self._connection.connect().session() as session:
                return session.execute_read(self._read_ukg_tx, version_id)
        except UkgPersistenceError:
            raise
        except Neo4jError as exc:
            raise UkgPersistenceError(f"Neo4j UKG retrieval failed: {exc}") from exc

    def _recover_after_constraint(
        self,
        ukg: UkgGraph,
        original_error: ConstraintError,
    ) -> UkgPersistenceResult:
        try:
            with self._connection.connect().session() as session:
                existing = session.execute_read(
                    self._read_ukg_tx,
                    ukg.version.version_id,
                )
                version_by_state = session.execute_read(
                    self._version_id_for_state_key_tx,
                    ukg.version.state_key,
                )
        except UkgPersistenceError:
            raise
        except Neo4jError as exc:
            raise UkgPersistenceError(
                f"Neo4j UKG conflict recovery failed: {exc}"
            ) from original_error

        if existing is not None and existing == ukg:
            return UkgPersistenceResult(
                ukg_version=ukg.version,
                outcome=UkgPersistenceOutcome.REUSED,
            )
        if version_by_state is not None and version_by_state != ukg.version.version_id:
            raise UkgPersistenceError(
                "stored UKG state key is already associated with a different version id"
            ) from original_error
        raise UkgPersistenceError(
            "Neo4j UKG persistence conflict: existing stored graph does not match "
            "the supplied UKG"
        ) from original_error

    @staticmethod
    def _version_id_for_state_key_tx(
        tx: Transaction,
        state_key: str,
    ) -> str | None:
        record = tx.run(
            """
            MATCH (v:UkgVersion {state_key: $state_key})
            RETURN v.version_id AS version_id
            """,
            state_key=state_key,
        ).single()
        if record is None:
            return None
        return _require_text(record["version_id"], label="UkgVersion.version_id")

    @staticmethod
    def _create_node(
        tx: Transaction,
        label: str,
        properties: dict[str, object],
    ) -> None:
        if label not in _NODE_LABELS:
            raise UkgPersistenceError(f"unsupported physical node label {label!r}")
        tx.run(
            f"CREATE (n:{label}) SET n = $properties",
            properties=properties,
        ).consume()

    @staticmethod
    def _create_relationship(
        tx: Transaction,
        relationship_type: str,
        source_label: str,
        source_key: str | None,
        target_label: str,
        target_key: str,
        version_id: str,
        properties: dict[str, object],
    ) -> None:
        allowed = _RELATIONSHIP_ENDPOINTS.get(relationship_type, set())
        if (source_label, target_label) not in allowed:
            raise UkgPersistenceError(
                f"unsupported physical relationship endpoints for {relationship_type}"
            )
        if source_label == "UkgVersion":
            query = f"""
                MATCH (a:UkgVersion {{version_id: $version_id}})
                MATCH (b:{target_label} {{
                    version_id: $version_id,
                    version_local_key: $target_key
                }})
                CREATE (a)-[r:{relationship_type}]->(b)
                SET r = $properties
                RETURN count(r) AS created
            """
            params = {
                "version_id": version_id,
                "target_key": target_key,
                "properties": properties,
            }
        else:
            query = f"""
                MATCH (a:{source_label} {{
                    version_id: $version_id,
                    version_local_key: $source_key
                }})
                MATCH (b:{target_label} {{
                    version_id: $version_id,
                    version_local_key: $target_key
                }})
                CREATE (a)-[r:{relationship_type}]->(b)
                SET r = $properties
                RETURN count(r) AS created
            """
            params = {
                "version_id": version_id,
                "source_key": source_key,
                "target_key": target_key,
                "properties": properties,
            }
        record = tx.run(query, **params).single()
        if record is None or int(record["created"]) != 1:
            raise UkgPersistenceError(
                f"failed to create {relationship_type} relationship between "
                f"version-local endpoints"
            )

    def _save_transaction(
        self,
        tx: Transaction,
        ukg: UkgGraph,
    ) -> UkgPersistenceResult:
        version = ukg.version
        existing = self._read_ukg_tx(tx, version.version_id)
        if existing is not None:
            if existing == ukg:
                return UkgPersistenceResult(
                    ukg_version=version,
                    outcome=UkgPersistenceOutcome.REUSED,
                )
            raise UkgPersistenceError(
                "an existing UKG version with the same version id has different content"
            )

        state_record = tx.run(
            """
            MATCH (v:UkgVersion {state_key: $state_key})
            RETURN v.version_id AS version_id
            """,
            state_key=version.state_key,
        ).single()
        if state_record is not None and state_record["version_id"] != version.version_id:
            raise UkgPersistenceError(
                "UKG state key is already associated with a different version id"
            )

        digest = compute_ukg_domain_digest(ukg)
        self._create_node(
            tx,
            "UkgVersion",
            {
                "version_id": version.version_id,
                "state_key": version.state_key,
                "construction_version": version.construction_version,
                "schema_version": version.schema_version,
                "domain_digest": digest,
            },
        )

        process = ukg.model_graph.process_model
        process_key = _process_model_key(version.version_id, process.process_model_id)
        self._create_node(
            tx,
            "ProcessModel",
            _process_model_properties(version.version_id, process),
        )
        self._create_relationship(
            tx,
            "HAS_MODEL",
            "UkgVersion",
            None,
            "ProcessModel",
            process_key,
            version.version_id,
            {"version_id": version.version_id},
        )

        element_keys: list[tuple[str, str]] = []
        for index, element in enumerate(process.elements):
            key = _model_element_key(version.version_id, element.element_id)
            properties = _model_element_properties(version.version_id, element, index)
            self._create_node(tx, "ModelElement", properties)
            element_keys.append((element.element_id, key))
            self._create_relationship(
                tx,
                "HAS_ELEMENT",
                "ProcessModel",
                process_key,
                "ModelElement",
                key,
                version.version_id,
                {"version_id": version.version_id},
            )
        element_key_by_id = dict(element_keys)
        for index, flow in enumerate(process.flows):
            self._create_relationship(
                tx,
                "FLOWS_TO",
                "ModelElement",
                element_key_by_id[flow.source_element_id],
                "ModelElement",
                element_key_by_id[flow.target_element_id],
                version.version_id,
                _model_flow_properties(version.version_id, flow, index),
            )

        scenario_step_key_by_id: dict[str, str] = {}
        for scenario_index, scenario in enumerate(ukg.scenario_graph.scenarios):
            scenario_key = _scenario_key(
                version.version_id, scenario.scenario_id, scenario.revision
            )
            self._create_node(
                tx,
                "Scenario",
                _scenario_properties(version.version_id, scenario, scenario_index),
            )
            self._create_relationship(
                tx,
                "HAS_SCENARIO",
                "UkgVersion",
                None,
                "Scenario",
                scenario_key,
                version.version_id,
                {"version_id": version.version_id},
            )
            for step in scenario.steps:
                step_key = _scenario_step_key(version.version_id, step.step_id)
                scenario_step_key_by_id[step.step_id] = step_key
                self._create_node(
                    tx,
                    "ScenarioStep",
                    _scenario_step_properties(version.version_id, step),
                )
                self._create_relationship(
                    tx,
                    "HAS_STEP",
                    "Scenario",
                    scenario_key,
                    "ScenarioStep",
                    step_key,
                    version.version_id,
                    {"version_id": version.version_id},
                )

        test_step_key_by_id: dict[str, str] = {}
        assertion_key_by_id: dict[str, str] = {}
        for test_index, test_case in enumerate(ukg.test_graph.test_cases):
            test_case_key = _test_case_key(
                version.version_id, test_case.test_id, test_case.revision
            )
            self._create_node(
                tx,
                "TestCase",
                _test_case_properties(version.version_id, test_case, test_index),
            )
            self._create_relationship(
                tx,
                "HAS_TEST",
                "UkgVersion",
                None,
                "TestCase",
                test_case_key,
                version.version_id,
                {"version_id": version.version_id},
            )
            for step in test_case.steps:
                step_key = _test_step_key(version.version_id, step.step_id)
                test_step_key_by_id[step.step_id] = step_key
                self._create_node(
                    tx,
                    "TestStep",
                    _test_step_properties(version.version_id, step),
                )
                self._create_relationship(
                    tx,
                    "HAS_STEP",
                    "TestCase",
                    test_case_key,
                    "TestStep",
                    step_key,
                    version.version_id,
                    {"version_id": version.version_id},
                )
            for index, assertion in enumerate(test_case.assertions):
                assertion_key = _assertion_key(
                    version.version_id, assertion.assertion_id
                )
                assertion_key_by_id[assertion.assertion_id] = assertion_key
                self._create_node(
                    tx,
                    "Assertion",
                    _assertion_properties(version.version_id, assertion, index),
                )
                self._create_relationship(
                    tx,
                    "HAS_ASSERTION",
                    "TestCase",
                    test_case_key,
                    "Assertion",
                    assertion_key,
                    version.version_id,
                    {"version_id": version.version_id},
                )

        artifact_key_by_state: dict[tuple[ArtifactIdentity, str], str] = {}
        for index, state in enumerate(ukg.artifact_states):
            key = _artifact_key(version.version_id, state)
            artifact_key_by_state[(state.identity, state.content_hash)] = key
            self._create_node(
                tx,
                "Artifact",
                _artifact_properties(version.version_id, state, index),
            )
            self._create_relationship(
                tx,
                "HAS_ARTIFACT",
                "UkgVersion",
                None,
                "Artifact",
                key,
                version.version_id,
                {"version_id": version.version_id},
            )

        for relation_name, relation in _MAPPING_RELATION_TYPES.items():
            for index, mapping in enumerate(ukg.integration_mappings):
                if mapping.relation is not relation:
                    continue
                if relation is MappingRelation.EXPRESSES:
                    source_label = "ScenarioStep"
                    source_key = scenario_step_key_by_id[mapping.source_element_id]
                elif relation is MappingRelation.EXERCISES:
                    source_label = "TestStep"
                    source_key = test_step_key_by_id[mapping.source_element_id]
                else:
                    source_label = "Assertion"
                    source_key = assertion_key_by_id[mapping.source_element_id]
                target_key = element_key_by_id[mapping.target_model_element_id]
                self._create_relationship(
                    tx,
                    relation_name,
                    source_label,
                    source_key,
                    "ModelElement",
                    target_key,
                    version.version_id,
                    {
                        "version_id": version.version_id,
                        "mapping_key": relationship_key(
                            version.version_id,
                            relation_name,
                            mapping.source_element_id,
                            mapping.target_model_element_id,
                            mapping.mapping_id,
                        ),
                        "mapping_id": mapping.mapping_id,
                        "basis": mapping.basis,
                        "inferred": mapping.inferred,
                        "position": index,
                        "provenance_json": provenance_to_json(mapping.provenance),
                    },
                )

        self._create_representation_relationships(
            tx,
            ukg,
            artifact_key_by_state,
            process_key,
        )

        persisted = self._read_ukg_tx(tx, version.version_id)
        if persisted is None or persisted != ukg:
            raise UkgPersistenceError(
                "post-write verification failed: persisted UKG does not match input"
            )
        return UkgPersistenceResult(
            ukg_version=version,
            outcome=UkgPersistenceOutcome.CREATED,
        )

    def _create_representation_relationships(
        self,
        tx: Transaction,
        ukg: UkgGraph,
        artifact_key_by_state: dict[tuple[ArtifactIdentity, str], str],
        process_key: str,
    ) -> None:
        process = ukg.model_graph.process_model
        bpmn_state_key = (process.provenance.artifact, process.provenance.content_hash)
        bpmn_artifact_key = artifact_key_by_state.get(bpmn_state_key)
        if bpmn_artifact_key is not None:
            self._create_relationship(
                tx,
                "REPRESENTS_PROCESS",
                "Artifact",
                bpmn_artifact_key,
                "ProcessModel",
                process_key,
                ukg.version.version_id,
                {"version_id": ukg.version.version_id},
            )
        for scenario in ukg.scenario_graph.scenarios:
            key = (scenario.provenance.artifact, scenario.provenance.content_hash)
            artifact_key = artifact_key_by_state.get(key)
            if artifact_key is not None:
                self._create_relationship(
                    tx,
                    "REPRESENTS_SCENARIO",
                    "Artifact",
                    artifact_key,
                    "Scenario",
                    _scenario_key(
                        ukg.version.version_id,
                        scenario.scenario_id,
                        scenario.revision,
                    ),
                    ukg.version.version_id,
                    {"version_id": ukg.version.version_id},
                )
        for test_case in ukg.test_graph.test_cases:
            key = (test_case.provenance.artifact, test_case.provenance.content_hash)
            artifact_key = artifact_key_by_state.get(key)
            if artifact_key is not None:
                self._create_relationship(
                    tx,
                    "REPRESENTS_TEST",
                    "Artifact",
                    artifact_key,
                    "TestCase",
                    _test_case_key(
                        ukg.version.version_id,
                        test_case.test_id,
                        test_case.revision,
                    ),
                    ukg.version.version_id,
                    {"version_id": ukg.version.version_id},
                )

    def _read_ukg_tx(self, tx: Transaction, version_id: str) -> UkgGraph | None:
        root = tx.run(
            """
            MATCH (v:UkgVersion {version_id: $version_id})
            RETURN v.version_id AS version_id,
                   v.state_key AS state_key,
                   v.construction_version AS construction_version,
                   v.schema_version AS schema_version,
                   v.domain_digest AS domain_digest
            """,
            version_id=version_id,
        ).single()
        if root is None:
            return None

        nodes: dict[str, dict[str, dict[str, Any]]] = {}
        for row in tx.run(
            """
            MATCH (n {version_id: $version_id})
            RETURN labels(n) AS labels, properties(n) AS properties
            """,
            version_id=version_id,
        ):
            labels = list(row["labels"])
            properties = dict(row["properties"])
            if len(labels) != 1 or labels[0] not in _NODE_LABELS:
                raise UkgPersistenceError("stored UKG graph has an unexpected node label")
            label = labels[0]
            key = _node_map_key(label, properties)
            bucket = nodes.setdefault(label, {})
            if key in bucket:
                raise UkgPersistenceError("stored UKG graph has duplicate physical node keys")
            if properties.get("version_id") != version_id:
                raise UkgPersistenceError("stored UKG graph has cross-version node ownership")
            bucket[key] = properties

        if version_id not in nodes.get("UkgVersion", {}):
            raise UkgPersistenceError("stored UKG graph is missing its version root node")

        relationships: list[dict[str, object]] = []
        for row in tx.run(
            """
            MATCH (a)-[r]->(b)
            WHERE a.version_id = $version_id
               OR b.version_id = $version_id
               OR r.version_id = $version_id
            RETURN type(r) AS rel_type, properties(r) AS properties,
                   labels(a) AS a_labels, properties(a) AS a_properties,
                   labels(b) AS b_labels, properties(b) AS b_properties
            """,
            version_id=version_id,
        ):
            rel_type = _require_text(row["rel_type"], label="relationship type")
            if rel_type not in _RELATIONSHIP_ENDPOINTS:
                raise UkgPersistenceError(
                    f"stored UKG graph has unexpected relationship type {rel_type!r}"
                )
            a_labels = list(row["a_labels"])
            b_labels = list(row["b_labels"])
            if len(a_labels) != 1 or len(b_labels) != 1:
                raise UkgPersistenceError("stored UKG graph has invalid endpoint labels")
            a_label, b_label = a_labels[0], b_labels[0]
            if (a_label, b_label) not in _RELATIONSHIP_ENDPOINTS[rel_type]:
                raise UkgPersistenceError(
                    f"stored UKG graph has invalid endpoints for {rel_type}"
                )
            a_props = dict(row["a_properties"])
            b_props = dict(row["b_properties"])
            rel_props = dict(row["properties"])
            if (
                a_props.get("version_id") != version_id
                or b_props.get("version_id") != version_id
                or rel_props.get("version_id") != version_id
            ):
                raise UkgPersistenceError(
                    "stored UKG graph contains a cross-version relationship"
                )
            a_key = _node_map_key(a_label, a_props)
            b_key = _node_map_key(b_label, b_props)
            if a_key not in nodes.get(a_label, {}) or b_key not in nodes.get(b_label, {}):
                raise UkgPersistenceError(
                    "stored UKG graph relationship references a missing node"
                )
            relationships.append(
                {
                    "type": rel_type,
                    "properties": rel_props,
                    "source_label": a_label,
                    "source_key": a_key,
                    "source_properties": a_props,
                    "target_label": b_label,
                    "target_key": b_key,
                    "target_properties": b_props,
                }
            )

        try:
            ukg = self._reconstruct_ukg(
                version_id=version_id,
                root=root,
                nodes=nodes,
                relationships=relationships,
            )
            _validate_domain_ukg(ukg)
            expected_digest = _require_text(
                root["domain_digest"], label="UkgVersion.domain_digest"
            )
            actual_digest = compute_ukg_domain_digest(ukg)
            if expected_digest != actual_digest:
                raise UkgPersistenceError(
                    "stored UKG graph failed domain integrity digest verification"
                )
            return ukg
        except UkgPersistenceError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise UkgPersistenceError(
                f"stored UKG graph is malformed or incomplete: {exc}"
            ) from exc

    def _reconstruct_ukg(
        self,
        *,
        version_id: str,
        root: Any,
        nodes: dict[str, dict[str, dict[str, Any]]],
        relationships: list[dict[str, object]],
    ) -> UkgGraph:
        version = UkgVersion(
            version_id=_require_text(root["version_id"], label="version_id"),
            state_key=_require_text(root["state_key"], label="state_key"),
            construction_version=_require_text(
                root["construction_version"], label="construction_version"
            ),
            schema_version=_require_text(root["schema_version"], label="schema_version"),
        )

        by_type: dict[str, list[dict[str, object]]] = {}
        for relationship in relationships:
            by_type.setdefault(str(relationship["type"]), []).append(relationship)

        process_model_nodes = nodes.get("ProcessModel", {})
        if len(process_model_nodes) != 1:
            raise UkgPersistenceError(
                "stored UKG graph must contain exactly one ProcessModel"
            )
        process_key, process_props = next(iter(process_model_nodes.items()))

        def ownership_targets(
            rel_type: str,
            source_label: str,
            target_label: str,
            *,
            source_key: str | None = None,
        ) -> set[str]:
            result: set[str] = set()
            for relationship in by_type.get(rel_type, []):
                if (
                    relationship["source_label"] != source_label
                    or relationship["target_label"] != target_label
                ):
                    continue
                if source_key is not None and relationship["source_key"] != source_key:
                    raise UkgPersistenceError(
                        f"stored UKG graph has invalid owner for {rel_type}"
                    )
                key = str(relationship["target_key"])
                if key in result:
                    raise UkgPersistenceError(
                        f"stored UKG graph has duplicate ownership for {target_label}"
                    )
                result.add(key)
            return result

        if ownership_targets("HAS_MODEL", "UkgVersion", "ProcessModel") != {
            process_key
        }:
            raise UkgPersistenceError("stored UKG graph has invalid HAS_MODEL ownership")
        if ownership_targets("HAS_SCENARIO", "UkgVersion", "Scenario") != set(
            nodes.get("Scenario", {})
        ):
            raise UkgPersistenceError("stored UKG graph has invalid HAS_SCENARIO ownership")
        if ownership_targets("HAS_TEST", "UkgVersion", "TestCase") != set(
            nodes.get("TestCase", {})
        ):
            raise UkgPersistenceError("stored UKG graph has invalid HAS_TEST ownership")
        if ownership_targets("HAS_ARTIFACT", "UkgVersion", "Artifact") != set(
            nodes.get("Artifact", {})
        ):
            raise UkgPersistenceError("stored UKG graph has invalid HAS_ARTIFACT ownership")
        if ownership_targets(
            "HAS_ELEMENT",
            "ProcessModel",
            "ModelElement",
            source_key=process_key,
        ) != set(nodes.get("ModelElement", {})):
            raise UkgPersistenceError("stored UKG graph has invalid HAS_ELEMENT ownership")

        scenario_recomputed = ownership_targets(
            "HAS_STEP", "Scenario", "ScenarioStep"
        )
        if scenario_recomputed != set(nodes.get("ScenarioStep", {})):
            raise UkgPersistenceError("stored UKG graph has invalid Scenario step ownership")
        test_steps_recomputed = ownership_targets("HAS_STEP", "TestCase", "TestStep")
        if test_steps_recomputed != set(nodes.get("TestStep", {})):
            raise UkgPersistenceError("stored UKG graph has invalid TestStep ownership")
        assertions_recomputed = ownership_targets("HAS_ASSERTION", "TestCase", "Assertion")
        if assertions_recomputed != set(nodes.get("Assertion", {})):
            raise UkgPersistenceError("stored UKG graph has invalid Assertion ownership")

        def ordered_nodes(
            label: str,
            *,
            unique_positions: bool = True,
        ) -> list[dict[str, Any]]:
            items = list(nodes.get(label, {}).values())
            decorated = [
                (
                    _require_int(item.get("position"), label=f"{label}.position"),
                    str(item.get("version_local_key", "")),
                    item,
                )
                for item in items
            ]
            positions = [position for position, _, _ in decorated]
            if unique_positions and len(set(positions)) != len(positions):
                raise UkgPersistenceError(f"stored UKG graph has duplicate {label} positions")
            return [
                item
                for _, _, item in sorted(
                    decorated,
                    key=lambda triple: (triple[0], triple[1]),
                )
            ]

        process = ProcessModel(
            process_model_id=_require_text(
                process_props.get("process_model_id"),
                label="ProcessModel.process_model_id",
            ),
            name=_require_text(process_props.get("name"), label="ProcessModel.name"),
            external_process_id=_require_text(
                process_props.get("external_process_id"),
                label="ProcessModel.external_process_id",
            ),
            external_process_revision=_require_text(
                process_props.get("external_process_revision"),
                label="ProcessModel.external_process_revision",
            ),
            bpmn_artifact_id=_require_text(
                process_props.get("bpmn_artifact_id"),
                label="ProcessModel.bpmn_artifact_id",
            ),
            bpmn_artifact_revision=_require_text(
                process_props.get("bpmn_artifact_revision"),
                label="ProcessModel.bpmn_artifact_revision",
            ),
            bpmn_internal_process_id=_optional_text(
                process_props.get("bpmn_internal_process_id"),
                label="ProcessModel.bpmn_internal_process_id",
            ),
            elements=tuple(
                ModelElement(
                    element_id=_require_text(
                        item.get("element_id"), label="ModelElement.element_id"
                    ),
                    element_type=_require_text(
                        item.get("element_type"), label="ModelElement.element_type"
                    ),
                    name=_require_text(item.get("name"), label="ModelElement.name"),
                    provenance=provenance_from_properties(item),
                    source_local_id=_optional_text(
                        item.get("source_local_id"),
                        label="ModelElement.source_local_id",
                    ),
                )
                for item in ordered_nodes("ModelElement")
            ),
            flows=(),
            provenance=provenance_from_properties(process_props),
        )

        flows: list[ModelFlow] = []
        for relationship in sorted(
            by_type.get("FLOWS_TO", []),
            key=lambda item: _require_int(
                item["properties"].get("position"), label="FLOWS_TO.position"
            ),
        ):
            props = relationship["properties"]
            if not isinstance(props, dict):
                raise UkgPersistenceError("stored UKG graph has invalid FLOWS_TO properties")
            source_props = relationship["source_properties"]
            target_props = relationship["target_properties"]
            source_element_id = _require_text(
                source_props.get("element_id"), label="source ModelElement.element_id"
            )
            target_element_id = _require_text(
                target_props.get("element_id"), label="target ModelElement.element_id"
            )
            flow_id = _require_text(props.get("flow_id"), label="FLOWS_TO.flow_id")
            if props.get("source_element_id") != source_element_id or (
                props.get("target_element_id") != target_element_id
            ):
                raise UkgPersistenceError("stored UKG graph has inconsistent FLOWS_TO endpoints")
            if props.get("flow_key") != relationship_key(
                version_id,
                "FLOWS_TO",
                source_element_id,
                target_element_id,
                flow_id,
            ):
                raise UkgPersistenceError("stored UKG graph has invalid FLOWS_TO physical key")
            flows.append(
                ModelFlow(
                    flow_id=flow_id,
                    source_element_id=source_element_id,
                    target_element_id=target_element_id,
                    condition=_optional_text(
                        props.get("condition"), label="FLOWS_TO.condition"
                    ),
                    provenance=provenance_from_properties(props),
                    source_local_id=_optional_text(
                        props.get("source_local_id"),
                        label="FLOWS_TO.source_local_id",
                    ),
                )
            )
        process = ProcessModel(
            process_model_id=process.process_model_id,
            name=process.name,
            external_process_id=process.external_process_id,
            external_process_revision=process.external_process_revision,
            bpmn_artifact_id=process.bpmn_artifact_id,
            bpmn_artifact_revision=process.bpmn_artifact_revision,
            bpmn_internal_process_id=process.bpmn_internal_process_id,
            elements=process.elements,
            flows=tuple(flows),
            provenance=process.provenance,
        )

        step_parents: dict[str, str] = {}
        for relationship in by_type.get("HAS_STEP", []):
            if relationship["source_label"] == "Scenario":
                step_parents[str(relationship["target_key"])] = str(
                    relationship["source_key"]
                )
        scenario_values = []
        for item in ordered_nodes("Scenario"):
            scenario_key = _require_text(
                item.get("version_local_key"), label="Scenario.version_local_key"
            )
            steps = []
            for step_item in ordered_nodes("ScenarioStep", unique_positions=False):
                step_key = _require_text(
                    step_item.get("version_local_key"),
                    label="ScenarioStep.version_local_key",
                )
                if step_parents.get(step_key) != scenario_key:
                    continue
                steps.append(
                    ScenarioStep(
                        step_id=_require_text(
                            step_item.get("step_id"), label="ScenarioStep.step_id"
                        ),
                        position=_require_int(
                            step_item.get("position"), label="ScenarioStep.position"
                        ),
                        clause=ScenarioClause(
                            _require_text(
                                step_item.get("clause"), label="ScenarioStep.clause"
                            )
                        ),
                        text=_require_text(
                            step_item.get("text"), label="ScenarioStep.text"
                        ),
                        provenance=provenance_from_properties(step_item),
                    )
                )
            scenario_values.append(
                Scenario(
                    scenario_id=_require_text(
                        item.get("scenario_id"), label="Scenario.scenario_id"
                    ),
                    revision=_require_text(
                        item.get("revision"), label="Scenario.revision"
                    ),
                    name=_require_text(item.get("name"), label="Scenario.name"),
                    steps=tuple(steps),
                    provenance=provenance_from_properties(item),
                )
            )

        test_step_parents: dict[str, str] = {}
        assertion_parents: dict[str, str] = {}
        for relationship in by_type.get("HAS_STEP", []):
            if relationship["source_label"] == "TestCase":
                test_step_parents[str(relationship["target_key"])] = str(
                    relationship["source_key"]
                )
        for relationship in by_type.get("HAS_ASSERTION", []):
            assertion_parents[str(relationship["target_key"])] = str(
                relationship["source_key"]
            )
        test_values = []
        for item in ordered_nodes("TestCase"):
            test_key = _require_text(
                item.get("version_local_key"), label="TestCase.version_local_key"
            )
            steps = tuple(
                TestStep(
                    step_id=_require_text(
                        step_item.get("step_id"), label="TestStep.step_id"
                    ),
                    position=_require_int(
                        step_item.get("position"), label="TestStep.position"
                    ),
                    action=_require_text(
                        step_item.get("action"), label="TestStep.action"
                    ),
                    provenance=provenance_from_properties(step_item),
                    source_local_id=_optional_text(
                        step_item.get("source_local_id"),
                        label="TestStep.source_local_id",
                    ),
                )
                for step_item in ordered_nodes("TestStep", unique_positions=False)
                if test_step_parents.get(str(step_item.get("version_local_key")))
                == test_key
            )
            assertions = tuple(
                Assertion(
                    assertion_id=_require_text(
                        assertion_item.get("assertion_id"),
                        label="Assertion.assertion_id",
                    ),
                    expression=_require_text(
                        assertion_item.get("expression"),
                        label="Assertion.expression",
                    ),
                    provenance=provenance_from_properties(assertion_item),
                    source_local_id=_optional_text(
                        assertion_item.get("source_local_id"),
                        label="Assertion.source_local_id",
                    ),
                )
                for assertion_item in ordered_nodes("Assertion", unique_positions=False)
                if assertion_parents.get(
                    str(assertion_item.get("version_local_key"))
                )
                == test_key
            )
            test_values.append(
                TestCase(
                    test_id=_require_text(
                        item.get("test_id"), label="TestCase.test_id"
                    ),
                    revision=_require_text(
                        item.get("revision"), label="TestCase.revision"
                    ),
                    name=_require_text(item.get("name"), label="TestCase.name"),
                    steps=steps,
                    assertions=assertions,
                    provenance=provenance_from_properties(item),
                    inputs=_optional_string_list(
                        item.get("inputs"), label="TestCase.inputs"
                    ),
                    preconditions=_optional_string_list(
                        item.get("preconditions"), label="TestCase.preconditions"
                    ),
                )
            )

        artifact_states = []
        for item in ordered_nodes("Artifact"):
            identity = ArtifactIdentity(
                ArtifactKind(_require_text(item.get("kind"), label="Artifact.kind")),
                _require_text(item.get("artifact_id"), label="Artifact.artifact_id"),
                _require_text(item.get("revision"), label="Artifact.revision"),
            )
            artifact_states.append(
                ArtifactState(
                    identity=identity,
                    content_hash=_require_text(
                        item.get("content_hash"), label="Artifact.content_hash"
                    ),
                    status=ArtifactProcessingStatus(
                        _require_text(item.get("status"), label="Artifact.status")
                    ),
                    diagnostics=diagnostics_from_json(
                        _require_text(
                            item.get("diagnostics_json"),
                            label="Artifact.diagnostics_json",
                        )
                    ),
                    external_process_id=_optional_text(
                        item.get("external_process_id"),
                        label="Artifact.external_process_id",
                    ),
                    bpmn_internal_process_id=_optional_text(
                        item.get("bpmn_internal_process_id"),
                        label="Artifact.bpmn_internal_process_id",
                    ),
                )
            )

        mappings: list[IntegrationMapping] = []
        for rel_name, relation in _MAPPING_RELATION_TYPES.items():
            for relationship in by_type.get(rel_name, []):
                props = relationship["properties"]
                if not isinstance(props, dict):
                    raise UkgPersistenceError(
                        f"stored UKG graph has invalid {rel_name} properties"
                    )
                source_props = relationship["source_properties"]
                target_props = relationship["target_properties"]
                if relation is MappingRelation.EXPRESSES:
                    source_id = _require_text(
                        source_props.get("step_id"), label="ScenarioStep.step_id"
                    )
                elif relation is MappingRelation.EXERCISES:
                    source_id = _require_text(
                        source_props.get("step_id"), label="TestStep.step_id"
                    )
                else:
                    source_id = _require_text(
                        source_props.get("assertion_id"),
                        label="Assertion.assertion_id",
                    )
                target_id = _require_text(
                    target_props.get("element_id"), label="ModelElement.element_id"
                )
                mapping_id = _require_text(
                    props.get("mapping_id"), label=f"{rel_name}.mapping_id"
                )
                if props.get("mapping_key") != relationship_key(
                    version_id,
                    rel_name,
                    source_id,
                    target_id,
                    mapping_id,
                ):
                    raise UkgPersistenceError(
                        f"stored UKG graph has invalid {rel_name} physical mapping key"
                    )
                mappings.append(
                    IntegrationMapping(
                        mapping_id=mapping_id,
                        relation=relation,
                        source_element_id=source_id,
                        target_model_element_id=target_id,
                        basis=_require_text(
                            props.get("basis"), label=f"{rel_name}.basis"
                        ),
                        inferred=bool(props.get("inferred")),
                        provenance=provenance_from_json(
                            _require_text(
                                props.get("provenance_json"),
                                label=f"{rel_name}.provenance_json",
                            )
                        ),
                    )
                )
        ordered_mappings: list[tuple[int, str]] = []
        for rel_name in _MAPPING_RELATION_TYPES:
            for relationship in by_type.get(rel_name, []):
                positional = relationship["properties"]
                if isinstance(positional, dict):
                    position = _require_int(
                        positional.get("position"),
                        label="integration mapping.position",
                    )
                    ordered_mappings.append(
                        (position, str(positional.get("mapping_id")))
                    )
        positions = [position for position, _ in ordered_mappings]
        if len(set(positions)) != len(positions):
            raise UkgPersistenceError("stored UKG graph has duplicate mapping positions")
        mapping_by_id = {mapping.mapping_id: mapping for mapping in mappings}
        sorted_mappings = tuple(
            mapping_by_id[mapping_id]
            for _, mapping_id in sorted(ordered_mappings)
        )

        reconstructed = UkgGraph(
            version=version,
            model_graph=ModelGraph(process),
            scenario_graph=ScenarioGraph(tuple(scenario_values)),
            test_graph=TestGraph(tuple(test_values)),
            integration_mappings=sorted_mappings,
            artifact_states=tuple(artifact_states),
        )
        self._verify_representation_relationships(
            version_id=version_id,
            ukg=reconstructed,
            by_type=by_type,
        )
        return reconstructed

    @staticmethod
    def _verify_representation_relationships(
        *,
        version_id: str,
        ukg: UkgGraph,
        by_type: dict[str, list[dict[str, object]]],
    ) -> None:
        expected: set[tuple[str, str, str]] = set()
        process = ukg.model_graph.process_model
        for state in ukg.artifact_states:
            artifact_key = _artifact_key(version_id, state)
            if state.identity == process.provenance.artifact and (
                state.content_hash == process.provenance.content_hash
            ):
                expected.add(
                    (
                        "REPRESENTS_PROCESS",
                        artifact_key,
                        _process_model_key(version_id, process.process_model_id),
                    )
                )
            for scenario in ukg.scenario_graph.scenarios:
                if state.identity == scenario.provenance.artifact and (
                    state.content_hash == scenario.provenance.content_hash
                ):
                    expected.add(
                        (
                            "REPRESENTS_SCENARIO",
                            artifact_key,
                            _scenario_key(
                                version_id, scenario.scenario_id, scenario.revision
                            ),
                        )
                    )
            for test_case in ukg.test_graph.test_cases:
                if state.identity == test_case.provenance.artifact and (
                    state.content_hash == test_case.provenance.content_hash
                ):
                    expected.add(
                        (
                            "REPRESENTS_TEST",
                            artifact_key,
                            _test_case_key(
                                version_id, test_case.test_id, test_case.revision
                            ),
                        )
                    )
        actual: set[tuple[str, str, str]] = set()
        for rel_type in _REPRESENTATION_RELATION_TYPES:
            for relationship in by_type.get(rel_type, []):
                edge = (
                    str(relationship["type"]),
                    str(relationship["source_key"]),
                    str(relationship["target_key"]),
                )
                if edge in actual:
                    raise UkgPersistenceError(
                        "stored UKG graph has duplicate representation relationships"
                    )
                actual.add(edge)
        if actual != expected:
            raise UkgPersistenceError(
                "stored UKG graph has missing or unexpected representation relationships"
            )


__all__ = ["Neo4jUkgRepository"]
