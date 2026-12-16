"""Structural Traceability stage: consumes the read-only query port once."""

from __future__ import annotations

import hashlib
import json

from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
    AnalyticalQueryError,
    ReadOnlyAnalyticalQueryPort,
    ScenarioTestCorrespondenceQuery,
)
from validation_service.domain.analysis import (
    EvidenceCandidate,
    QueryFinding,
    StructuralFinding,
    StructuralTraceabilityResult,
)
from validation_service.domain.artifacts import Provenance
from validation_service.domain.graph import UkgGraph

EVIDENCE_DESCRIPTION = (
    "Provisional structural connectivity derived from explicit fixture query "
    "findings; not evidence sufficiency or a validation conclusion."
)


def _provenance_key(provenance: Provenance) -> tuple[str, str, str, str, str, str]:
    artifact = provenance.artifact
    return (
        artifact.kind.value,
        artifact.artifact_id,
        artifact.revision,
        provenance.content_hash,
        provenance.external_process_id or "",
        provenance.bpmn_internal_process_id or "",
    )


def _unique_sorted_provenance(
    provenances: list[Provenance] | tuple[Provenance, ...],
) -> tuple[Provenance, ...]:
    return tuple(sorted(set(provenances), key=_provenance_key))


def _evidence_id(
    *,
    scenario_id: str,
    scenario_revision: str,
    test_id: str,
    test_revision: str,
    basis: str,
    source_finding_ids: tuple[str, ...],
) -> str:
    payload = {
        "scenario_id": scenario_id,
        "scenario_revision": scenario_revision,
        "test_id": test_id,
        "test_revision": test_revision,
        "basis": basis,
        "source_finding_ids": list(source_finding_ids),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"evidence-{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"


def _structural_finding_sort_key(finding: StructuralFinding) -> tuple[object, ...]:
    return (
        finding.scenario_id,
        finding.scenario_revision,
        finding.test_id,
        finding.test_revision,
        finding.model_element_ids,
        finding.mapping_ids,
        finding.basis,
    )


def _evidence_sort_key(evidence: EvidenceCandidate) -> tuple[object, ...]:
    return (
        evidence.scenario_id,
        evidence.scenario_revision,
        evidence.test_id,
        evidence.test_revision,
        evidence.basis,
        evidence.evidence_id,
    )


def _validate_query_findings(
    query_findings: tuple[QueryFinding, ...],
    *,
    ukg: UkgGraph,
) -> None:
    for finding in query_findings:
        if finding.ukg_version_id != ukg.version.version_id:
            raise AnalyticalQueryError(
                f"query finding {finding.finding_id!r} references a different UKG version"
            )
        if not finding.scenario_revision or not finding.test_revision:
            raise AnalyticalQueryError(
                f"query finding {finding.finding_id!r} has missing scenario/test revision metadata"
            )
        if not finding.basis:
            raise AnalyticalQueryError(
                f"query finding {finding.finding_id!r} has missing mapping basis"
            )


class StructuralTraceabilityStage:
    """Execute the predefined read-only query once and derive stage records."""

    def __init__(
        self,
        *,
        query_port: ReadOnlyAnalyticalQueryPort,
    ) -> None:
        self._query_port = query_port

    def analyze(
        self,
        *,
        ukg: UkgGraph,
    ) -> StructuralTraceabilityResult:
        query = ScenarioTestCorrespondenceQuery(
            query_name=SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
            query_version=SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
            ukg_version_id=ukg.version.version_id,
            basis=STRUCTURAL_QUERY_BASIS,
        )
        query_findings = self._query_port.execute(query, ukg=ukg)
        _validate_query_findings(query_findings, ukg=ukg)

        structural_findings = tuple(
            sorted(
                (
                    StructuralFinding(
                        scenario_id=finding.scenario_id,
                        scenario_revision=finding.scenario_revision,
                        test_id=finding.test_id,
                        test_revision=finding.test_revision,
                        model_element_ids=finding.model_element_ids,
                        mapping_ids=finding.mapping_ids,
                        basis=finding.basis,
                        provenance=finding.provenance,
                    )
                    for finding in query_findings
                    if finding.model_element_ids and finding.mapping_ids
                ),
                key=_structural_finding_sort_key,
            )
        )

        evidence_by_key: dict[
            tuple[str, str, str, str, str],
            tuple[list[str], list[Provenance], str],
        ] = {}
        for finding in query_findings:
            if not finding.model_element_ids or not finding.mapping_ids:
                continue
            key = (
                finding.scenario_id,
                finding.scenario_revision,
                finding.test_id,
                finding.test_revision,
                finding.basis,
            )
            source_ids, provenances, _ = evidence_by_key.setdefault(
                key,
                ([], [], finding.basis),
            )
            source_ids.append(finding.finding_id)
            provenances.extend(finding.provenance)

        evidence_candidates = tuple(
            sorted(
                (
                    EvidenceCandidate(
                        evidence_id=_evidence_id(
                            scenario_id=key[0],
                            scenario_revision=key[1],
                            test_id=key[2],
                            test_revision=key[3],
                            basis=key[4],
                            source_finding_ids=tuple(sorted(set(source_ids))),
                        ),
                        scenario_id=key[0],
                        scenario_revision=key[1],
                        test_id=key[2],
                        test_revision=key[3],
                        source_finding_ids=tuple(sorted(set(source_ids))),
                        basis=basis,
                        description=EVIDENCE_DESCRIPTION,
                        provenance=_unique_sorted_provenance(provenances),
                    )
                    for key, (source_ids, provenances, basis) in evidence_by_key.items()
                ),
                key=_evidence_sort_key,
            )
        )

        return StructuralTraceabilityResult(
            query_findings=query_findings,
            structural_findings=structural_findings,
            evidence_candidates=evidence_candidates,
        )


__all__ = [
    "EVIDENCE_DESCRIPTION",
    "StructuralTraceabilityStage",
]
