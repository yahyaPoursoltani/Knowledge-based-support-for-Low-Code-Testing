# Prototype Architectural Baseline

- **Status:** Accepted — Step 0 documentation updated for the approved graph-oriented vertical slice; Steps 1–2, Step 3A/3B/3C (in-memory integration/UKG construction, shared application orchestration/ports, in-memory structural analysis/AnalysisResult), Step 4A UKG persistence/retrieval, and Step 4B real read-only analytical Cypher over the persisted UKG are implemented. Step 4A is accepted for the V0 vertical slice (subject to documented ADR-0022 deferral) after automated Neo4j verification and researcher-confirmed Browser acceptance; Step 4B is automatically verified with researcher manual acceptance pending; Steps 4C and 5–7 remain pending
- **Date:** 2026-12-01
- **Scope:** Minimum architecture for the repository skeleton and first runnable vertical slice. Detailed graph schemas, algorithms, API contracts, and evaluation design remain deferred.
- **Related:** ADR-0021 (integrated source KGs / UKG-centric evidence), ADR-0022 (content integrity and construction identity), ADR-0023 (external runtime observations excluded), `docs/vertical-slice-v0.md`

## Architecture style

One deployable **Knowledge-Based Validation Service**: a modular monolith using lightweight **Ports-and-Adapters**.

The analytical pipeline is graph-centred:

```text
BPMN/other models -> Model KG \
Scenarios         -> Scenario KG -> integration -> constructed UKG (Neo4j)
Tests             -> Test KG   /                         ^
                                                         | read-only Cypher
                                                  analysis engine
                                                         |
                                                         v
                              findings -> graph-derived evidence candidates
                                                         v
                                             analysis stages / assessment
```

```text
Inbound adapters (REST, CLI, future)
        |
        v
Application core / orchestrator
   |          |            |            |
stage      persistence  integration   graph-query
ports         ports        port          port
   |          |            |            |
   +----------+------------+------------+
        |
Infrastructure adapters (Neo4j graph/run/result/query, parsers, filesystem, future LLM)
```

The three source KGs are constructed from BPMN, Scenario, and Test Case definitions. External test execution/runtime observations are outside the current prototype scope (ADR-0023).

**UKG construction vs. analysis:** integration constructs an explicit, versioned UKG and persists it. Analytical Cypher queries are read-only consumers of the already constructed UKG; they do not construct or mutate it. The UKG is not pre-populated with validation conclusions, integration mappings are not established validation relationships, structural correspondence alone is not validation evidence, and Analysis Results are separate from the UKG.

No microservices, queues, event buses, CQRS, distributed transactions, unit-of-work, generic repository frameworks, DI frameworks, or plugin systems. Composition is plain Python in `bootstrap.py`.

## Repository layout (initial skeleton)

The existing repository root remains the Python project root. `Dataset/` and `Study Resources/` stay in place; they are never package content.

```text
project-root/
├── pyproject.toml
├── README.md
├── CONTEXT.md
├── AGENTS.md
├── .gitignore
├── .env.example
├── docker-compose.yml
├── src/
│   └── validation_service/
│       ├── __init__.py
│       ├── bootstrap.py             # outermost composition/wiring only
│       ├── api/                     # REST inbound adapter
│       │   ├── app.py
│       │   ├── routes.py
│       │   ├── schemas.py
│       │   └── dependencies.py  # FastAPI dependency wiring
│       ├── cli/                 # CLI/file inbound adapter
│       │   └── main.py
│       ├── application/
│       │   ├── analysis_service.py   # orchestrator
│       │   ├── commands.py           # Analysis Request
│       │   ├── results.py            # Analysis Result
│       │   └── ports/
│       │       ├── persistence.py    # UKG + run/result ports
│       │       ├── analysis.py       # stage ports
│       │       └── ai.py             # future AI/LLM port
│       ├── domain/                  # pure domain models
│       │   └── models.py
│       ├── ingestion/               # source-independent source KG construction
│       │   ├── contracts.py         # parser Protocols
│       │   └── source_kg_builder.py
│       ├── analysis/                # stage implementations (placeholders)
│       │   ├── candidate_discovery.py
│       │   ├── structural_traceability.py
│       │   └── validation_assessment.py
│       └── infrastructure/          # concrete adapters
│           ├── config.py
│           ├── neo4j/               # UKG + result adapters
│           ├── parsers/             # BPMN XML, Gherkin, Test JSON
│           └── filesystem/          # dataset/sample access
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── data/
│   └── sample/                      # tiny dev fixtures only
├── notebooks/
├── Dataset/                         # research data (git-ignored)
├── Study Resources/                 # reference library (git-ignored)
└── docs/
    └── adr/
```

Distribution name `knowledge-validation-service`; import package `validation_service`; `src/` layout; editable install with `pip install -e .`; no manual `PYTHONPATH`.

**Note:** the earlier draft included a top-level `persistence/` directory. Q7 supersedes it: outbound persistence ports live in `application/ports/`, and Neo4j adapters live in `infrastructure/neo4j/`.

The approved graph-oriented slice adds graph construction/integration/query capabilities. Steps 1–2 implement the domain artifact/graph/analysis records, application input-verification/state-key layer, and deterministic extraction into Model/Scenario/Test source graphs. Step 3A adds explicit fixture integration and in-memory `UkgGraph` construction in `analysis/knowledge_graph_integration.py` with service-side fixture declarations in `analysis/fixtures/`. Step 3B adds `AnalysisOrchestrator` (`application/analysis_orchestrator.py`), application-owned construction ports (`application/ports/construction.py`), shared construction result records (`domain/construction.py`), and a generic in-memory application factory in `bootstrap.py` with lazy Neo4j imports. Step 3C adds application-owned analytical query/stage/run-ID ports (`application/ports/analysis.py`), the read-only `InMemoryQueryAdapter` (`analysis/in_memory_query.py`), empty `CandidateDiscoveryStage`, `StructuralTraceabilityStage` (query consumer + provisional evidence), `ValidationAssessmentStage` (`not_assessed`), and in-memory `AnalysisResult`/`AnalysisWorkflowResult` construction through `AnalysisOrchestrator.analyze(request)`. Step 4A adds `UkgRepositoryPort` (`application/ports/persistence.py`), `Neo4jUkgRepository`/schema/serialization (`infrastructure/neo4j/`), `PersistedUkgResult`, `construct_and_persist_ukg()`/`get_ukg()`, `create_neo4j_application()`, and `scripts/demo_source_kg.py --neo4j`; all 8 Neo4j integration tests passed and researcher-confirmed Browser acceptance is recorded, so Step 4A is accepted for V0 subject to the documented ADR-0022 deferral. Step 4B adds `application/query_semantics.py`, `Neo4jQueryAdapter` (`infrastructure/neo4j/query_adapter.py`), `PersistedAnalysisWorkflowResult`, `AnalysisExecutionMode`, `analyze_persisted_ukg()`, shared analysis-stage execution, bootstrap query-port wiring, and `scripts/demo_source_kg.py --neo4j --analyze`; 19 Neo4j integration tests and 177 unit/architecture tests passed, with researcher manual acceptance pending. Step 4C Analysis Run/Result persistence, production CLI/bootstrap wiring (Step 5), REST (Step 6), and end-to-end verification (Step 7) remain unimplemented. See `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/neo4j-ukg-persistence-v0.md`, and `docs/neo4j-analytical-query-v0.md`.

The tree above is indicative of the original skeleton. Steps 1–2 implement the domain/application records and infrastructure parsers, Step 3A implements in-memory integration, Step 3B routes the verified request through shared application orchestration, Step 3C implements the limited in-memory analytical pipeline, Step 4A implements UKG persistence/retrieval against connected Neo4j nodes/relationships, and Step 4B implements read-only analytical Cypher over the persisted UKG through `Neo4jQueryAdapter`. Analysis Run/Result persistence, CLI, and REST remain unimplemented. `docs/vertical-slice-v0.md`, `docs/source-kg-extraction-v0.md`, `docs/neo4j-ukg-persistence-v0.md`, and `docs/neo4j-analytical-query-v0.md` are authoritative for the implemented inventory.

## Module responsibilities and dependency rules

| Module | Responsibility | May depend on |
| --- | --- | --- |
| `domain/` | Pure domain models/concepts, including artifact provenance, source graph/UKG records, shared construction-result records (`construction.py`), query findings, structural traceability result, and analysis records; no FastAPI, Neo4j, parsing libraries, filesystem, SDKs, or transport concerns. | standard library only |
| `application/` | `AnalysisOrchestrator` (`construct_ukg`/`analyze`/`construct_and_persist_ukg`/`get_ukg`/`analyze_persisted_ukg`)/`AnalysisWorkflowResult`/`UkgConstructionResult`/`PersistedUkgResult`/`PersistedAnalysisWorkflowResult`/`AnalysisExecutionMode`, shared pure `query_semantics.py`, Analysis Request/Verification, `UuidAnalysisRunIdGenerator`, outbound construction/analysis/persistence ports (`ports/construction.py`, `ports/analysis.py`, `ports/persistence.py`; run/result repository port remains deferred to Step 4C), input verification, identity/state keys. | `domain` |
| `ingestion/` | Source-independent source knowledge graph construction and parser contracts (Protocols) for BPMN/Gherkin/Test; produces source graph fragments and re-exports `SourceKnowledgeGraphBuildResult` from `domain/construction.py`. No source-specific logic (no Camunda, no dataset). | `domain` |
| `analysis/` | Explicit fixture integration (Step 3A; re-exports `KnowledgeGraphIntegrationResult` from `domain/construction.py`), fixture declarations, read-only in-memory query adapter, empty candidate discovery placeholder, structural traceability with provisional evidence, validation assessment (`not_assessed`). Step 4A persistence and Step 4B `Neo4jQueryAdapter` analytical querying remain in infrastructure/application ports. | `domain`, `application` ports |
| `infrastructure/` | Neo4j connectivity/config/schema/UKG serialization and atomic UKG repository (Step 4A), read-only `Neo4jQueryAdapter` analytical Cypher (Step 4B), concrete parsers, filesystem/dataset adapter, config; run/result adapters remain Step 4C; future LLM/embedding/REST adapters. | `application`, `ingestion`, third-party SDKs |
| `bootstrap.py` | **Outermost composition root.** Constructs and wires the orchestrator, repositories, parsers, stages, and future adapters, including `create_in_memory_application()` (`IN_MEMORY`) and `create_neo4j_application()` (`PERSISTED_UKG`, wiring `Neo4jQueryAdapter` lazily). Wiring only: no business logic. | `application`, `ingestion`, `analysis`, `infrastructure` |
| `api/` | REST inbound adapter: HTTP, request/response models, error mapping. Wired by bootstrap, not constructing infrastructure itself. | `application`, `bootstrap` (wiring only) |
| `cli/` | CLI/file inbound adapter: read samples, translate to the same command, invoke, print. Wired by bootstrap. | `application`, `bootstrap` (wiring only) |

The core (`domain`, `application`, `ingestion`, `analysis`) must never import `api`, `cli`, `bootstrap`, `infrastructure`, FastAPI, the Neo4j driver, or parser libraries. Inner layers never depend on outer layers.

**Terminology:** the ingestion component that constructs the three source graphs is `SourceKnowledgeGraphBuilder` (`SourceKnowledgeGraphBuildResult`). *Builder* denotes its domain responsibility of knowledge graph construction and does not imply the GoF Builder pattern. It does not perform source graph integration, UKG construction, Cypher execution, requirements validation, or evidence sufficiency assessment.

Dependency direction:

```text
domain
  <- application / ingestion contracts
  <- analysis implementations + infrastructure adapters
  <- bootstrap (composition)
  <- executable entry points (REST / CLI)
```

## Inbound adapters (REST + CLI)

REST and CLI are independent driving adapters over the same application core. Both are constructed and wired by `bootstrap.py`; neither constructs repositories or parsers itself. They only:

1. obtain input from their context;
2. translate it into the common Analysis Request;
3. invoke the same application service;
4. present/serialize the returned result.

No duplicated domain, validation, persistence, KG, or orchestration logic. Adding another interaction mechanism later means adding another inbound adapter, not modifying the core.

- **REST** checks the operational Camunda integration boundary; it may accept a JSON envelope carrying BPMN XML, Gherkin source, and Test Case JSON. External execution-evidence JSON is deferred by ADR-0023.
- **CLI** is intentionally minimal: it constructs an Analysis Request from `data/sample/`. It is not the evaluation harness, a batch framework, an interactive app, or a second core.

## Ingestion and input paths

```text
Transport adapter != artifact native representation != normalized internal representation
```

- Native BPMN/XML is ingested directly (research dataset path) through the filesystem/dataset adapter.
- REST may carry native artifact content inside JSON; it must not require the subsystem to build thesis-specific semantic/KG entities.
- All sources converge on one Analysis Request and shared normalization; the core is source-independent.
- The service remains independently executable without the Camunda subsystem.

## Persistence and graph querying

Two narrow ports, both implemented on the **same Neo4j instance** in the first slice:

1. **UKG Version Repository**;
2. **Analysis Run / Result Repository**.

Neo4j is both the persistence technology and the graph-query platform. A third narrow port, **Validation Query Gateway**, exposes analytical query intent; the concrete Cypher adapter remains in infrastructure. Query findings are returned as domain records, never as Neo4j driver objects. Querying is a shared analytical capability (ADR-0021), not exclusive to one stage.

Using one instance is a prototype simplification, not a conceptual merge. UKG knowledge state != Analysis Run/Result history, and result records do not become UKG schema merely by sharing the database.

Rules:

- The UKG is an explicit integrated graph (source graph nodes/relationships plus integration edges), not a JSON snapshot collection. The V0 placement-holder schema is temporary.
- UKG version and full graph contents are written in **one transaction**; partial UKGs are prohibited.
- Result creation and run completion occur in **one transaction**; failed runs persist failure metadata only.
- Every validation query is anchored to exactly one UKG version; nodes/relationships are version-local and not shared across versions.
- UKG reuse identity includes artifact content hashes, the UKG construction version, and extraction/schema/integration versions (ADR-0022). Query/analysis-method changes do not rebuild the UKG.
- Results are immutable; applicability is bound to the exact artifact/knowledge state. Changed relevant state -> new UKG version -> new run -> new result; old results remain historical.
- No generic CRUD, ORM, unit-of-work, generic query engine, or distributed transaction.
- No SQLite, filesystem JSON, or in-memory result persistence on the primary first-slice path.
- The final graph schema remains deferred; the first slice uses only the minimum graph needed to cross-query the three source representations.

## Orchestration (first slice)

```text
start service
  -> receive (REST) or construct (CLI) Analysis Request
  -> verify request, identities, content hashes
  -> parse target BPMN (fatal if unusable); create Analysis Run
  -> normalize scenarios/tests/evidence -> Model KG + Scenario KG + Test KG + diagnostics
  -> explicit fixture integration -> UKG graph
  -> atomically find-or-create UKG version in Neo4j
  -> attach UKG version to run
  -> Candidate Discovery (empty placeholder)
  -> Structural Traceability:
       execute one predefined read-only Cypher query on the exact UKG version
       -> query findings + provenance -> provisional evidence candidates
  -> Validation Assessment: not_assessed where evidence/reasoning is absent
  -> atomically persist immutable result + complete run
  -> return/display run and result
```

Synchronous request/response (ADR-0008). Graph construction/integration precede the three accepted stages. Querying is a shared analytical capability; in V0 only Structural Traceability consumes it (ADR-0021). The three stages are extension seams, not algorithms; placeholders must be explicit and must not masquerade as real validation. The Target BPMN Process remains essential analytical context. In Step 3C, Candidate Discovery remains an empty placeholder, Structural Traceability consumes the read-only query port once and derives provisional structural findings/evidence candidates, Validation Assessment remains `not_assessed`, and Analysis Results are separate from the UKG. Step 4A implements immutable versioned UKG persistence/retrieval and retrieval-time integrity verification; the in-memory query path remains unchanged. Step 4B adds real read-only analytical Cypher over the persisted UKG through `analyze_persisted_ukg()`, preserving the in-memory `analyze()` path and rejecting unsupported workflow/backend combinations before side effects. Analysis Run/Result persistence (Step 4C) remains pending, and production CLI/REST wiring belongs to later steps.

## Extension points

- AI/LLM extraction and query assistance behind explicit ports; provider/model/prompt deferred.
- Embedding/vector port reserved on the same principle.
- Parser ports for BPMN/Gherkin/Test formats.
- Future integration/alignment strategies behind the integration port; V0 fixture is replaceable.
- Automatic Cypher generation/query catalogue behind the query gateway; V0 query is predefined.
- Filesystem/dataset adapter with configurable root.
- External REST clients as adapters.
- Future graph/database technology behind the persistence ports.

## Environment and tooling

- Python 3.12, `venv`, `pip`, project-local `.venv/`.
- `pyproject.toml`, `pytest`, `ruff`, type annotations at module boundaries.
- `mypy` deferred; `uv` not required; production logic must not live in notebooks.
- `.idea/` remains git-ignored.
- Neo4j runs locally via Docker Compose; connection data comes from environment variables and/or `.env`; `.env.example` is provided; secrets are never committed.

## First vertical-slice acceptance criteria

1. `python -m venv .venv`, `pip install -e .` succeeds; `from validation_service...` works in tests, CLI, and notebooks.
2. `docker compose up -d` starts Neo4j; the service connects using values from `.env` (no hard-coded credentials/paths).
3. `pytest` runs unit tests without Neo4j; documented integration tests run against the Docker instance; `ruff check` passes.
4. REST `POST` accepts a minimal self-contained Analysis Request (target BPMN XML, Gherkin source, Test JSON, identities/revisions, optional evidence) and returns one structured response.
5. The three artifact families have actual source-graph node/relationship representations with provenance.
6. Explicit fixture integration produces a UKG with cross-source relationships; the UKG version and full graph are persisted and retrieved atomically from Neo4j.
7. One predefined, parameterized, read-only Cypher query traverses Scenario → Model → Test/Assertion within exactly the intended UKG version; findings carry external artifact IDs/revisions and mapping basis.
8. Positive and negative query fixtures show that changing/removing a mapping or assertion changes findings, without asserting absence, Traceability Gap, insufficiency, MBTT, or validation.
9. Candidate Discovery remains empty; Structural Traceability records provisional fixture-based findings; Validation Assessment is `not_assessed` where the required science is absent.
10. The run mints a run id and UKG version id; the completed result is persisted immutably and addressable by run id; the response echoes external identities/revisions plus the minted ids.
11. Repeating the request with the same content and construction version may reuse the compatible UKG version but creates a new run; changing content/revision/construction version creates a new UKG version and leaves prior results intact.
12. The CLI builds the same Analysis Request from `data/sample/`, invokes the same application service, and prints the result without duplicated core logic.
13. An invalid/unusable request fails explicitly as an Input Failure with no result persisted; failed execution, if triggered, persists run/failure metadata only.
14. Core modules import no FastAPI, Neo4j, Cypher, parser-library, filesystem APIs, `bootstrap`, or `infrastructure`; `bootstrap.py` contains wiring only.
15. No final ontology, automatic alignment, automatic Cypher generation, LLM integration, evidence-sufficiency logic, or `VALIDATES` materialisation is introduced.

## Deferred

Final Model/Scenario/Test/UKG schemas and provenance graph; integration/alignment algorithms beyond fixtures; automatic Cypher generation/query catalogue; LLM extraction/Cypher/agents; embeddings/vector indexes; GraphRAG; similarity and evidence-sufficiency algorithms; scoring; final assessment vocabulary and validation-relationship materialisation; detailed REST contract and Camunda/CPT JSON version; evaluation harness/data scanning; ground truth; deployment beyond local Docker; result lifecycle labels; configuration-library choice.
