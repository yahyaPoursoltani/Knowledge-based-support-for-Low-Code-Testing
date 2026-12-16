# Project State Handoff

- **Updated:** 2026-12-16
- **Starting baseline for Step 3B (historical):** `75f0c4809127a7ff2fd475f3c46504fc47146de9` — `feat(integration): construct versioned in-memory UKG with explicit fixtures`
- **Current state:** Step 3B is implemented in the working tree; changes may be uncommitted until reviewed. Inspect actual Git HEAD and `git status` before relying on this file for commit state.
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
- **Step 3A complete (in-memory):** `KnowledgeGraphIntegrator`, explicit service-side fixture declarations, fixture applicability/content-state bindings, deterministic fixture fingerprints, canonical effective construction versions, integration diagnostics, and unmapped-artifact reporting.
- **Step 3B complete in working tree:** shared application orchestration and construction ports:
  - `application/analysis_orchestrator.py`: `AnalysisOrchestrator.construct_ukg(request)` and intermediate `UkgConstructionResult`.
  - `application/ports/construction.py`: `SourceKnowledgeGraphConstructionPort` and `KnowledgeGraphIntegrationPort`.
  - `domain/construction.py`: canonical shared `SourceKnowledgeGraphBuildResult` and `KnowledgeGraphIntegrationResult`; previous import paths are re-exports of the same class objects.
  - `bootstrap.py`: generic `create_in_memory_application(fixture_mappings=...)` factory; existing Neo4j connectivity helpers use lazy imports so the in-memory path does not load the Neo4j driver.
  - `scripts/demo_source_kg.py`: same filename/sample paths/output sections; delegates processing to `AnalysisOrchestrator` through the bootstrap factory; no direct parser/builder/integrator/version sequencing.
  - Malformed fixture declarations now raise `KnowledgeGraphIntegrationError` consistently from `fixture_fingerprint`, `integrate()`, and `compute_fixture_fingerprint()` before raw fingerprint access errors.
- **Step 3C pending:** analysis pipeline, fake query adapters, structural findings, evidence candidates, and Analysis Result construction are not implemented.
- **Steps 4–7 pending:** Neo4j persistence/querying, production bootstrap/CLI, REST API, end-to-end verification.
- Last verified results for Step 3B working tree: **110 passed, 1 deselected** (Neo4j integration skipped because `NEO4J_PASSWORD` was not exported); Ruff passed; extended demo output matches the Step 3A baseline and executes without Neo4j.
- Sample inputs: `data/sample/loan-approval/{loan-approval.bpmn,scenario.feature,test-case.json}`.

## Request-to-UKG consistency and port obligations

- `AnalysisOrchestrator.construct_ukg()` performs Input Verification once, calls `require_verified()`, passes the same request fields/diagnostics to source construction, gets the configured integrator's `fixture_fingerprint`, calls existing `build_ukg_version(request, fixture_fingerprint=...)`, then sends the source graphs/states and version to integration.
- `SourceKnowledgeGraphConstructionPort` implementations must produce graph records and artifact states corresponding to supplied artifacts and prior diagnostics.
- `KnowledgeGraphIntegrationPort` implementations must preserve supplied source graphs/states and construct the UKG under the supplied version. Its `fixture_fingerprint` property is the V0 fixture-specific construction-context contract; future automatic integration may need a more general context contract.
- No identity algorithms are duplicated in orchestration; `UKG_STATE_KEY_SCHEMA = "ukg-state-key-v2"`, `compute_ukg_state_key()`, `build_ukg_version()`, canonical construction-version formatting/parsing, fixture declarations/hashes, and deterministic fixture/UKG identities are unchanged.
- ADR-0022 revision/content integrity diagnostic remains a **future obligation** when historical artifact-state lookup becomes available; no persistence subsystem was introduced in Step 3B.

## Key constraints / do not reintroduce

- No external runtime observations, execution traces, execution engines, Passed/Failed dependencies, or speculative observation interfaces unless a new explicit architectural decision authorizes them.
- Do not begin Step 3C or Steps 4–7 without explicit instruction: no analysis stages, query ports/adapters/Cypher, repository ports/implementations, Neo4j persistence, Analysis Run/Result construction, CLI, REST, LLM extraction, or validation algorithms yet.
- Do not treat graph paths, query results, LLM output, integration mappings, or structural correspondence as validation evidence or scientific gaps by themselves.
- Preserve the UKG / Analysis Result separation and read-only query rule.
- Keep source-graph construction and UKG construction conceptually distinct.
- Preserve architecture boundaries:
  - domain imports only standard library + domain;
  - application imports only domain (not ingestion/analysis/infrastructure/web/bootstrap/cli);
  - ingestion imports only domain;
  - analysis does not import ingestion or outer/infrastructure layers;
  - concrete wiring lives in `bootstrap.py`; Neo4j helpers are lazy for in-memory paths.
- Do not commit or push unless explicitly instructed.

## Important documents

- `docs/adr/0023-exclude-external-test-execution-observations.md` — current scope decision.
- `docs/adr/0021-integrated-source-kgs-and-ukg-centric-evidence.md` — UKG construction vs analysis clarification.
- `docs/adr/0022-artifact-content-integrity-and-ukg-identity.md` — identity/versioning; v2 change noted.
- `AGENTS.md` — constraints for AI sessions.
- `CONTEXT.md` — terminology including Input Verification, Requirements Validation, Test Case Definition, External Test Execution/Runtime Observation, Graph-Derived Behavioral Evidence.
- `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/prototype-architecture-baseline.md` — approved slice, Step 3A/3B notes, and remaining Step 3C/4–7 limitations.

## Research-source note

The local `proposal.pdf` and `sosym-Article.pdf` were reviewed with targeted searches. No explicit requirement was found that the current prototype must ingest runtime observations. This was not a complete formal verification; documents were not modified.

## Next action

1. Inspect actual `git status`; review Step 3B working-tree changes in PyCharm. Suggested commit message: `feat(application): introduce shared UKG construction orchestration and ports`. Do not commit unless instructed.
2. After explicit approval, implement Step 3C; do not begin it automatically.
