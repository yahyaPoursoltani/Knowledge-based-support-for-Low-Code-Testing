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

from validation_service.application.request import AnalysisRequest
from validation_service.domain.artifacts import ArtifactKind, RawArtifact
from validation_service.domain.graph import UkgVersion
from validation_service.domain.hashing import sha256_content_hash
from validation_service.domain.ukg_version import format_ukg_construction_version

UKG_STATE_KEY_SCHEMA = "ukg-state-key-v2"
UKG_CONSTRUCTION_VERSION = "ukg-construction-v1"
UKG_SCHEMA_VERSION = "ukg-schema-v0"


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
    revision**, every graph-affecting source artifact identity/revision/content
    hash, and the UKG construction version. The scope revision excluding external
    runtime observations requires a new UKG construction version (ADR-0023).
    """
    if not isinstance(construction_version, str) or not construction_version:
        raise ValueError("ukg construction version must be a non-empty string")

    artifacts = [
        _artifact_entry(request.bpmn),
        *(_artifact_entry(artifact) for artifact in request.scenarios),
        *(_artifact_entry(artifact) for artifact in request.test_cases),
    ]
    artifacts.sort(key=lambda item: (item["kind"], item["artifact_id"], item["revision"]))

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
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_ukg_version(
    request: AnalysisRequest,
    *,
    fixture_fingerprint: str,
    construction_version: str = UKG_CONSTRUCTION_VERSION,
    schema_version: str = UKG_SCHEMA_VERSION,
) -> UkgVersion:
    """Build a deterministic UKG version using the existing state-key schema.

    The effective construction version canonically binds the base construction
    version, temporary schema version, and fixture fingerprint. Request-to-source
    consistency is a caller responsibility; shared application orchestration
    uses the same verified request for source construction and version building.
    """
    effective_construction_version = format_ukg_construction_version(
        base_construction_version=construction_version,
        schema_version=schema_version,
        fixture_fingerprint=fixture_fingerprint,
    )
    state_key = compute_ukg_state_key(request, effective_construction_version)
    return UkgVersion(
        version_id=f"ukg-{state_key}",
        state_key=state_key,
        construction_version=effective_construction_version,
        schema_version=schema_version,
    )


__all__ = [
    "UKG_CONSTRUCTION_VERSION",
    "UKG_SCHEMA_VERSION",
    "UKG_STATE_KEY_SCHEMA",
    "build_ukg_version",
    "compute_ukg_state_key",
    "sha256_content_hash",
]
