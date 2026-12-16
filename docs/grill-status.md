# Grill Checkpoint — Scope & System Boundary

- **Updated:** 2026-12-16
- **Status:** concluded — Scope & System Boundary (Q1–Q11 answered); Steps 0–2, Step 3A (in-memory fixture integration/UKG construction), Step 3B (shared application orchestration/ports), and Step 3C (in-memory structural analysis/AnalysisResult) are complete in the working tree. Real Cypher/Neo4j persistence/querying, production CLI, and REST remain unimplemented.
- **Purpose:** durable state so a later session can resume without rereading the conversation. Sources of truth remain `README.md`, `CONTEXT.md`, `docs/vertical-slice-v0.md`, `docs/project-state-handoff.md`, and `docs/adr/`.

## Confirmed decisions

| Decision | Where |
| --- | --- |
| On-demand invocation; subsystem decides when; one request -> one result | ADR-0002 |
| Analysis unit is an Analysis Scope with a process-level default; ownership != participation; declared membership authoritative; no silent expansion; extensible to composite/application scopes | ADR-0007 (amends ADR-0002) |
| Input is self-contained with stable artifact identity (id, type, source system, revision, maybe content hash); no fetch-back for V0 inputs | ADR-0003 |
| UKG persists and is versioned per analysis-scope artifact state; Artifact Version != UKG Version != Analysis Run | ADR-0001, ADR-0005 |
| Three levels: request-level fatal failure, artifact/input diagnostic, research-level conclusion; input inconsistency is not automatically a gap | ADR-0006 |
| Structural coverage/traceability allowed as internal analysis, not a coverage deliverable; three gap situations | ADR-0004 |
| Synchronous transport in V0; Input Failure, Completed Analysis, Execution Failure are distinct; no semantic partial result on cutoff | ADR-0008 |
| Actor model: external subsystem only operational system actor; end user indirect; researcher + harness in evaluation context; no LLM/embedding/solver/vector-DB/test-runner/modeler actors | `README.md` |
| Negative boundary (no test execution/generation, no authoring, no UI/link-store ownership, no ground-truth generation, no autonomous stakeholder substitute) | `README.md` |
| Identifier ownership: subsystem owns scope/artifact ids; service mints UKG version + run id; request id is not a run id | ADR-0009 |
| Repeated/concurrent runs allowed; each request is its own run; no dedupe/serialization/ordering/idempotency promises; deterministic analytical output not guaranteed | ADR-0010 |
| Completed results are immutable, run-addressable research state; failed runs keep metadata only; results are not external links | ADR-0011 |
| UKG is an explicit integrated graph of three source KGs; Cypher findings are not evidence; version-isolated queries | ADR-0021 |
| UKG identity includes artifact content hashes + construction version; analysis method version is separate | ADR-0022 |
| External runtime observations excluded from current prototype; three source artifacts only; graph-derived evidence remains in scope | ADR-0023 |
| UKG construction by integration is distinct from read-only Cypher analysis of the constructed UKG | ADR-0021 clarification |

## Terms established

Analysis Scope, Owning Process, Analysis Request, Analysis Result, Artifact Identity, Artifact Version, Artifact Content State, Artifact Processing Status, UKG Version, UKG Construction Version, Analysis Method Version, Analysis Run, Analysis Core, Evaluation Harness, End User, Researcher, Evaluation Ground Truth, Input Failure, Completed Analysis, Execution Failure, Request-Level Fatal Failure, Input Diagnostic, Structural Traceability, Analysis Reproducibility, External Scenario–Test Link, Request/Correlation Identifier, Model KG, Scenario KG, Test KG, Knowledge Graph Integration, Graph Query Finding, Validation Evidence Candidate, Test Case Definition, External Test Execution, External Runtime Observation, Graph-Derived Behavioral Evidence, provisional gap-situation names.

## Open / deferred (not decided)

- Result schema, status vocabulary, explanation structure.
- Link-mutation authority (service REST call vs. subsystem after response).
- Final UKG/node/relationship ontology and physical version-isolation mechanism; retention, caching.
- Physical analysis-result storage, retention/deletion, intermediate reasoning artifacts.
- Knowledge graph integration/alignment algorithms beyond explicit fixtures.
- BDD details and source-graph extraction completeness.
- Cypher generation strategy/query catalogue (predefined manual query is the V0 baseline).
- Evidence model/sufficiency, MBTT detection, many-to-many/collective evidence.
- Whether/how established validation relationships are materialised.
- Scope identity derivation; multi-root scopes; reusable scenarios/tests; composite/application-level scope abstractions.
- Timeout value, cancellation, result envelope for execution failures.
- REST endpoint paths, payload schemas, error codes.
- Evaluation harness invocation (in-process/library vs service endpoint) — deferred to Evaluation/Prototype Architecture.
- Authentication/authorization — deferred.
- Ground-truth construction methodology.
- Recreating persistent Docker volumes or deleting research data is never part of ordinary development.

## Working notes

- Historical starting baseline for Step 3C was `15eccfb` (Step 3B orchestration/ports commit). Inspect actual git HEAD/status; Step 3C changes may be uncommitted.
- Domain Concepts & Ubiquitous Language Grill is closed; see `docs/domain-concepts-summary.md` and ADR-0012–0015.
- Prototype Architectural Baseline Grill is closed; see `docs/prototype-architecture-baseline.md` and ADR-0016–0020.
- Graph-oriented vertical-slice Step 0 is complete; see `docs/vertical-slice-v0.md` and ADR-0021–0023.
- Step 1 is complete: domain artifact/graph/analysis records; parse-free input verification of the Analysis Request; deterministic content hashing and UKG state identity.
- Step 2 is complete: deterministic BPMN/Gherkin/Test extraction into three source graphs, artifact processing records/diagnostics; see `docs/source-kg-extraction-v0.md`. External runtime observations are out of current scope (ADR-0023).
- Step 3A is complete in memory: explicit fixture integration constructs a versioned `UkgGraph` with fixed artifact content-state bindings, deterministic fixture fingerprints, diagnostics, and unmapped-artifact reporting.
- Step 3B is complete: `AnalysisOrchestrator.construct_ukg()` coordinates verification/source/integration through application-owned ports; shared construction result records live in `domain/construction.py`; `bootstrap.create_in_memory_application()` wires the in-memory path with lazy Neo4j imports.
- Step 3C is complete in the working tree: `AnalysisOrchestrator.analyze()` adds read-only in-memory querying, empty Candidate Discovery placeholder, Structural Traceability query consumption/provisional evidence, not-assessed Validation Assessment, independent run IDs/method version, and `AnalysisResult`/`AnalysisWorkflowResult`. Real Cypher/Neo4j persistence/query, CLI, and REST remain unimplemented.
- Durable handoff for a context reset: `docs/project-state-handoff.md`.
- `Dataset/` and research-library binaries are git-ignored; `resource-structure.txt` is now tracked (stale UTF-16 inventory).
