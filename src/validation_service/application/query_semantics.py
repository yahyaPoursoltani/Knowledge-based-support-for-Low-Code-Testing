"""Pure shared semantics for the predefined V0 analytical query."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable

from validation_service.application.ports.analysis import (
    ScenarioTestCorrespondenceQuery,
)
from validation_service.domain.analysis import QueryFinding
from validation_service.domain.artifacts import Provenance

# Explicit V0 type qualification based on the existing supported BPMN subset.
ACTIVITY_MODEL_ELEMENT_TYPES = frozenset(
    {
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
)
OUTCOME_MODEL_ELEMENT_TYPES = frozenset(
    {
        "endEvent",
        "intermediateThrowEvent",
    }
)


def provenance_sort_key(
    provenance: Provenance,
) -> tuple[str, str, str, str, str, str]:
    """Return the stable key used to order and deduplicate provenance records."""
    artifact = provenance.artifact
    return (
        artifact.kind.value,
        artifact.artifact_id,
        artifact.revision,
        provenance.content_hash,
        provenance.external_process_id or "",
        provenance.bpmn_internal_process_id or "",
    )


def unique_sorted_provenance(
    provenances: Iterable[Provenance],
) -> tuple[Provenance, ...]:
    """Return deduplicated provenance in deterministic order."""
    return tuple(sorted(set(provenances), key=provenance_sort_key))


def unique_in_order(values: Iterable[str]) -> tuple[str, ...]:
    """Return non-empty identifiers deduplicated while preserving first order."""
    return tuple(dict.fromkeys(values))


def query_finding_id(
    *,
    query: ScenarioTestCorrespondenceQuery,
    scenario_id: str,
    scenario_revision: str,
    test_id: str,
    test_revision: str,
    scenario_step_ids: tuple[str, ...],
    model_element_ids: tuple[str, ...],
    test_step_ids: tuple[str, ...],
    assertion_ids: tuple[str, ...],
    mapping_ids: tuple[str, ...],
) -> str:
    """Return the deterministic finding identity shared by query adapters."""
    payload = {
        "query_name": query.query_name,
        "query_version": query.query_version,
        "ukg_version_id": query.ukg_version_id,
        "basis": query.basis,
        "scenario_id": scenario_id,
        "scenario_revision": scenario_revision,
        "test_id": test_id,
        "test_revision": test_revision,
        "scenario_step_ids": list(scenario_step_ids),
        "model_element_ids": list(model_element_ids),
        "test_step_ids": list(test_step_ids),
        "assertion_ids": list(assertion_ids),
        "mapping_ids": list(mapping_ids),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"qf-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"


def query_finding_sort_key(finding: QueryFinding) -> tuple[object, ...]:
    """Return the stable ordering key shared by query adapters."""
    return (
        finding.scenario_id,
        finding.scenario_revision,
        finding.test_id,
        finding.test_revision,
        finding.scenario_step_ids,
        finding.model_element_ids,
        finding.test_step_ids,
        finding.assertion_ids,
        finding.mapping_ids,
        finding.finding_id,
    )


__all__ = [
    "ACTIVITY_MODEL_ELEMENT_TYPES",
    "OUTCOME_MODEL_ELEMENT_TYPES",
    "provenance_sort_key",
    "query_finding_id",
    "query_finding_sort_key",
    "unique_in_order",
    "unique_sorted_provenance",
]
