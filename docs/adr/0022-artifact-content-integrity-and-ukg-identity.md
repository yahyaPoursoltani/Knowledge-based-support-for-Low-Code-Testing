# ADR-0022: Artifact content integrity and UKG construction-state identity

- **Status:** Accepted (ADR-0023 removes external runtime observations; `ukg-state-key-v2` and a new construction version are required)
- **Date:** 2026-12-01
- **Scope:** Knowledge-Based Validation Service — identity and versioning
- **Related:** ADR-0005, ADR-0009, ADR-0011, ADR-0021, ADR-0023

## Context

ADR-0005 versions the UKG by analysis-unit artifact state; ADR-0009 assigns external identity/revision ownership to the subsystem. If reuse is keyed only by external identifiers and revisions, differing content under the same revision could silently reuse the wrong UKG.

Separately, extraction logic, graph schema placement, and integration mappings can change while the source artifacts remain unchanged. Those changes produce different knowledge and must not overwrite or be confused with an earlier UKG version. Analytical query changes, by contrast, should not force UKG reconstruction.

## Decision

Keep the following distinct:

1. **External artifact identity and revision** — owned by the external subsystem (ADR-0009).
2. **Internal artifact content state** — SHA-256 content hashes of the supplied artifact content.
3. **UKG construction state** — artifact content state plus a `ukg_construction_version` covering extraction behaviour, graph schema placement, and integration mappings.
4. **Analysis method version** — query set/version, stage implementations, and eventual evidence rules.
5. **Analysis Run ID** — one execution identity.

The UKG reuse key is a canonical hash over:

```text
scope identity
+ target external process identity and revision
+ sorted [{artifact_kind, external artifact_id, external revision, content_hash}]
+ ukg_construction_version
```

Rules:

- Same key -> a compatible UKG version may be reused.
- Any content-hash or construction-version change -> a new UKG version; earlier versions remain historical.
- Same external ID + revision with different content -> **distinct internal UKG state**, not reuse. Both content hashes are preserved and a revision/content integrity diagnostic is recorded. This is not treated as silently authoritative external history.
- Changes to analytical queries alone do not rebuild the UKG. Analysis Results record the analysis method/query provenance needed to distinguish results produced by different analytical methods.
- No speculative version-management framework; only the minimal keys/metadata required for provenance and reuse.

## Consequences

- Incorrect UKG reuse under content divergence is prevented.
- Two UKG versions may share external revision identifiers but differ by content hash; results must expose the distinction.
- Method/schema/integration evolution creates new historical UKG versions rather than mutating old ones.
- Results remain reproducible at both knowledge-state and analysis-method level.
- A minimal integrity diagnostic is required; no permanent external restriction is implied.

## Alternatives considered

- **Reuse by external ID + revision only** — can silently reuse the wrong knowledge. Rejected.
- **Reject every content/revision mismatch as a request-level failure** — safe but discards analyzable content and conflicts with best-effort ADR-0006 semantics; retained as a possible future policy for strict integrations.
- **Always rebuild without reuse** — loses compatibility reuse; not required.
- **Include query version in the UKG key** — needlessly rebuilds knowledge when only analysis changes. Rejected.

## Open questions

- Exact canonicalisation and hash algorithm documentation.
- Whether a strict integration should later reject revision/content conflicts.
- How analysis-method versions are registered and compared.
- Retention policy for multiple UKG versions sharing external revision identities.
