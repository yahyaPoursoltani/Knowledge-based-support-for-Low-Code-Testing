"""Framework-independent Analysis Request contract and minimal validation.

Validation here is intentionally parse-free. It checks the request envelope,
required external identities/revisions, artifact kinds, duplicates, and raw
content presence. It does not parse BPMN/Gherkin/Test content; those checks and
their artifact-level diagnostics belong to ingestion.
"""

from __future__ import annotations

from dataclasses import dataclass

from validation_service.application.errors import InvalidAnalysisRequest
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactKind,
    Diagnostic,
    ExecutionObservation,
    RawArtifact,
    TargetProcessRef,
)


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


def _is_identifier(value: object) -> bool:
    """Identities and revisions must be non-empty after whitespace removal."""
    return isinstance(value, str) and bool(value.strip())


def _is_content(value: object) -> bool:
    """Content must be text; empty text is handled by the caller."""
    return isinstance(value, str)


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

    if not _is_identifier(artifact.artifact_id):
        errors.append(f"{label}.artifact_id must be a non-empty identifier")
    if not _is_identifier(artifact.revision):
        errors.append(f"{label}.revision must be a non-empty revision")

    if not _is_content(artifact.content):
        errors.append(f"{label}.content must be text")
    elif not artifact.content:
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

    if kind_valid and kind is expected_kind and _is_identifier(artifact.artifact_id):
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
    if not isinstance(scope, AnalysisScope):
        errors.append("scope must be an AnalysisScope")
    else:
        if not _is_identifier(scope.scope_id):
            errors.append("scope.scope_id must be a non-empty identifier")
        target = scope.target_process
        if not isinstance(target, TargetProcessRef):
            errors.append("scope.target_process must be a TargetProcessRef")
        else:
            if not _is_identifier(target.process_id):
                errors.append(
                    "scope.target_process.process_id must be a non-empty identifier"
                )
            if not _is_identifier(target.revision):
                errors.append(
                    "scope.target_process.revision must be a non-empty revision"
                )

    _validate_artifact(
        request.bpmn,
        expected_kind=ArtifactKind.BPMN,
        label="bpmn",
        require_content=True,
        errors=errors,
        diagnostics=diagnostics,
        seen=seen,
    )

    scenarios = request.scenarios
    if not isinstance(scenarios, (tuple, list)):
        errors.append("scenarios must be a collection")
    else:
        for index, scenario in enumerate(scenarios):
            _validate_artifact(
                scenario,
                expected_kind=ArtifactKind.SCENARIO,
                label=f"scenarios[{index}]",
                require_content=False,
                errors=errors,
                diagnostics=diagnostics,
                seen=seen,
            )

    test_cases = request.test_cases
    if not isinstance(test_cases, (tuple, list)):
        errors.append("test_cases must be a collection")
    else:
        for index, test_case in enumerate(test_cases):
            _validate_artifact(
                test_case,
                expected_kind=ArtifactKind.TEST_CASE,
                label=f"test_cases[{index}]",
                require_content=False,
                errors=errors,
                diagnostics=diagnostics,
                seen=seen,
            )

    test_revisions: dict[str, set[str]] = {}
    for test_case in test_cases if isinstance(test_cases, (tuple, list)) else ():
        if (
            isinstance(test_case, RawArtifact)
            and isinstance(test_case.kind, ArtifactKind)
            and test_case.kind is ArtifactKind.TEST_CASE
            and _is_identifier(test_case.artifact_id)
            and _is_identifier(test_case.revision)
        ):
            test_revisions.setdefault(test_case.artifact_id, set()).add(
                test_case.revision
            )

    observations = request.execution_observations
    if not isinstance(observations, (tuple, list)):
        errors.append("execution_observations must be a collection")
    else:
        observation_ids: set[str] = set()
        for index, observation in enumerate(observations):
            label = f"execution_observations[{index}]"
            if not isinstance(observation, ExecutionObservation):
                errors.append(f"{label} must be an ExecutionObservation")
                continue

            fields = (
                observation.observation_id,
                observation.test_id,
                observation.test_revision,
                observation.revision,
                observation.content,
            )
            if not all(_is_content(value) for value in fields):
                errors.append(f"{label} fields must all be text")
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
                if not _is_identifier(value)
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
                        message=(
                            f"duplicate execution observation "
                            f"{observation.observation_id}"
                        ),
                        artifact_kind=ArtifactKind.EXECUTION_OBSERVATION,
                        artifact_id=observation.observation_id,
                        revision=observation.revision,
                    )
                )
                continue
            observation_ids.add(observation.observation_id)

            if observation.test_id not in test_revisions:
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
            elif observation.test_revision not in test_revisions[observation.test_id]:
                diagnostics.append(
                    Diagnostic(
                        code="execution_observation_test_revision_mismatch",
                        message=(
                            f"{label} references test {observation.test_id!r} "
                            f"revision {observation.test_revision!r}, which is not "
                            "a supplied revision of that test"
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
