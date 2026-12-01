"""Framework-independent source graph and integrated UKG records.

The node names and relationship types are temporary placement holders for the
approved first slice. This module does not define the final research ontology,
does not extract artifacts, and does not persist or query graphs.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from validation_service.domain.artifacts import ArtifactState, Provenance


class ScenarioClause(StrEnum):
    """Normalised behavioural clause for a scenario step."""

    GIVEN = "given"
    WHEN = "when"
    THEN = "then"


class MappingRelation(StrEnum):
    """Temporary integration relation kinds used by the first slice."""

    EXPRESSES = "expresses"
    EXERCISES = "exercises"
    CHECKS = "checks"


@dataclass(frozen=True, slots=True)
class ModelElement:
    """A temporary Model KG element representation."""

    element_id: str
    element_type: str
    name: str
    provenance: Provenance
    source_local_id: str | None = None


@dataclass(frozen=True, slots=True)
class ModelFlow:
    """A temporary directed flow between model elements."""

    flow_id: str
    source_element_id: str
    target_element_id: str
    condition: str | None
    provenance: Provenance
    source_local_id: str | None = None


@dataclass(frozen=True, slots=True)
class ProcessModel:
    """A model representation with explicit external/internal identities."""

    process_model_id: str
    name: str
    external_process_id: str
    external_process_revision: str
    bpmn_artifact_id: str
    bpmn_artifact_revision: str
    bpmn_internal_process_id: str | None
    elements: tuple[ModelElement, ...]
    flows: tuple[ModelFlow, ...]
    provenance: Provenance


@dataclass(frozen=True, slots=True)
class ModelGraph:
    """The temporary Model KG fragment for the target process."""

    process_model: ProcessModel


@dataclass(frozen=True, slots=True)
class ScenarioStep:
    """A behavioural step preserving clause and order."""

    step_id: str
    position: int
    clause: ScenarioClause
    text: str
    provenance: Provenance


@dataclass(frozen=True, slots=True)
class Scenario:
    """One concrete behavioural scenario representation."""

    scenario_id: str
    revision: str
    name: str
    steps: tuple[ScenarioStep, ...]
    provenance: Provenance


@dataclass(frozen=True, slots=True)
class ScenarioGraph:
    """The temporary Scenario KG fragment."""

    scenarios: tuple[Scenario, ...]


@dataclass(frozen=True, slots=True)
class TestStep:
    """A test definition step."""

    step_id: str
    position: int
    action: str
    provenance: Provenance
    source_local_id: str | None = None


@dataclass(frozen=True, slots=True)
class Assertion:
    """A test assertion expression."""

    assertion_id: str
    expression: str
    provenance: Provenance
    source_local_id: str | None = None


@dataclass(frozen=True, slots=True)
class TestExecution:
    """An optional supplied execution observation for a test case.

    The observation's own revision and the referenced Test Case revision remain
    distinct.
    """

    execution_id: str
    test_id: str
    test_revision: str
    observation_revision: str
    outcome: str | None
    content: str
    provenance: Provenance
    source_local_id: str | None = None


@dataclass(frozen=True, slots=True)
class TestCase:
    """A test definition representation, distinct from its executions."""

    test_id: str
    revision: str
    name: str
    steps: tuple[TestStep, ...]
    assertions: tuple[Assertion, ...]
    executions: tuple[TestExecution, ...]
    provenance: Provenance
    inputs: tuple[str, ...] = ()
    preconditions: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TestGraph:
    """The temporary Test KG fragment."""

    test_cases: tuple[TestCase, ...]


@dataclass(frozen=True, slots=True)
class IntegrationMapping:
    """An explicit relationship connecting a source step/assertion to a model element.

    ``basis`` labels how the mapping was obtained. V0 uses only explicit fixture
    mappings; ``inferred`` is therefore false. ``provenance`` retains all source
    artifacts involved in the mapping.
    """

    mapping_id: str
    relation: MappingRelation
    source_element_id: str
    target_model_element_id: str
    basis: str
    inferred: bool
    provenance: tuple[Provenance, ...]


@dataclass(frozen=True, slots=True)
class UkgVersion:
    """Version metadata for one integrated UKG graph."""

    version_id: str
    state_key: str
    construction_version: str
    schema_version: str


@dataclass(frozen=True, slots=True)
class UkgGraph:
    """The integrated Unified Knowledge Graph with distinguishable source graphs.

    The three source graph fields remain distinct. Integration mappings provide
    the cross-source relationships; this is not a bag of artifact snapshots.
    """

    version: UkgVersion
    model_graph: ModelGraph
    scenario_graph: ScenarioGraph
    test_graph: TestGraph
    integration_mappings: tuple[IntegrationMapping, ...]
    artifact_states: tuple[ArtifactState, ...]


__all__ = [
    "Assertion",
    "IntegrationMapping",
    "MappingRelation",
    "ModelElement",
    "ModelFlow",
    "ModelGraph",
    "ProcessModel",
    "Scenario",
    "ScenarioClause",
    "ScenarioGraph",
    "ScenarioStep",
    "TestCase",
    "TestExecution",
    "TestGraph",
    "TestStep",
    "UkgGraph",
    "UkgVersion",
]
