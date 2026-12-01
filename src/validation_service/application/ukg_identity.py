"""Deterministic content hashing and UKG state-key computation.

Canonicalisation is deliberately minimal:

- artifact content is hashed as exact UTF-8 bytes; no whitespace, case, or
  semantic normalisation is applied;
- collections are sorted by external identity so collection order cannot change
  the UKG state key;
- the envelope is serialised as canonical JSON (sorted keys, compact separators)
  before SHA-256 hashing.

The analysis-method/query version is intentionally not an input: changing the
analysis method must not rebuild the UKG (ADR-0022).
"""

from __future__ import annotations

import hashlib
import json

from validation_service.application.request import AnalysisRequest, RawArtifact
from validation_service.domain.artifacts import ArtifactKind

UKG_STATE_KEY_SCHEMA = "ukg-state-key-v1"


def sha256_content_hash(content: str) -> str:
    """Return the SHA-256 hex digest of exact UTF-8 artifact content."""
    if not isinstance(content, str):
        raise TypeError("artifact content must be a string")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _artifact_entry(artifact: RawArtifact) -> dict[str, str]:
    kind = artifact.kind
    if not isinstance(kind, ArtifactKind):
        raise TypeError("artifact kind must be an ArtifactKind")
    return {
        "kind": kind.value,
        "artifact_id": artifact.artifact_id,
        "revision": artifact.revision,
        "content_hash": sha256_content_hash(artifact.content),
    }


def compute_ukg_state_key(request: AnalysisRequest, construction_version: str) -> str:
    """Compute the deterministic UKG reuse/state key for a validated request.

    The key includes scope identity, target external process identity **and
    revision**, every graph-affecting artifact identity/revision/content hash,
    optional execution observations, and the UKG construction version.
    """
    if not isinstance(construction_version, str) or not construction_version:
        raise ValueError("ukg construction version must be a non-empty string")

    artifacts = [
        _artifact_entry(request.bpmn),
        *(_artifact_entry(artifact) for artifact in request.scenarios),
        *(_artifact_entry(artifact) for artifact in request.test_cases),
    ]
    artifacts.sort(key=lambda item: (item["kind"], item["artifact_id"], item["revision"]))

    observations = [
        {
            "observation_id": observation.observation_id,
            "test_id": observation.test_id,
            "test_revision": observation.test_revision,
            "revision": observation.revision,
            "content_hash": sha256_content_hash(observation.content),
        }
        for observation in request.execution_observations
    ]
    observations.sort(
        key=lambda item: (
            item["observation_id"],
            item["test_id"],
            item["test_revision"],
            item["revision"],
        )
    )

    target = request.scope.target_process
    payload = {
        "schema": UKG_STATE_KEY_SCHEMA,
        "scope_id": request.scope.scope_id,
        "target_process": {
            "process_id": target.process_id,
            "revision": target.revision,
        },
        "ukg_construction_version": construction_version,
        "artifacts": artifacts,
        "execution_observations": observations,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = ["UKG_STATE_KEY_SCHEMA", "compute_ukg_state_key", "sha256_content_hash"]
