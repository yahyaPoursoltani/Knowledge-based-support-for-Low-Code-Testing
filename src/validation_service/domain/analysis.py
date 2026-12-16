"""Pure analysis records for candidates, findings, evidence, and assessments.

Step 1 defines records only. It does not execute queries, derive evidence,
perform validation assessments, detect MBTT, or materialise validation links.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from validation_service.domain.artifacts import ArtifactState, Diagnostic, Provenance


class AssessmentOutcome(StrEnum):
    """Explicit assessment outcome; final vocabulary is deferred."""

    NOT_ASSESSED = "not_assessed"


class AnalysisOutcome(StrEnum):
    """Program-level outcome, distinct from scientific validation."""

    COMPLETED = "completed"
    INPUT_FAILURE = "input_failure"
    EXECUTION_FAILURE = "execution_failure"


@dataclass(frozen=True, slots=True)
class CandidateRelationship:
    """A pre-analysis hypothesis that a test may be relevant to a scenario."""

    scenario_id: str
    scenario_revision: str
    test_id: str
    test_revision: str
    basis: str
    provenance: tuple[Provenance, ...] = ()


@dataclass(frozen=True, slots=True)
class StructuralFinding:
    """A model-grounded structural finding; not semantic validation."""

    scenario_id: str
    scenario_revision: str
    test_id: str
    test_revision: str
    model_element_ids: tuple[str, ...]
    mapping_ids: tuple[str, ...]
    basis: str
    provenance: tuple[Provenance, ...]


@dataclass(frozen=True, slots=True)
class QueryFinding:
    """A read-only graph-query finding for one scenario/test pair.

    Empty ID tuples represent an empty finding. They do not represent absence
    of representation, traceability, evidence, or validation.
    """

    finding_id: str
    query_name: str
    query_version: str
    ukg_version_id: str
    scenario_id: str
    test_id: str
    scenario_step_ids: tuple[str, ...]
    model_element_ids: tuple[str, ...]
    test_step_ids: tuple[str, ...]
    assertion_ids: tuple[str, ...]
    mapping_ids: tuple[str, ...]
    provenance: tuple[Provenance, ...]
    scenario_revision: str = ""
    test_revision: str = ""
    basis: str = ""


@dataclass(frozen=True, slots=True)
class EvidenceCandidate:
    """Provisional behavioural evidence derived from graph findings.

    Sufficiency is not encoded here; a separate validation assessment decides it.
    """

    evidence_id: str
    scenario_id: str
    scenario_revision: str
    test_id: str
    test_revision: str
    source_finding_ids: tuple[str, ...]
    basis: str
    description: str
    provenance: tuple[Provenance, ...]


@dataclass(frozen=True, slots=True)
class StructuralTraceabilityResult:
    """Typed output of the structural traceability stage."""

    query_findings: tuple[QueryFinding, ...]
    structural_findings: tuple[StructuralFinding, ...]
    evidence_candidates: tuple[EvidenceCandidate, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidationAssessment:
    """An analytical conclusion; V0 supports only explicit not_assessed."""

    scenario_id: str
    scenario_revision: str
    outcome: AssessmentOutcome
    candidate_test_ids: tuple[str, ...]
    evidence_candidate_ids: tuple[str, ...]
    explanation: str


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    """Immutable analysis output with findings and assessments kept distinct.

    ``outcome`` describes whether the program completed; it never means that a
    scenario was scientifically validated.
    """

    run_id: str
    scope_id: str
    outcome: AnalysisOutcome
    analysis_method_version: str
    ukg_version_id: str | None = None
    ukg_state_key: str | None = None
    candidates: tuple[CandidateRelationship, ...] = ()
    structural_findings: tuple[StructuralFinding, ...] = ()
    query_findings: tuple[QueryFinding, ...] = ()
    evidence_candidates: tuple[EvidenceCandidate, ...] = ()
    assessments: tuple[ValidationAssessment, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    limitations: tuple[str, ...] = ()
    artifact_states: tuple[ArtifactState, ...] = ()


__all__ = [
    "AnalysisOutcome",
    "AnalysisResult",
    "AssessmentOutcome",
    "CandidateRelationship",
    "EvidenceCandidate",
    "QueryFinding",
    "StructuralFinding",
    "StructuralTraceabilityResult",
    "ValidationAssessment",
]
