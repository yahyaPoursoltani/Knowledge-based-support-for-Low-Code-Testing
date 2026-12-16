"""V0 Candidate Discovery placeholder stage."""

from __future__ import annotations

from validation_service.domain.analysis import CandidateRelationship
from validation_service.domain.graph import UkgGraph


class CandidateDiscoveryStage:
    """V0 placeholder: scientific candidate discovery is not implemented.

    An empty result is an unimplemented-stage placeholder, not a claim that no
    potential Scenario-Test relationships exist.
    """

    def discover(
        self,
        *,
        ukg: UkgGraph,
    ) -> tuple[CandidateRelationship, ...]:
        """Return no candidates in V0; no automatic grouping is implemented."""
        return ()


__all__ = ["CandidateDiscoveryStage"]
