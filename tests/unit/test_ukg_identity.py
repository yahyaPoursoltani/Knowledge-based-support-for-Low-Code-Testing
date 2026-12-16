"""Content-hash and UKG state-identity tests."""

from __future__ import annotations

import inspect

import pytest

from validation_service.application.request import AnalysisRequest, RawArtifact
from validation_service.application.ukg_identity import (
    UKG_CONSTRUCTION_VERSION,
    UKG_SCHEMA_VERSION,
    UKG_STATE_KEY_SCHEMA,
    build_ukg_version,
    compute_ukg_state_key,
    sha256_content_hash,
)
from validation_service.domain.analysis import AnalysisOutcome, AnalysisResult
from validation_service.domain.artifacts import AnalysisScope, ArtifactKind, TargetProcessRef
from validation_service.domain.ukg_version import (
    format_ukg_construction_version,
    parse_ukg_construction_version,
)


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
    )


def test_content_hash_is_exact_sha256_of_utf8_content() -> None:
    assert sha256_content_hash("abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_content_hash_preserves_meaningful_whitespace() -> None:
    assert sha256_content_hash("a b") != sha256_content_hash("a  b")


def test_state_key_schema_reflects_three_source_scope() -> None:
    assert UKG_STATE_KEY_SCHEMA == "ukg-state-key-v2"


def test_state_key_is_stable_for_artifact_collection_order() -> None:
    scenario_a = _artifact(ArtifactKind.SCENARIO, "S1", content="Scenario: A")
    scenario_b = _artifact(ArtifactKind.SCENARIO, "S2", content="Scenario: B")
    test_a = _artifact(ArtifactKind.TEST_CASE, "T1", content='{"name": "A"}')
    test_b = _artifact(ArtifactKind.TEST_CASE, "T2", content='{"name": "B"}')

    first = _request(
        scenarios=(scenario_a, scenario_b),
        test_cases=(test_a, test_b),
    )
    reversed_collections = _request(
        scenarios=(scenario_b, scenario_a),
        test_cases=(test_b, test_a),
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


def test_ukg_construction_version_constants() -> None:
    assert UKG_CONSTRUCTION_VERSION == "ukg-construction-v1"
    assert UKG_SCHEMA_VERSION == "ukg-schema-v0"
    assert UKG_STATE_KEY_SCHEMA == "ukg-state-key-v2"


def test_build_ukg_version_is_deterministic_and_uses_state_key_convention() -> None:
    request = _request()
    fingerprint = "a" * 64

    first = build_ukg_version(request, fixture_fingerprint=fingerprint)
    second = build_ukg_version(request, fixture_fingerprint=fingerprint)

    assert first == second
    assert first.version_id == f"ukg-{first.state_key}"
    assert len(first.state_key) == 64
    assert first.schema_version == UKG_SCHEMA_VERSION
    assert compute_ukg_state_key(request, first.construction_version) == (
        first.state_key
    )
    parts = parse_ukg_construction_version(first.construction_version)
    assert parts.base_construction_version == UKG_CONSTRUCTION_VERSION
    assert parts.schema_version == UKG_SCHEMA_VERSION
    assert parts.fixture_fingerprint == fingerprint
    assert format_ukg_construction_version(
        base_construction_version=parts.base_construction_version,
        schema_version=parts.schema_version,
        fixture_fingerprint=parts.fixture_fingerprint,
    ) == first.construction_version


def test_changed_fixture_fingerprint_changes_version_identity() -> None:
    request = _request()
    first = build_ukg_version(request, fixture_fingerprint="a" * 64)
    second = build_ukg_version(request, fixture_fingerprint="b" * 64)

    assert first.construction_version != second.construction_version
    assert first.state_key != second.state_key
    assert first.version_id != second.version_id


def test_changed_schema_version_changes_version_identity() -> None:
    request = _request()
    first = build_ukg_version(request, fixture_fingerprint="a" * 64)
    second = build_ukg_version(
        request,
        fixture_fingerprint="a" * 64,
        schema_version="ukg-schema-v1",
    )

    assert first.construction_version != second.construction_version
    assert first.state_key != second.state_key
    assert second.schema_version == "ukg-schema-v1"


@pytest.mark.parametrize(
    "fingerprint",
    ["", "a" * 63, "a" * 65, "A" * 64, "g" * 64, "not-a-fingerprint"],
)
def test_invalid_fixture_fingerprint_is_rejected(fingerprint: str) -> None:
    with pytest.raises(ValueError):
        build_ukg_version(_request(), fixture_fingerprint=fingerprint)


def test_malformed_or_noncanonical_construction_version_is_rejected() -> None:
    canonical = format_ukg_construction_version(
        base_construction_version=UKG_CONSTRUCTION_VERSION,
        schema_version=UKG_SCHEMA_VERSION,
        fixture_fingerprint="a" * 64,
    )
    noncanonical = canonical.replace('"fixture_fingerprint":"', '"fixture_fingerprint": "')

    with pytest.raises(ValueError):
        parse_ukg_construction_version("not-a-construction-version")
    with pytest.raises(ValueError):
        parse_ukg_construction_version(noncanonical)
    with pytest.raises(ValueError):
        parse_ukg_construction_version(
            canonical.replace('"fixture_fingerprint"', '"extra":"x","fixture_fingerprint"')
        )
