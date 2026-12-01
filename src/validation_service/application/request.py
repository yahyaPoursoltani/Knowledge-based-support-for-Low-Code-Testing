"""Framework-independent Analysis Request contract and minimal validation.

Validation here is intentionally parse-free. It checks the request envelope,
required external identities/revisions, artifact kinds, duplicates, and raw
content presence. It does not parse BPMN/Gherkin/Test content; those checks and
their artifact-level diagnostics belong to a later ingestion step.
"""

from __future__ import annotations

from dataclasses import dataclass

from validation_service.application.errors import InvalidAnalysisRequest
from validation_service.domain.artifacts import AnalysisScope, ArtifactKind, Diagnostic


@dataclass(frozen=True, slots=True)
class RawArtifact:
    """A supplied artifact in its native raw form, not a graph representation."""

    kind: ArtifactKind
    artifact_id: str
    revision: str
    content: str


@dataclass(frozen=True, slots=True)
class ExecutionObservation:
    """Optional externally supplied execution information for a test case."""

    observation_id: str
    test_id: str
    test_revision: str
    revision: str
    content: str


@dataclass(frozen=True, slots=True)
class AnalysisRequest:
    """Self-contained input to one analysis request.

    Callers supply raw artifacts and external identities/revisions. They do not
    supply thesis-specific graph representations or integration mappings.
    """

    scope: AnalysisScope
    bpmn: RawArtifact
    scenarios: tuple[RawArtifact, ...]
    test_cases: tuple[RawArtifact, ...]
    execution_observations: tuple[ExecutionObservation, ...] = ()
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class RequestValidation:
    """Outcome of parse-free request validation.

    ``errors`` are fatal request-envelope failures. ``diagnostics`` describe
    usable-artifact deficiencies that do not invalidate the whole request.
    """

    errors: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def is_valid(self) -> bool:
        """Return whether the request has no fatal envelope errors."""
        return not self.errors

    def require_valid(self) -> None:
        """Raise ``InvalidAnalysisRequest`` when fatal errors are present."""
        if self.errors:
            raise InvalidAnalysisRequest(self.errors)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _validate_artifact(
    artifact: RawArtifact | None,
    *,
    expected_kind: ArtifactKind,
    label: str,
    require_content: bool,
    errors: list[str],
    diagnostics: list[Diagnostic],
    seen: dict[tuple[ArtifactKind, str], str],
) -> None:
    if not isinstance(artifact, RawArtifact):
        errors.append(f"{label} must be a raw artifact")
        return

    kind = artifact.kind
    kind_valid = isinstance(kind, ArtifactKind)
    if not kind_valid:
        errors.append(f"{label}.kind is invalid")
    elif kind is not expected_kind:
        errors.append(f"{label}.kind must be {expected_kind.value}")

    if not _is_text(artifact.artifact_id):
        errors.append(f"{label}.artifact_id is required")
    if not _is_text(artifact.revision):
        errors.append(f"{label}.revision is required")

    if not _is_text(artifact.content):
        if require_content:
            errors.append(f"{label}.content is required")
        else:
            diagnostics.append(
                Diagnostic(
                    code="missing_artifact_content",
                    message=f"{label} has no raw content and cannot be analyzed",
                    artifact_kind=kind if kind_valid else None,
                    artifact_id=artifact.artifact_id or None,
                    revision=artifact.revision or None,
                )
            )

    if kind_valid and kind is expected_kind and _is_text(artifact.artifact_id):
        identity = (kind, artifact.artifact_id)
        if identity in seen:
            errors.append(
                f"duplicate artifact identity {kind.value}:{artifact.artifact_id}; "
                f"already declared as {seen[identity]}"
            )
        else:
            seen[identity] = label


def validate_analysis_request(request: AnalysisRequest) -> RequestValidation:
    """Validate the request envelope without parsing any artifact content."""
    errors: list[str] = []
    diagnostics: list[Diagnostic] = []
    seen: dict[tuple[ArtifactKind, str], str] = {}

    scope = request.scope
    if scope is None:
        errors.append("scope is required")
    else:
        if not _is_text(scope.scope_id):
            errors.append("scope.scope_id is required")
        target = scope.target_process
        if target is None:
            errors.append("scope.target_process is required")
        else:
            if not _is_text(target.process_id):
                errors.append("scope.target_process.process_id is required")
            if not _is_text(target.revision):
                errors.append("scope.target_process.revision is required")

    _validate_artifact(
        request.bpmn,
        expected_kind=ArtifactKind.BPMN,
        label="bpmn",
        require_content=True,
        errors=errors,
        diagnostics=diagnostics,
        seen=seen,
    )

    for index, scenario in enumerate(request.scenarios):
        _validate_artifact(
            scenario,
            expected_kind=ArtifactKind.SCENARIO,
            label=f"scenarios[{index}]",
            require_content=False,
            errors=errors,
            diagnostics=diagnostics,
            seen=seen,
        )

    for index, test_case in enumerate(request.test_cases):
        _validate_artifact(
            test_case,
            expected_kind=ArtifactKind.TEST_CASE,
            label=f"test_cases[{index}]",
            require_content=False,
            errors=errors,
            diagnostics=diagnostics,
            seen=seen,
        )

    test_ids = {
        test.artifact_id
        for test in request.test_cases
        if isinstance(test, RawArtifact)
        and isinstance(test.kind, ArtifactKind)
        and test.kind is ArtifactKind.TEST_CASE
        and _is_text(test.artifact_id)
    }
    observation_ids: set[str] = set()
    for index, observation in enumerate(request.execution_observations):
        label = f"execution_observations[{index}]"
        if not isinstance(observation, ExecutionObservation):
            diagnostics.append(
                Diagnostic(
                    code="invalid_execution_observation",
                    message=f"{label} is not a valid execution observation",
                )
            )
            continue
        missing = [
            field
            for field, value in (
                ("observation_id", observation.observation_id),
                ("test_id", observation.test_id),
                ("test_revision", observation.test_revision),
                ("revision", observation.revision),
                ("content", observation.content),
            )
            if not _is_text(value)
        ]
        if missing:
            diagnostics.append(
                Diagnostic(
                    code="incomplete_execution_observation",
                    message=f"{label} is missing: {', '.join(missing)}",
                    artifact_kind=ArtifactKind.EXECUTION_OBSERVATION,
                    artifact_id=observation.observation_id or None,
                    revision=observation.revision or None,
                )
            )
            continue
        if observation.observation_id in observation_ids:
            diagnostics.append(
                Diagnostic(
                    code="duplicate_execution_observation",
                    message=f"duplicate execution observation {observation.observation_id}",
                    artifact_kind=ArtifactKind.EXECUTION_OBSERVATION,
                    artifact_id=observation.observation_id,
                    revision=observation.revision,
                )
            )
            continue
        observation_ids.add(observation.observation_id)
        if observation.test_id not in test_ids:
            diagnostics.append(
                Diagnostic(
                    code="unknown_test_for_observation",
                    message=(
                        f"{label} references test {observation.test_id!r}, "
                        "which is not declared in this request"
                    ),
                    artifact_kind=ArtifactKind.EXECUTION_OBSERVATION,
                    artifact_id=observation.observation_id,
                    revision=observation.revision,
                )
            )

    return RequestValidation(errors=tuple(errors), diagnostics=tuple(diagnostics))


__all__ = [
    "AnalysisRequest",
    "ExecutionObservation",
    "RawArtifact",
    "RequestValidation",
    "validate_analysis_request",
]
