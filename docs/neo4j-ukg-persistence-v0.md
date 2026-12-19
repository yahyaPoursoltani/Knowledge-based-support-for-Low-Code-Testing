# Neo4j UKG Persistence — V0 (Step 4A)

- **Scope:** Persist an already constructed, immutable, versioned `UkgGraph` in the existing local Neo4j instance, retrieve it as domain records, verify integrity, and inspect it manually in Neo4j Browser.
- **Status:** Step 4A implementation complete; real Neo4j integration/demo verification is pending/blocked when Docker or exported credentials are unavailable. Step 4B (real analytical Cypher adapter) and Step 4C (Analysis Run/Result persistence) remain unimplemented.
- **Related:** ADR-0017, ADR-0021, ADR-0022, ADR-0023, `docs/vertical-slice-v0.md`, `docs/prototype-architecture-baseline.md`.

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
- Browser can inspect all properties per node/relationship; future Step 4B Cypher can read mapping basis/provenance and artifact provenance.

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

## Expected positive sample graph

- 18 nodes: `UkgVersion` 1, `ProcessModel` 1, `ModelElement` 4, `Scenario` 1, `ScenarioStep` 4, `TestCase` 1, `TestStep` 2, `Assertion` 1, `Artifact` 3.
- 27 relationships: `HAS_MODEL` 1, `HAS_SCENARIO` 1, `HAS_TEST` 1, `HAS_ARTIFACT` 3, `HAS_ELEMENT` 4, `HAS_STEP` 6 (4 Scenario + 2 Test), `HAS_ASSERTION` 1, `FLOWS_TO` 3, `EXPRESSES` 2, `EXERCISES` 1, `CHECKS` 1, `REPRESENTS_PROCESS` 1, `REPRESENTS_SCENARIO` 1, `REPRESENTS_TEST` 1.
- Existing domain identity unchanged: `ukg-e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`; state key `e86f29f8a93ec55b144ee09aae0d085e94fd9b637695723609c7e66228fd9731`; fixture fingerprint `fe5f7b45647b4a5b195d338c33d18799860ec1e6dca626e7d266ee86fed371f3`.
- No `VALIDATES` relationships or scientific validation claims.

## Test isolation

Integration tests use unique test-owned construction versions/version IDs and scoped cleanup:

```cypher
MATCH (n {version_id: $test_version_id})
DETACH DELETE n;
```

They never delete the demonstration `UkgVersion`, unrelated versions/relationships, or use unscoped `MATCH (n) DETACH DELETE n`. Cleanup targets only exact test-owned version IDs; test order is not assumed. No test database/container is required by default; current Community setup uses one local instance.

## Verification status

- Unit tests: `151 passed, 8 deselected` (all existing 139 plus Step 4A unit tests).
- Ruff: all checks passed.
- Architecture-boundary tests: passed.
- Real Neo4j integration tests: **not executed successfully** in this environment; Docker daemon is unavailable (`//./pipe/dockerDesktopLinuxEngine` missing) and the process environment did not export `NEO4J_PASSWORD` during verification. Integration suite reported 8 skipped; this is **incomplete database acceptance**, not successful persistence verification.
- Persistence-enabled demo was attempted without exported credentials and failed explicitly with `ConfigurationError`; Neo4j-backed demo/Browser persistence is pending Docker availability.

## Deferred

- Step 4B: real read-only analytical Cypher query adapter and parity with in-memory query semantics, query-finding verification follow-ups.
- Step 4C: Analysis Run/Result persistence, run history, failure persistence, retrieval by run ID.
- Historical artifact revision/content integrity diagnostic pending artifact identity namespace/scope decision.
- Production bootstrap/CLI/REST, final ontology, scientific validation algorithms, automatic integration, runtime observations, and actual test execution.
