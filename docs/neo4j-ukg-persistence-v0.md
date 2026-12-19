# Neo4j UKG Persistence — V0 (Step 4A)

- **Scope:** Persist an already constructed, immutable, versioned `UkgGraph` in the existing local Neo4j instance, retrieve it as domain records, verify integrity, and inspect it manually in Neo4j Browser.
- **Status:** Step 4A accepted for the V0 vertical slice, subject to the explicitly documented ADR-0022 historical artifact diagnostic deferral. Implementation, automated Neo4j integration verification, and researcher-confirmed manual visual acceptance in Neo4j Browser are complete. Step 4B real analytical Cypher is now implemented and automatically verified in `docs/neo4j-analytical-query-v0.md` (researcher manual acceptance pending). Step 4C (Analysis Run/Result persistence) remains unimplemented.
- **Related:** ADR-0017, ADR-0021, ADR-0022, ADR-0023, `docs/vertical-slice-v0.md`, `docs/prototype-architecture-baseline.md`, `docs/neo4j-analytical-query-v0.md`.

## Boundaries

- Neo4j stores an already constructed UKG. The repository does not parse, integrate, or semantically construct knowledge.
- The three source graphs and integration edges remain actual connected graph nodes/relationships, not a serialized `UkgGraph` JSON snapshot.
- The UKG is immutable; analysis results remain separate. No `VALIDATES` relationship is produced.
- The application layer depends on `UkgRepositoryPort` only; all Neo4j driver/session/transaction/Cypher code stays in `infrastructure/neo4j/`.

## Repository contract and application integration

```python
class UkgRepositoryPort(Protocol):
    def save(self, ukg: UkgGraph) -> UkgPersistenceResult: ...
    def get(self, version_id: str) -> UkgGraph | None: ...
```

`UkgPersistenceResult` contains the `UkgVersion`, `UkgPersistenceOutcome` (`created` / `reused`), and an optional diagnostic tuple (reserved for future persistence integrity diagnostics).

`AnalysisOrchestrator` preserves unchanged `construct_ukg()` and in-memory `analyze()`, and adds:

- `construct_and_persist_ukg(request) -> PersistedUkgResult` — constructs the UKG once and calls `UkgRepositoryPort.save`.
- `get_ukg(version_id) -> UkgGraph | None` — retrieves through the repository.

`bootstrap.create_neo4j_application(connection=..., fixture_mappings=...)` wires the same application/components with `Neo4jUkgRepository` and explicitly initializes the schema once at startup. `create_in_memory_application()` remains Neo4j-driver-free.

## Physical graph schema

V0 labels/properties are temporary placement holders; this is not a final ontology.

### Nodes

- `:UkgVersion` — `version_id` (unique), `state_key` (unique), `construction_version`, `schema_version`, `domain_digest`.
- `:ProcessModel` — `version_local_key` (unique), `version_id`, `process_model_id`, `name`, `external_process_id`, `external_process_revision`, `bpmn_artifact_id`, `bpmn_artifact_revision`, optional `bpmn_internal_process_id`, flat provenance properties.
- `:ModelElement` — `version_local_key` (unique), `version_id`, `element_id`, `element_type`, `name`, `position`, optional `source_local_id`, flat provenance properties.
- `:Scenario` — `version_local_key` (unique), `version_id`, `scenario_id`, `revision`, `name`, `position`, flat provenance properties.
- `:ScenarioStep` — `version_local_key` (unique), `version_id`, `step_id`, `position`, `clause`, `text`, flat provenance properties.
- `:TestCase` — `version_local_key` (unique), `version_id`, `test_id`, `revision`, `name`, `position`, `inputs`, `preconditions`, flat provenance properties.
- `:TestStep` — `version_local_key` (unique), `version_id`, `step_id`, `position`, `action`, optional `source_local_id`, flat provenance properties.
- `:Assertion` — `version_local_key` (unique), `version_id`, `assertion_id`, `expression`, `position`, optional `source_local_id`, flat provenance properties.
- `:Artifact` — `version_local_key` (unique), `version_id`, `kind`, `artifact_id`, `revision`, `content_hash`, `status`, `position`, `diagnostics_json`, optional `external_process_id`, `bpmn_internal_process_id`, `diagnostic_codes`.

Flat provenance properties are:

```text
provenance_kind, provenance_artifact_id, provenance_revision,
provenance_content_hash,
provenance_external_process_id (optional),
provenance_bpmn_internal_process_id (optional)
```

### Relationships

- Ownership/lineage: `HAS_MODEL`, `HAS_SCENARIO`, `HAS_TEST`, `HAS_ARTIFACT`, `HAS_ELEMENT`, `HAS_STEP`, `HAS_ASSERTION`, `REPRESENTS_PROCESS`, `REPRESENTS_SCENARIO`, `REPRESENTS_TEST`.
- Model flows: `(ModelElement)-[:FLOWS_TO]->(ModelElement)` with `flow_key`, `flow_id`, `source_element_id`, `target_element_id`, `condition` (optional), `source_local_id` (optional), `position`, `version_id`, provenance properties.
- Integration: `EXPRESSES` (`ScenarioStep → ModelElement`), `EXERCISES` (`TestStep → ModelElement`), `CHECKS` (`Assertion → ModelElement`) with `mapping_key`, `mapping_id`, `basis`, `inferred`, `position`, `version_id`, and canonical JSON `provenance_json` containing every provenance record in order.
- All relationships carry `version_id` and connect only nodes of that same UKG version.

`REPRESENTS_*` are physical artifact-lineage links, not validation relationships.

## Version-local physical identity

All physical node keys are deterministic SHA-256 values:

```text
version_local_key = "vloc-" + sha256(canonical_json(
    [version_id, node_kind, *identity_parts]
))
```

Identity parts:

```text
ProcessModel  (process_model_id)
ModelElement  (element_id)
Scenario      (scenario_id, revision)
ScenarioStep  (step_id)
TestCase      (test_id, revision)
TestStep      (step_id)
Assertion     (assertion_id)
Artifact      (kind, artifact_id, revision, content_hash)
```

Flow/integration relationship keys similarly use `"vrel-"` with `version_id`, relationship type, endpoints, and `flow_id`/`mapping_id`. Domain identities and `version_id` remain stored separately for inspection and future Cypher queries. Neo4j internal IDs are never domain identities.

## Constraints and indexes

`initialize_ukg_schema(connection)` applies these idempotently (Community-compatible; no NODE KEY or Enterprise-only features):

- unique constraints on `:UkgVersion.version_id`, `:UkgVersion.state_key`, and `version_local_key` for every version-owned node label;
- indexes on `version_id` for version-owned node labels and a composite `:Artifact` index on `(kind, artifact_id, revision)`.

No schema drop, data deletion, or migration framework is used. Schema initialization runs once at Neo4j application composition (`create_neo4j_application`) or via the explicit `initialize_neo4j_schema(connection)` helper, not on every repository operation.

## Atomicity, concurrency, immutability, and integrity

- `Neo4jUkgRepository.save()` performs all writes for a new UKG in one `session.execute_write` transaction.
- `get()` uses one read transaction.
- Existing equivalent version: return `REUSED` without creating duplicates.
- Existing version with different content or state-key conflict: raise `UkgPersistenceError`; never overwrite.
- Constraint/concurrency failure: the failed transaction rolls back; recovery uses a fresh read transaction and returns `REUSED` only after exact graph equivalence verification, otherwise raises `UkgPersistenceError`.
- All relationship writes are matched to version-scoped endpoints; post-write retrieval verifies the graph before commit.
- No repository update/delete operations exist.

### Complete-domain integrity digest

The `:UkgVersion` root stores `domain_digest = compute_ukg_domain_digest(ukg)`, a SHA-256 over canonical JSON of every domain field relevant to round-trip equality:

- version metadata;
- all model/scenario/test graph records, fields, and tuple ordering;
- all integration mappings, order, basis/inferred, and all provenance records;
- all artifact states, content hashes, statuses, process metadata, and diagnostics.

Physical-only metadata (`version_local_key`, `version_id` duplication, relationship keys, `position` properties, `domain_digest` itself, labels) is excluded from the digest. Retrieval reconstructs actual nodes/relationships, validates ownership/endpoint/version/position/key consistency, computes the digest from reconstructed domain records, and raises `UkgPersistenceError` on mismatch. A missing version returns `None`; a present but incomplete/corrupt graph raises an error.

## Provenance and artifact-state persistence

- Single-provenance nodes and flows store flat provenance properties.
- Integration mappings store all provenance records in canonical `provenance_json`.
- Artifact states are version-local `:Artifact` nodes; full `Diagnostic` records are stored in `diagnostics_json` and status/process/hash fields are preserved.
- Diagnostic-only/unrepresented artifacts remain present; no artifact is dropped because it was not mapped.
- Browser can inspect all properties per node/relationship; Step 4B `Neo4jQueryAdapter` reads mapping basis/provenance and artifact provenance through read-only Cypher (see `docs/neo4j-analytical-query-v0.md`).

## Historical artifact revision/content integrity policy

ADR-0022 requires a diagnostic for same external artifact ID + revision with different content, but does not require rejection. **This focused diagnostic is deferred in Step 4A** because the accepted contracts do not define the namespace in which external artifact IDs are globally unique:

- `ArtifactIdentity` contains only kind/artifact_id/revision, with no scope or source-system identifier;
- `AnalysisScope` is not part of `UkgGraph` persistence;
- ADR-0003 defers exact identity metadata/schema and ADR-0009 does not declare artifact IDs globally unique across scopes.

Implementing repository-wide ID+revision comparison would invent an unapproved scope/namespace policy. When a later accepted decision establishes artifact identity namespace/scope metadata, persist the required scope metadata and compare historical states within that namespace; do not reject changed content, do not overwrite prior versions, and keep the diagnostic separate from scientific validation. `UkgPersistenceResult.diagnostics` is reserved for that future obligation and currently remains empty.

## Retrieval and round-trip policy

`get(version_id)` reconstructs all immutable domain records with stored ordering:

- model elements/flows by `position`;
- scenarios and their steps by position;
- test cases, test steps, assertions by position;
- test inputs/preconditions in stored order;
- integration mappings by stored `position`;
- artifact states by `position`, including diagnostics/process metadata.

`retrieved == original` is the round-trip equivalence criterion (domain dataclass equality).

## Demo modes

In-memory (unchanged, no Neo4j/driver/credentials required):

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe scripts\demo_source_kg.py
```

Persistence-enabled (requires local Neo4j and exported environment variables):

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe scripts\demo_source_kg.py --neo4j
```

`--neo4j` constructs the sample UKG once, initializes schema at application startup, persists it, retrieves it, verifies round-trip equality, prints outcome/version/state key/counts/diagnostics and Browser inspection commands, and leaves the graph in Neo4j. It does not run the in-memory analysis pipeline in persistence-only mode.

### Verified PowerShell environment loading

`run.bat` does not export its child-process environment back into the parent PowerShell session. To load the ignored `.env` into the current PowerShell session (no values printed) before running integration tests or `--neo4j`:

```powershell
Get-Content .env |
  Where-Object { $_ -match '^\s*[^#][^=]*=' } |
  ForEach-Object {
    $name, $value = $_ -split '=', 2
    Set-Item -Path "Env:$($name.Trim())" -Value $value.Trim().Trim('"')
  }
```

For PyCharm, set `NEO4J_URI`, `NEO4J_USER`, and `NEO4J_PASSWORD` in the Run/Debug Configuration → Environment variables (or an approved EnvFile mechanism) using the ignored `.env` values; do not commit or print credentials. `run.bat` can start/check the container, but does not itself populate a separate PyCharm process environment.

## Neo4j Browser visualization

URL: `http://localhost:7474/browser/` — Bolt `bolt://localhost:7687`. Start with `docker compose up -d`. Use `NEO4J_USER`/`NEO4J_PASSWORD` from ignored `.env`. Paste:

```cypher
:param version_id => 'the-actual-version-id';
```

Ready-to-run read-only queries (also printed by `--neo4j`):

```cypher
// A. List stored UKG versions
MATCH (v:UkgVersion)
RETURN v.version_id AS version_id, v.state_key AS state_key,
       v.construction_version AS construction_version,
       v.schema_version AS schema_version, v.domain_digest AS domain_digest
ORDER BY v.version_id;

// B. Complete selected UKG (version-scoped nodes and relationships)
MATCH (a {version_id: $version_id})
OPTIONAL MATCH (a)-[r {version_id: $version_id}]->(b {version_id: $version_id})
RETURN a, r, b;

// C. Model KG
MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_MODEL {version_id: $version_id}]->(pm:ProcessModel)
WHERE pm.version_id = $version_id
MATCH (pm)-[:HAS_ELEMENT {version_id: $version_id}]->(el:ModelElement)
WHERE el.version_id = $version_id
OPTIONAL MATCH (el)-[flow:FLOWS_TO {version_id: $version_id}]->(next:ModelElement)
WHERE next.version_id = $version_id
RETURN pm, el, flow, next
ORDER BY el.position;

// D. Scenario KG
MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_SCENARIO {version_id: $version_id}]->(s:Scenario)
WHERE s.version_id = $version_id
OPTIONAL MATCH (s)-[:HAS_STEP {version_id: $version_id}]->(step:ScenarioStep)
WHERE step.version_id = $version_id
RETURN s, step
ORDER BY s.position, step.position;

// E. Test KG
MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_TEST {version_id: $version_id}]->(t:TestCase)
WHERE t.version_id = $version_id
OPTIONAL MATCH (t)-[:HAS_STEP {version_id: $version_id}]->(ts:TestStep)
WHERE ts.version_id = $version_id
OPTIONAL MATCH (t)-[:HAS_ASSERTION {version_id: $version_id}]->(a:Assertion)
WHERE a.version_id = $version_id
RETURN t, ts, a
ORDER BY t.position, ts.position, a.position;

// F. Display cross-source integration relationships
MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_SCENARIO {version_id: $version_id}]->(s:Scenario)
WHERE s.version_id = $version_id
MATCH (s)-[:HAS_STEP {version_id: $version_id}]
  ->(start:ScenarioStep {version_id: $version_id})
MATCH (start)-[r:EXPRESSES {version_id: $version_id}]
  ->(target:ModelElement {version_id: $version_id})
RETURN start, r, target
UNION ALL
MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_TEST {version_id: $version_id}]->(t:TestCase)
WHERE t.version_id = $version_id
MATCH (t)-[:HAS_STEP {version_id: $version_id}]
  ->(start:TestStep {version_id: $version_id})
MATCH (start)-[r:EXERCISES {version_id: $version_id}]
  ->(target:ModelElement {version_id: $version_id})
RETURN start, r, target
UNION ALL
MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_TEST {version_id: $version_id}]->(t:TestCase)
WHERE t.version_id = $version_id
MATCH (t)-[:HAS_ASSERTION {version_id: $version_id}]
  ->(start:Assertion {version_id: $version_id})
MATCH (start)-[r:CHECKS {version_id: $version_id}]
  ->(target:ModelElement {version_id: $version_id})
RETURN start, r, target;

// G. Inspect artifact provenance and mapping properties
MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_ARTIFACT {version_id: $version_id}]->(a:Artifact)
WHERE a.version_id = $version_id
RETURN a.artifact_id, a.kind, a.revision, a.content_hash, a.status,
       a.external_process_id, a.bpmn_internal_process_id,
       a.diagnostics_json;

MATCH (v:UkgVersion {version_id: $version_id})
MATCH (v)-[:HAS_SCENARIO {version_id: $version_id}]->(s:Scenario)
WHERE s.version_id = $version_id
MATCH (s)-[:HAS_STEP {version_id: $version_id}]
  ->(step:ScenarioStep {version_id: $version_id})
MATCH (step)-[r:EXPRESSES {version_id: $version_id}]
  ->(m:ModelElement {version_id: $version_id})
RETURN r.mapping_id, r.basis, r.inferred, r.provenance_json,
       step.step_id, m.element_id;

// H. Counts by label/type for selected version
MATCH (n) WHERE n.version_id = $version_id
UNWIND labels(n) AS label
RETURN 'node' AS kind, label AS name, count(*) AS count
UNION ALL
MATCH ()-[r]->() WHERE r.version_id = $version_id
RETURN 'relationship' AS kind, type(r) AS name, count(*) AS count
ORDER BY kind, name;

// I. Detect unexpected cross-version relationships
MATCH (a)-[r]->(b)
WHERE a.version_id = $version_id OR b.version_id = $version_id OR r.version_id = $version_id
WITH a, r, b
WHERE coalesce(a.version_id, '') <> $version_id
   OR coalesce(b.version_id, '') <> $version_id
   OR coalesce(r.version_id, '') <> $version_id
RETURN a, r, b;
```

All queries are read-only and use the exact versions printed by `--neo4j`.

## Observed demonstration graph (V0 sample)

The following counts were confirmed automatically by read-only database audit and independently by researcher visual inspection in Neo4j Browser:

- 18 nodes: `UkgVersion` 1, `ProcessModel` 1, `ModelElement` 4, `Scenario` 1, `ScenarioStep` 4, `TestCase` 1, `TestStep` 2, `Assertion` 1, `Artifact` 3.
- 27 relationships: `HAS_MODEL` 1, `HAS_SCENARIO` 1, `HAS_TEST` 1, `HAS_ARTIFACT` 3, `HAS_ELEMENT` 4, `HAS_STEP` 6 (4 Scenario + 2 Test), `HAS_ASSERTION` 1, `FLOWS_TO` 3, `EXPRESSES` 2, `EXERCISES` 1, `CHECKS` 1, `REPRESENTS_PROCESS` 1, `REPRESENTS_SCENARIO` 1, `REPRESENTS_TEST` 1.
- Database-wide counts also remained 18 nodes and 27 relationships after repeated execution, with 0 cross-version relationships.
- Existing domain identity unchanged: `ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`; state key `e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`; fixture fingerprint `fe5f7b45647b4a5b195d338c33d18799860ec1e6dca626e7d266ee86fed371f3`.
- No `VALIDATES` relationships or scientific validation claims.

## Test isolation

Integration tests use unique test-owned construction versions/version IDs and scoped cleanup:

```cypher
MATCH (n {version_id: $test_version_id})
DETACH DELETE n;
```

They never delete the demonstration `UkgVersion`, unrelated versions/relationships, or use unscoped `MATCH (n) DETACH DELETE n`. Cleanup targets only exact test-owned version IDs; test order is not assumed. `_cleanup` explicitly rejects the demonstration version ID, and all test cleanup now routes through that guard. Rollback verification additionally asserts that a failed save leaves only the pre-seeded conflicting node and no partial UKG nodes/relationships. No test database/container is required by default; current Community setup uses one local instance.

## Verification status

### Automated verification (OpenCode, 2026-12-19)

- Environment: Docker `29.7.2`; `kbvs-prototype-neo4j-1` (`neo4j:2026.05-community`) running and healthy on ports `7474`/`7687`.
- Environment loading: existing ignored `.env` loaded into the test PowerShell process without printing values (see the verified loader snippet above; `run.bat` does not export into a parent shell/PyCharm process).
- Neo4j integration tests: **8 passed, 151 deselected** (`pytest -m integration -v -rs`, exit code 0):
  - `test_neo4j_connectivity`
  - `test_schema_initialization_is_idempotent`
  - `test_persist_retrieve_and_round_trip_positive_ukg`
  - `test_versions_are_isolated_and_historical_graph_remains_immutable`
  - `test_missing_version_and_conflicting_content`
  - `test_corruption_detection_after_step_or_mapping_deletion`
  - `test_rollback_after_constraint_failure`
  - `test_concurrent_persistence_creates_and_reuses_without_duplicates`
- Unit/architecture tests: `151 passed, 8 deselected`; Ruff: `All checks passed!`.
- In-memory demo: exit code 0; existing in-memory output/identity preserved.
- Persistence-enabled demo: exit code 0; repeated runs returned `outcome=reused`, `integrity_diagnostics=()`, `retrieved_graph_equals_constructed=True`, with 4 model elements, 3 flows, 1 scenario, 4 scenario steps, 1 test case, 2 test steps, 1 assertion, 3 artifact states, and 4 mappings.
- Demonstration UKG remained retrievable and unchanged before/after integration tests and repeated demos: identity `ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`; database-wide counts 18 nodes / 27 relationships; 0 cross-version relationships.

### Researcher-confirmed manual acceptance (PyCharm + Neo4j Browser)

- Researcher reported Docker Desktop/Neo4j running, Browser reachable at `http://localhost:7474/browser/`, Bolt at `localhost:7687`, authentication successful, and PyCharm loading the existing `.env`.
- First `--neo4j` execution: persistence succeeded with `outcome=created`; round-trip equality was `True`; researcher visually inspected the persisted graph in Neo4j Browser.
- Second identical execution: `outcome=reused`, `integrity_diagnostics=()`, `retrieved_graph_equals_constructed=True`, all retrieved counts matched the sample, exit code 0.
- Neo4j Browser visual inspection confirmed 18 nodes / 27 relationships including 1 `UkgVersion`, 3 `Artifact`, 1 `ProcessModel`, 4 `ModelElement`, 1 `Scenario`, 4 `ScenarioStep`, 1 `TestCase`, 2 `TestStep`, 1 `Assertion`, 2 `EXPRESSES`, 1 `EXERCISES`, 1 `CHECKS`, and 3 `FLOWS_TO`; counts remained unchanged after repeated execution and Browser panel refresh.
- These are researcher-confirmed manual acceptance observations, separately corroborated by the automated checks above; they are not presented as automated tests run by the researcher.

### Neo4j notification investigation

- The previously observed warnings (`UnknownPropertyKeyWarning` for `construction_version`, `schema_version`, and `domain_digest`) were investigated without modifying/deleting the demonstration graph.
- Root cause: `_read_ukg_tx` is called at the start of the first save to check whether the version already exists. On an initially empty database, its `RETURN v.construction_version, v.schema_version, v.domain_digest` references property keys that have not yet been used anywhere; Neo4j emits compile-time `Neo.ClientNotification.Statement.UnknownPropertyKeyWarning` notifications ("property key is not in the database").
- This was confirmed read-only against the running database by running `EXPLAIN` on an equivalent query with a nonexistent property key: the same notification code/title/description was returned without executing or mutating anything. Once the first `UkgVersion` is created, those keys exist and later executions do not require the initial-introduction warning.
- Conclusion: harmless first-introduction database notification, not a persistence/integrity defect. Notifications were not suppressed. No graph deletion/recreation was performed to reproduce it.

## Deferred

- **Outstanding architectural decision (ADR-0022):** historical artifact revision/content integrity diagnostic remains deferred pending an explicit artifact identity namespace/scope decision; absence of persistence diagnostics must not be read as establishing historical artifact consistency. Do not resolve by inventing global/scope-local identity policy.
- Step 4B (now implemented/auto-verified in `docs/neo4j-analytical-query-v0.md`; researcher manual acceptance pending): real read-only analytical Cypher query adapter and parity with in-memory query semantics.
- Step 4C: Analysis Run/Result persistence, run history, failure persistence, retrieval by run ID; backend provenance in durable records remains an open consideration.
- Production bootstrap/CLI/REST, final ontology, scientific validation algorithms, automatic integration, runtime observations, and actual test execution.
