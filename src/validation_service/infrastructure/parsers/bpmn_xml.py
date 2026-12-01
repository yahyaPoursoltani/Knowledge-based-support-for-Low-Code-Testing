"""Minimal deterministic BPMN XML extraction for the supported V0 subset."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactIdentity,
    ArtifactKind,
    Provenance,
    RawArtifact,
)
from validation_service.domain.graph import (
    ModelElement,
    ModelFlow,
    ModelGraph,
    ProcessModel,
)
from validation_service.domain.hashing import sha256_content_hash
from validation_service.ingestion.contracts import BpmnParseError
from validation_service.ingestion.identities import (
    model_element_id,
    model_flow_id,
    process_model_id,
)

_ACTIVITY_TYPES = {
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
_EVENT_TYPES = {
    "startEvent",
    "endEvent",
    "intermediateCatchEvent",
    "intermediateThrowEvent",
    "boundaryEvent",
}
_GATEWAY_TYPES = {
    "exclusiveGateway",
    "inclusiveGateway",
    "parallelGateway",
    "eventBasedGateway",
    "complexGateway",
}
_FLOW_ELEMENT_TYPES = _ACTIVITY_TYPES | _EVENT_TYPES | _GATEWAY_TYPES


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class ElementTreeBpmnParser:
    """Parse one BPMN XML document containing exactly one supported process.

    Supported subset: exactly one process; direct-child activities, events,
    gateways, and sequence flows. Nested subprocess content is not traversed.
    Every sequence flow must reference a supported extracted element.
    """

    def parse(self, artifact: RawArtifact, scope: AnalysisScope) -> ModelGraph:
        """Return a ModelGraph or raise ``BpmnParseError``."""
        if artifact.kind is not ArtifactKind.BPMN:
            raise BpmnParseError("invalid_artifact_kind", "artifact is not BPMN")
        if not artifact.content:
            raise BpmnParseError("empty_bpmn_content", "BPMN content is empty")

        try:
            root = ET.fromstring(artifact.content)
        except ET.ParseError as exc:
            raise BpmnParseError("malformed_bpmn_xml", str(exc)) from exc

        processes = [
            element for element in root.iter() if _local_name(element.tag) == "process"
        ]
        if not processes:
            raise BpmnParseError("missing_bpmn_process", "no BPMN process found")
        if len(processes) > 1:
            raise BpmnParseError(
                "multiple_bpmn_processes",
                "the V0 slice supports exactly one BPMN process per artifact",
            )

        process = processes[0]
        internal_process_id = (process.get("id") or "").strip()
        if not internal_process_id:
            raise BpmnParseError(
                "missing_bpmn_process_id", "the BPMN process has no id"
            )
        process_name = process.get("name") or ""

        bpmn_identity = ArtifactIdentity(
            ArtifactKind.BPMN, artifact.artifact_id, artifact.revision
        )
        provenance = Provenance(
            artifact=bpmn_identity,
            content_hash=sha256_content_hash(artifact.content),
            external_process_id=scope.target_process.process_id,
            bpmn_internal_process_id=internal_process_id,
        )

        elements: list[ModelElement] = []
        local_ids: dict[str, str] = {}
        for child in list(process):
            element_type = _local_name(child.tag)
            if element_type not in _FLOW_ELEMENT_TYPES:
                continue
            local_id = (child.get("id") or "").strip()
            if not local_id:
                raise BpmnParseError(
                    "missing_bpmn_element_id",
                    f"BPMN {element_type} has no id",
                )
            if local_id in local_ids:
                raise BpmnParseError(
                    "duplicate_bpmn_element_id",
                    f"duplicate BPMN element id {local_id!r}",
                )
            local_ids[local_id] = element_type
            elements.append(
                ModelElement(
                    element_id=model_element_id(
                        artifact.artifact_id, artifact.revision, local_id
                    ),
                    element_type=element_type,
                    name=child.get("name") or "",
                    provenance=provenance,
                    source_local_id=local_id,
                )
            )

        flows: list[ModelFlow] = []
        seen_flow_ids: set[str] = set()
        for child in list(process):
            if _local_name(child.tag) != "sequenceFlow":
                continue
            local_id = (child.get("id") or "").strip()
            source_ref = (child.get("sourceRef") or "").strip()
            target_ref = (child.get("targetRef") or "").strip()
            if not local_id or not source_ref or not target_ref:
                raise BpmnParseError(
                    "incomplete_bpmn_sequence_flow",
                    "sequenceFlow requires id, sourceRef, and targetRef",
                )
            if local_id in seen_flow_ids:
                raise BpmnParseError(
                    "duplicate_bpmn_flow_id",
                    f"duplicate BPMN flow id {local_id!r}",
                )
            seen_flow_ids.add(local_id)
            missing = [ref for ref in (source_ref, target_ref) if ref not in local_ids]
            if missing:
                raise BpmnParseError(
                    "unsupported_bpmn_flow_endpoint",
                    (
                        f"sequenceFlow {local_id!r} references unsupported or "
                        f"missing element(s): {', '.join(missing)}"
                    ),
                )
            condition = None
            for flow_child in list(child):
                if _local_name(flow_child.tag) == "conditionExpression":
                    condition = flow_child.text
                    break
            flows.append(
                ModelFlow(
                    flow_id=model_flow_id(
                        artifact.artifact_id, artifact.revision, local_id
                    ),
                    source_element_id=model_element_id(
                        artifact.artifact_id, artifact.revision, source_ref
                    ),
                    target_element_id=model_element_id(
                        artifact.artifact_id, artifact.revision, target_ref
                    ),
                    condition=condition,
                    provenance=provenance,
                    source_local_id=local_id,
                )
            )

        process_model = ProcessModel(
            process_model_id=process_model_id(
                artifact.artifact_id, artifact.revision
            ),
            name=process_name,
            external_process_id=scope.target_process.process_id,
            external_process_revision=scope.target_process.revision,
            bpmn_artifact_id=artifact.artifact_id,
            bpmn_artifact_revision=artifact.revision,
            bpmn_internal_process_id=internal_process_id,
            elements=tuple(elements),
            flows=tuple(flows),
            provenance=provenance,
        )
        return ModelGraph(process_model=process_model)


__all__ = ["ElementTreeBpmnParser"]
