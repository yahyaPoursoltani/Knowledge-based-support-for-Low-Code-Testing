# Project State Handoff

- **Updated:** 2026-12-01
- **Repository HEAD:** `7ab4096` (external-runtime-observation removal committed)
- **Working tree:** inspect `git status`; a terminology refactor (Input Verification) may be uncommitted.
- **Purpose:** durable context for a future session after context reset. Sources of truth: this handoff, `AGENTS.md`, `CONTEXT.md`, `README.md`, `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, and `docs/adr/`.

## Current architecture in one paragraph

BPMN models, behavioral scenarios, and Test Case definitions are extracted independently into Model KG, Scenario KG, and Test KG. Knowledge graph integration constructs an explicit, versioned Unified Knowledge Graph (UKG), which is persisted. Analysis then executes **read-only** Cypher queries **against the already constructed UKG**; query findings support graph-derived behavioral evidence and validation assessment. Cypher does not construct or mutate the UKG. The UKG and Analysis Results are separate; the UKG is not pre-populated with validation conclusions, integration mappings are not validation relationships, and structural correspondence alone is not sufficient validation evidence.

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
- **Step 3 not started:** no fixture integration, no UKG construction, no Neo4j graph/query persistence, no orchestration, no CLI/REST, no candidate/evidence/assessment implementation.
- Tests at last run: **56 passed, 1 deselected** (Neo4j integration test). Ruff: all checks passed. Demo: three source graphs only.
- Sample inputs: `data/sample/loan-approval/{loan-approval.bpmn,scenario.feature,test-case.json}`.

## Committed baseline and current changes

The ADR-0023 baseline is committed in `7ab4096` and removes external execution-observation support:

- Removed `ExecutionObservation`, `TestExecution`, `ArtifactKind.EXECUTION_OBSERVATION`, `TestCase.executions`, observation parser/contract/module, sample observation file.
- `AnalysisRequest` now has only BPMN, scenarios, Test Cases, scope, optional request id.
- `SourceKnowledgeGraphBuilder` takes exactly BPMN/Gherkin/Test parsers; `build()` has no observations parameter.
- Processing inventory reports three artifacts, not four.
- `UKG_STATE_KEY_SCHEMA` is **`ukg-state-key-v2`** and the key no longer includes observations. **Use a new `ukg_construction_version`** for this construction behaviour; do not reuse an observation-era version.
- ADR-0023 documents the decision and supersession notes. ADR-0021 now explicitly distinguishes UKG construction from read-only UKG analysis.
- If a terminology refactor is uncommitted, proposed commit message: `refactor(terminology): distinguish input verification from requirements validation`.

## Key constraints / do not reintroduce

- No external runtime observations, execution traces, execution engines, Passed/Failed dependencies, or speculative observation interfaces unless a new explicit architectural decision authorizes them.
- No Step 3+ work without explicit instruction: no integration mappings, UKG persistence, Cypher implementation, analysis stages, CLI, REST, LLM extraction, or validation algorithms.
- Do not treat graph paths, query results, LLM output, or structural correspondence as validation evidence by themselves.
- Preserve the UKG / Analysis Result separation and read-only query rule.
- Keep source-graph construction and UKG construction conceptually distinct.

## Important documents

- `docs/adr/0023-exclude-external-test-execution-observations.md` — current scope decision.
- `docs/adr/0021-integrated-source-kgs-and-ukg-centric-evidence.md` — UKG construction vs analysis clarification.
- `docs/adr/0022-artifact-content-integrity-and-ukg-identity.md` — identity/versioning; v2 change noted.
- `docs/adr/0002`, `0003`, `0006`, `0018` — status notes record deferred execution-observation/input clauses.
- `AGENTS.md` — constraints for AI sessions.
- `CONTEXT.md` — terminology including Input Verification, Requirements Validation, Test Case Definition, External Test Execution/Runtime Observation, Graph-Derived Behavioral Evidence.
- `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/prototype-architecture-baseline.md` — approved slice and extraction baseline (Steps 3–7 unimplemented).

## Research-source note

The local `proposal.pdf` and `sosym-Article.pdf` were reviewed with targeted searches. No explicit requirement was found that the current prototype must ingest runtime observations. This was not a complete formal verification; documents were not modified.

## Next action

1. Inspect git status; review and commit any pending terminology refactor.
2. Only after explicit approval, start Step 3 (fixture integration + UKG construction). Do not begin it automatically.
