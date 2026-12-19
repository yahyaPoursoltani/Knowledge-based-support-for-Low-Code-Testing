# Neo4j Analytical Query — V0 (Step 4B)

- **Status:** Step 4B implementation and automated verification completed. Researcher manual acceptance is pending. Step 4A remains accepted for V0 subject to the documented ADR-0022 deferral. Step 4C (Analysis Run/Result persistence), production CLI/REST, and Steps 5–7 remain unimplemented.
- **Scope:** Execute one predefined, parameterized, read-only Cypher query against an already constructed and persisted UKG version, return domain `QueryFinding` records, and feed the existing analysis stages.
- **Related:** ADR-0021, ADR-0022, ADR-0023, `docs/neo4j-ukg-persistence-v0.md`, `docs/vertical-slice-v0.md`.

## Scientific and architectural boundary

The UKG is constructed independently and persisted before analysis. `Neo4jQueryAdapter` consumes the persisted UKG through read-only Cypher; it does not construct or mutate the UKG, pre-populate validation conclusions, create `VALIDATES` relationships, or delegate structural matching to the in-memory snapshot. A structural match remains limited structural connectivity only; it is not proof that a test case validates a scenario, complete coverage, behavioral equivalence, evidence sufficiency, or requirements validation.

Integration mappings remain explicit fixture inputs. Query findings, structural findings, provisional evidence candidates, evidence sufficiency, and established validation remain distinct. Candidate Discovery remains an empty V0 placeholder; Validation Assessment remains `not_assessed`.

## Components

| Component | Responsibility |
|---|---|
| `application/query_semantics.py` | Pure shared V0 activity/outcome type sets, deterministic finding-ID generation, ordering key, and provenance deduplication/order helpers. Used by both query adapters to preserve exact finding identity and ordering. |
| `infrastructure/neo4j/query_adapter.py` | `Neo4jQueryAdapter` implementing `ReadOnlyAnalyticalQueryPort`; read-only read-transaction execution, existence/mapping-property/model-type guards, record validation/transformation, explicit error mapping. |
| `application/analysis_orchestrator.py` | `AnalysisExecutionMode`, `PersistedAnalysisWorkflowResult`, `analyze_persisted_ukg(request)`, shared private analysis-stage execution, and explicit workflow/backend guards. |
| `bootstrap.py` | Supports optional application-owned query-port injection; `create_in_memory_application()` wires `InMemoryQueryAdapter` in `IN_MEMORY` mode; `create_neo4j_application()` lazily wires `Neo4jQueryAdapter` and `Neo4jUkgRepository` in `PERSISTED_UKG` mode. |
| `scripts/demo_source_kg.py` | Preserves default in-memory and `--neo4j` persistence-only modes; adds `--neo4j --analyze` persisted-analysis mode with Browser visualization query. |

The existing `ReadOnlyAnalyticalQueryPort.execute(query, *, ukg)` signature is preserved. The Neo4j adapter uses `query.ukg_version_id` for Cypher anchoring and validates snapshot version consistency; it never reads `ukg` graph contents for matching.

## Supported workflows and guards

| Composition mode | `analyze(request)` | `construct_and_persist_ukg(request)` | `analyze_persisted_ukg(request)` |
|---|---|---|---|
| In-memory (`AnalysisExecutionMode.IN_MEMORY`, `create_in_memory_application`) | Supported | Requires configured repository | Rejected explicitly before side effects |
| Neo4j persisted (`AnalysisExecutionMode.PERSISTED_UKG`, `create_neo4j_application`) | Rejected explicitly before side effects | Supported (persistence-only) | Supported |

Mode checks are application-owned enum checks; no concrete infrastructure type check exists in the application layer. A Neo4j-configured application cannot accidentally run `analyze(request)` through the Neo4j query adapter before persistence. `analyze_persisted_ukg` constructs once, persists or reuses the immutable UKG once, then executes Candidate Discovery → Structural Traceability (query port once) → Validation Assessment (`not_assessed`) → in-memory `AnalysisResult`. Analysis Run/Result persistence remains deferred to Step 4C.

Public signatures:

```python
class AnalysisExecutionMode(StrEnum):
    IN_MEMORY = "in_memory"
    PERSISTED_UKG = "persisted_ukg"

@dataclass(frozen=True, slots=True)
class PersistedAnalysisWorkflowResult:
    persisted_ukg_result: PersistedUkgResult
    analysis_result: AnalysisResult

class AnalysisOrchestrator:
    def analyze_persisted_ukg(
        self,
        request: AnalysisRequest,
    ) -> PersistedAnalysisWorkflowResult: ...

class Neo4jQueryAdapter:
    def __init__(self, connection: Neo4jConnection) -> None: ...
    def execute(
        self,
        query: ScenarioTestCorrespondenceQuery,
        *,
        ukg: UkgGraph,
    ) -> tuple[QueryFinding, ...]: ...
```

## Production Cypher queries

All analytical statements execute inside one `session.execute_read(...)` transaction. Parameters are bound, never interpolated: `$ukg_version_id`, `$basis`, `$activity_element_types`, `$outcome_element_types`.

### Version-existence check

```cypher
MATCH (root:UkgVersion {version_id: $ukg_version_id})
RETURN root.version_id AS version_id
```

A missing version raises `AnalyticalQueryError`, not empty findings.

### Malformed mapping-property guard

```cypher
MATCH ()-[mapping]->()
WHERE mapping.version_id = $ukg_version_id
  AND type(mapping) IN ['EXPRESSES', 'EXERCISES', 'CHECKS']
  AND (
      mapping.mapping_id IS NULL
      OR NOT (valueType(mapping.mapping_id) STARTS WITH 'STRING')
      OR mapping.mapping_id = ''
      OR mapping.basis IS NULL
      OR NOT (valueType(mapping.basis) STARTS WITH 'STRING')
      OR mapping.basis = ''
      OR mapping.inferred IS NULL
      OR NOT (valueType(mapping.inferred) STARTS WITH 'BOOLEAN')
      OR mapping.provenance_json IS NULL
      OR NOT (valueType(mapping.provenance_json) STARTS WITH 'STRING')
      OR mapping.provenance_json = ''
  )
RETURN type(mapping) AS relation,
       coalesce(mapping.mapping_id, '<missing>') AS mapping_id
ORDER BY relation, mapping_id
```

Any row raises `AnalyticalQueryError` rather than silently treating a malformed participating mapping as absence. This is a targeted mapping-property guard, not a comprehensive graph-integrity audit.

### Model-type compatibility guard

```cypher
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_SCENARIO {version_id: $ukg_version_id}]
  ->(scenario:Scenario {version_id: $ukg_version_id})
MATCH (scenario)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(step:ScenarioStep {version_id: $ukg_version_id})
MATCH (step)-[mapping:EXPRESSES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(element:ModelElement {version_id: $ukg_version_id})
WHERE (step.clause = 'when'
       AND NOT (element.element_type IN $activity_element_types))
   OR (step.clause = 'then'
       AND NOT (element.element_type IN $outcome_element_types))
RETURN mapping.mapping_id AS mapping_id,
       'EXPRESSES' AS relation,
       step.step_id AS source_id,
       element.element_id AS target_id,
       element.element_type AS target_type
UNION ALL
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_TEST {version_id: $ukg_version_id}]
  ->(test_case:TestCase {version_id: $ukg_version_id})
MATCH (test_case)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(step:TestStep {version_id: $ukg_version_id})
MATCH (step)-[mapping:EXERCISES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(element:ModelElement {version_id: $ukg_version_id})
WHERE NOT (element.element_type IN $activity_element_types)
RETURN mapping.mapping_id AS mapping_id,
       'EXERCISES' AS relation,
       step.step_id AS source_id,
       element.element_id AS target_id,
       element.element_type AS target_type
UNION ALL
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_TEST {version_id: $ukg_version_id}]
  ->(test_case:TestCase {version_id: $ukg_version_id})
MATCH (test_case)-[:HAS_ASSERTION {version_id: $ukg_version_id}]
  ->(assertion:Assertion {version_id: $ukg_version_id})
MATCH (assertion)-[mapping:CHECKS {
  version_id: $ukg_version_id,
  basis: $basis
}]->(element:ModelElement {version_id: $ukg_version_id})
WHERE NOT (element.element_type IN $outcome_element_types)
RETURN mapping.mapping_id AS mapping_id,
       'CHECKS' AS relation,
       assertion.assertion_id AS source_id,
       element.element_id AS target_id,
       element.element_type AS target_type
```

### Main analytical query

```cypher
MATCH (root:UkgVersion {version_id: $ukg_version_id})
MATCH (root)-[:HAS_MODEL {version_id: $ukg_version_id}]
  ->(process:ProcessModel {version_id: $ukg_version_id})
MATCH (root)-[:HAS_SCENARIO {version_id: $ukg_version_id}]
  ->(scenario:Scenario {version_id: $ukg_version_id})
MATCH (scenario)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(when_step:ScenarioStep {version_id: $ukg_version_id, clause: 'when'})
MATCH (when_step)-[when_mapping:EXPRESSES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(activity:ModelElement {version_id: $ukg_version_id})
WHERE activity.element_type IN $activity_element_types
MATCH (process)-[:HAS_ELEMENT {version_id: $ukg_version_id}]->(activity)
MATCH (root)-[:HAS_TEST {version_id: $ukg_version_id}]
  ->(test_case:TestCase {version_id: $ukg_version_id})
MATCH (test_case)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(test_step:TestStep {version_id: $ukg_version_id})
MATCH (test_step)-[exercise_mapping:EXERCISES {
  version_id: $ukg_version_id,
  basis: $basis
}]->(activity)
OPTIONAL MATCH (scenario)-[:HAS_STEP {version_id: $ukg_version_id}]
  ->(then_step:ScenarioStep {version_id: $ukg_version_id, clause: 'then'})
  -[then_mapping:EXPRESSES {
    version_id: $ukg_version_id,
    basis: $basis
  }]->(outcome:ModelElement {version_id: $ukg_version_id})
  <-[:HAS_ELEMENT {version_id: $ukg_version_id}]-(process)
WHERE outcome.element_type IN $outcome_element_types
OPTIONAL MATCH (test_case)-[:HAS_ASSERTION {version_id: $ukg_version_id}]
  ->(assertion:Assertion {version_id: $ukg_version_id})
  -[assertion_mapping:CHECKS {
    version_id: $ukg_version_id,
    basis: $basis
  }]->(outcome)
RETURN
  scenario.scenario_id AS scenario_id,
  scenario.revision AS scenario_revision,
  test_case.test_id AS test_id,
  test_case.revision AS test_revision,
  when_step.step_id AS when_step_id,
  then_step.step_id AS then_step_id,
  activity.element_id AS activity_element_id,
  outcome.element_id AS outcome_element_id,
  test_step.step_id AS test_step_id,
  assertion.assertion_id AS assertion_id,
  when_mapping.mapping_id AS when_mapping_id,
  exercise_mapping.mapping_id AS exercise_mapping_id,
  then_mapping.mapping_id AS then_mapping_id,
  assertion_mapping.mapping_id AS assertion_mapping_id,
  when_mapping.basis AS when_basis,
  exercise_mapping.basis AS exercise_basis,
  then_mapping.basis AS then_basis,
  assertion_mapping.basis AS assertion_basis,
  when_mapping.inferred AS when_inferred,
  exercise_mapping.inferred AS exercise_inferred,
  then_mapping.inferred AS then_inferred,
  assertion_mapping.inferred AS assertion_inferred,
  when_mapping.provenance_json AS when_provenance_json,
  exercise_mapping.provenance_json AS exercise_provenance_json,
  then_mapping.provenance_json AS then_provenance_json,
  assertion_mapping.provenance_json AS assertion_provenance_json
ORDER BY
  scenario_id,
  scenario_revision,
  test_id,
  test_revision,
  when_step_id,
  activity_element_id,
  test_step_id,
  then_step_id,
  outcome_element_id,
  assertion_id,
  when_mapping_id,
  exercise_mapping_id,
  then_mapping_id,
  assertion_mapping_id
```

The output column alias is `when_step_id` (not `scenario_when_step_id`). Finding identity is computed by shared deterministic `query_finding_id` and final ordering by shared `query_finding_sort_key`.

## Query semantics and safeguards

- Mandatory structural chain: Scenario → WHEN step → EXPRESSES → activity ModelElement ← EXERCISES ← TestStep ← TestCase.
- Optional chain: Scenario → THEN step → EXPRESSES → outcome ModelElement (same process) ← CHECKS ← Assertion ← HAS_ASSERTION ← same TestCase.
- Every node and relationship pattern is version-scoped; all ownership paths (`HAS_MODEL`, `HAS_SCENARIO`, `HAS_TEST`, `HAS_STEP`, `HAS_ASSERTION`, `HAS_ELEMENT`) are enforced.
- Missing THEN/outcome preserves primary finding; matched THEN/outcome without matching CHECKS preserves outcome and mapping provenance but returns no assertion; unmatched assertions from another test case or checking another outcome are excluded.
- Multiple WHEN steps, test steps, model elements, THEN mappings, and assertions preserve the same finding granularity as `InMemoryQueryAdapter`; duplicate `finding_id` rows are deduplicated; final findings are sorted deterministically.
- `provenance_json` is parsed only for actually matched relationships; combined provenance is deduplicated/sorted using shared semantics. `basis` and `inferred` are validated; `QueryFinding` exposes `basis` per finding and has no per-mapping `inferred` field.
- Read-only execution uses `session.execute_read` and only MATCH/OPTIONAL MATCH/RETURN/WHERE/ORDER BY statements.
- Error semantics: unsupported query parameters, snapshot version mismatch, missing version, malformed participating mapping properties, incompatible model types, malformed/inconsistent result records, and Neo4j/driver failures raise `AnalyticalQueryError`; a valid version with no structural match returns `()`.

### Integrity guarantee precision

This adapter performs:

- version and ownership constraints in the analytical query;
- targeted required-property checks on all version-local `EXPRESSES`/`EXERCISES`/`CHECKS` relationships;
- explicit model-type compatibility checks;
- returned-record consistency checks during domain transformation.

It is **not** a comprehensive persisted-graph corruption auditor and does not replace `Neo4jUkgRepository` domain-digest retrieval verification. Raw database corruption outside these checks (for example unrelated nodes, duplicate relationship keys, or altered non-participating graph data) is not exhaustively detected by this adapter.

## Neo4j record-to-domain transformation

`Neo4jQueryAdapter._transform_records` validates each returned row, requires mandatory identifiers/basis/booleans/provenance JSON, validates optional branch grouping, parses provenance using `provenance_from_json`, constructs `QueryFinding` with shared `query_finding_id`, deduplicates by `finding_id`, and sorts with shared `query_finding_sort_key`. Missing required fields, malformed JSON, inconsistent optional fields, basis mismatches, or missing assertion mappings raise `AnalyticalQueryError`. No Python matching over `ukg` graph contents occurs.

## Demo modes and commands

```powershell
# Existing default in-memory mode (unchanged, Neo4j-free)
.\.venv\Scripts\python.exe scripts\demo_source_kg.py

# Existing persistence/retrieval-only mode
.\.venv\Scripts\python.exe scripts\demo_source_kg.py --neo4j

# New persisted analytical Cypher mode
.\.venv\Scripts\python.exe scripts\demo_source_kg.py --neo4j --analyze
```

`--neo4j --analyze` uses `create_neo4j_application()` and `analyze_persisted_ukg(request)`. Output distinguishes UKG construction, persistence/reuse, selected version, `execution_backend=neo4j_cypher`, `analytical_matching=persisted_neo4j_ukg`, `used_in_memory_ukg_for_matching=False`, query findings, structural findings, evidence candidates, validation assessment, and Browser visualization query. Expected sample: one finding, one structural finding, one evidence candidate, zero candidates, `not_assessed`, four participating mapping IDs, unchanged demonstration UKG.

`--analyze` without `--neo4j` and any other unsupported argument combination exit with a usage error.

## Neo4j Browser visualization query

Read-only, version-scoped, returns all eight participating nodes and all eight existing participating relationships explicitly (four ownership relationships plus EXPRESSES/EXERCISES/CHECKS); it does not rely on Browser auto-displaying unreturned relationships.

```cypher
:param version_id => 'ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731';
:param basis => 'explicit_fixture';
:param activity_types => ["businessRuleTask", "callActivity", "manualTask", "receiveTask", "scriptTask", "sendTask", "serviceTask", "subProcess", "task", "transaction", "userTask"];
:param outcome_types => ["endEvent", "intermediateThrowEvent"];

MATCH (root:UkgVersion {version_id: $version_id})
MATCH (root)-[:HAS_MODEL {version_id: $version_id}]
  ->(process:ProcessModel {version_id: $version_id})
MATCH (root)-[:HAS_SCENARIO {version_id: $version_id}]
  ->(scenario:Scenario {version_id: $version_id})
MATCH (root)-[:HAS_TEST {version_id: $version_id}]
  ->(test_case:TestCase {version_id: $version_id})
MATCH (scenario)-[scenario_when_has_step:HAS_STEP {version_id: $version_id}]
  ->(when_step:ScenarioStep {version_id: $version_id, clause: 'when'})
MATCH (when_step)-[when_mapping:EXPRESSES {
  version_id: $version_id,
  basis: $basis
}]->(activity:ModelElement {version_id: $version_id})
WHERE activity.element_type IN $activity_types
MATCH (process)-[:HAS_ELEMENT {version_id: $version_id}]->(activity)
MATCH (test_case)-[test_case_has_step:HAS_STEP {version_id: $version_id}]
  ->(test_step:TestStep {version_id: $version_id})
MATCH (test_step)-[exercise_mapping:EXERCISES {
  version_id: $version_id,
  basis: $basis
}]->(activity)
OPTIONAL MATCH (scenario)-[scenario_then_has_step:HAS_STEP {
  version_id: $version_id
}]->(then_step:ScenarioStep {version_id: $version_id, clause: 'then'})
  -[then_mapping:EXPRESSES {
    version_id: $version_id,
    basis: $basis
  }]->(outcome:ModelElement {version_id: $version_id})
  <-[:HAS_ELEMENT {version_id: $version_id}]-(process)
WHERE outcome.element_type IN $outcome_types
OPTIONAL MATCH (test_case)-[test_case_has_assertion:HAS_ASSERTION {
  version_id: $version_id
}]->(assertion:Assertion {version_id: $version_id})
  -[assertion_mapping:CHECKS {
    version_id: $version_id,
    basis: $basis
  }]->(outcome)
RETURN scenario,
       scenario_when_has_step,
       when_step,
       when_mapping,
       activity,
       exercise_mapping,
       test_step,
       test_case_has_step,
       test_case,
       scenario_then_has_step,
       then_step,
       then_mapping,
       outcome,
       assertion_mapping,
       assertion,
       test_case_has_assertion
ORDER BY
  scenario.scenario_id,
  when_step.position,
  activity.position,
  test_case.test_id,
  test_step.position,
  then_step.position,
  outcome.position,
  assertion.position
```

Automated integration verification asserts this query returns 8 nodes and 8 relationships for a test-owned sample UKG and leaves counts unchanged.

## Verification status (automated, 2026-12-19)

- Unit/architecture tests: **177 passed, 19 deselected**.
- Real Neo4j integration tests: **19 passed, 177 deselected** (11 new Step 4B tests plus 8 existing Step 4A tests), including full `QueryFinding` equality parity with `InMemoryQueryAdapter`, optional-match edge cases, multi-match granularity, version isolation, missing version, malformed mapping properties, incompatible model types, no-mutation counts, Browser visualization 8/8 nodes/relationships, and end-to-end `analyze_persisted_ukg` created/reused workflow.
- Ruff: all checks passed.
- Default in-memory demo: exit 0; existing output/message preserved.
- `--neo4j` persistence-only demo: exit 0; `outcome=reused`, `retrieved_graph_equals_constructed=True`.
- `--neo4j --analyze`: exit 0; executed against persisted Neo4j UKG; one QueryFinding with four mapping IDs; one StructuralFinding; one EvidenceCandidate; `candidates=0`; `assessments=1` with `not_assessed`.
- Demonstration UKG audit before/after: identity unchanged `ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`, 18 nodes / 27 relationships, database-wide 18/27, 0 cross-version relationships.
- Researcher manual acceptance: **pending**; do not mark Step 4B researcher-accepted until researcher confirms.

## Remaining limitations and deferred decisions

- Step 4C Analysis Run/Result persistence remains unimplemented; `analyze_persisted_ukg` returns an in-memory `AnalysisResult`.
- Query execution backend is demonstrated/verified in output/tests; domain records do not add a persisted backend field. Consider backend provenance explicitly for Step 4C.
- ADR-0022 historical same-artifact-ID-and-revision/different-content diagnostic remains deferred pending an artifact identity namespace/scope decision; absence of persistence diagnostics is not evidence of historical artifact consistency.
- Candidate Discovery is still an empty placeholder; structural findings remain provisional; validation remains `not_assessed`; no `VALIDATES` relationships or scientific validation conclusions are produced.
- Production CLI/REST, final ontology, automatic integration, LLM/Cypher generation, GraphRAG/embeddings/GNN, runtime observations, and actual test execution remain deferred.
