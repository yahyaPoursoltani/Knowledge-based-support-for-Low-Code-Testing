# Project State Handoff

- **Updated:** 2026-12-16
- **Starting baseline (historical):** `8f1171c486e306ebb835da85b9cf8c892f8f723a` — `refactor(terminology): distinguish input verification from requirements validation`
- **Current state:** Step 3A is implemented in the working tree; changes may be uncommitted until reviewed. Inspect the actual Git HEAD and `git status` before relying on this file for commit state.
- **Purpose:** durable context for a future session after context reset. Sources of truth: this handoff, `AGENTS.md`, `CONTEXT.md`, `README.md`, `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, and `docs/adr/`.

## Current architecture in one paragraph

BPMN models, behavioral scenarios, and Test Case definitions are extracted independently into Model KG, Scenario KG, and Test KG. Knowledge graph integration constructs an explicit, versioned Unified Knowledge Graph (UKG), which is persisted in later slices. Analysis then executes **read-only** Cypher queries **against the already constructed UKG**; query findings support graph-derived behavioral evidence and validation assessment. Cypher does not construct or mutate the UKG. The UKG and Analysis Results are separate; the UKG is not pre-populated with validation conclusions, integration mappings are not validation relationships, and structural correspondence alone is not sufficient validation evidence.

```text
BPMN + Scenarios + Test Case definitions
  -> Source KG construction (Model KG + Scenario KG + Test KG)
  -> integration -> constructed, versioned UKG
  -> read-only Cypher analysis of the existing UKG
  -> query findings -> graph-derived behavioral evidence
  -> evidence sufficiency / validation assessment
  -> separate Analysis Result
```

External test execution and runtime observations are **out of current scope** (ADR-0023). Graph-derived behavioral evidence remains central.

## Implemented state

- **Step 1 complete:** pure domain artifact/graph/analysis records; `AnalysisRequest`; parse-free input verification; content hashing and UKG state identity.
- **Step 2 complete:** deterministic BPMN/Gherkin/Test extraction; three source graphs; artifact processing records/diagnostics; `SourceKnowledgeGraphBuilder` with exactly three parsers.
- **Step 3A complete (in-memory):**
  - `analysis/knowledge_graph_integration.py`: `KnowledgeGraphIntegrator`, `FixtureMappingSpec`, `FixtureArtifactBinding`, `KnowledgeGraphIntegrationResult`, `KnowledgeGraphIntegrationError`, deterministic fixture fingerprinting, fixture applicability/endpoint checking, diagnostics, and unmapped-artifact reporting.
  - `analysis/fixtures/loan_approval.py`: explicit service-side fixture declarations for the loan-approval sample (four mappings, fixed artifact identity/revision/content-hash bindings).
  - `domain/ukg_version.py`: canonical effective construction-version representation and parsing/verification.
  - `application/ukg_identity.py`: `UKG_CONSTRUCTION_VERSION = "ukg-construction-v1"`, `UKG_SCHEMA_VERSION = "ukg-schema-v0"`, and `build_ukg_version()`; existing `UKG_STATE_KEY_SCHEMA = "ukg-state-key-v2"` and `compute_ukg_state_key()` semantics preserved.
  - `scripts/demo_source_kg.py`: constructs and prints the in-memory UKG after source-KG construction; remains Neo4j-free and is still the temporary composition/inspection path.
- **Step 3B pending:** shared application orchestration and application ports are not implemented.
- **Step 3C pending:** analysis pipeline, fake query adapters, structural findings, and Analysis Result construction are not implemented.
- **Steps 4–7 pending:** Neo4j persistence/querying, bootstrap/CLI, REST API, end-to-end verification.
- Last verified results for Step 3A working tree: **88 passed, 1 deselected** (Neo4j integration skipped because `NEO4J_PASSWORD` was not exported); Ruff passed; extended demo executed without Neo4j.
- Sample inputs: `data/sample/loan-approval/{loan-approval.bpmn,scenario.feature,test-case.json}`.

## Committed baseline and current changes

The historical starting baseline `8f1171c` contains the terminology refactor and builds on the ADR-0023 observation-free construction baseline (`7ab4096`) and prior source-KG work. It is not guaranteed to be the current HEAD.

ADR-0023 baseline facts:

- Removed `ExecutionObservation`, `TestExecution`, `ArtifactKind.EXECUTION_OBSERVATION`, `TestCase.executions`, observation parser/contract/module, and sample observation file.
- `AnalysisRequest` now has only BPMN, scenarios, Test Cases, scope, optional request id.
- `SourceKnowledgeGraphBuilder` takes exactly BPMN/Gherkin/Test parsers; `build()` has no observations parameter.
- Processing inventory reports three artifacts, not four.
- `UKG_STATE_KEY_SCHEMA` is **`ukg-state-key-v2`**; use the new construction version `ukg-construction-v1` (approved for Step 3A), not an observation-era version.
- ADR-0023 documents the decision and supersession notes; ADR-0021 distinguishes UKG construction from read-only UKG analysis.

Step 3A working-tree state (verify with `git status`; may be uncommitted):

- Fixture declarations are bound to fixed artifact identities/revisions/content hashes; stale mappings produce diagnostics and are skipped rather than silently applied.
- Structurally invalid fixture declarations/applicable mappings raise `KnowledgeGraphIntegrationError`.
- Effective construction version is canonical JSON prefixed with `ukg-construction-version:` binding base construction version, schema version, and fixture fingerprint; integrator verifies supplied `UkgVersion` matches configured fixture fingerprint/schema metadata and deterministic `ukg-<state_key>` version ID convention.
- Request-to-source-graph consistency remains a caller responsibility in Step 3A; shared orchestration must centralize it in Step 3B.
- ADR-0022 revision/content integrity diagnostic remains a **future obligation** when historical artifact-state lookup becomes available (future orchestration/persistence boundary); Step 3A only preserves current content hashes and distinguishes states via state key.

## Key constraints / do not reintroduce

- No external runtime observations, execution traces, execution engines, Passed/Failed dependencies, or speculative observation interfaces unless a new explicit architectural decision authorizes them.
- Do not begin Step 3B/3C or Steps 4–7 without explicit instruction: no orchestrator, application ports, repository implementations, Cypher/fake query adapters, analysis stages, CLI, REST, LLM extraction, or validation algorithms yet.
- Do not treat graph paths, query results, LLM output, integration mappings, or structural correspondence as validation evidence or scientific gaps by themselves.
- Preserve the UKG / Analysis Result separation and read-only query rule.
- Keep source-graph construction and UKG construction conceptually distinct.
- Preserve architecture boundaries: Step 3A analysis code imports only standard library + domain; it does not import `ingestion`, `application`, `infrastructure`, or Neo4j.

## Important documents

- `docs/adr/0023-exclude-external-test-execution-observations.md` — current scope decision.
- `docs/adr/0021-integrated-source-kgs-and-ukg-centric-evidence.md` — UKG construction vs analysis clarification.
- `docs/adr/0022-artifact-content-integrity-and-ukg-identity.md` — identity/versioning; v2 change noted.
- `AGENTS.md` — constraints for AI sessions.
- `CONTEXT.md` — terminology including Input Verification, Requirements Validation, Test Case Definition, External Test Execution/Runtime Observation, Graph-Derived Behavioral Evidence.
- `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/prototype-architecture-baseline.md` — approved slice and extraction baseline; Step 3A notes and remaining Steps 3B/3C/4–7 limitations.

## Research-source note

The local `proposal.pdf` and `sosym-Article.pdf` were reviewed with targeted searches. No explicit requirement was found that the current prototype must ingest runtime observations. This was not a complete formal verification; documents were not modified.

## Next action

1. Inspect actual `git status`; review the Step 3A working-tree changes in PyCharm (suggested commit message: `feat(integration): construct versioned in-memory UKG with explicit fixtures`). Do not commit unless instructed.
2. After explicit approval, implement Step 3B (shared application orchestration and necessary application ports), then Step 3C; do not begin them automatically.
