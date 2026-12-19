"""Unit tests for Neo4j UKG serialization and canonical domain digest helpers."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from validation_service.analysis.fixtures.loan_approval import (
    LOAN_APPROVAL_FIXTURE_MAPPINGS,
)
from validation_service.application.request import AnalysisRequest, RawArtifact
from validation_service.bootstrap import create_in_memory_application
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactIdentity,
    ArtifactKind,
    Diagnostic,
    Provenance,
    TargetProcessRef,
)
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

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "data" / "sample" / "loan-approval"


def _read(name: str) -> str:
    return (SAMPLE_DIR / name).read_text(encoding="utf-8")


def _sample_request() -> AnalysisRequest:
    return AnalysisRequest(
        scope=AnalysisScope(
            "demo-scope-1",
            TargetProcessRef("loan-process", "r1"),
        ),
        bpmn=RawArtifact(
            ArtifactKind.BPMN,
            "loan-bpmn",
            "r1",
            _read("loan-approval.bpmn"),
        ),
        scenarios=(
            RawArtifact(
                ArtifactKind.SCENARIO,
                "S1",
                "r1",
                _read("scenario.feature"),
            ),
        ),
        test_cases=(
            RawArtifact(
                ArtifactKind.TEST_CASE,
                "T1",
                "r1",
                _read("test-case.json"),
            ),
        ),
    )


def _sample_ukg():
    application = create_in_memory_application(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS
    )
    return application.construct_ukg(_sample_request()).ukg


def _provenance() -> Provenance:
    return Provenance(
        ArtifactIdentity(ArtifactKind.SCENARIO, "S1", "r1"),
        "content-hash",
        external_process_id="process-1",
        bpmn_internal_process_id="xml-process",
    )


def test_version_local_keys_are_deterministic_and_version_isolated() -> None:
    first = version_local_key("ukg-a", "ModelElement", "element-1")
    assert first == version_local_key("ukg-a", "ModelElement", "element-1")
    assert first != version_local_key("ukg-b", "ModelElement", "element-1")
    assert first != version_local_key("ukg-a", "ScenarioStep", "element-1")
    assert first.startswith("vloc-")
    assert len(first) == len("vloc-") + 64


def test_relationship_keys_are_deterministic_and_include_endpoints() -> None:
    first = relationship_key(
        "ukg-a",
        "EXPRESSES",
        "scenario-step-1",
        "model-element-1",
        "mapping-1",
    )
    assert first == relationship_key(
        "ukg-a",
        "EXPRESSES",
        "scenario-step-1",
        "model-element-1",
        "mapping-1",
    )
    assert first != relationship_key(
        "ukg-b",
        "EXPRESSES",
        "scenario-step-1",
        "model-element-1",
        "mapping-1",
    )
    assert first.startswith("vrel-")


def test_provenance_flat_properties_round_trip_with_optional_fields() -> None:
    provenance = _provenance()
    properties = provenance_to_properties(provenance)

    assert properties["provenance_kind"] == "scenario"
    assert properties["provenance_external_process_id"] == "process-1"
    assert provenance_from_properties(properties) == provenance

    minimal = Provenance(
        ArtifactIdentity(ArtifactKind.BPMN, "bpmn-1", "r1"),
        "hash",
    )
    minimal_properties = provenance_to_properties(minimal)
    assert "provenance_external_process_id" not in minimal_properties
    assert provenance_from_properties(minimal_properties) == minimal


def test_multiple_provenance_json_preserves_all_records_and_order() -> None:
    first = _provenance()
    second = Provenance(
        ArtifactIdentity(ArtifactKind.BPMN, "bpmn-1", "r1"),
        "bpmn-hash",
        external_process_id="process-1",
        bpmn_internal_process_id="xml-process",
    )
    serialized = provenance_to_json((second, first))

    assert provenance_from_json(serialized) == (second, first)
    with pytest.raises(ValueError):
        provenance_from_json("not-json")


def test_diagnostics_json_preserves_all_fields_and_order() -> None:
    first = Diagnostic(
        "code-a",
        "first",
        ArtifactKind.SCENARIO,
        "S1",
        "r1",
    )
    second = Diagnostic("code-b", "second")

    serialized = diagnostics_to_json((first, second))

    assert diagnostics_from_json(serialized) == (first, second)
    with pytest.raises(ValueError):
        diagnostics_from_json("{}")


def test_domain_digest_is_deterministic_and_sensitive_to_domain_fields() -> None:
    ukg = _sample_ukg()
    digest = compute_ukg_domain_digest(ukg)

    assert digest == compute_ukg_domain_digest(ukg)
    assert len(digest) == 64

    process = ukg.model_graph.process_model
    changed_element = replace(process.elements[0], name="Changed name")
    changed_elements = (changed_element, *process.elements[1:])
    changed_process = replace(process, elements=changed_elements)
    changed_model = replace(ukg.model_graph, process_model=changed_process)
    assert compute_ukg_domain_digest(replace(ukg, model_graph=changed_model)) != digest

    scenario = ukg.scenario_graph.scenarios[0]
    reversed_steps = tuple(reversed(scenario.steps))
    changed_scenario = replace(scenario, steps=reversed_steps)
    changed_scenarios = replace(
        ukg.scenario_graph,
        scenarios=(changed_scenario,),
    )
    assert compute_ukg_domain_digest(replace(ukg, scenario_graph=changed_scenarios)) != (
        digest
    )

    changed_mapping = replace(ukg.integration_mappings[0], basis="changed-basis")
    assert compute_ukg_domain_digest(
        replace(ukg, integration_mappings=(changed_mapping, *ukg.integration_mappings[1:]))
    ) != digest

    changed_state = replace(
        ukg.artifact_states[0],
        diagnostics=(Diagnostic("d", "changed"),),
    )
    assert compute_ukg_domain_digest(
        replace(ukg, artifact_states=(changed_state, *ukg.artifact_states[1:]))
    ) != digest
