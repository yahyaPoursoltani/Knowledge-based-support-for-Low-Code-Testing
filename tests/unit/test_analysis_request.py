"""Parse-free request validation tests."""

import pytest

from validation_service.application.errors import InvalidAnalysisRequest
from validation_service.application.request import (
    AnalysisRequest,
    ExecutionObservation,
    RawArtifact,
    validate_analysis_request,
)
from validation_service.domain.artifacts import AnalysisScope, ArtifactKind, TargetProcessRef


def _artifact(
    kind: ArtifactKind,
    artifact_id: str,
    revision: str = "r1",
    content: str = "content",
) -> RawArtifact:
    return RawArtifact(kind=kind, artifact_id=artifact_id, revision=revision, content=content)


def _request(
    *,
    scope: AnalysisScope | None = None,
    bpmn: RawArtifact | None = None,
    scenarios: tuple[RawArtifact, ...] | None = None,
    test_cases: tuple[RawArtifact, ...] | None = None,
    observations: tuple[ExecutionObservation, ...] = (),
) -> AnalysisRequest:
    return AnalysisRequest(
        scope=scope or AnalysisScope("scope-1", TargetProcessRef("process-1", "r1")),
        bpmn=bpmn or _artifact(ArtifactKind.BPMN, "bpmn-1", content="<bpmn/>"),
        scenarios=scenarios
        if scenarios is not None
        else (_artifact(ArtifactKind.SCENARIO, "S1", content="Scenario: S1"),),
        test_cases=test_cases
        if test_cases is not None
        else (_artifact(ArtifactKind.TEST_CASE, "T1", content='{"name": "T1"}'),),
        execution_observations=observations,
    )


def test_valid_minimal_request() -> None:
    validation = validate_analysis_request(_request())

    assert validation.is_valid
    assert validation.errors == ()


def test_missing_scope_target_and_bpmn_metadata_are_fatal() -> None:
    request = _request(
        scope=AnalysisScope("", TargetProcessRef("", "")),
        bpmn=_artifact(ArtifactKind.BPMN, "", "", content=""),
    )

    validation = validate_analysis_request(request)

    assert not validation.is_valid
    assert any("scope.scope_id" in error for error in validation.errors)
    assert any("target_process.process_id" in error for error in validation.errors)
    assert any("target_process.revision" in error for error in validation.errors)
    assert any("bpmn.artifact_id" in error for error in validation.errors)
    assert any("bpmn.revision" in error for error in validation.errors)
    assert any("bpmn.content" in error for error in validation.errors)


def test_duplicate_artifact_identity_is_fatal() -> None:
    request = _request(
        scenarios=(
            _artifact(ArtifactKind.SCENARIO, "S1", revision="r1"),
            _artifact(ArtifactKind.SCENARIO, "S1", revision="r2"),
        )
    )

    validation = validate_analysis_request(request)

    assert not validation.is_valid
    assert any("duplicate artifact identity" in error for error in validation.errors)


def test_external_process_and_bpmn_artifact_identities_are_distinct() -> None:
    request = _request(bpmn=_artifact(ArtifactKind.BPMN, "file-1", content="<bpmn/>"))

    validation = validate_analysis_request(request)

    assert validation.is_valid
    assert request.bpmn.artifact_id == "file-1"
    assert request.scope.target_process.process_id == "process-1"


def test_invalid_artifact_kind_is_fatal() -> None:
    request = _request(scenarios=(_artifact("wrong-kind", "S1"),))  # type: ignore[arg-type]

    validation = validate_analysis_request(request)

    assert not validation.is_valid
    assert any("scenarios[0].kind" in error for error in validation.errors)


def test_missing_scenario_content_is_a_non_fatal_diagnostic() -> None:
    request = _request(scenarios=(_artifact(ArtifactKind.SCENARIO, "S1", content=""),))

    validation = validate_analysis_request(request)

    assert validation.is_valid
    assert len(validation.diagnostics) == 1
    assert validation.diagnostics[0].code == "missing_artifact_content"
    assert validation.diagnostics[0].artifact_id == "S1"


def test_missing_scenario_identity_is_fatal() -> None:
    request = _request(scenarios=(_artifact(ArtifactKind.SCENARIO, "", revision=""),))

    validation = validate_analysis_request(request)

    assert not validation.is_valid
    assert any("scenarios[0].artifact_id" in error for error in validation.errors)
    assert any("scenarios[0].revision" in error for error in validation.errors)


def test_unknown_observation_test_is_a_diagnostic() -> None:
    request = _request(
        observations=(
            ExecutionObservation(
                observation_id="O1",
                test_id="not-declared",
                test_revision="r1",
                revision="r1",
                content="{}",
            ),
        )
    )

    validation = validate_analysis_request(request)

    assert validation.is_valid
    assert [diagnostic.code for diagnostic in validation.diagnostics] == [
        "unknown_test_for_observation"
    ]


def test_incomplete_observation_is_a_diagnostic() -> None:
    request = _request(
        observations=(
            ExecutionObservation(
                observation_id="O1",
                test_id="T1",
                test_revision="",
                revision="",
                content="",
            ),
        )
    )

    validation = validate_analysis_request(request)

    assert validation.is_valid
    assert [diagnostic.code for diagnostic in validation.diagnostics] == [
        "incomplete_execution_observation"
    ]


def test_require_valid_raises_for_fatal_errors() -> None:
    validation = validate_analysis_request(
        _request(scope=AnalysisScope("", TargetProcessRef("P", "r1")))
    )

    with pytest.raises(InvalidAnalysisRequest) as raised:
        validation.require_valid()

    assert raised.value.errors == validation.errors


def test_empty_scenario_and_test_lists_are_structurally_valid() -> None:
    validation = validate_analysis_request(_request(scenarios=(), test_cases=()))

    assert validation.is_valid


def test_execution_observation_revision_mismatch_is_a_diagnostic() -> None:
    request = _request(
        observations=(
            ExecutionObservation(
                observation_id="O1",
                test_id="T1",
                test_revision="r2",
                revision="r1",
                content='{"outcome": "passed"}',
            ),
        )
    )

    validation = validate_analysis_request(request)

    assert validation.is_valid
    assert [diagnostic.code for diagnostic in validation.diagnostics] == [
        "execution_observation_test_revision_mismatch"
    ]


def test_non_text_scenario_content_is_a_contract_failure() -> None:
    request = _request(
        scenarios=(
            _artifact(ArtifactKind.SCENARIO, "S1", content=None),  # type: ignore[arg-type]
        )
    )

    validation = validate_analysis_request(request)

    assert not validation.is_valid
    assert any("scenarios[0].content must be text" in error for error in validation.errors)


def test_non_text_observation_fields_are_contract_failures() -> None:
    request = _request(
        observations=(
            ExecutionObservation(
                observation_id="O1",
                test_id="T1",
                test_revision="r1",
                revision="r1",
                content=None,  # type: ignore[arg-type]
            ),
        )
    )

    validation = validate_analysis_request(request)

    assert not validation.is_valid
    assert any("must all be text" in error for error in validation.errors)


def test_whitespace_only_identities_and_revisions_are_rejected() -> None:
    request = _request(
        scope=AnalysisScope("  ", TargetProcessRef(" ", "\t")),
        bpmn=_artifact(ArtifactKind.BPMN, "  ", " ", content="<bpmn/>"),
    )

    validation = validate_analysis_request(request)

    assert not validation.is_valid
    assert any("scope.scope_id" in error for error in validation.errors)
    assert any("target_process.process_id" in error for error in validation.errors)
    assert any("target_process.revision" in error for error in validation.errors)
    assert any("bpmn.artifact_id" in error for error in validation.errors)
    assert any("bpmn.revision" in error for error in validation.errors)
