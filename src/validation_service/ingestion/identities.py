"""Deterministic graph-element identity conventions for source extraction.

Identities are scoped by artifact kind/identity/revision and use percent-encoded
components so delimiter characters in external identifiers cannot create
collisions. Original BPMN/local identifiers are retained separately as
``source_local_id`` provenance on the graph records.
"""

from __future__ import annotations

from urllib.parse import quote


def _token(value: str) -> str:
    return quote(value, safe="")


def process_model_id(bpmn_artifact_id: str, bpmn_artifact_revision: str) -> str:
    """Return the Model KG process identity."""
    return f"process-model/{_token(bpmn_artifact_id)}@{_token(bpmn_artifact_revision)}"


def model_element_id(
    bpmn_artifact_id: str, bpmn_artifact_revision: str, local_id: str
) -> str:
    """Return a Model KG element identity while preserving the BPMN local ID."""
    return (
        f"model/{_token(bpmn_artifact_id)}@{_token(bpmn_artifact_revision)}"
        f"/element/{_token(local_id)}"
    )


def model_flow_id(
    bpmn_artifact_id: str, bpmn_artifact_revision: str, local_id: str
) -> str:
    """Return a Model KG sequence-flow identity."""
    return (
        f"model/{_token(bpmn_artifact_id)}@{_token(bpmn_artifact_revision)}"
        f"/flow/{_token(local_id)}"
    )


def scenario_step_id(scenario_id: str, revision: str, position: int) -> str:
    """Return a Scenario KG step identity scoped to its scenario/revision."""
    return f"scenario/{_token(scenario_id)}@{_token(revision)}/step/{position}"


def test_step_id(test_id: str, revision: str, position: int) -> str:
    """Return a Test KG step identity scoped to its test/revision."""
    return f"test/{_token(test_id)}@{_token(revision)}/step/{position}"


def assertion_id(test_id: str, revision: str, position: int) -> str:
    """Return a Test KG assertion identity scoped to its test/revision."""
    return f"test/{_token(test_id)}@{_token(revision)}/assertion/{position}"


def execution_id(
    test_id: str,
    test_revision: str,
    observation_id: str,
    observation_revision: str,
) -> str:
    """Return a Test KG execution identity preserving both revisions."""
    return (
        f"test/{_token(test_id)}@{_token(test_revision)}"
        f"/execution/{_token(observation_id)}@{_token(observation_revision)}"
    )


__all__ = [
    "assertion_id",
    "execution_id",
    "model_element_id",
    "model_flow_id",
    "process_model_id",
    "scenario_step_id",
    "test_step_id",
]
