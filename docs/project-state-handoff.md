# Project State Handoff

- **Updated:** 2026-12-19
- **Verified starting baseline for Step 4B:** `5a6e97a8f0d51fe3ee1c7e4b5ffdfb48d9e2432a` — `docs(persistence): record Step 4A database verification and acceptance`
- **Current state:** Step 4B is implemented and automatically verified in the working tree; researcher manual acceptance is pending. Step 4A remains accepted for V0 subject to the documented ADR-0022 deferral. Step 4C (Analysis Run/Result persistence), production CLI/REST, and Steps 5–7 remain unimplemented. Working-tree Step 4B changes are uncommitted; inspect actual `git status` before relying on commit state.
- **Purpose:** durable context for a future session after context reset. Sources of truth: this handoff, `AGENTS.md`, `CONTEXT.md`, `README.md`, `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/neo4j-ukg-persistence-v0.md`, `docs/neo4j-analytical-query-v0.md`, and `docs/adr/`.

## Current architecture in one paragraph

BPMN models, behavioral scenarios, and Test Case definitions are extracted independently into Model KG, Scenario KG, and Test KG. Knowledge graph integration constructs an explicit, versioned Unified Knowledge Graph (UKG), persisted in Neo4j. Analysis executes read-only Cypher queries against the already constructed UKG; query findings support graph-derived behavioral evidence and validation assessment. Cypher does not construct or mutate the UKG. The UKG and Analysis Results are separate; the UKG is not pre-populated with validation conclusions, integration mappings are not validation relationships, and structural correspondence alone is not sufficient validation evidence.

```text
BPMN + Scenarios + Test Case definitions
  -> Source KG construction (Model KG + Scenario KG + Test KG)
  -> integration -> constructed, versioned UKG
  -> Neo4j persistence/retrieval (Step 4A implemented and accepted)
  -> read-only analytical Cypher over the persisted UKG (Step 4B implemented, auto-verified)
  -> query findings -> provisional evidence candidates -> not-assessed result
  -> separate Analysis Run/Result persistence (Step 4C pending)
```

External test execution and runtime observations are out of current scope (ADR-0023).

## Implemented state

- **Steps 1–2 complete:** domain records, request/Input Verification, hashing/state key, deterministic source graph extraction.
- **Step 3A/3B/3C complete:** fixture UKG construction, shared `AnalysisOrchestrator`/ports, read-only in-memory query/stages/evidence/not-assessed assessment, `AnalysisResult`.
- **Step 4A implemented and accepted for V0 (ADR-0022 deferral):** `UkgRepositoryPort`/`Neo4jUkgRepository`, schema, serialization, persistence/retrieval, digest verification, `PersistedUkgResult`, persisted demo; 8 integration tests, researcher-confirmed Browser acceptance, demonstration UKG preserved at 18 nodes/27 relationships.
- **Step 4B implemented at code/unit/integration level:**
  - `application/query_semantics.py`: shared V0 activity/outcome type sets, deterministic finding ID/order, provenance helpers; `InMemoryQueryAdapter` uses them with unchanged behavior/IDs.
  - `infrastructure/neo4j/query_adapter.py`: `Neo4jQueryAdapter` implementing `ReadOnlyAnalyticalQueryPort`; read-only `execute_read` transaction; parameterized production Cypher; existence, malformed-mapping-property, and model-type guards; strict record-to-`QueryFinding` transformation; `AnalyticalQueryError` wrapping for driver/query/inconsistent-record failures.
  - `application/analysis_orchestrator.py`: `AnalysisExecutionMode` (`IN_MEMORY`/`PERSISTED_UKG`), `PersistedAnalysisWorkflowResult`, `analyze_persisted_ukg()`, shared `_run_analysis_stages()`, explicit rejection of unsupported workflow/backend combinations before side effects.
  - `bootstrap.py`: injectable application-owned query port; in-memory factory unchanged; Neo4j factory lazily wires `Neo4jQueryAdapter` + `Neo4jUkgRepository` in `PERSISTED_UKG` mode.
  - `scripts/demo_source_kg.py`: default in-memory and `--neo4j` persistence-only modes preserved; `--neo4j --analyze` runs construct → persist/reuse → real analytical query → stages, reports Neo4j backend explicitly, and prints complete 8-node/8-relationship Browser visualization query; unsupported args rejected.
  - Tests: `tests/unit/test_neo4j_query_adapter.py` (fake connection/record transformation/error tests), `tests/unit/test_analysis_orchestrator.py` (persisted workflow + mode safeguards), `tests/unit/test_demo_source_kg.py` (new mode/compatibility), `tests/integration/test_neo4j_analytical_query.py` (11 real Neo4j tests including full semantic parity, optional-match edge cases, multi-match granularity, version isolation, missing/malformed/incompatible errors, no-mutation counts, Browser visualization 8/8, end-to-end `analyze_persisted_ukg` created/reused).
  - `docs/neo4j-analytical-query-v0.md`: query semantics, full Cypher queries, Browser visualization, workflow modes, integrity guarantees/limitations, demo commands, verification.
- **Automated verification:** unit/architecture **177 passed**, real Neo4j integration **19 passed**, Ruff passed; all three demo modes exit 0; demonstration UKG remains identity `ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`, 18 nodes / 27 relationships, 0 cross-version relationships.
- **Researcher manual acceptance for Step 4B:** pending. Do not mark Step 4B researcher-accepted until reported.
- **Step 4C pending:** Analysis Run/Result persistence, run history, failure handling, retrieval by run ID. Backend provenance in durable analysis records is an open consideration for Step 4C; domain records were not changed in Step 4B.
- **Steps 5–7 pending:** production bootstrap/CLI, REST, end-to-end verification.
- **ADR-0022 historical artifact integrity diagnostic deferred:** same external artifact ID+revision/different content diagnostic remains blocked on artifact identity namespace/scope policy (`ArtifactIdentity` has kind/id/revision only; no scope/source-system; `AnalysisScope` not in `UkgGraph`). Do not implement repository-wide ID comparison or invent scope policy; absence of persistence diagnostics is not evidence of historical consistency. `UkgPersistenceResult.diagnostics` remains reserved/empty.

## Key constraints / do not reintroduce

- No external runtime observations, execution traces/engines, Passed/Failed dependencies, or speculative observation interfaces.
- Do not treat graph paths, query findings, provisional evidence, integration mappings, or structural correspondence as validation evidence by themselves; no `VALIDATES` edge.
- Preserve UKG/Analysis Result separation, read-only query rule, version-local physical identity, immutable historical UKG versions, atomic writes.
- Neo4j must store actual connected property graph, not a serialized snapshot. Domain integrity digest is infrastructure metadata, not a replacement state key/version ID.
- Analytical query matching is performed in Neo4j by Cypher for the persisted version; never reconstruct the UKG in Python and delegate matching to `InMemoryQueryAdapter`. The analytical adapter is not a comprehensive corruption auditor; separate its guards from repository digest integrity.
- Preserve architecture boundaries: domain only stdlib/domain; application only domain + application ports; infrastructure owns driver/Cypher; analysis may use application ports, not ingestion/outer layers; bootstrap lazy Neo4j imports; in-memory path no Neo4j driver.
- Preserve `ReadOnlyAnalyticalQueryPort.execute(query, *, ukg)` signature and existing `InMemoryQueryAdapter` behavior/finding IDs.
- Workflow modes are explicit: in-memory `analyze()`, Neo4j persistence-only `construct_and_persist_ukg()`, Neo4j analytical `analyze_persisted_ukg()`; reject unsupported combinations in application layer without concrete infrastructure type checks.
- Do not commit or push unless explicitly instructed.
- Do not expose `.env` credentials or modify credentials/volumes for verification.

## Important documents

- `docs/neo4j-analytical-query-v0.md` — Step 4B queries, safeguards, Browser visualization, verification, limitations.
- `docs/neo4j-ukg-persistence-v0.md` — Step 4A schema/repository/digest/acceptance.
- `docs/vertical-slice-v0.md`, `docs/prototype-architecture-baseline.md`, `docs/source-kg-extraction-v0.md`.
- `docs/adr/0017-real-neo4j-and-persistence-ports.md`, ADR-0021/0022/0023.
- `AGENTS.md`, `CONTEXT.md`, `README.md`.

## Next action

1. Researcher performs manual verification of `scripts/demo_source_kg.py --neo4j --analyze` and Browser visualization; record manual acceptance separately from automated test results.
2. Review uncommitted Step 4B changes; leave uncommitted unless explicitly asked to commit.
3. Do not begin Step 4C or further scope until explicitly instructed.
4. When working with Neo4j from PowerShell/PyCharm, load the ignored `.env` into the executing process (see `docs/neo4j-ukg-persistence-v0.md`; `run.bat` does not export into a parent process).
5. Resolve the ADR-0022 artifact identity namespace decision before implementing the focused historical diagnostic; preserve the deferral. Consider backend provenance for Step 4C without changing domain records implicitly.
