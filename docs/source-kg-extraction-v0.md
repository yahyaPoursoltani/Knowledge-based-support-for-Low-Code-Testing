# Source Knowledge Graph Extraction — V0

- **Status:** Step 2 implemented. Steps 3–7 are not implemented.
- **Date:** 2026-12-01
- **Scope:** Deterministic structural extraction from BPMN XML, per-scenario Gherkin snippets, Test JSON, and optional execution observations.
- **Authority:** ADR-0006, ADR-0009, ADR-0013, ADR-0016, ADR-0018, ADR-0021, ADR-0022; `docs/vertical-slice-v0.md`.

## What this step does and does not do

Step 2 builds three distinguishable source graph representations:

```text
BPMN XML             -> ModelGraph
Gherkin scenario     -> ScenarioGraph
Test JSON artifact   -> TestGraph
optional observations -> TestExecution records inside TestGraph
```

It also produces `ArtifactState` processing records and artifact-level diagnostics.

## Terminology

The **Source Knowledge Graph Builder** (`SourceKnowledgeGraphBuilder`) coordinates source artifact processing and the construction of the Model KG, Scenario KG, and Test KG. The term *Builder* describes its domain responsibility and does **not** imply the GoF Builder design pattern. Knowledge extraction and knowledge graph construction remain conceptually distinct responsibilities.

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

## Execution observations

Observations remain optional source information and are never automatically validation evidence.

- The observation's own revision and the referenced Test Case revision are distinct fields.
- An observation is associated only when both its `test_id` and `test_revision` match a graph-represented supplied Test Case.
- Unknown test, revision mismatch, incomplete fields, duplicate observation identity, malformed JSON, or an unrepresented test produce diagnostic-only processing; no `TestExecution` is created.
- A supplied `outcome` string is preserved when present; raw observation content is retained on the `TestExecution`.
- A passed observation does not by itself validate any Scenario.

## Artifact processing and diagnostics

`SourceKnowledgeGraphBuilder` returns:

```text
SourceKnowledgeGraphBuildResult(
  model_graph, scenario_graph, test_graph,
  artifact_states, diagnostics
)
```

- Every supplied BPMN/scenario/test/observation artifact receives an `ArtifactState`.
- Statuses distinguish `GRAPH_REPRESENTED` from `DIAGNOSTIC_ONLY` (and the enum supports supplied/parsed/unprocessed for later steps).
- Request-validation diagnostics are reused, not duplicated: `SourceKnowledgeGraphBuildResult.diagnostics` contains only new construction diagnostics; prior validation diagnostics are attached to the relevant artifact state.
- BPMN structural failure is fatal for source KG construction and raises `BpmnParseError`. Scenario/Test/observation failures are best-effort artifact diagnostics.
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
test/<test-id>@<revision>/execution/<observation-id>@<observation-revision>
```

Original BPMN element/flow IDs, Test local step/assertion IDs, and observation IDs are retained in `source_local_id` where available. These IDs are not Neo4j physical identities or UKG-version isolation; those remain Step 4 concerns.

## Step 1 contract corrections applied

- **C1:** execution observations now check the referenced Test Case revision; mismatches are diagnostics and are never associated with a different revision.
- **C2:** duplicate observation identity entries are included in deterministic order using content hashes in the UKG state key; no order-dependent first-wins behaviour.
- **C3:** non-text runtime content/identity fields are contract failures; empty but correctly typed Scenario/Test content remains best-effort diagnostic; accepted requests remain state-key computable.
- **C4:** deterministic graph-element identities prevent step/assertion/model collisions across artifacts, revisions, and kinds.
- **C5:** whitespace-only required scope/target/artifact identities and revisions are rejected; raw content is never trimmed before hashing.

## Demo

`scripts/demo_source_kg.py` loads the sample artifacts from
`data/sample/loan-approval/`:

- `loan-approval.bpmn` — BPMN XML with standard BPMN DI for bpmn.io/Camunda Modeler;
- `scenario.feature`;
- `test-case.json`;
- `execution-observation.json`.

The BPMN DI is presentation metadata only; the parser extracts direct process
flow elements and sequence flows, not diagram shapes/edges.

## Known limitations

- No UKG, integration mappings, Cypher, persistence, orchestration, CLI, or REST.
- Scenario Outline, Background, and nested BPMN subprocess extraction are deferred.
- Test JSON and observation formats are temporary.
- Semantic interpretation, alignment, LLM extraction, evidence sufficiency, and validation conclusions are deferred.

## Tests

Unit tests cover the supported subsets, all five corrections, provenance, deterministic identities, artifact inventory, best-effort diagnostics, and architecture boundaries. They do not require Neo4j.
