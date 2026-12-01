"""Minimal parser for optional supplied execution-observation payloads."""

from __future__ import annotations

import json

from validation_service.domain.artifacts import ExecutionObservation
from validation_service.ingestion.contracts import ArtifactParseError


class JsonExecutionObservationParser:
    """Extract an optional ``outcome`` from an observation JSON object."""

    def parse(self, observation: ExecutionObservation) -> str | None:
        """Return the supplied outcome string, or None when absent."""
        try:
            payload = json.loads(observation.content)
        except json.JSONDecodeError as exc:
            raise ArtifactParseError("malformed_execution_json", str(exc)) from exc
        if not isinstance(payload, dict):
            raise ArtifactParseError(
                "invalid_execution_json", "execution observation must be an object"
            )
        outcome = payload.get("outcome")
        return outcome if isinstance(outcome, str) else None


__all__ = ["JsonExecutionObservationParser"]
