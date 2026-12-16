"""V0 Validation Assessment stage."""

from __future__ import annotations

from validation_service.domain.analysis import (
    AssessmentOutcome,
    CandidateRelationship,
    EvidenceCandidate,
    ValidationAssessment,
)
from validation_service.domain.graph import Scenario

NOT_ASSESSED_EXPLANATION = (
    "Requirements validation was not assessed in V0; structural findings and "
    "provisional evidence candidates are not validation conclusions."
)


class ValidationAssessmentStage:
    """Emit explicit not-assessed V0 assessment per represented Scenario."""

    def assess(
        self,
        *,
        scenarios: tuple[Scenario, ...],
        candidates: tuple[CandidateRelationship, ...],
        evidence_candidates: tuple[EvidenceCandidate, ...],
    ) -> tuple[ValidationAssessment, ...]:
        assessments: list[ValidationAssessment] = []
        for scenario in sorted(
            scenarios,
            key=lambda item: (item.scenario_id, item.revision),
        ):
            candidate_test_ids = tuple(
                sorted(
                    {
                        candidate.test_id
                        for candidate in candidates
                        if candidate.scenario_id == scenario.scenario_id
                        and candidate.scenario_revision == scenario.revision
                    }
                )
            )
            evidence_candidate_ids = tuple(
                sorted(
                    {
                        evidence.evidence_id
                        for evidence in evidence_candidates
                        if evidence.scenario_id == scenario.scenario_id
                        and evidence.scenario_revision == scenario.revision
                    }
                )
            )
            assessments.append(
                ValidationAssessment(
                    scenario_id=scenario.scenario_id,
                    scenario_revision=scenario.revision,
                    outcome=AssessmentOutcome.NOT_ASSESSED,
                    candidate_test_ids=candidate_test_ids,
                    evidence_candidate_ids=evidence_candidate_ids,
                    explanation=NOT_ASSESSED_EXPLANATION,
                )
            )
        return tuple(assessments)


__all__ = ["NOT_ASSESSED_EXPLANATION", "ValidationAssessmentStage"]
