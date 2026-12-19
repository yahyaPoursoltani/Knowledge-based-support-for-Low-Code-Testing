# Project State Handoff

- **Updated:** 2026-12-16
- **Starting baseline for Step 4A (historical):** `6525207bcb623a842b6dc3a6f5b554bbadfc0e28` — `feat(analysis): introduce read-only structural analysis pipeline and results`
- **Current state:** Step 4A is implemented in the working tree; real Neo4j integration/demo verification is pending while Docker is unavailable and credentials are not exported. Inspect actual Git HEAD and `git status` before relying on this file for commit state.
- **Purpose:** durable context for a future session after context reset. Sources of truth: this handoff, `AGENTS.md`, `CONTEXT.md`, `README.md`, `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/neo4j-ukg-persistence-v0.md`, and `docs/adr/`.

## Current architecture in one paragraph

BPMN models, behavioral scenarios, and Test Case definitions are extracted independently into Model KG, Scenario KG, and Test KG. Knowledge graph integration constructs an explicit, versioned Unified Knowledge Graph (UKG), persisted in Neo4j. Analysis executes read-only Cypher queries against the already constructed UKG; query findings support graph-derived behavioral evidence and validation assessment. Cypher does not construct or mutate the UKG. The UKG and Analysis Results are separate; the UKG is not pre-populated with validation conclusions, integration mappings are not validation relationships, and structural correspondence alone is not sufficient validation evidence.

```text
BPMN + Scenarios + Test Case definitions
  -> Source KG construction (Model KG + Scenario KG + Test KG)
  -> integration -> constructed, versioned UKG
  -> Neo4j persistence/retrieval (Step 4A implemented)
  -> read-only Cypher analysis of the existing UKG (Step 4B pending)
  -> query findings -> graph-derived behavioral evidence
  -> evidence sufficiency / validation assessment
  -> separate Analysis Result persistence (Step 4C pending)
```

External test execution and runtime observations are out of current scope (ADR-0023).

## Implemented state

- **Steps 1–2 complete:** domain records, request/Input Verification, hashing/state key, deterministic source graph extraction.
- **Step 3A/3B/3C complete:** fixture UKG construction, shared `AnalysisOrchestrator`/ports, read-only in-memory structural query/stages/evidence/not-assessed assessment, `AnalysisResult`.
- **Step 4A implemented at code/unit level:**
  - `application/ports/persistence.py`: `UkgRepositoryPort`, `UkgPersistenceOutcome`, `UkgPersistenceResult`, `UkgPersistenceError`.
  - `infrastructure/neo4j/ukg_serialization.py`: deterministic `version_local_key`/`relationship_key`, canonical complete-domain digest, provenance/diagnostic JSON helpers.
  - `infrastructure/neo4j/ukg_repository.py`: `Neo4jUkgRepository.save/get`, version-local physical graph writes/retrieval, complete-domain digest verification, idempotent `REUSED`, conflict errors, rollback/concurrency handling.
  - `infrastructure/neo4j/schema.py`: idempotent Community-compatible constraints/indexes.
  - `infrastructure/neo4j/connection.py`: existing driver lifecycle; repository uses sessions/transactions, never closes supplied connection.
  - `bootstrap.py`: shared internal `_build_application`; `create_neo4j_application()` and explicit `initialize_neo4j_schema()`; in-memory factory remains Neo4j-driver-free.
  - `application/analysis_orchestrator.py`: `PersistedUkgResult`, `construct_and_persist_ukg(request)`, `get_ukg(version_id)`; existing `construct_ukg`/`analyze` preserved.
  - `scripts/demo_source_kg.py`: `--neo4j` persistence mode, explicit round-trip verification, Browser URL/queries; normal mode unchanged.
  - `docs/neo4j-ukg-persistence-v0.md`: physical schema, repository, digest, Browser queries, test isolation, limitations.
- **Verification:** unit tests **151 passed, 8 integration tests skipped**; Ruff pass; architecture tests 4 pass. Integration/demo blocked: Docker daemon unreachable (`//./pipe/dockerDesktopLinuxEngine` missing); exported `NEO4J_PASSWORD` absent in test/demo process. Persistent demo without env raises `ConfigurationError`; no DB acceptance claimed.
- **Historical artifact integrity diagnostic deferred:** ADR-0022 requires same external artifact ID+revision with different content diagnostic. Current accepted contracts do not define artifact identity namespace/global uniqueness/scope metadata (`ArtifactIdentity` has kind/id/revision; no scope/source-system; `AnalysisScope` not in `UkgGraph`; ADR-0003 defers schema; ADR-0009 does not declare global uniqueness). Do not implement repository-wide ID comparison or invent scope policy until researcher decides. `UkgPersistenceResult.diagnostics` reserved/empty.
- **Step 4B pending:** real read-only Neo4j/Cypher analytical adapter and parity with in-memory query.
- **Step 4C pending:** Analysis Run/Result persistence, run history, failure handling, retrieval by run ID.
- **Steps 5–7 pending:** production bootstrap/CLI, REST, end-to-end verification.

## Key constraints / do not reintroduce

- No external runtime observations, execution traces/engines, Passed/Failed dependencies, or speculative observation interfaces.
- Do not treat graph paths, query findings, provisional evidence, integration mappings, or structural correspondence as validation evidence by themselves; no `VALIDATES` edge.
- Preserve UKG/Analysis Result separation, read-only query rule, version-local physical identity, immutable historical UKG versions, atomic writes.
- Neo4j must store actual connected property graph, not a serialized snapshot. Domain integrity digest is infrastructure metadata, not a replacement state key/version ID.
- Preserve architecture boundaries: domain only stdlib/domain; application only domain + application ports; infrastructure owns driver/Cypher; analysis may use application ports, not ingestion/outer layers; bootstrap lazy Neo4j imports; in-memory path no Neo4j driver.
- Do not commit or push unless explicitly instructed.

## Important documents

- `docs/neo4j-ukg-persistence-v0.md` — Step 4A physical schema, repository, digest, Browser queries, test isolation, deferred diagnostic.
- `docs/vertical-slice-v0.md`, `docs/prototype-architecture-baseline.md`, `docs/source-kg-extraction-v0.md`.
- `docs/adr/0017-real-neo4j-and-persistence-ports.md`, ADR-0021/0022/0023.
- `AGENTS.md`, `CONTEXT.md`, `README.md`.

## Next action

1. Inspect actual `git status`; review Step 4A changes in PyCharm.
2. Start Docker Desktop/Neo4j and load ignored `.env` into the process environment (see `docs/neo4j-ukg-persistence-v0.md` loader snippet; `run.bat` does not export into a parent/PyCharm process), then run real integration tests and `--neo4j` demo twice to verify CREATED/REUSED and Browser visualization.
3. Only after explicit instruction, decide historical artifact identity namespace and implement the focused ADR-0022 diagnostic; do not begin Step 4B/4C automatically.
