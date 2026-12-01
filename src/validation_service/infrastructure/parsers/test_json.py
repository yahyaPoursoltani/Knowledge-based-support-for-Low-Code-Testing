"""Minimal temporary Test Case JSON parser.

Accepted format (temporary, not the final Camunda/CPT contract):

{
  "name": "Eligibility and approval",
  "steps": ["complete eligibility", {"id": "local-1", "action": "submit"}],
  "assertions": ["outcome is approved", {"id": "a1", "expression": "approved"}],
  "inputs": ["applicant=eligible"],
  "preconditions": ["customer is active"]
}

Missing ``steps``/``assertions``/``inputs``/``preconditions`` default to empty.
Unknown top-level fields are ignored. Steps and assertions may be strings or
objects with an ``action``/``expression`` plus optional local ``id``.
"""

from __future__ import annotations

import json
from typing import Any

from validation_service.domain.artifacts import (
    ArtifactIdentity,
    ArtifactKind,
    Provenance,
    RawArtifact,
)
from validation_service.domain.graph import Assertion, TestCase, TestStep
from validation_service.domain.hashing import sha256_content_hash
from validation_service.ingestion.contracts import ArtifactParseError
from validation_service.ingestion.identities import assertion_id, test_step_id


def _string_list(value: Any, field: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ArtifactParseError(
            "invalid_test_json", f"{field} must be a list of strings"
        )
    result: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ArtifactParseError(
                "invalid_test_json", f"{field} must contain non-empty strings"
            )
        result.append(item.strip())
    return tuple(result)


def _parse_steps(
    value: Any, artifact: RawArtifact, provenance: Provenance
) -> tuple[TestStep, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ArtifactParseError("invalid_test_json", "steps must be a list")
    steps: list[TestStep] = []
    for index, item in enumerate(value):
        source_id: str | None = None
        if isinstance(item, str):
            action = item.strip()
        elif isinstance(item, dict):
            raw_action = item.get("action")
            action = raw_action.strip() if isinstance(raw_action, str) else ""
            raw_id = item.get("id")
            source_id = raw_id if isinstance(raw_id, str) and raw_id.strip() else None
        else:
            raise ArtifactParseError(
                "invalid_test_json", "steps must be strings or objects"
            )
        if not action:
            raise ArtifactParseError(
                "invalid_test_json", f"steps[{index}] has no action"
            )
        steps.append(
            TestStep(
                step_id=test_step_id(
                    artifact.artifact_id, artifact.revision, index
                ),
                position=index,
                action=action,
                provenance=provenance,
                source_local_id=source_id,
            )
        )
    return tuple(steps)


def _parse_assertions(
    value: Any, artifact: RawArtifact, provenance: Provenance
) -> tuple[Assertion, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ArtifactParseError("invalid_test_json", "assertions must be a list")
    assertions: list[Assertion] = []
    for index, item in enumerate(value):
        source_id: str | None = None
        if isinstance(item, str):
            expression = item.strip()
        elif isinstance(item, dict):
            raw_expression = item.get("expression")
            expression = (
                raw_expression.strip() if isinstance(raw_expression, str) else ""
            )
            raw_id = item.get("id")
            source_id = raw_id if isinstance(raw_id, str) and raw_id.strip() else None
        else:
            raise ArtifactParseError(
                "invalid_test_json", "assertions must be strings or objects"
            )
        if not expression:
            raise ArtifactParseError(
                "invalid_test_json", f"assertions[{index}] has no expression"
            )
        assertions.append(
            Assertion(
                assertion_id=assertion_id(
                    artifact.artifact_id, artifact.revision, index
                ),
                expression=expression,
                provenance=provenance,
                source_local_id=source_id,
            )
        )
    return tuple(assertions)


class JsonTestCaseParser:
    """Parse the temporary Test Case JSON format."""

    def parse(self, artifact: RawArtifact) -> TestCase:
        """Return a TestCase or raise ``ArtifactParseError``."""
        if artifact.kind is not ArtifactKind.TEST_CASE:
            raise ArtifactParseError("invalid_artifact_kind", "artifact is not a test case")
        if not artifact.content:
            raise ArtifactParseError("empty_test_content", "test content is empty")
        try:
            payload = json.loads(artifact.content)
        except json.JSONDecodeError as exc:
            raise ArtifactParseError("malformed_test_json", str(exc)) from exc
        if not isinstance(payload, dict):
            raise ArtifactParseError("invalid_test_json", "test definition must be an object")

        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ArtifactParseError("missing_test_name", "test definition has no name")

        provenance = Provenance(
            artifact=ArtifactIdentity(
                ArtifactKind.TEST_CASE, artifact.artifact_id, artifact.revision
            ),
            content_hash=sha256_content_hash(artifact.content),
        )
        return TestCase(
            test_id=artifact.artifact_id,
            revision=artifact.revision,
            name=name.strip(),
            steps=_parse_steps(payload.get("steps"), artifact, provenance),
            assertions=_parse_assertions(
                payload.get("assertions"), artifact, provenance
            ),
            executions=(),
            provenance=provenance,
            inputs=_string_list(payload.get("inputs"), "inputs"),
            preconditions=_string_list(
                payload.get("preconditions"), "preconditions"
            ),
        )


__all__ = ["JsonTestCaseParser"]
