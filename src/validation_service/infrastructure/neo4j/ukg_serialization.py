"""Pure serialization and canonical digest helpers for Neo4j UKG persistence."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from validation_service.domain.artifacts import (
    ArtifactIdentity,
    ArtifactKind,
    Diagnostic,
    Provenance,
)
from validation_service.domain.graph import UkgGraph


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def version_local_key(version_id: str, node_kind: str, *identity_parts: str) -> str:
    """Return a deterministic version-local physical node key."""
    payload = _canonical_json([version_id, node_kind, *identity_parts])
    return "vloc-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def relationship_key(
    version_id: str,
    relationship_type: str,
    *identity_parts: str,
) -> str:
    """Return a deterministic version-local physical relationship key."""
    payload = _canonical_json([version_id, relationship_type, *identity_parts])
    return "vrel-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _provenance_payload(provenance: Provenance) -> dict[str, object]:
    artifact = provenance.artifact
    return {
        "artifact": {
            "kind": artifact.kind.value,
            "artifact_id": artifact.artifact_id,
            "revision": artifact.revision,
        },
        "content_hash": provenance.content_hash,
        "external_process_id": provenance.external_process_id,
        "bpmn_internal_process_id": provenance.bpmn_internal_process_id,
    }


def _diagnostic_payload(diagnostic: Diagnostic) -> dict[str, object]:
    return {
        "code": diagnostic.code,
        "message": diagnostic.message,
        "artifact_kind": (
            diagnostic.artifact_kind.value
            if diagnostic.artifact_kind is not None
            else None
        ),
        "artifact_id": diagnostic.artifact_id,
        "revision": diagnostic.revision,
    }


def ukg_domain_payload(ukg: UkgGraph) -> dict[str, object]:
    """Return the complete canonical domain payload covered by the UKG digest."""
    process = ukg.model_graph.process_model
    return {
        "version": {
            "version_id": ukg.version.version_id,
            "state_key": ukg.version.state_key,
            "construction_version": ukg.version.construction_version,
            "schema_version": ukg.version.schema_version,
        },
        "model_graph": {
            "process_model": {
                "process_model_id": process.process_model_id,
                "name": process.name,
                "external_process_id": process.external_process_id,
                "external_process_revision": process.external_process_revision,
                "bpmn_artifact_id": process.bpmn_artifact_id,
                "bpmn_artifact_revision": process.bpmn_artifact_revision,
                "bpmn_internal_process_id": process.bpmn_internal_process_id,
                "provenance": _provenance_payload(process.provenance),
                "elements": [
                    {
                        "element_id": element.element_id,
                        "element_type": element.element_type,
                        "name": element.name,
                        "source_local_id": element.source_local_id,
                        "provenance": _provenance_payload(element.provenance),
                    }
                    for element in process.elements
                ],
                "flows": [
                    {
                        "flow_id": flow.flow_id,
                        "source_element_id": flow.source_element_id,
                        "target_element_id": flow.target_element_id,
                        "condition": flow.condition,
                        "source_local_id": flow.source_local_id,
                        "provenance": _provenance_payload(flow.provenance),
                    }
                    for flow in process.flows
                ],
            }
        },
        "scenario_graph": {
            "scenarios": [
                {
                    "scenario_id": scenario.scenario_id,
                    "revision": scenario.revision,
                    "name": scenario.name,
                    "provenance": _provenance_payload(scenario.provenance),
                    "steps": [
                        {
                            "step_id": step.step_id,
                            "position": step.position,
                            "clause": step.clause.value,
                            "text": step.text,
                            "provenance": _provenance_payload(step.provenance),
                        }
                        for step in scenario.steps
                    ],
                }
                for scenario in ukg.scenario_graph.scenarios
            ]
        },
        "test_graph": {
            "test_cases": [
                {
                    "test_id": test_case.test_id,
                    "revision": test_case.revision,
                    "name": test_case.name,
                    "inputs": list(test_case.inputs),
                    "preconditions": list(test_case.preconditions),
                    "provenance": _provenance_payload(test_case.provenance),
                    "steps": [
                        {
                            "step_id": step.step_id,
                            "position": step.position,
                            "action": step.action,
                            "source_local_id": step.source_local_id,
                            "provenance": _provenance_payload(step.provenance),
                        }
                        for step in test_case.steps
                    ],
                    "assertions": [
                        {
                            "assertion_id": assertion.assertion_id,
                            "expression": assertion.expression,
                            "source_local_id": assertion.source_local_id,
                            "provenance": _provenance_payload(assertion.provenance),
                        }
                        for assertion in test_case.assertions
                    ],
                }
                for test_case in ukg.test_graph.test_cases
            ]
        },
        "integration_mappings": [
            {
                "mapping_id": mapping.mapping_id,
                "relation": mapping.relation.value,
                "source_element_id": mapping.source_element_id,
                "target_model_element_id": mapping.target_model_element_id,
                "basis": mapping.basis,
                "inferred": mapping.inferred,
                "provenance": [
                    _provenance_payload(provenance)
                    for provenance in mapping.provenance
                ],
            }
            for mapping in ukg.integration_mappings
        ],
        "artifact_states": [
            {
                "kind": state.identity.kind.value,
                "artifact_id": state.identity.artifact_id,
                "revision": state.identity.revision,
                "content_hash": state.content_hash,
                "status": state.status.value,
                "external_process_id": state.external_process_id,
                "bpmn_internal_process_id": state.bpmn_internal_process_id,
                "diagnostics": [
                    _diagnostic_payload(diagnostic)
                    for diagnostic in state.diagnostics
                ],
            }
            for state in ukg.artifact_states
        ],
    }


def compute_ukg_domain_digest(ukg: UkgGraph) -> str:
    """Return a deterministic canonical SHA-256 digest of the complete UKG domain."""
    payload = ukg_domain_payload(ukg)
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def provenance_to_properties(provenance: Provenance) -> dict[str, object]:
    """Convert one provenance record to flat Neo4j-compatible properties."""
    artifact = provenance.artifact
    properties: dict[str, object] = {
        "provenance_kind": artifact.kind.value,
        "provenance_artifact_id": artifact.artifact_id,
        "provenance_revision": artifact.revision,
        "provenance_content_hash": provenance.content_hash,
    }
    if provenance.external_process_id is not None:
        properties["provenance_external_process_id"] = provenance.external_process_id
    if provenance.bpmn_internal_process_id is not None:
        properties["provenance_bpmn_internal_process_id"] = (
            provenance.bpmn_internal_process_id
        )
    return properties


def provenance_from_properties(properties: Mapping[str, Any]) -> Provenance:
    """Restore one provenance record from flat Neo4j properties."""
    try:
        return Provenance(
            artifact=ArtifactIdentity(
                ArtifactKind(properties["provenance_kind"]),
                properties["provenance_artifact_id"],
                properties["provenance_revision"],
            ),
            content_hash=properties["provenance_content_hash"],
            external_process_id=properties.get("provenance_external_process_id"),
            bpmn_internal_process_id=properties.get(
                "provenance_bpmn_internal_process_id"
            ),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("malformed flat provenance properties") from exc


def provenance_to_json(provenances: tuple[Provenance, ...]) -> str:
    """Serialize multiple mapping provenance records without losing any source."""
    return _canonical_json(
        [_provenance_payload(provenance) for provenance in provenances]
    )


def provenance_from_json(value: str) -> tuple[Provenance, ...]:
    """Restore multiple mapping provenance records from canonical JSON."""
    try:
        payload = json.loads(value)
        if not isinstance(payload, list):
            raise ValueError("provenance JSON must be an array")
        result = []
        for item in payload:
            if not isinstance(item, dict):
                raise ValueError("provenance entry must be an object")
            artifact = item["artifact"]
            result.append(
                Provenance(
                    artifact=ArtifactIdentity(
                        ArtifactKind(artifact["kind"]),
                        artifact["artifact_id"],
                        artifact["revision"],
                    ),
                    content_hash=item["content_hash"],
                    external_process_id=item.get("external_process_id"),
                    bpmn_internal_process_id=item.get(
                        "bpmn_internal_process_id"
                    ),
                )
            )
        return tuple(result)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("malformed provenance JSON") from exc


def diagnostics_to_json(diagnostics: tuple[Diagnostic, ...]) -> str:
    """Serialize artifact diagnostics preserving fields and tuple order."""
    return _canonical_json(
        [_diagnostic_payload(diagnostic) for diagnostic in diagnostics]
    )


def diagnostics_from_json(value: str) -> tuple[Diagnostic, ...]:
    """Restore artifact diagnostics from canonical JSON."""
    try:
        payload = json.loads(value)
        if not isinstance(payload, list):
            raise ValueError("diagnostics JSON must be an array")
        result = []
        for item in payload:
            if not isinstance(item, dict):
                raise ValueError("diagnostic entry must be an object")
            raw_kind = item.get("artifact_kind")
            result.append(
                Diagnostic(
                    code=item["code"],
                    message=item["message"],
                    artifact_kind=(
                        ArtifactKind(raw_kind) if raw_kind is not None else None
                    ),
                    artifact_id=item.get("artifact_id"),
                    revision=item.get("revision"),
                )
            )
        return tuple(result)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("malformed diagnostics JSON") from exc


__all__ = [
    "compute_ukg_domain_digest",
    "diagnostics_from_json",
    "diagnostics_to_json",
    "provenance_from_json",
    "provenance_from_properties",
    "provenance_to_json",
    "provenance_to_properties",
    "relationship_key",
    "ukg_domain_payload",
    "version_local_key",
]
