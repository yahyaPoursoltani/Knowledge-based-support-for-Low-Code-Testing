"""Explicit fixture integration and in-memory UKG construction.

The integrator consumes immutable source graph records, artifact states, and
explicitly declared fixture mappings. It does not parse artifacts, verify raw
requests, persist graphs, execute Cypher, or perform scientific validation.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from validation_service.domain.artifacts import (
    ArtifactIdentity,
    ArtifactKind,
    ArtifactProcessingStatus,
    ArtifactState,
    Diagnostic,
    Provenance,
)
from validation_service.domain.construction import KnowledgeGraphIntegrationResult
from validation_service.domain.graph import (
    IntegrationMapping,
    MappingRelation,
    ModelGraph,
    ScenarioGraph,
    TestGraph,
    UkgGraph,
    UkgVersion,
)
from validation_service.domain.ukg_version import parse_ukg_construction_version

EXPLICIT_FIXTURE_BASIS = "explicit_fixture"
FIXTURE_MAPPING_NOT_APPLICABLE = "fixture_mapping_not_applicable"
FIXTURE_ARTIFACT_NOT_REPRESENTED = "fixture_artifact_not_represented"

_RELATION_SOURCE_KIND = {
    MappingRelation.EXPRESSES: ArtifactKind.SCENARIO,
    MappingRelation.EXERCISES: ArtifactKind.TEST_CASE,
    MappingRelation.CHECKS: ArtifactKind.TEST_CASE,
}


@dataclass(frozen=True, slots=True)
class FixtureArtifactBinding:
    """Expected artifact identity/revision and content state for applicability."""

    identity: ArtifactIdentity
    content_hash: str


@dataclass(frozen=True, slots=True)
class FixtureMappingSpec:
    """Explicit fixture declaration for one cross-source mapping."""

    mapping_id: str
    relation: MappingRelation
    source_element_id: str
    target_model_element_id: str
    source_artifact: FixtureArtifactBinding
    target_artifact: FixtureArtifactBinding


class KnowledgeGraphIntegrationError(ValueError):
    """Raised when fixture declarations or applicable mappings are invalid."""

    def __init__(self, errors: tuple[str, ...]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def _is_non_empty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_sha256_hex(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdef" for character in value)
    )


def _binding_fingerprint_entry(binding: FixtureArtifactBinding) -> dict[str, str]:
    if not isinstance(binding, FixtureArtifactBinding):
        raise TypeError("fixture artifact binding must be a FixtureArtifactBinding")
    identity = binding.identity
    if not isinstance(identity, ArtifactIdentity):
        raise TypeError("fixture artifact identity must be an ArtifactIdentity")
    if not isinstance(identity.kind, ArtifactKind):
        raise TypeError("fixture artifact kind must be an ArtifactKind")
    return {
        "artifact_id": identity.artifact_id,
        "revision": identity.revision,
        "kind": identity.kind.value,
        "content_hash": binding.content_hash,
    }


def compute_fixture_fingerprint(
    fixture_mappings: tuple[FixtureMappingSpec, ...],
) -> str:
    """Return a deterministic SHA-256 fingerprint of fixture declarations."""
    syntax_errors = _fixture_syntax_errors(fixture_mappings)
    if syntax_errors:
        raise KnowledgeGraphIntegrationError(syntax_errors)

    entries: list[dict[str, object]] = []
    for mapping in sorted(fixture_mappings, key=lambda item: item.mapping_id):
        entries.append(
            {
                "mapping_id": mapping.mapping_id,
                "relation": mapping.relation.value,
                "source_element_id": mapping.source_element_id,
                "target_model_element_id": mapping.target_model_element_id,
                "source_artifact": _binding_fingerprint_entry(mapping.source_artifact),
                "target_artifact": _binding_fingerprint_entry(mapping.target_artifact),
            }
        )
    canonical = json.dumps(
        entries,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _state_key(identity: ArtifactIdentity) -> tuple[ArtifactKind, str, str]:
    return (identity.kind, identity.artifact_id, identity.revision)


def _ukg_version_errors(
    ukg_version: UkgVersion,
    expected_fixture_fingerprint: str,
) -> tuple[str, ...]:
    if not isinstance(ukg_version, UkgVersion):
        return ("ukg_version must be a UkgVersion",)

    errors: list[str] = []
    if not _is_sha256_hex(ukg_version.state_key):
        errors.append("ukg_version.state_key must be a lowercase SHA-256 hex digest")
    elif ukg_version.version_id != f"ukg-{ukg_version.state_key}":
        errors.append(
            "ukg_version.version_id must follow the deterministic ukg-<state_key> convention"
        )

    try:
        parts = parse_ukg_construction_version(ukg_version.construction_version)
    except ValueError as exc:
        errors.append(f"invalid UKG construction version metadata: {exc}")
    else:
        if parts.fixture_fingerprint != expected_fixture_fingerprint:
            errors.append(
                "UKG construction version fixture fingerprint does not match "
                "configured fixture declarations"
            )
        if not isinstance(ukg_version.schema_version, str) or (
            parts.schema_version != ukg_version.schema_version
        ):
            errors.append(
                "UKG construction version schema metadata does not match "
                "UkgVersion.schema_version"
            )
    return tuple(errors)


def _binding_errors(binding: FixtureArtifactBinding, *, label: str) -> list[str]:
    if not isinstance(binding, FixtureArtifactBinding):
        return [f"{label} must be a FixtureArtifactBinding"]
    errors: list[str] = []
    identity = binding.identity
    if not isinstance(identity, ArtifactIdentity):
        errors.append(f"{label}.identity must be an ArtifactIdentity")
    else:
        if not isinstance(identity.kind, ArtifactKind):
            errors.append(f"{label}.identity.kind must be an ArtifactKind")
        if not _is_non_empty_text(identity.artifact_id):
            errors.append(f"{label}.identity.artifact_id must be a non-empty identifier")
        if not _is_non_empty_text(identity.revision):
            errors.append(f"{label}.identity.revision must be a non-empty revision")
    if not _is_sha256_hex(binding.content_hash):
        errors.append(
            f"{label}.content_hash must be a lowercase SHA-256 hex digest"
        )
    return errors


def _fixture_syntax_errors(
    fixture_mappings: tuple[FixtureMappingSpec, ...],
) -> tuple[str, ...]:
    errors: list[str] = []
    seen_mapping_ids: dict[str, int] = {}

    for index, mapping in enumerate(fixture_mappings):
        label = f"fixture_mappings[{index}]"
        if not isinstance(mapping, FixtureMappingSpec):
            errors.append(f"{label} must be a FixtureMappingSpec")
            continue

        mapping_id = mapping.mapping_id
        if not _is_non_empty_text(mapping_id):
            errors.append(f"{label}.mapping_id must be a non-empty identifier")
        elif mapping_id in seen_mapping_ids:
            errors.append(
                f"duplicate mapping_id {mapping_id!r}; "
                f"already declared at fixture_mappings[{seen_mapping_ids[mapping_id]}]"
            )
        else:
            seen_mapping_ids[mapping_id] = index

        if not isinstance(mapping.relation, MappingRelation):
            errors.append(f"{label}.relation must be a MappingRelation")

        if not _is_non_empty_text(mapping.source_element_id):
            errors.append(f"{label}.source_element_id must be a non-empty identifier")
        if not _is_non_empty_text(mapping.target_model_element_id):
            errors.append(
                f"{label}.target_model_element_id must be a non-empty identifier"
            )

        errors.extend(
            _binding_errors(mapping.source_artifact, label=f"{label}.source_artifact")
        )
        errors.extend(
            _binding_errors(mapping.target_artifact, label=f"{label}.target_artifact")
        )

    return tuple(errors)


def _fixture_declaration_errors(
    fixture_mappings: tuple[FixtureMappingSpec, ...],
) -> tuple[str, ...]:
    errors = list(_fixture_syntax_errors(fixture_mappings))

    for index, mapping in enumerate(fixture_mappings):
        if not isinstance(mapping, FixtureMappingSpec):
            continue
        if not isinstance(mapping.relation, MappingRelation):
            continue
        label = f"fixture_mappings[{index}]"
        expected_source_kind = _RELATION_SOURCE_KIND[mapping.relation]
        source_binding = mapping.source_artifact
        target_binding = mapping.target_artifact
        if isinstance(source_binding, FixtureArtifactBinding) and isinstance(
            source_binding.identity, ArtifactIdentity
        ) and isinstance(source_binding.identity.kind, ArtifactKind):
            if source_binding.identity.kind is not expected_source_kind:
                errors.append(
                    f"{label}.source_artifact.kind must be "
                    f"{expected_source_kind.value} for {mapping.relation.value}"
                )
        if isinstance(target_binding, FixtureArtifactBinding) and isinstance(
            target_binding.identity, ArtifactIdentity
        ) and isinstance(target_binding.identity.kind, ArtifactKind):
            if target_binding.identity.kind is not ArtifactKind.BPMN:
                errors.append(
                    f"{label}.target_artifact.kind must be bpmn for any integration mapping"
                )

    return tuple(errors)


def _build_indexes(
    *,
    model_graph: ModelGraph,
    scenario_graph: ScenarioGraph,
    test_graph: TestGraph,
    artifact_states: tuple[ArtifactState, ...],
) -> tuple[
    dict[str, Provenance],
    dict[str, Provenance],
    dict[str, Provenance],
    dict[str, Provenance],
    dict[tuple[ArtifactKind, str, str], ArtifactState],
    tuple[str, ...],
]:
    errors: list[str] = []
    model_elements: dict[str, Provenance] = {}
    scenario_steps: dict[str, Provenance] = {}
    test_steps: dict[str, Provenance] = {}
    assertions: dict[str, Provenance] = {}
    states: dict[tuple[ArtifactKind, str, str], ArtifactState] = {}

    for element in model_graph.process_model.elements:
        if element.element_id in model_elements:
            errors.append(f"duplicate model element id {element.element_id!r}")
        else:
            model_elements[element.element_id] = element.provenance

    for scenario in scenario_graph.scenarios:
        for step in scenario.steps:
            if step.step_id in scenario_steps:
                errors.append(f"duplicate scenario step id {step.step_id!r}")
            else:
                scenario_steps[step.step_id] = step.provenance

    for test_case in test_graph.test_cases:
        for step in test_case.steps:
            if step.step_id in test_steps:
                errors.append(f"duplicate test step id {step.step_id!r}")
            else:
                test_steps[step.step_id] = step.provenance
        for assertion in test_case.assertions:
            if assertion.assertion_id in assertions:
                errors.append(f"duplicate assertion id {assertion.assertion_id!r}")
            else:
                assertions[assertion.assertion_id] = assertion.provenance

    for state in artifact_states:
        if not isinstance(state, ArtifactState):
            errors.append("artifact_states must contain ArtifactState records")
            continue
        key = _state_key(state.identity)
        if key in states:
            errors.append(
                f"duplicate artifact state identity {state.identity.kind.value}:"
                f"{state.identity.artifact_id}@{state.identity.revision}"
            )
        else:
            states[key] = state

    return model_elements, scenario_steps, test_steps, assertions, states, tuple(errors)


def _diagnostic_for(
    code: str,
    message: str,
    identity: ArtifactIdentity,
) -> Diagnostic:
    return Diagnostic(
        code=code,
        message=message,
        artifact_kind=identity.kind,
        artifact_id=identity.artifact_id,
        revision=identity.revision,
    )


def _diagnostic_sort_key(
    diagnostic: Diagnostic,
) -> tuple[str, str, str, str, str]:
    return (
        diagnostic.code,
        diagnostic.artifact_kind.value if diagnostic.artifact_kind else "",
        diagnostic.artifact_id or "",
        diagnostic.revision or "",
        diagnostic.message,
    )


def _not_applicable_mismatches(
    mapping: FixtureMappingSpec,
    state_index: dict[tuple[ArtifactKind, str, str], ArtifactState],
) -> tuple[list[str], ArtifactIdentity | None]:
    mismatches: list[str] = []
    first_identity: ArtifactIdentity | None = None
    for label, binding in (
        ("source", mapping.source_artifact),
        ("target", mapping.target_artifact),
    ):
        state = state_index.get(_state_key(binding.identity))
        if state is None:
            mismatches.append(f"{label} artifact state is missing")
            if first_identity is None:
                first_identity = binding.identity
        elif state.content_hash != binding.content_hash:
            mismatches.append(f"{label} content hash does not match expected fixture binding")
            if first_identity is None:
                first_identity = binding.identity
    return mismatches, first_identity


def _unrepresented_mismatches(
    mapping: FixtureMappingSpec,
    state_index: dict[tuple[ArtifactKind, str, str], ArtifactState],
) -> tuple[list[str], ArtifactIdentity | None]:
    mismatches: list[str] = []
    first_identity: ArtifactIdentity | None = None
    for label, binding in (
        ("source", mapping.source_artifact),
        ("target", mapping.target_artifact),
    ):
        state = state_index.get(_state_key(binding.identity))
        if state is not None and state.status is not ArtifactProcessingStatus.GRAPH_REPRESENTED:
            mismatches.append(f"{label} artifact is {state.status.value}, not graph_represented")
            if first_identity is None:
                first_identity = binding.identity
    return mismatches, first_identity


def _provenance_matches_binding(
    provenance: Provenance,
    binding: FixtureArtifactBinding,
) -> bool:
    return (
        provenance.artifact == binding.identity
        and provenance.content_hash == binding.content_hash
    )


class KnowledgeGraphIntegrator:
    """Integrate three source graphs into an explicit, versioned in-memory UKG.

    The integrator is configured with explicit fixture declarations. It never
    constructs source graphs, verifies requests, persists graphs, executes
    Cypher, or performs scientific validation.
    """

    def __init__(
        self,
        *,
        fixture_mappings: tuple[FixtureMappingSpec, ...] = (),
    ) -> None:
        self._fixture_mappings = tuple(fixture_mappings)

    @property
    def fixture_fingerprint(self) -> str:
        """Return the deterministic fingerprint of configured fixture declarations."""
        declaration_errors = _fixture_declaration_errors(self._fixture_mappings)
        if declaration_errors:
            raise KnowledgeGraphIntegrationError(declaration_errors)
        return compute_fixture_fingerprint(self._fixture_mappings)

    def integrate(
        self,
        *,
        model_graph: ModelGraph,
        scenario_graph: ScenarioGraph,
        test_graph: TestGraph,
        artifact_states: tuple[ArtifactState, ...],
        ukg_version: UkgVersion,
    ) -> KnowledgeGraphIntegrationResult:
        """Construct an explicit in-memory UKG for the supplied source graphs.

        The supplied version must correspond to this integrator's configured
        fixture declarations and schema metadata. Source graphs and artifact
        states are preserved; the integrator does not verify raw requests.
        """
        declaration_errors = _fixture_declaration_errors(self._fixture_mappings)
        if declaration_errors:
            raise KnowledgeGraphIntegrationError(declaration_errors)

        expected_fixture_fingerprint = compute_fixture_fingerprint(
            self._fixture_mappings
        )
        errors: list[str] = list(
            _ukg_version_errors(ukg_version, expected_fixture_fingerprint)
        )

        if not isinstance(model_graph, ModelGraph):
            errors.append("model_graph must be a ModelGraph")
        if not isinstance(scenario_graph, ScenarioGraph):
            errors.append("scenario_graph must be a ScenarioGraph")
        if not isinstance(test_graph, TestGraph):
            errors.append("test_graph must be a TestGraph")
        if not isinstance(artifact_states, tuple):
            errors.append("artifact_states must be a tuple")

        if errors:
            raise KnowledgeGraphIntegrationError(tuple(errors))

        (
            model_elements,
            scenario_steps,
            test_steps,
            assertions,
            state_index,
            index_errors,
        ) = _build_indexes(
            model_graph=model_graph,
            scenario_graph=scenario_graph,
            test_graph=test_graph,
            artifact_states=artifact_states,
        )
        if index_errors:
            raise KnowledgeGraphIntegrationError(index_errors)

        mappings: list[IntegrationMapping] = []
        diagnostics: list[Diagnostic] = []
        structural_errors: list[str] = []

        for mapping in sorted(self._fixture_mappings, key=lambda item: item.mapping_id):
            mismatches, failing_identity = _not_applicable_mismatches(
                mapping, state_index
            )
            if mismatches:
                if failing_identity is not None:
                    diagnostics.append(
                        _diagnostic_for(
                            FIXTURE_MAPPING_NOT_APPLICABLE,
                            f"{mapping.mapping_id}: {'; '.join(mismatches)}",
                            failing_identity,
                        )
                    )
                continue

            unrepresented, failing_identity = _unrepresented_mismatches(
                mapping, state_index
            )
            if unrepresented:
                if failing_identity is not None:
                    diagnostics.append(
                        _diagnostic_for(
                            FIXTURE_ARTIFACT_NOT_REPRESENTED,
                            f"{mapping.mapping_id}: {'; '.join(unrepresented)}",
                            failing_identity,
                        )
                    )
                continue

            if mapping.relation is MappingRelation.EXPRESSES:
                source_provenance = scenario_steps.get(mapping.source_element_id)
                source_label = "ScenarioStep"
            elif mapping.relation is MappingRelation.EXERCISES:
                source_provenance = test_steps.get(mapping.source_element_id)
                source_label = "TestStep"
            else:
                source_provenance = assertions.get(mapping.source_element_id)
                source_label = "Assertion"

            if source_provenance is None:
                structural_errors.append(
                    f"{mapping.mapping_id}: source element {mapping.source_element_id!r} "
                    f"is not a {source_label} in the supplied {mapping.relation.value} source graph"
                )
                continue

            target_provenance = model_elements.get(mapping.target_model_element_id)
            if target_provenance is None:
                structural_errors.append(
                    f"{mapping.mapping_id}: target model element "
                    f"{mapping.target_model_element_id!r} is not in the supplied Model KG"
                )
                continue

            if not _provenance_matches_binding(
                source_provenance, mapping.source_artifact
            ):
                structural_errors.append(
                    f"{mapping.mapping_id}: source element provenance does not match "
                    "the fixture source artifact identity or content hash"
                )
                continue

            if not _provenance_matches_binding(
                target_provenance, mapping.target_artifact
            ):
                structural_errors.append(
                    f"{mapping.mapping_id}: target element provenance does not match "
                    "the fixture target artifact identity or content hash"
                )
                continue

            mappings.append(
                IntegrationMapping(
                    mapping_id=mapping.mapping_id,
                    relation=mapping.relation,
                    source_element_id=mapping.source_element_id,
                    target_model_element_id=mapping.target_model_element_id,
                    basis=EXPLICIT_FIXTURE_BASIS,
                    inferred=False,
                    provenance=(source_provenance, target_provenance),
                )
            )

        if structural_errors:
            raise KnowledgeGraphIntegrationError(tuple(structural_errors))

        mappings.sort(
            key=lambda mapping: (
                mapping.mapping_id,
                mapping.relation.value,
                mapping.source_element_id,
                mapping.target_model_element_id,
            )
        )

        participating_artifacts = {
            provenance.artifact
            for mapping in mappings
            for provenance in mapping.provenance
        }
        unmapped_artifacts = tuple(
            sorted(
                (
                    state.identity
                    for state in artifact_states
                    if state.status is ArtifactProcessingStatus.GRAPH_REPRESENTED
                    and state.identity not in participating_artifacts
                ),
                key=lambda identity: (
                    identity.kind.value,
                    identity.artifact_id,
                    identity.revision,
                ),
            )
        )
        diagnostics.sort(key=_diagnostic_sort_key)

        ukg = UkgGraph(
            version=ukg_version,
            model_graph=model_graph,
            scenario_graph=scenario_graph,
            test_graph=test_graph,
            integration_mappings=tuple(mappings),
            artifact_states=artifact_states,
        )
        return KnowledgeGraphIntegrationResult(
            ukg=ukg,
            unmapped_artifacts=unmapped_artifacts,
            diagnostics=tuple(diagnostics),
        )


__all__ = [
    "EXPLICIT_FIXTURE_BASIS",
    "FIXTURE_ARTIFACT_NOT_REPRESENTED",
    "FIXTURE_MAPPING_NOT_APPLICABLE",
    "FixtureArtifactBinding",
    "FixtureMappingSpec",
    "KnowledgeGraphIntegrationError",
    "KnowledgeGraphIntegrationResult",
    "KnowledgeGraphIntegrator",
    "compute_fixture_fingerprint",
]
