# AGENTS.md

## Current state
- Steps 1–2 are complete: domain artifact/graph/analysis records; request contract + parse-free input verification; deterministic content hashing/UKG state key; deterministic BPMN/Gherkin/Test extraction into three source graphs; artifact processing records/diagnostics. External runtime observations are out of scope (ADR-0023). Unit tests cover these, including the applicable Step 1 corrections.
- **Step 3A is implemented (in-memory UKG construction):** `KnowledgeGraphIntegrator`, explicit service-side fixture data for the loan-approval sample, determinism/canonical UKG construction-version identity helpers, integration diagnostics, and the extended source-KG demo.
- **Step 3B is implemented (shared application orchestration):** `AnalysisOrchestrator.construct_ukg()`, application-owned construction ports, shared `domain/construction.py` result records, `UkgConstructionResult`, generic `create_in_memory_application()` wiring with lazy Neo4j imports, and a demo that delegates to the shared workflow.
- **Step 3C is implemented (in-memory analytical pipeline):** `AnalysisOrchestrator.analyze()`, read-only `ReadOnlyAnalyticalQueryPort`/`InMemoryQueryAdapter`, accepted stage order `construct UKG -> Candidate Discovery (empty placeholder) -> Structural Traceability (consumes query once) -> Validation Assessment (not_assessed) -> AnalysisResult`, provisional `EvidenceCandidate`s from actual query findings, independent Analysis Run IDs and `ANALYSIS_METHOD_VERSION`, and `AnalysisWorkflowResult` preserving construction + analysis outputs.
- **Step 4A is implemented and accepted for the V0 vertical slice (subject to the documented ADR-0022 deferral):** `UkgRepositoryPort`, `Neo4jUkgRepository`, idempotent schema initialization, version-local physical node/relationship keys, actual connected property-graph persistence/retrieval, domain integrity digest verification, atomic/idempotent save semantics, `PersistedUkgResult`, `AnalysisOrchestrator.construct_and_persist_ukg()`/`get_ukg()`, `create_neo4j_application()`, and `scripts/demo_source_kg.py --neo4j`. Automated Neo4j verification passed all 8 integration tests (`8 passed`), and researcher-confirmed manual acceptance verified Browser visualization, 18-node/27-relationship counts, and repeated `created`/`reused` execution. See `docs/neo4j-ukg-persistence-v0.md`.
- Inspect the actual Git HEAD and working-tree status at the start of each development session; do not rely on this file for whether changes are currently committed.
- **Step 4B is implemented and automatically verified (researcher manual acceptance pending):** `application/query_semantics.py`, `infrastructure/neo4j/query_adapter.py` (`Neo4jQueryAdapter`), read-only parameterized Cypher analytical query with existence/mapping-property/model-type guards and record consistency validation, `PersistedAnalysisWorkflowResult`, `AnalysisOrchestrator.analyze_persisted_ukg()`, explicit `AnalysisExecutionMode` workflow guards, bootstrap Neo4j query-adapter wiring, and `scripts/demo_source_kg.py --neo4j --analyze`. Automated verification: 177 unit/architecture tests passed, 19 real Neo4j integration tests passed, Ruff passed, all three demo modes passed, and the demonstration UKG remained 18 nodes / 27 relationships with 0 cross-version relationships. See `docs/neo4j-analytical-query-v0.md`. Do not mark Step 4B researcher-accepted until researcher manual verification is reported.
- **Step 4C and Steps 5–7 remain unimplemented:** Analysis Run/Result persistence, production CLI/bootstrap wiring, REST, and end-to-end verification. Do not begin them without explicit instruction.
- Follow `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/prototype-architecture-baseline.md`, and ADR-0021/0022/0023 (with ADR-0001–0020). Do not add a final ontology, automatic alignment/Cypher generation, LLM code, or validation conclusions before the relevant implementation/design step.
- Commands below are verified; use `.venv` and never invent alternatives.

## Architectural constraints
- The current thesis prototype must remain independent of actual test execution and external runtime observations. Do not introduce execution-observation artifacts, runtime trace ingestion, test execution engines, or pass/fail execution dependencies unless a subsequent explicit architectural decision authorizes them. Graph-derived behavioral evidence remains within scope and must not be confused with external runtime observations.
- UKG construction and UKG analysis are distinct. Integration constructs an explicit, versioned UKG from Model/Scenario/Test KGs; analytical Cypher queries are read-only consumers of that existing UKG. Do not pre-populate the UKG with validation conclusions, treat integration mappings as established validation relationships, or require queries to mutate the UKG. Analysis results remain separate from the UKG.
- Step 3A integration constructs in-memory `UkgGraph` records only; fixture declarations are explicit and replaceable, fixture applicability is bound to artifact identity/revision/content hash, and fixture changes participate in the effective UKG construction version. Step 3B routes the verified request through `AnalysisOrchestrator` using application-owned construction ports; shared result records live in `domain/construction.py` and are re-exported for import compatibility. Step 3C adds read-only in-memory structural analysis and separate `AnalysisResult`s while preserving accepted stage order and ADR-0021 query ownership: Candidate Discovery remains an empty V0 placeholder, Structural Traceability consumes the query port once, and Validation Assessment remains `not_assessed`. Step 4A persists immutable versioned UKGs in Neo4j through `UkgRepositoryPort`/`Neo4jUkgRepository`; nodes/relationships are version-local, stored graphs are verified by a complete-domain digest on retrieval. Step 4A is accepted for V0 after automated Neo4j tests and researcher-confirmed visual acceptance, subject to the explicit ADR-0022 deferral. Step 4B implements `ReadOnlyAnalyticalQueryPort` in infrastructure via `Neo4jQueryAdapter`; it executes parameterized read-only Cypher over the persisted version via `analyze_persisted_ukg()`, returns `QueryFinding`s through shared deterministic semantics, and never matches over the in-memory UKG snapshot. `AnalysisExecutionMode` rejects unsupported workflow/backend combinations before side effects; no concrete infrastructure type checks belong in application code. Query findings and provisional structural evidence are not validation conclusions; no `VALIDATES` edge is produced. The analytical adapter is not a comprehensive corruption auditor; distinguish its version/ownership/type/property/record checks from repository digest integrity. ADR-0022 historical revision/content integrity diagnostics remain deferred because current accepted contracts do not define artifact identity namespace/scope uniqueness; implement only after an explicit scope/source-system identity decision, and never interpret the absence of persistence diagnostics as evidence of historical consistency.
- **Terminology rule (researcher-approved):** Do not use the terms *Input Validation* or *Request Validation* for structural correctness checking of incoming requests and artifacts. Use **Input Verification** and verification-related identifiers instead (`verify_analysis_request`, `RequestVerification`, `require_verified`, `is_verified`). Preserve *Validation* for the scientific requirements-validation concepts of the thesis. Do not apply this rule as a blind replacement to research concepts, the `validation_service` package name, or third-party APIs.

## Environment gotchas
- Platform is Windows with PowerShell 5.1. `&&` and `||` are unsupported; chain with `; if ($?) { ... }`.
- The working path contains a space (`D:\PhD Thesis Solution`) — always quote paths.
- Git repo exists on `main` with commits; keep generated artifacts out of version control via `.gitignore`.
- Neo4j runs through Docker Compose (`neo4j:2026.05-community`, locally cached). The Python code reads `NEO4J_*` from the process environment (no dotenv dependency). Docker Compose reads `.env` for interpolation; `run.bat` also loads `.env` into the process environment. Export the same values for direct tests/PyCharm.
- The thesis architecture is UKG-centric: Model KG + Scenario KG + Test KG → integration → constructed UKG → read-only Cypher analysis → query findings → provisional graph-derived evidence → analysis stages. Cypher/driver usage stays in infrastructure; query results are not validation evidence; queries do not mutate the UKG.

## Conventions
- Owner preferences (apply unless the project establishes otherwise):
  - Python: type hints, PEP 8, docstrings for public functions, descriptive names.
  - Prefer comprehensions/functional style when it stays readable.
  - Semantic commit messages (`feat:`, `fix:`, `docs:`); work on feature branches, not `main`/`master`; run tests before committing.
- Never commit or push unless explicitly asked.
- Review and test AI-generated code, and mark it as AI-generated when added.
- Global instructions live in `C:\Users\yahya\.config\opencode\AGENTS.md` and already apply — don't duplicate them here; only record project-specific differences.

## Research and Source Policy

### Repository boundary
- Normal inspection must remain inside `D:\PhD Thesis Solution`.
- Do not inspect unrelated directories or drives. Do not perform broad filesystem discovery.

### Targeted research only
- Do not recursively scan all of `Study Resources/` or `Dataset/`.
- Use targeted file inspection based on the active question.
- If additional evidence is needed, name the relevant source category (`Study Resources/INDEX.md`) before performing a broader search.

### Source authority order
When sources or assumptions conflict, use this priority:

1. Explicit decisions made by the researcher during the current Grill/design process.
2. Approved thesis proposal for research scope and approved objectives.
3. Accepted project `CONTEXT.md` terminology and accepted ADRs.
4. SoSyM manuscript for formal problem definitions and terminology.
5. Thesis-specific progress/planning documents, when available.
6. Undergraduate-project documentation for the external Camunda subsystem boundary and integration responsibilities.
7. Books and research papers for conceptual and technical guidance.
8. Dataset material for empirical evaluation only.

Later explicit researcher decisions override earlier implementation assumptions.

### Conflicts
- Never silently reconcile conflicting sources. Identify the disagreement, state which source has higher authority, explain the consequence, and ask the researcher when a design choice is still required.

### Research claims vs engineering decisions
- Do not infer a research claim from an implementation convenience.
- Keep established research claims, research hypotheses, empirical findings, architectural decisions, and implementation choices distinct.

### LLM discipline
- Do not assume LLM usage unless the current design justifies it.
- Never treat an LLM answer, embedding similarity, graph-path existence, or a Cypher result as semantic-validation evidence by itself.

### Evidence discipline
- Do not convert absence of evidence into evidence of absence.
- Represent insufficient or unknown evidence explicitly.

### Dataset discipline
- Do not inspect `Dataset/` during ordinary architecture/domain sessions unless explicitly requested.
- Do not train, tune, or derive domain definitions from the evaluation dataset unless that is explicitly part of the designed methodology.

## Commands
Verified on Windows/PowerShell 5.1 from the repository root:

```text
install:      python -m venv .venv
              .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
neo4j:        docker compose up -d          # needs NEO4J_PASSWORD in env/.env
stack:        .\run.bat                     # restarts Neo4j if running + connectivity check
stack stop:   .\run.bat stop
run:          not defined yet (no service entrypoint)
test:         .\.venv\Scripts\python.exe -m pytest -m "not integration"
test (single): .\.venv\Scripts\python.exe -m pytest tests/unit/test_config.py::test_settings_defaults
test (ne4j):  .\.venv\Scripts\python.exe -m pytest -m integration
demo (mem):   .\.venv\Scripts\python.exe scripts\demo_source_kg.py
demo (4A):    .\.venv\Scripts\python.exe scripts\demo_source_kg.py --neo4j
demo (4B):    .\.venv\Scripts\python.exe scripts\demo_source_kg.py --neo4j --analyze
lint:         .\.venv\Scripts\ruff.exe check .
typecheck:    not configured (mypy deferred)
```

Integration tests require `docker compose up -d` and exported `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`. A skipped integration suite is not full acceptance; report skips explicitly.

## Structure
Python `src/` layout with the accepted modular layers:

- `src/validation_service/` — package root:
  - `domain/` pure models (`artifacts.py`, `graph.py`, `analysis.py`, `hashing.py`, `ukg_version.py`, `construction.py`); `application/` request/input verification + UKG identity/version builder + `analysis_orchestrator.py` + `analysis_run_ids.py` + `query_semantics.py` + `ports/` (construction, analysis, persistence); `ingestion/` parser contracts, identities, source knowledge graph builder; `analysis/` Step 3A fixture integration and fixture data, Step 3C in-memory query adapter/stages; `infrastructure/` Neo4j connectivity/config/schema/UKG repository/analytical query adapter + `parsers/`; `api/` and `cli/` inbound placeholders.
  - `bootstrap.py` — only composition root; constructs shared in-memory/Neo4j application wiring (including `Neo4jQueryAdapter` and `AnalysisExecutionMode`) and lazily loads Neo4j connectivity/repository/query/schema helpers; never imported by core.
- `tests/unit/`, `tests/integration/`, `tests/fixtures/`.
- `data/sample/` — small development fixtures only. `Dataset/` and `Study Resources/` are not package content and must not be scanned by ordinary tests.
- `pyproject.toml`, `docker-compose.yml`, `.env.example` — project/tooling/Neo4j setup.
- `docs/adr/`, `docs/prototype-architecture-baseline.md`, `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/neo4j-ukg-persistence-v0.md`, `docs/neo4j-analytical-query-v0.md`, `docs/project-state-handoff.md`, `CONTEXT.md`, `README.md` — decisions, approved slice plan, extraction details, persistence/query documentation, durable handoff, terminology.
- Step 1 domain/request/state-key, Step 2 deterministic source-graph extraction, Step 3A in-memory fixture integration/UKG construction, Step 3B shared application orchestration/ports, Step 3C in-memory structural analysis/AnalysisResult construction, Step 4A UKG persistence/retrieval, and Step 4B real analytical Cypher over the persisted UKG are implemented; Step 4C Analysis Run/Result persistence and Steps 5–7 (production CLI/bootstrap, REST, end-to-end verification) are not implemented yet.

No service entrypoint exists yet (no FastAPI app, CLI/REST entrypoint, or complete vertical slice).
