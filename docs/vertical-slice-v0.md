# Vertical Slice V0 — Graph-Oriented Plan

- **Status:** Approved implementation plan. Steps 1–2, Step 3A (in-memory fixture integration/UKG construction), Step 3B (shared application orchestration/ports), and Step 3C (in-memory structural analysis/AnalysisResult construction) are implemented. Steps 4–7 are not implemented.
- **Date:** 2026-12-01
- **Authority:** ADR-0021, ADR-0022, ADR-0023, ADR-0005, ADR-0009, ADR-0017, ADR-0019, ADR-0012, ADR-0014
- **Scope:** First executable graph-oriented vertical slice only. No final ontology, validation algorithm, or established validation relationship.

## Approved research workflow

```text
BPMN models + Scenario artifacts + Test Case definitions
        -> Source KG construction (Model KG + Scenario KG + Test KG)
        -> Knowledge Graph Integration
        -> explicit, versioned Unified Knowledge Graph (UKG)
        -> read-only Cypher queries against the existing UKG
        -> query findings
        -> graph-derived behavioural evidence
        -> evidence sufficiency assessment
        -> (eventual) established validation relationships
```

The UKG is constructed by integration and persisted; Cypher queries consume the already constructed UKG and do not construct or mutate it. The UKG is not pre-populated with validation conclusions, integration mappings are not established validation relationships, and Analysis Results are separate from the UKG. External runtime observations are deferred (ADR-0023). Graph querying is an analytical capability shared across future stages; V0 uses it only inside Structural Traceability, but that is not a permanent assignment.

## Planned implementation scope

Steps 1–2 implement domain records, the Analysis Request contract, parse-free input verification, UKG content/state identity, and deterministic extraction into three source graph representations. Step 3A adds explicit service-side fixture integration and in-memory UKG construction. Step 3B adds shared application orchestration and application-owned construction ports; the demo delegates to that shared workflow. Step 3C adds the read-only in-memory analytical query adapter, accepted-stage pipeline, provisional structural findings/evidence candidates, and AnalysisResult construction. Steps 4–7 do **not** yet implement real Cypher execution, Neo4j graph persistence, CLI, or REST. The items below describe the complete planned slice; Steps 4–7 remain unimplemented.

1. One self-contained Analysis Request: BPMN XML, per-scenario Gherkin snippets, Test JSON, external identities/revisions, content hashes. **Implemented (Step 1).**
2. Minimal deterministic extraction into three source graph representations with provenance. **Implemented (Step 2; see `docs/source-kg-extraction-v0.md`).**
3. Explicit service-side fixture integration into a UKG version with `basis = explicit_fixture`. **Step 3A implemented in memory:** `analysis/knowledge_graph_integration.py` constructs `UkgGraph` from explicit fixture declarations and preserves source graphs/states; integration diagnostics and unmapped-artifact reporting are in place. **Step 3B implemented:** `application/analysis_orchestrator.py` coordinates Input Verification, source construction, UKG identity/version construction, and integration through application-owned Protocols; `scripts/demo_source_kg.py` invokes this shared workflow. **Step 3C implemented:** `AnalysisOrchestrator.analyze()` adds the read-only in-memory query/stage pipeline and `AnalysisResult`/`AnalysisWorkflowResult`; real Cypher/Neo4j persistence remains Step 4.
4. Atomic persistence/retrieval of the UKG graph in the existing Neo4j.
5. One predefined, parameterized, read-only Cypher query across Scenario → Model → Test/Assertion.
6. Query findings with source provenance; provisional evidence candidates. **Step 3C implemented in memory** via `InMemoryQueryAdapter` and Structural Traceability; real Cypher querying remains Step 4.
7. Candidate Discovery (empty placeholder), Structural Traceability (query consumer), Validation Assessment (`not_assessed`). **Step 3C implemented in memory** with accepted stage order preserved.
8. Immutable Analysis Result; retrieval by run ID; separate runs per request. **Step 3C implements in-memory `AnalysisResult` and independent run IDs; persistence/retrieval remains Step 4.**
9. Thin REST and CLI adapters over one application core.

## Deferred

Final ontology/schema; complete semantic extraction; automatic alignment/inference; LLM extraction or Cypher generation; GraphRAG/embeddings/GNN; evidence sufficiency and MBTT detection; `VALIDATES` materialisation; many-to-many/collective evidence aggregation; Scenario Outline support; multi-process BPMN artifacts; Camunda/CPT contract; full evaluation harness; UI; test execution and external runtime observation ingestion (future work; ADR-0023).

## End-to-end flow

```text
REST/CLI -> AnalysisRequest
  -> verify envelope, identities, content hashes
  -> parse BPMN (fatal if unusable) and create Analysis Run
  -> construct Model KG + Scenario KG + Test KG + diagnostics
  -> fixture integration -> UKG graph (source KGs + integration edges)
  -> atomically construct/persist UKG version
  -> attach UKG to run
  -> Candidate Discovery (empty)
  -> Structural Traceability:
       run read-only Cypher against the already constructed UKG
       -> query findings + provenance
       -> graph-derived evidence candidates
  -> Validation Assessment: not_assessed per scenario
  -> atomically persist immutable result + complete run
  -> return; GET/CLI retrieves by run ID
```

Candidate Discovery does not fabricate relevance. Structural Traceability records fixture-based structural findings only; it does not establish semantic validation. Validation Assessment does not emit Representation Gap, Traceability Gap, Semantic Validation Insufficiency, MBTT, or Validated for fixture-based analysis.

## Temporary graph model

All labels and properties are temporary placement holders.

```text
(:UkgVersion {id, state_key, ukg_construction_version, schema_version, created_at})

(:Artifact {artifact_id, kind, revision, content_hash,
            external_process_id, bpmn_internal_process_id,
            processing_status, diagnostic_codes})
(:UkgVersion)-[:HAS_ARTIFACT]->(:Artifact)

# Model KG
(:ProcessModel {process_model_id, name})
(:ModelElement {element_id, element_type, name})
(:ModelElement)-[:FLOWS_TO {flow_id}]->(:ModelElement)
(:UkgVersion)-[:HAS_MODEL]->(:ProcessModel)
(:ProcessModel)-[:HAS_ELEMENT]->(:ModelElement)
(:Artifact)-[:REPRESENTS_PROCESS]->(:ProcessModel)

# Scenario KG
(:Scenario {scenario_id, revision, name})
(:ScenarioStep {step_id, position, clause, text})   # clause: given | when | then
(:UkgVersion)-[:HAS_SCENARIO]->(:Scenario)
(:Scenario)-[:HAS_STEP]->(:ScenarioStep)
(:Artifact)-[:REPRESENTS_SCENARIO]->(:Scenario)

# Test KG
(:TestCase {test_id, revision, name})
(:TestStep {step_id, position, action})
(:Assertion {assertion_id, expression})
(:UkgVersion)-[:HAS_TEST]->(:TestCase)
(:TestCase)-[:HAS_STEP]->(:TestStep)
(:TestCase)-[:HAS_ASSERTION]->(:Assertion)
(:Artifact)-[:REPRESENTS_TEST]->(:TestCase)

# Integration (V0 fixture only)
(:ScenarioStep)-[:EXPRESSES {basis: "explicit_fixture", inferred: false, mapping_id}]->(:ModelElement)
(:TestStep)-[:EXERCISES {basis: "explicit_fixture", inferred: false, mapping_id}]->(:ModelElement)
(:Assertion)-[:CHECKS {basis: "explicit_fixture", inferred: false, mapping_id}]->(:ModelElement)
```

No automatic equivalence, textual-similarity edges, or `VALIDATES` edges. `processing_status` distinguishes supplied, parsed, graph-represented, diagnostic-only, and unprocessed artifacts.

## Illustrative integrated graph

```text
(UkgVersion)
  -[:HAS_SCENARIO]->(Scenario S1)
      -[:HAS_STEP]->(Step S1-WHEN: "eligible applicant applies")
          -[:EXPRESSES {explicit_fixture}]->(Task "Check eligibility")

      -[:HAS_STEP]->(Step S1-THEN: "loan is approved")
          -[:EXPRESSES {explicit_fixture}]->(EndEvent "Approved")

  -[:HAS_MODEL]->(ProcessModel P)
      -[:HAS_ELEMENT]->(Task "Check eligibility")
      -[:HAS_ELEMENT]->(EndEvent "Approved")

  -[:HAS_TEST]->(TestCase T1)
      -[:HAS_STEP]->(TestStep "complete eligibility")
          -[:EXERCISES {explicit_fixture}]->(Task "Check eligibility")
      -[:HAS_ASSERTION]->(Assertion A1 "approved")
          -[:CHECKS {explicit_fixture}]->(EndEvent "Approved")
```

## Representative query

```cypher
MATCH (v:UkgVersion {id: $ukg_version_id})
MATCH (v)-[:HAS_SCENARIO]->(s:Scenario {scenario_id: $scenario_id})
MATCH (s)-[:HAS_STEP]->(when_step:ScenarioStep {clause: "when"})
MATCH (when_step)-[expr:EXPRESSES {basis: $basis}]->(activity:ModelElement)

MATCH (v)-[:HAS_TEST]->(t:TestCase)
MATCH (t)-[:HAS_STEP]->(test_step:TestStep)
MATCH (test_step)-[exer:EXERCISES {basis: $basis}]->(activity)

OPTIONAL MATCH (s)-[:HAS_STEP]->(then_step:ScenarioStep {clause: "then"})
OPTIONAL MATCH (then_step)-[expr_out:EXPRESSES {basis: $basis}]->(outcome:ModelElement)
OPTIONAL MATCH (t)-[:HAS_ASSERTION]->(a:Assertion)
OPTIONAL MATCH (a)-[chk:CHECKS {basis: $basis}]->(outcome)

RETURN s.scenario_id              AS scenario_id,
       t.test_id                  AS test_id,
       activity.element_id        AS activity_id,
       outcome.element_id         AS outcome_id,
       collect(DISTINCT when_step.step_id)  AS scenario_when_steps,
       collect(DISTINCT then_step.step_id)  AS scenario_then_steps,
       collect(DISTINCT test_step.step_id)  AS test_steps,
       collect(DISTINCT a.assertion_id)     AS assertion_ids,
       collect(DISTINCT expr.mapping_id)    AS mapping_ids
```

The query uses the declared direction `(:TestCase)-[:HAS_STEP]->(:TestStep)`, requires the Scenario When-step → model activity mapping, and uses relationship property maps for basis filtering. `OPTIONAL MATCH` allows missing Then/assertion mappings without erasing the required When/activity structural finding.

**Demonstrates:** a real cross-source traversal inside one UKG version, with model elements, assertion IDs, and mapping provenance.  
**Does not demonstrate:** that the assertion or test validates the scenario, execution success/failure, evidence sufficiency, absence when there are no rows, or any `VALIDATES` relationship.

## Step 4 query-implementation follow-ups

The representative query is illustrative only. During Step 4:

- Distinguish supplied assertion IDs from assertions actually matched through a `CHECKS` relationship to the modeled outcome. The current `OPTIONAL MATCH` can return assertion IDs even when `CHECKS` is absent.
- Return all integration mapping provenance needed to trace every finding, not only a partial `mapping_ids` collection.

## Version isolation

- Every UKG graph node/relationship is version-local; nodes are not shared across versions.
- Queries are anchored at `(:UkgVersion {id: $ukg_version_id})` and traverse only that version’s root relationships.
- Integration edges exist only within one version.
- Future integration test: two UKG versions with the same external IDs must not influence each other’s query findings.

## Identity and method versions

Keep separate:

```text
external artifact identity/revision
!= internal artifact content state
!= UKG construction version
!= analysis method version
!= Analysis Run ID
```

- UKG state key includes scope identity, target external process identity **and revision**, sorted artifact `{kind, id, revision, content_hash}`, and `ukg_construction_version` (extraction, graph schema placement, integration mappings). External runtime observations are not part of the current key (ADR-0023); the scope revision requires a new construction version and uses `ukg-state-key-v2`.
- Same content + construction version may reuse a UKG; content or construction changes create a new UKG.
- Query/analysis-method changes do not rebuild the UKG; results record `analysis_method_version` / query provenance.
- Same external ID + revision with different content creates a distinct UKG state and a revision/content integrity diagnostic (ADR-0022). Step 3A preserves current content hashes and distinguishes states by key; the historical revision/content integrity diagnostic remains a future obligation when artifact-state history lookup exists.

## Integration fixture rules

- Fixture mappings live in service-side analysis fixture data, not in general orchestration and not in the external contract.
- Every integration edge records `basis = explicit_fixture`, `inferred = false`, `mapping_id`.
- Fixture data is replaceable; it is not a discovered scientific relationship.
- Unmapped artifacts remain graph-represented without integration edges and are reported as such.
- **Step 3A implementation (approved refinements):**
  - `KnowledgeGraphIntegrator` receives the three source graphs and artifact states separately, plus a validated `UkgVersion`; it does not import `SourceKnowledgeGraphBuildResult` or application request types.
  - Fixture declarations include fixed expected artifact identities, revisions, and content hashes (`FixtureArtifactBinding`), so stale mappings are detected even when element IDs remain unchanged.
  - Structurally invalid fixture declarations/mappings raise `KnowledgeGraphIntegrationError`; mappings not applicable to current content states and mappings targeting non-graph-represented artifacts are skipped with explicit diagnostics; represented artifacts without mappings are reported as unmapped.
  - Fixture declaration order does not affect the deterministic fixture fingerprint or constructed UKG mapping order.
  - Effective construction identity canonically binds base construction version (`ukg-construction-v1`), temporary schema version (`ukg-schema-v0`), and the deterministic fixture fingerprint. The integrator checks the supplied `UkgVersion` against configured fixture declarations and schema metadata; request-to-source-graph consistency remains a caller responsibility until shared orchestration is implemented.
  - The existing `UKG_STATE_KEY_SCHEMA = "ukg-state-key-v2"` and `compute_ukg_state_key()` semantics are unchanged; analysis-method version and Analysis Run ID are not part of UKG construction identity.
  - The loan-approval sample uses four explicit mappings only; Scenario and Test step ordering remains intentionally different, and no `VALIDATES` relationship or scientific claim is produced.
  - `scripts/demo_source_kg.py` remains the temporary executable composition path and prints the in-memory UKG, mappings, unmapped artifacts, diagnostics, and summary; it requires no Neo4j, Docker, or external services.

## Step 3B implementation notes

- `AnalysisOrchestrator` (`application/analysis_orchestrator.py`) owns the sequential workflow via `construct_ukg(request)`:
  Input Verification → source KG construction → configured fixture fingerprint → `build_ukg_version(request, ...)` → Knowledge Graph Integration → `UkgConstructionResult`.
- Application-owned Protocols live in `application/ports/construction.py`:
  - `SourceKnowledgeGraphConstructionPort.build(...)`
  - `KnowledgeGraphIntegrationPort.fixture_fingerprint` and `.integrate(...)`
- Concrete `SourceKnowledgeGraphBuilder` and `KnowledgeGraphIntegrator` satisfy the Protocols structurally; no adapter wrappers are introduced.
- `SourceKnowledgeGraphBuildResult` and `KnowledgeGraphIntegrationResult` live canonically in `domain/construction.py`. Their previous import paths are re-exports of the same class objects.
- `UkgConstructionResult` is an intermediate application result containing `input_verification`, `source_kg_result`, and `integration_result`, with `ukg` and `ukg_version` properties. It is **not** a completed `AnalysisResult` and does not introduce run IDs, analysis-method versions, query findings, or scientific outcomes.
- The verified request drives both source construction and UKG identity; the integrator's actual fixture fingerprint participates in identity and its existing version-consistency safeguards remain active. Request-to-source-graph consistency remains a contract obligation of the source-construction port implementation.
- `bootstrap.create_in_memory_application(...)` wires concrete parsers/builder/integrator/orchestrator; it contains no fixture data or processing logic. Neo4j connectivity helpers are lazily imported so the in-memory path does not load/initialize the Neo4j driver.
- `scripts/demo_source_kg.py` keeps its filename/sample paths/output sections and delegates processing to `AnalysisOrchestrator` through the bootstrap factory.
- Fixture-specific `fixture_fingerprint` is the V0 integration construction-context contract; future automatic integration may need a more general context contract.
- Malformed fixture declarations are checked before fingerprint computation in both `fixture_fingerprint` and `integrate()`, preserving `KnowledgeGraphIntegrationError` behavior. Valid fixture fingerprints/UKG identities are unchanged.
- Manual debugging path: in `scripts/demo_source_kg.py`, set a breakpoint at `application.construct_ukg(request)` and Step Into. Inspect sequential variables `input_verification`, `source_kg_result`, `fixture_fingerprint`, `ukg_version`, `integration_result`, and the returned `UkgConstructionResult` (`result.input_verification`, `result.source_kg_result`, `result.integration_result`, `result.ukg`, `result.ukg_version`). After returning, inspect `result` before `_print_result(result)`. No Neo4j, Docker, credentials, or external services are required.

## Step 3C implementation notes

- Accepted stage order is preserved: `construct_ukg(request)` → Candidate Discovery (empty V0 placeholder) → Structural Traceability (consumes the read-only query port once) → Validation Assessment (`not_assessed`) → `AnalysisResult`.
- `AnalysisOrchestrator.analyze(request)` returns `AnalysisWorkflowResult(construction_result, analysis_result)`, preserving the intermediate construction records and the immutable domain `AnalysisResult`.
- Application-owned contracts live in `application/ports/analysis.py`: `ReadOnlyAnalyticalQueryPort`, `ScenarioTestCorrespondenceQuery`, `AnalyticalQueryError`, stage Protocols, and `AnalysisRunIdGeneratorPort`.
- `InMemoryQueryAdapter` reads actual UKG mappings; it is read-only, contains no sample-specific IDs, and returns deterministic `QueryFinding`s with explicit UKG version, scenario/test revisions, basis, matched IDs, and deduplicated actual mapping provenance.
- V0 query name/version/basis: `scenario_test_correspondence`, `query-v1`, `explicit_fixture`.
- Query semantics: required `ScenarioStep(WHEN) -[:EXPRESSES]-> ModelElement(activity) <-[:EXERCISES]- TestStep`; optional `ScenarioStep(THEN) -[:EXPRESSES]-> ModelElement(outcome) <-[:CHECKS]- Assertion`. Optional matches belong to the matched Scenario/TestCase pair and preserve required findings when absent. Only assertions actually matched through `CHECKS` are included.
- Explicit V0 query type qualification: activity-compatible model element types are the supported BPMN activity types (`task`, `userTask`, `serviceTask`, `scriptTask`, `businessRuleTask`, `manualTask`, `sendTask`, `receiveTask`, `callActivity`, `subProcess`, `transaction`); outcome-compatible types are `endEvent` and `intermediateThrowEvent`. This is a V0 query criterion, not a final ontology.
- `QueryFinding` retains compatibility-preserving appended fields `scenario_revision`, `test_revision`, and `basis` (defaults `""`); production query findings always populate non-empty revisions/basis, and Structural Traceability rejects missing metadata.
- Structural Traceability derives one `StructuralFinding` per structural query path and one provisional `EvidenceCandidate` per Scenario–Test pair from actual query findings, preserving source finding IDs, basis, explicit fixture structural origin, and provenance. Evidence candidates are provisional, not evidence-sufficiency conclusions.
- Candidate Discovery remains an empty placeholder in V0 and does not group query findings. An empty candidate result is not a negative scientific claim. Validation Assessment emits `NOT_ASSESSED` per represented scenario, never fabricates candidate IDs, and preserves references to actual provisional evidence candidate IDs.
- Analysis Run IDs are minted by an injectable `AnalysisRunIdGeneratorPort` (production `UuidAnalysisRunIdGenerator`); run IDs are independent of UKG identity. `ANALYSIS_METHOD_VERSION = "analysis-method-v1"` is separate from UKG construction identity. `AnalysisResult` records program outcome `COMPLETED`, findings/candidates/evidence/assessments, diagnostic union, V0 limitation, and artifact states. No `VALIDATES` edge is produced.
- `scripts/demo_source_kg.py` invokes `application.analyze(request)` once, preserves source KG/UKG output sections, and adds analysis run/method, candidate discovery, query findings, structural traceability, evidence candidates, validation assessment, and analysis result summary sections. It remains Neo4j-free.
- Step 4 remains responsible for real Cypher/Neo4j query adapter, persistence of UKG versions and Analysis Run/Result lifecycle, failure persistence, artifact history, and ADR-0022 revision/content integrity diagnostics. ADR-0021 query ownership remains preserved; the Stage 3C empty Candidate Discovery placeholder follows accepted documentation.

## Module responsibilities

- `domain/`: artifact/provenance records; source graph and UKG records; shared construction-result records (`construction.py`); query findings; analysis records including `StructuralTraceabilityResult`.
- `application/`: input verification, state key/IDs, `AnalysisOrchestrator` (`construct_ukg`/`analyze`)/`AnalysisWorkflowResult`/`UkgConstructionResult`, `UuidAnalysisRunIdGenerator`, and application-owned ports (`ports/construction.py`, `ports/analysis.py`). Future repositories remain deferred.
- `ingestion/`: parser contracts and source knowledge graph construction (re-exports `SourceKnowledgeGraphBuildResult` from `domain/construction.py`).
- `analysis/`: explicit fixture integration (`knowledge_graph_integration.py`, `fixtures/loan_approval.py`), read-only in-memory query (`in_memory_query.py`), empty candidate discovery (`candidate_discovery.py`), structural traceability with provisional evidence (`structural_traceability.py`), and not-assessed validation (`validation_assessment.py`).
- `infrastructure/`: BPMN/Gherkin/Test parsers; atomic Neo4j graph/run/result adapters; real Cypher adapter; constraints.
- `api/`, `cli/`: thin inbound adapters; `bootstrap.py`: composition/lifecycle, including generic in-memory application factory with query/stages/run-ID generator and lazy Neo4j helpers.

Dependency direction remains `domain <- application/ingestion <- analysis/infrastructure <- bootstrap <- REST/CLI`. Application imports only domain (not ingestion/analysis/infrastructure). Analysis must not import ingestion or outer/infrastructure layers; analysis implementations may import application-owned ports. Core does not import Neo4j, Cypher, FastAPI, or parsers.

## Incremental implementation steps

1. Domain graph/artifact/analysis records; input verification; state key including content hash + construction version. Unit tests only. **Step 1: implemented.**
2. Deterministic parsers → three source graphs + artifact processing records/diagnostics. Unit tests. **Step 2: implemented; no integration/UKG/query.**
3. Fixture integration → UKG graph; fake query/stages; orchestrator, evidence candidates, stage order, no scientific claims. Unit tests. **Step 3A implemented (in-memory fixture integration/UKG construction). Step 3B implemented (shared application orchestration and construction ports). Step 3C implemented in memory (read-only structural query/stages, provisional evidence candidates, AnalysisResult; Candidate Discovery empty placeholder; no real Cypher/Neo4j persistence).**
4. Neo4j graph/query/run-result adapters with transactions/constraints/version isolation. Integration tests.
5. Bootstrap, CLI, sample positive/negative requests.
6. REST API, `__main__` entrypoint, PyCharm/run.bat conflict guard.
7. End-to-end positive/negative query tests, docs, Ruff.

## Acceptance criteria

- Three artifact families have actual Neo4j node/relationship representations.
- An explicit fixture integration creates cross-source UKG edges with provenance.
- The UKG is persisted/retrieved atomically; queries are version-isolated.
- One real read-only parameterized Cypher query traverses Scenario → Model → Test/Assertion.
- Findings are traceable to external artifact IDs/revisions and mapping basis.
- Positive fixture yields findings; negative fixture (removed/echoed mapping or assertion) changes findings without asserting absence, Traceability Gap, insufficiency, or MBTT.
- Candidate Discovery empty; Structural Traceability provisional; Validation Assessment `not_assessed`.
- Run/UKG/result identities preserved; repeated requests create new runs; changed content/revision creates a new UKG and preserves history.
- REST and CLI share the core; unit tests need no Neo4j; integration/E2E use real Neo4j; Ruff passes.
- Integration skips are reported as incomplete, not full acceptance.
