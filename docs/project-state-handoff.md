# Project State Handoff

- **Updated:** 2026-12-19
- **Verified committed baseline:** `cbeb61bc715ea954386e614b6656f48e79c1eb0a` — `feat(persistence): add versioned Neo4j UKG persistence and retrieval`
- **Current state:** Step 4A is implemented and **accepted for the V0 vertical slice**, subject to the documented ADR-0022 historical artifact diagnostic deferral. Automated Neo4j integration verification passed (8/8 tests), the persistence demo and in-memory demo passed, and researcher-confirmed manual Browser acceptance was recorded. Working-tree changes after this baseline are final acceptance verification documentation plus a focused integration-test strengthening; they are not committed. Inspect actual `git status` before relying on commit state.
- **Purpose:** durable context for a future session after context reset. Sources of truth: this handoff, `AGENTS.md`, `CONTEXT.md`, `README.md`, `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/neo4j-ukg-persistence-v0.md`, and `docs/adr/`.

## Current architecture in one paragraph

BPMN models, behavioral scenarios, and Test Case definitions are extracted independently into Model KG, Scenario KG, and Test KG. Knowledge graph integration constructs an explicit, versioned Unified Knowledge Graph (UKG), persisted in Neo4j. Analysis executes read-only Cypher queries against the already constructed UKG; query findings support graph-derived behavioral evidence and validation assessment. Cypher does not construct or mutate the UKG. The UKG and Analysis Results are separate; the UKG is not pre-populated with validation conclusions, integration mappings are not validation relationships, and structural correspondence alone is not sufficient validation evidence.

```text
BPMN + Scenarios + Test Case definitions
  -> Source KG construction (Model KG + Scenario KG + Test KG)
  -> integration -> constructed, versioned UKG
  -> Neo4j persistence/retrieval (Step 4A implemented and accepted)
  -> read-only Cypher analysis of the existing UKG (Step 4B pending)
  -> query findings -> graph-derived behavioral evidence
  -> evidence sufficiency / validation assessment
  -> separate Analysis Result persistence (Step 4C pending)
```

External test execution and runtime observations are out of current scope (ADR-0023).

## Implemented state

- **Steps 1–2 complete:** domain records, request/Input Verification, hashing/state key, deterministic source graph extraction.
- **Step 3A/3B/3C complete:** fixture UKG construction, shared `AnalysisOrchestrator`/ports, read-only in-memory structural query/stages/evidence/not-assessed assessment, `AnalysisResult`.
- **Step 4A implemented and accepted for V0:**
  - `application/ports/persistence.py`: `UkgRepositoryPort.save/get`, `UkgPersistenceOutcome`, `UkgPersistenceResult`, `UkgPersistenceError`.
  - `infrastructure/neo4j/ukg_serialization.py`: deterministic `version_local_key`/`relationship_key`, canonical complete-domain digest, provenance/diagnostic JSON helpers.
  - `infrastructure/neo4j/ukg_repository.py`: `Neo4jUkgRepository.save/get`, version-local physical graph writes/retrieval, complete-domain digest verification, idempotent `REUSED`, conflict errors, rollback/concurrency handling.
  - `infrastructure/neo4j/schema.py`: idempotent Community-compatible constraints/indexes.
  - `infrastructure/neo4j/connection.py`: existing driver lifecycle; repository uses sessions/transactions, never closes supplied connection.
  - `bootstrap.py`: shared internal `_build_application`; `create_neo4j_application()` and explicit `initialize_neo4j_schema()`; in-memory factory remains Neo4j-driver-free.
  - `application/analysis_orchestrator.py`: `PersistedUkgResult`, `construct_and_persist_ukg(request)`, `get_ukg(version_id)`; existing `construct_ukg`/`analyze` preserved.
  - `scripts/demo_source_kg.py`: `--neo4j` persistence mode, explicit round-trip verification, Browser URL/queries; normal mode unchanged.
  - `tests/integration/test_ukg_repository.py`: 7 repository integration tests; acceptance verification strengthened rollback assertion to prove no partial UKG nodes remain and routed rollback cleanup through the guarded `_cleanup`.
  - `docs/neo4j-ukg-persistence-v0.md`: physical schema, repository, digest, Browser queries, test isolation, automated verification, researcher-confirmed acceptance, warning investigation, limitations.

## Verification and acceptance

- **Automated database verification (OpenCode):**
  - Docker `29.7.2`; Neo4j container `kbvs-prototype-neo4j-1` (`neo4j:2026.05-community`) healthy; HTTP `7474` / Bolt `7687`.
  - Existing ignored `.env` loaded into the PowerShell test process with the documented safe loader (no secret output, no dotenv dependency, `.env` unchanged).
  - Integration suite: **8 passed**, 151 deselected, exit code 0 (`pytest -m integration -v -rs`).
  - Unit tests: **151 passed**, 8 deselected, exit code 0.
  - Ruff: `All checks passed!`.
  - In-memory demo and persistence-enabled demo both exit code 0. Persistence demo returned `outcome=reused`, `integrity_diagnostics=()`, `retrieved_graph_equals_constructed=True`; counts matched 4 model elements / 3 flows / 1 scenario / 4 scenario steps / 1 test case / 2 test steps / 1 assertion / 3 artifact states / 4 mappings.
  - Demonstration UKG preserved: `ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`; database-wide and version-scoped counts remained **18 nodes / 27 relationships**; 0 cross-version relationships; 1 `UkgVersion`.
- **Researcher-confirmed manual acceptance (PyCharm + Neo4j Browser):**
  - Researcher confirmed Docker/Neo4j running, Browser reachable at `http://localhost:7474/browser/`, Bolt available, authentication successful, and PyCharm loading `.env`.
  - First `--neo4j` execution: `outcome=created`, round-trip equality `True`, persisted graph visually inspected.
  - Second identical execution: `outcome=reused`, `integrity_diagnostics=()`, `retrieved_graph_equals_constructed=True`, matching retrieved counts, exit code 0.
  - Browser visual inspection confirmed 18 nodes / 27 relationships, including 3 `Artifact`, 4 `ModelElement`, 1 `ProcessModel`, 1 `Scenario`, 4 `ScenarioStep`, 1 `TestCase`, 2 `TestStep`, 1 `Assertion`, 2 `EXPRESSES`, 1 `EXERCISES`, 1 `CHECKS`, 3 `FLOWS_TO`; counts unchanged after repeated execution and Browser panel refresh.
  - These are researcher-confirmed observations, not automated tests executed by the researcher.
- **Neo4j notification investigation:** The earlier warnings for `construction_version`, `schema_version`, and `domain_digest` are harmless `Neo.ClientNotification.Statement.UnknownPropertyKeyWarning` notifications caused by `_read_ukg_tx` referencing those property keys on first save in an initially empty database before the first `UkgVersion` node introduces them. Confirmed read-only with an `EXPLAIN` probe using a nonexistent property key; no graph deletion/recreation and no notification suppression. Not a persistence defect.
- **Historical artifact integrity diagnostic deferred:** ADR-0022 requires a same external artifact ID+revision/different content diagnostic. Current accepted contracts do not define artifact identity namespace/global uniqueness/scope metadata (`ArtifactIdentity` has kind/id/revision only; no scope/source-system; `AnalysisScope` not in `UkgGraph`; ADR-0003 defers schema; ADR-0009 does not declare global uniqueness). Do not implement repository-wide ID comparison or invent scope policy until researcher decides. `UkgPersistenceResult.diagnostics` is reserved/empty; absence of persistence diagnostics does not establish historical artifact consistency.
- **Step 4B pending:** real read-only Neo4j/Cypher analytical adapter and parity with in-memory query. Do not start without explicit researcher approval.
- **Step 4C pending:** Analysis Run/Result persistence, run history, failure handling, retrieval by run ID.
- **Steps 5–7 pending:** production bootstrap/CLI, REST, end-to-end verification.

## Key constraints / do not reintroduce

- No external runtime observations, execution traces/engines, Passed/Failed dependencies, or speculative observation interfaces.
- Do not treat graph paths, query findings, provisional evidence, integration mappings, or structural correspondence as validation evidence by themselves; no `VALIDATES` edge.
- Preserve UKG/Analysis Result separation, read-only query rule, version-local physical identity, immutable historical UKG versions, atomic writes.
- Neo4j must store actual connected property graph, not a serialized snapshot. Domain integrity digest is infrastructure metadata, not a replacement state key/version ID.
- Preserve architecture boundaries: domain only stdlib/domain; application only domain + application ports; infrastructure owns driver/Cypher; analysis may use application ports, not ingestion/outer layers; bootstrap lazy Neo4j imports; in-memory path no Neo4j driver.
- Do not commit or push unless explicitly instructed.
- Do not expose `.env` credentials or modify credentials/volumes for verification.

## Important documents

- `docs/neo4j-ukg-persistence-v0.md` — Step 4A physical schema, repository, digest, Browser queries, test isolation, automated verification, researcher-confirmed acceptance, warning investigation, deferred diagnostic.
- `docs/vertical-slice-v0.md`, `docs/prototype-architecture-baseline.md`, `docs/source-kg-extraction-v0.md`.
- `docs/adr/0017-real-neo4j-and-persistence-ports.md`, ADR-0021/0022/0023.
- `AGENTS.md`, `CONTEXT.md`, `README.md`.

## Next action

1. Review the final Step 4A acceptance changes; leave uncommitted unless explicitly asked to commit.
2. Wait for explicit researcher approval before starting Step 4B. When working with Neo4j from PowerShell/PyCharm, load the ignored `.env` into the executing process (see `docs/neo4j-ukg-persistence-v0.md`; `run.bat` does not export into a parent process).
3. Resolve the ADR-0022 artifact identity namespace decision before implementing the focused historical diagnostic; preserve the deferral and do not treat empty `diagnostics` as evidence of consistency.
