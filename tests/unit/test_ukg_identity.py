"""Content-hash and UKG state-identity tests."""

from __future__ import annotations

import inspect

import pytest

from validation_service.application.request import (
    AnalysisRequest,
    ExecutionObservation,
    RawArtifact,
)
from validation_service.application.ukg_identity import (
    compute_ukg_state_key,
    sha256_content_hash,
)
from validation_service.domain.analysis import AnalysisOutcome, AnalysisResult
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
    scope_id: str = "scope-1",
    process_id: str = "process-1",
    process_revision: str = "r1",
    bpmn_content: str = "<bpmn/>",
    bpmn_revision: str = "r1",
    scenario_content: str = "Scenario: S1",
    scenario_revision: str = "r1",
    test_content: str = '{"name": "T1"}',
    test_revision: str = "r1",
    scenarios: tuple[RawArtifact, ...] | None = None,
    test_cases: tuple[RawArtifact, ...] | None = None,
    observations: tuple[ExecutionObservation, ...] = (),
) -> AnalysisRequest:
    return AnalysisRequest(
        scope=AnalysisScope(
            scope_id,
            TargetProcessRef(process_id, process_revision),
        ),
        bpmn=_artifact(ArtifactKind.BPMN, "bpmn-1", bpmn_revision, bpmn_content),
        scenarios=scenarios
        if scenarios is not None
        else (
            _artifact(ArtifactKind.SCENARIO, "S1", scenario_revision, scenario_content),
        ),
        test_cases=test_cases
        if test_cases is not None
        else (
            _artifact(ArtifactKind.TEST_CASE, "T1", test_revision, test_content),
        ),
        execution_observations=observations,
    )


def test_content_hash_is_exact_sha256_of_utf8_content() -> None:
    assert sha256_content_hash("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_content_hash_preserves_meaningful_whitespace() -> None:
    assert sha256_content_hash("a b") != sha256_content_hash("a  b")


def test_state_key_is_stable_for_artifact_collection_order() -> None:
    scenario_a = _artifact(ArtifactKind.SCENARIO, "S1", content="Scenario: A")
    scenario_b = _artifact(ArtifactKind.SCENARIO, "S2", content="Scenario: B")
    test_a = _artifact(ArtifactKind.TEST_CASE, "T1", content='{"name": "A"}')
    test_b = _artifact(ArtifactKind.TEST_CASE, "T2", content='{"name": "B"}')
    obs_a = ExecutionObservation("O1", "T1", "r1", "r1", '{"outcome": "passed"}')
    obs_b = ExecutionObservation("O2", "T2", "r1", "r1", '{"outcome": "failed"}')

    first = _request(
        scenarios=(scenario_a, scenario_b),
        test_cases=(test_a, test_b),
        observations=(obs_a, obs_b),
    )
    reversed_collections = _request(
        scenarios=(scenario_b, scenario_a),
        test_cases=(test_b, test_a),
        observations=(obs_b, obs_a),
    )

    assert compute_ukg_state_key(first, "construction-v1") == compute_ukg_state_key(
        reversed_collections, "construction-v1"
    )


def test_changed_content_under_same_identity_and_revision_changes_key() -> None:
    first = _request(scenario_content="Scenario: approved")
    second = _request(scenario_content="Scenario: rejected")

    assert compute_ukg_state_key(first, "construction-v1") != compute_ukg_state_key(
        second, "construction-v1"
    )


def test_changed_artifact_revision_changes_key() -> None:
    first = _request(scenario_revision="r1")
    second = _request(scenario_revision="r2")

    assert compute_ukg_state_key(first, "construction-v1") != compute_ukg_state_key(
        second, "construction-v1"
    )


def test_changed_scope_or_target_process_changes_key() -> None:
    base = compute_ukg_state_key(_request(), "construction-v1")

    assert compute_ukg_state_key(_request(scope_id="scope-2"), "construction-v1") != base
    assert compute_ukg_state_key(_request(process_id="process-2"), "construction-v1") != base
    assert (
        compute_ukg_state_key(_request(process_revision="r2"), "construction-v1") != base
    )


def test_changed_construction_version_changes_key() -> None:
    request = _request()

    assert compute_ukg_state_key(request, "construction-v1") != compute_ukg_state_key(
        request, "construction-v2"
    )


def test_analysis_method_version_does_not_change_ukg_state_key() -> None:
    request = _request()
    first_key = compute_ukg_state_key(request, "construction-v1")
    result = AnalysisResult(
        run_id="run-1",
        scope_id=request.scope.scope_id,
        outcome=AnalysisOutcome.COMPLETED,
        analysis_method_version="analysis-v2",
        ukg_state_key=first_key,
    )

    assert result.analysis_method_version == "analysis-v2"
    assert compute_ukg_state_key(request, "construction-v1") == result.ukg_state_key
    assert "analysis_method_version" not in inspect.signature(
        compute_ukg_state_key
    ).parameters


def test_optional_execution_observation_affects_state_key() -> None:
    without_observation = _request()
    with_observation = _request(
        observations=(ExecutionObservation("O1", "T1", "r1", "r1", "{}"),)
    )

    assert compute_ukg_state_key(
        without_observation, "construction-v1"
    ) != compute_ukg_state_key(with_observation, "construction-v1")


def test_changed_observation_content_affects_state_key() -> None:
    passed = _request(
        observations=(
            ExecutionObservation("O1", "T1", "r1", "r1", '{"outcome": "passed"}'),
        )
    )
    failed = _request(
        observations=(
            ExecutionObservation("O1", "T1", "r1", "r1", '{"outcome": "failed"}'),
        )
    )

    assert compute_ukg_state_key(passed, "construction-v1") != compute_ukg_state_key(
        failed, "construction-v1"
    )


def test_duplicate_observation_identity_is_order_independent() -> None:
    first = ExecutionObservation("O1", "T1", "r1", "r1", '{"value": 1}')
    second = ExecutionObservation("O1", "T1", "r1", "r1", '{"value": 2}')

    forward = _request(observations=(first, second))
    reverse = _request(observations=(second, first))

    assert compute_ukg_state_key(forward, "construction-v1") == compute_ukg_state_key(
        reverse, "construction-v1"
    )


def test_empty_text_scenario_content_is_usable_for_state_identity() -> None:
    request = _request(scenario_content="")

    key = compute_ukg_state_key(request, "construction-v1")

    assert len(key) == 64


def test_changed_bpmn_content_changes_key_despite_same_revision() -> None:
    first = _request(bpmn_content="<bpmn/>")
    second = _request(bpmn_content="<bpmn><!--changed--></bpmn>")

    assert compute_ukg_state_key(first, "construction-v1") != compute_ukg_state_key(
        second, "construction-v1"
    )


def test_state_key_is_a_sha256_hex_digest() -> None:
    key = compute_ukg_state_key(_request(), "construction-v1")

    assert len(key) == 64
    assert int(key, 16) >= 0


def test_empty_construction_version_is_rejected() -> None:
    with pytest.raises(ValueError):
        compute_ukg_state_key(_request(), "")
