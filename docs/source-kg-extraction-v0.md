# Source Knowledge Graph Extraction — V0

- **Status:** Step 2 implemented. Step 3A extends the demo with in-memory fixture integration/UKG construction, Step 3B moves processing into shared application orchestration, Step 3C adds the in-memory structural analysis pipeline/AnalysisResult, Step 4A adds immutable versioned UKG persistence/retrieval in Neo4j (implemented and accepted for V0 after passing Neo4j integration tests and researcher-confirmed Browser acceptance, subject to the documented ADR-0022 deferral), and Step 4B adds real read-only analytical Cypher over the persisted UKG (automatically verified; researcher manual acceptance pending). Step 4C and Steps 5–7 are not implemented.
- **Date:** 2026-12-01
- **Scope:** Deterministic structural extraction from BPMN XML, per-scenario Gherkin snippets, and Test JSON.
- **Authority:** ADR-0006, ADR-0009, ADR-0013, ADR-0016, ADR-0018, ADR-0021, ADR-0022, ADR-0023; `docs/vertical-slice-v0.md`.

## What this step does and does not do

Step 2 builds three distinguishable source graph representations:

```text
BPMN XML             -> ModelGraph
Gherkin scenario     -> ScenarioGraph
Test JSON artifact   -> TestGraph
```

It also produces `ArtifactState` processing records and artifact-level diagnostics.

## Terminology

The **Source Knowledge Graph Builder** (`SourceKnowledgeGraphBuilder`) coordinates source artifact processing and the construction of the Model KG, Scenario KG, and Test KG. It depends on exactly three parsers: BPMN, Gherkin, and Test JSON. The term *Builder* describes its domain responsibility and does **not** imply the GoF Builder design pattern. Knowledge extraction and knowledge graph construction remain conceptually distinct responsibilities.

The builder does **not** perform:

- source graph integration;
- Unified Knowledge Graph construction;
- Cypher query execution;
- requirements validation;
- evidence sufficiency assessment.

It does **not**:

- integrate the source graphs into a UKG;
- create fixture or semantic integration relationships;
- execute Cypher;
- analyse scenarios or derive validation evidence;
- perform semantic extraction, alignment, or LLM interpretation;
- persist anything to Neo4j;
- execute tests.

Structural extraction is not semantic knowledge extraction. Extracted elements and steps are deterministic representations of supplied structure, not claims that the model correctly represents stakeholder intent.

## Supported BPMN subset

The BPMN parser (`infrastructure/parsers/bpmn_xml.py`) uses `xml.etree.ElementTree` and accepts:

- exactly one `<process>` element in the document;
- a required internal process `id`; `name` is preserved when present;
- direct-child activities: task, userTask, serviceTask, scriptTask, businessRuleTask, manualTask, sendTask, receiveTask, callActivity, subProcess, transaction;
- direct-child events: startEvent, endEvent, intermediateCatchEvent, intermediateThrowEvent, boundaryEvent;
- direct-child gateways: exclusiveGateway, inclusiveGateway, parallelGateway, eventBasedGateway, complexGateway;
- direct-child `sequenceFlow` elements with `id`, `sourceRef`, and `targetRef`;
- optional direct-child `conditionExpression` text on a sequence flow.

Limitations:

- Nested subprocess/lane content is not traversed.
- Every sequence-flow endpoint must be one of the supported extracted elements. A flow to an unsupported or missing element is a fatal supported-subset failure, not a silently ignored edge.
- Malformed XML, no process, multiple processes, missing internal process id, missing element ids, duplicate element ids, and incomplete sequence flows raise `BpmnParseError`.
- No BPMN execution, verification, reachability, token simulation, or semantic interpretation is performed.
- A missing or unsupported model element is **not** proof that behaviour is absent.

The external target process identity/revision, BPMN artifact identity/revision, and internal BPMN XML process id remain separate fields.

## Supported Gherkin subset

Each Scenario artifact contains exactly one plain Scenario snippet. Supported:

- optional `Feature:` line;
- one `Scenario:` line with a non-empty name;
- `Given`, `When`, `Then` steps;
- `And`/`But` continuation using the preceding clause;
- original step text and order;
- comments (`#`) and tags (`@...`) are ignored.

Artifact-level parse failures (diagnostic-only; other artifacts continue):

- `Scenario Outline` / `Scenario Template`;
- `Background`;
- Examples/tables and other unsupported syntax;
- multiple Scenarios in one excerpt;
- steps before a Scenario;
- `And`/`But` without a preceding clause;
- missing Scenario or name.

A Scenario is not required to contain all three clause types. Scenario Outline support is deferred.

## Temporary Test JSON format

```json
{
  "name": "Eligibility and approval",
  "steps": ["complete eligibility", {"id": "local-step-1", "action": "submit"}],
  "assertions": ["outcome is approved", {"id": "a1", "expression": "approved"}],
  "inputs": ["applicant=eligible"],
  "preconditions": ["customer is active"]
}
```

- `name` is required and non-empty.
- `steps` and `assertions` may be strings or objects with `action`/`expression`; object `id` is preserved as `source_local_id`.
- `inputs` and `preconditions` are lists of strings.
- Missing optional lists become empty.
- Unknown top-level fields are ignored.
- Malformed JSON, missing name, wrong field types, empty actions/expressions produce artifact-level diagnostics.
- This is **not** the final Camunda/CPT contract.

## External runtime observations

External test execution and runtime-observation ingestion are outside the current prototype scope and deferred to future work (ADR-0023). They are not accepted input, are not represented in the Test KG, and must not be replaced with fabricated execution results. Graph-derived behavioral evidence remains in scope and is discovered later from the UKG.

## Artifact processing and diagnostics

`SourceKnowledgeGraphBuilder` returns:

```text
SourceKnowledgeGraphBuildResult(
  model_graph, scenario_graph, test_graph,
  artifact_states, diagnostics
)
```

- Every supplied BPMN/scenario/test artifact receives an `ArtifactState`.
- Statuses distinguish `GRAPH_REPRESENTED` from `DIAGNOSTIC_ONLY` (and the enum supports supplied/parsed/unprocessed for later steps).
- Input-verification diagnostics are reused, not duplicated: `SourceKnowledgeGraphBuildResult.diagnostics` contains only new construction diagnostics; prior input-verification diagnostics are attached to the relevant artifact state.
- BPMN structural failure is fatal for source KG construction and raises `BpmnParseError`. Scenario/Test failures are best-effort artifact diagnostics.
- Output collections are ordered deterministically; artifact collection order does not change constructed output.

## Deterministic graph-element identity

Graph element IDs are temporary, readable, and content-independent. Components are percent-encoded so delimiters inside external IDs cannot create collisions.

```text
process-model/<bpmn-artifact-id>@<bpmn-artifact-revision>
model/<bpmn-artifact-id>@<revision>/element/<local-bpmn-id>
model/<bpmn-artifact-id>@<revision>/flow/<local-flow-id>
scenario/<scenario-id>@<revision>/step/<zero-based-position>
test/<test-id>@<revision>/step/<zero-based-position>
test/<test-id>@<revision>/assertion/<zero-based-position>
```

Original BPMN element/flow IDs and Test local step/assertion IDs are retained in `source_local_id` where available. These IDs are not Neo4j physical identities or UKG-version isolation; Step 4A now derives version-local physical keys separately in `infrastructure/neo4j/ukg_serialization.py` (see `docs/neo4j-ukg-persistence-v0.md`).

## Step 1 contract corrections applied

- **C1/C2:** removed with the external runtime-observation capability by ADR-0023.
- **C3:** non-text artifact content/identity fields are contract failures; empty but correctly typed Scenario/Test content remains best-effort diagnostic; accepted requests remain state-key computable.
- **C4:** deterministic graph-element identities prevent step/assertion/model collisions across artifacts, revisions, and kinds.
- **C5:** whitespace-only required scope/target/artifact identities and revisions are rejected; raw content is never trimmed before hashing.

## Demo

`scripts/demo_source_kg.py` loads the sample artifacts from
`data/sample/loan-approval/`:

- `loan-approval.bpmn` — BPMN XML with standard BPMN DI for bpmn.io/Camunda Modeler;
- `scenario.feature`;
- `test-case.json`.

The BPMN DI is presentation metadata only; the parser extracts direct process
flow elements and sequence flows, not diagram shapes/edges.

The default demo invokes the shared Step 3B/3C application workflow via
`create_in_memory_application()` and `AnalysisOrchestrator.analyze(request)`
using the explicit declarations in `analysis/fixtures/loan_approval.py`. It
prints Input Verification, the three source graphs, artifact inventory, source
construction diagnostics, UKG version, integration mappings, unmapped artifacts,
integration diagnostics, UKG summary, analysis run/method, candidate discovery
(empty placeholder), query findings, structural traceability, provisional
evidence candidates, validation assessments (`not_assessed`), and analysis result
summary. It does not require Neo4j, Docker, credentials, or external services
and does not implement real Cypher execution or scientific requirements
validation. Step 4A adds an explicit `scripts/demo_source_kg.py --neo4j` mode
that persists/retrieves the constructed UKG through the shared Neo4j
application factory and verifies round-trip domain equality; it requires local
Neo4j and exported `NEO4J_*` settings (see `docs/neo4j-ukg-persistence-v0.md`).
Step 4B adds `--neo4j --analyze` for real read-only analytical Cypher over the
persisted UKG through `analyze_persisted_ukg()` (see
`docs/neo4j-analytical-query-v0.md`).

## Known limitations

- Step 2 does not construct a UKG; Step 3A constructs an in-memory UKG from explicit fixtures only.
- Step 3B shares orchestration across adapters through application-owned ports; Step 3C provides a limited in-memory structural query/stage pipeline; Step 4A persists/retrieves immutable versioned UKGs in Neo4j (verified by passing Neo4j integration tests and researcher-confirmed Browser acceptance); Step 4B adds real read-only analytical Cypher over the persisted UKG (automatically verified; researcher manual acceptance pending). No Analysis Run/Result persistence, Candidate Discovery algorithm, requirements validation, production CLI, or REST exists yet.
- Scenario Outline, Background, and nested BPMN subprocess extraction are deferred.
- Test JSON format is temporary.
- External test execution/runtime observations are deferred (ADR-0023).
- Semantic interpretation, alignment, LLM extraction, evidence sufficiency, and validation conclusions are deferred.

## Tests

Unit tests cover the supported subsets, applicable contract corrections, provenance, deterministic identities, artifact inventory, best-effort diagnostics, and architecture boundaries. They do not require Neo4j.
