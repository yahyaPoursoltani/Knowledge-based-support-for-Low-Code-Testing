"""Canonical UKG construction-version components shared by application and analysis."""

from __future__ import annotations

import json
from dataclasses import dataclass

_CONSTRUCTION_VERSION_PREFIX = "ukg-construction-version:"
_CONSTRUCTION_VERSION_KEYS = {
    "base_construction_version",
    "fixture_fingerprint",
    "schema_version",
}


@dataclass(frozen=True, slots=True)
class UkgConstructionVersionParts:
    """Decoded components of an effective UKG construction version."""

    base_construction_version: str
    schema_version: str
    fixture_fingerprint: str


def _require_non_empty(value: object, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _require_fixture_fingerprint(value: object) -> str:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError(
            "fixture fingerprint must be a 64-character lowercase SHA-256 hex digest"
        )
    return value


def format_ukg_construction_version(
    *,
    base_construction_version: str,
    schema_version: str,
    fixture_fingerprint: str,
) -> str:
    """Return the unambiguous canonical effective UKG construction version."""
    payload = {
        "base_construction_version": _require_non_empty(
            base_construction_version, field="base construction version"
        ),
        "fixture_fingerprint": _require_fixture_fingerprint(fixture_fingerprint),
        "schema_version": _require_non_empty(schema_version, field="schema version"),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"{_CONSTRUCTION_VERSION_PREFIX}{canonical}"


def parse_ukg_construction_version(value: object) -> UkgConstructionVersionParts:
    """Parse and verify a canonical effective UKG construction version."""
    if not isinstance(value, str) or not value.startswith(_CONSTRUCTION_VERSION_PREFIX):
        raise ValueError("malformed UKG construction version: missing canonical prefix")

    encoded = value.removeprefix(_CONSTRUCTION_VERSION_PREFIX)
    try:
        payload = json.loads(encoded)
    except json.JSONDecodeError as exc:
        raise ValueError("malformed UKG construction version: invalid JSON") from exc

    if not isinstance(payload, dict) or set(payload) != _CONSTRUCTION_VERSION_KEYS:
        raise ValueError("malformed UKG construction version metadata")

    try:
        parts = UkgConstructionVersionParts(
            base_construction_version=_require_non_empty(
                payload["base_construction_version"],
                field="base construction version",
            ),
            schema_version=_require_non_empty(
                payload["schema_version"], field="schema version"
            ),
            fixture_fingerprint=_require_fixture_fingerprint(
                payload["fixture_fingerprint"]
            ),
        )
        canonical = format_ukg_construction_version(
            base_construction_version=parts.base_construction_version,
            schema_version=parts.schema_version,
            fixture_fingerprint=parts.fixture_fingerprint,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"malformed UKG construction version metadata: {exc}"
        ) from exc

    if value != canonical:
        raise ValueError("non-canonical UKG construction version metadata")
    return parts


__all__ = [
    "UkgConstructionVersionParts",
    "format_ukg_construction_version",
    "parse_ukg_construction_version",
]
