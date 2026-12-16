# Project State Handoff

- **Updated:** 2026-12-16
- **Starting baseline for Step 3C (historical):** `15eccfb1c7ee9c57fb8cd01cd9f9e05037c9adaa` — `feat(application): introduce shared UKG construction orchestration and ports`
- **Current state:** Step 3C is implemented in the working tree; changes may be uncommitted until reviewed. Inspect actual Git HEAD and `git status` before relying on this file for commit state.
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
- **Step 3B complete:** `AnalysisOrchestrator.construct_ukg()`, application-owned construction ports, shared `domain/construction.py` records with compatible re-exports, `UkgConstructionResult`, bootstrap `create_in_memory_application()` wiring with lazy Neo4j imports, and demo delegation.
- **Step 3C complete in working tree:**
  - `application/analysis_orchestrator.py`: new `analyze(request)` operation and `AnalysisWorkflowResult`; `construct_ukg()` behavior preserved.
  - `application/ports/analysis.py`: `ReadOnlyAnalyticalQueryPort`, `ScenarioTestCorrespondenceQuery`, `AnalyticalQueryError`, stage Protocols, and `AnalysisRunIdGeneratorPort`.
  - `application/analysis_run_ids.py`: `UuidAnalysisRunIdGenerator` (`run-<uuid4>`); injectable for deterministic tests.
  - `analysis/in_memory_query.py`: read-only `InMemoryQueryAdapter` over actual UKG mappings; no sample-specific IDs; deterministic `QueryFinding`s with revisions/basis/provenance; focused structural-consistency errors.
  - `analysis/candidate_discovery.py`: V0 empty placeholder; does not group query findings or infer negative results.
  - `analysis/structural_traceability.py`: consumes query port once; returns `StructuralTraceabilityResult` with query findings, per-path `StructuralFinding`s, and provisional `EvidenceCandidate`s per Scenario–Test pair.
  - `analysis/validation_assessment.py`: one `NOT_ASSESSED` `ValidationAssessment` per represented Scenario; candidate references only from actual Candidate Discovery (empty in V0), evidence references preserved from actual provisional evidence.
  - `domain/analysis.py`: `QueryFinding` appended compatibility fields `scenario_revision`, `test_revision`, `basis` (defaults `""`); added pure `StructuralTraceabilityResult`; existing records unchanged.
  - `bootstrap.py`: wires `InMemoryQueryAdapter`, stage implementations, and run-ID generator; lazy Neo4j imports preserved.
  - `scripts/demo_source_kg.py`: invokes `application.analyze(request)` once, preserves source/UKG sections, adds analysis run/method, candidate discovery, query findings, structural traceability, evidence candidates, validation assessment, and analysis result summary sections.
- **Steps 4–7 pending:** real Cypher/Neo4j graph/query/run-result persistence, production bootstrap/CLI, REST API, end-to-end verification.
- Last verified results for Step 3C working tree: **139 passed, 1 deselected** (Neo4j integration skipped because `NEO4J_PASSWORD` was not exported); Ruff passed; extended demo executes without loading Neo4j.
- Sample inputs: `data/sample/loan-approval/{loan-approval.bpmn,scenario.feature,test-case.json}`.

## Accepted stage order and V0 semantics

```text
construct/obtain versioned UKG
  -> Candidate Discovery (empty V0 placeholder)
  -> Structural Traceability (consumes ReadOnlyAnalyticalQueryPort once)
       -> query findings
       -> StructuralFindings (one per path)
       -> provisional EvidenceCandidates (one per Scenario-Test pair)
  -> Validation Assessment (NOT_ASSESSED per Scenario)
  -> AnalysisResult
  -> AnalysisWorkflowResult(construction_result, analysis_result)
```

- Accepted ADR-0019/ADR-0021 stage ownership is preserved: Structural Traceability is the V0 query consumer; Candidate Discovery is **not** derived from structural findings and remains empty.
- `ValidationAssessment.candidate_test_ids` is empty because Candidate Discovery produced no candidates. `evidence_candidate_ids` references actual provisional evidence candidates for the scenario when present.
- No evidence-sufficiency assessment, positive/negative validation outcome, Traceability Gap, MBTT, or `VALIDATES` edge is produced.
- `AnalysisResult.outcome = COMPLETED` means the program completed; `AssessmentOutcome.NOT_ASSESSED` means scientific requirements validation was not assessed.
- `ANALYSIS_METHOD_VERSION = "analysis-method-v1"` and query identity `scenario_test_correspondence@query-v1`/basis `explicit_fixture` are independent of UKG construction identity.
- Query finding/evidence IDs are deterministic and independent of Analysis Run ID. Evidence candidate derivation is provisional structural evidence only.

## Request-to-UKG consistency and identity

- `AnalysisOrchestrator.analyze()` calls existing `construct_ukg(request)` unchanged, mints an independent run ID, then runs stages over the constructed `UkgGraph`.
- Existing `UKG_STATE_KEY_SCHEMA = "ukg-state-key-v2"`, `UKG_CONSTRUCTION_VERSION = "ukg-construction-v1"`, `UKG_SCHEMA_VERSION = "ukg-schema-v0"`, `compute_ukg_state_key()`, `build_ukg_version()`, fixture declarations, and identity algorithms are unchanged.
- Analysis method version and Analysis Run ID do not participate in UKG identity.
- `ReadOnlyAnalyticalQueryPort` receives the immutable `UkgGraph` snapshot for Step 3C and an explicit `ScenarioTestCorrespondenceQuery` containing `ukg_version_id`; future Neo4j adapter can use the same port contract anchored to persisted UKG version identity.
- ADR-0022 revision/content integrity diagnostic remains a **future obligation** when historical artifact-state lookup becomes available; no persistence subsystem was introduced.

## Key constraints / do not reintroduce

- No external runtime observations, execution traces, execution engines, Passed/Failed dependencies, or speculative observation interfaces unless a new explicit architectural decision authorizes them.
- Do not begin Steps 4–7 without explicit instruction: no real Cypher/Neo4j query/persistence adapters, repositories, persisted Analysis Run lifecycle, CLI, REST, or artifact-history services yet.
- Do not treat graph paths, query findings, provisional evidence candidates, LLM output, integration mappings, or structural correspondence as validation evidence or scientific gaps by themselves.
- Preserve the UKG / Analysis Result separation and read-only query rule; analysis must not mutate UKG.
- Keep source-graph construction, UKG construction, and analysis conceptually distinct.
- Preserve architecture boundaries:
  - domain imports only standard library + domain;
  - application imports only domain (not ingestion/analysis/infrastructure/web/bootstrap/cli);
  - ingestion imports only domain;
  - analysis may import domain and application-owned ports, but not ingestion or outer/infrastructure layers;
  - concrete wiring lives in `bootstrap.py`; Neo4j helpers lazy for in-memory paths.
- Do not commit or push unless explicitly instructed.

## Important documents

- `docs/adr/0023-exclude-external-test-execution-observations.md` — current scope decision.
- `docs/adr/0021-integrated-source-kgs-and-ukg-centric-evidence.md` — UKG construction vs analysis clarification (accepted query ownership preserved).
- `docs/adr/0022-artifact-content-integrity-and-ukg-identity.md` — identity/versioning; v2 change noted.
- `AGENTS.md`, `CONTEXT.md`, `README.md` — constraints and terminology.
- `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/prototype-architecture-baseline.md` — approved slice, Step 3A/3B/3C notes, and remaining Step 4–7 limitations.

## Research-source note

The local `proposal.pdf` and `sosym-Article.pdf` were reviewed with targeted searches. No explicit requirement was found that the current prototype must ingest runtime observations. This was not a complete formal verification; documents were not modified.

## Next action

1. Inspect actual `git status`; review Step 3C working-tree changes in PyCharm. Suggested commit message: `feat(analysis): introduce read-only structural analysis pipeline and results`. Do not commit unless instructed.
2. After explicit approval, implement Step 4; do not begin it automatically.
