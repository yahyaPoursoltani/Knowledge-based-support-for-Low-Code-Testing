# Domain Concepts & Ubiquitous Language Summary

- **Session:** Domain Concepts & Ubiquitous Language (closed)
- **Date:** 2026-10-26
- **Scope:** V0 domain semantics only. Final graph schema, API, algorithm, evidence scoring, and implementation design remain deferred.
- **Source note:** `fig_Validation_Fail_Taxonomy.pdf` was referenced by the researcher but is not present in the repository; the staged flow is recorded from the researcher's statement (ADR-0012).
- **Addendum 2026-12-01:** graph-centric clarification recorded: three source KGs → integration → UKG → Cypher findings → provisional evidence. See ADR-0021 and ADR-0022; final ontology remains deferred.

## Research-context terms

### Requirement

A stakeholder/business need, rule, expectation, or intended behavior.

- **Not** a V0 operational input entity: no Requirement entities, IDs, or Requirement-to-Scenario mappings.
- A Requirement may be illustrated by multiple Scenarios (research context only).
- Findings are relative to the supplied behavioral specification, never "requirement coverage" or absolute requirement correctness.
- Explicit requirement traceability may be added later as a new concept.

### Input Verification

Structural and contractual correctness checking of incoming analysis requests and artifacts: required fields, artifact types/identifiers/revisions, required content, duplicate identities, request-level consistency, blocking errors, and non-blocking diagnostics.

- Engineering responsibility; does not parse artifact contents or establish behavioral/semantic correspondence.
- **Not** Requirements Validation.

**Project terminology constraint:** *Validation* is reserved for scientific requirements validation and its evidence, assessments, relationships, and conclusions. Structural input checking is **Input Verification**.

### Verification (thesis-specific)

Whether the BPMN model itself is technically/structurally valid: deadlocks, control-flow defects, exception handling, service/dependency wiring, executability.

- "Is the model built correctly?"
- **Out of scope** for the service; not the standard "implementation vs specification" meaning (ADR-0015).
- Distinct from Input Verification (request/artifact contracts vs BPMN technical correctness).

### Requirements Validation

Whether modeled and tested behavior corresponds to the expected behavior expressed by the supplied Scenarios. Within project terminology, this is the sense reserved for **Validation**.

- Questions: which existing Test Case(s) provide sufficient evidence to validate a Scenario's behavior, given its representation in the target BPMN model?
- Test Case origin (manual/generated/other) is irrelevant.
- The service performs evidence-based Validation Assessment, **not** BPMN-model Verification.
- "Validated" is relative to Scenario, artifact state, scope, tests, and available evidence — not absolute stakeholder correctness.

## Specification terms

### Feature

Lightweight organizational grouping for Scenarios from the same Gherkin specification.

- Not a reasoning entity, not a Validation Claim subject, not a Process.
- No Feature–Process mapping; no Feature-level persisted conclusions. Derived roll-ups only.

### Behavioral Example

The general concept of a concrete example illustrating intended behavior. A Scenario or Scenario Instance is a Behavioral Example; an Example Row alone is not.

### Scenario

A concrete, structured example of expected behavior in context, preserving Given (context/preconditions), When (action/event/trigger), Then (expected outcome), and And/But (clause continuation).

- A plain Gherkin `Scenario` directly represents one concrete Scenario and is one validation subject.
- Never flattened into unstructured text; not a Requirement and not a Test Case.

### Scenario Outline

A parameterized behavioral template. Not itself a concrete analysis subject.

### Example Row

A row in a Gherkin Examples table supplying concrete values. Not by itself a Behavioral Example.

### Scenario Instance

The concrete scenario produced by Scenario Outline + one Example Row.

- Independently assessable, because different rows may be covered by different tests.
- Same validation-subject role as a plain Scenario; provenance differs. Scenario and Scenario Instance are **not unconditional synonyms**.

## Process and scope terms

### Process

A domain/business process. Distinct from any BPMN artifact; conceptual identity must not collapse into a serialization.

### BPMN Artifact

A supplied BPMN representation of a Process at an artifact revision. One artifact may represent more than one Process (e.g. collaboration). Different revisions are different artifact versions.

### Target Process

The primary Process of an Analysis Scope, at one declared authoritative revision.

- V0: one target process revision per scope.
- No comparison of alternative representations or multiple revisions of the target inside one scope (ADR-0013).
- Sub-Processes, Call Activities, and supplied supporting Processes remain allowed.

### Application

A higher-level software/business context that may contain or coordinate multiple Processes. Application ≠ Analysis Scope.

### Analysis Scope

The explicitly declared artifact boundary over which one analysis may reason.

- Contains one Target Process (+ revision), supplied contained/supporting processes, and the declared Scenario set and Test Case set.
- Declared membership is authoritative; relationships inside may be inferred; out-of-scope references are diagnostics; silent expansion prohibited (ADR-0007).

### Owning Process

The Process a Scenario or Test Case is declared to belong to. Ownership ≠ participation: a test owned by one process may provide evidence for a scenario owned by another, within the same scope.

## Knowledge graph terms

### Model Knowledge Graph (Model KG)

A logical graph extracted from BPMN and other relevant models: process elements, events, activities, gateways, flows, conditions, behavioural relationships, with provenance to source artifacts. Final schema deferred.

### Scenario Knowledge Graph (Scenario KG)

A logical graph extracted from behavioural specifications: concrete scenarios, preconditions, actions/triggers, expected outcomes, step relationships, with provenance. Final schema deferred.

### Test Knowledge Graph (Test KG)

A logical graph extracted from Test Case definitions: steps, actions, expected paths/outcomes, and assertions, with provenance. External execution information is out of the current prototype scope (ADR-0023); Test specification and execution remain conceptually distinct. Final schema deferred.

### Knowledge Graph Integration

The construction of meaningful cross-source relationships among the three source KGs. Integration is not co-location of unrelated nodes under one version. It preserves provenance and distinguishes explicit from inferred relationships. V0 uses only explicit, replaceable research-fixture mappings, not discovered scientific relationships.

### Unified Knowledge Graph (UKG)

The integrated, versioned graph combining the Model KG, Scenario KG, and Test KG through integration relationships. The UKG is explicit graph state, not a snapshot collection, and is the object of validation-oriented Cypher queries. Integration constructs the UKG; queries are read-only consumers and do not construct or mutate it. Validation conclusions are not pre-populated in the UKG; analysis results are separate. Neo4j is the prototype platform; final ontology/schema/version-isolation mechanics are deferred. External runtime observations are out of current scope (ADR-0023).

### Graph Query Finding

The result of a read-only analytical Cypher query against exactly one UKG version: matched elements/paths plus provenance and mapping/query basis. A query finding is not automatically validation evidence; an empty finding is not proof of absence. Step 3C's `QueryFinding` carries scenario/test revisions and mapping `basis` alongside IDs and provenance; provisional `EvidenceCandidate`s may be derived from actual findings but remain non-validation evidence candidates.

### Validation Evidence Candidate

Provisional behavioural evidence derived from UKG query findings and provenance. It is not a sufficiency conclusion and not an established validation relationship.

### UKG Construction Version

The version of extraction behaviour, graph schema placement, and integration mappings used to build a UKG. It participates in UKG reuse identity and is distinct from external artifact identity, artifact content state, analysis method version, and Analysis Run.

### Analysis Method Version

The version of queries, stage implementations, and evidence rules used for analysis. Recorded in results; changes do not automatically rebuild the UKG.

## Test and evidence terms

### Test Case Definition

A definition of how behavior is checked: conditions, inputs/actions, expected assertions/outcomes. Also referred to as a Test Case.

- Scenario states expected behavior; Test Case states how it is checked.
- No one-to-one cardinality: one Scenario may need several Test Cases; one Test Case may serve several Scenarios.
- Origin is irrelevant.

### External Test Execution

A particular execution/observation of a Test Case on an operational system. Test Case ≠ Test Execution; the service does not execute tests. External test execution and runtime observations are deferred to future work and are not part of the current input or Test KG (ADR-0023).

### External Runtime Observation

Information from actual test execution: traces, runtime events, observed activity sequences, concrete assertion outcomes, or pass/fail results. Deferred; not part of the current prototype input.

### Graph-Derived Behavioral Evidence

Information discovered or inferred by UKG analysis: behavioral correspondence, activity ordering, model paths, preconditions, test actions, assertions, and relationships between scenarios, models, and test cases. It remains central to the research and must not be confused with observed runtime behavior.

### Evidence

Traceable information that may support, weaken, contradict, or leave unresolved a Validation Claim.

- Candidate sources: relevant test definitions, assertions, expected outcomes, and derived graph-query findings.
- Externally supplied runtime observations are outside the current prototype (ADR-0023); their absence is not evidence of absence.
- Structural correspondence, graph connectivity, query success, and a query result are not evidence by themselves.
- Existence ≠ sufficiency; the evidence model and sufficiency criteria are deferred.

### Analysis Signal

Information used to discover, prioritize, or reason about possible relationships or evidence — structural correspondence, graph paths, similarity, mappings, query findings, LLM suggestions.

- Analysis Signal ≠ Validation Evidence; not semantic validation proof by itself.
- Conceptual distinction only; **not** a modeled/persisted first-class entity in V0.
- Query findings may become provisional evidence candidates only through explicit derivation, never automatically.

### Structural Traceability

A defensible structural correspondence between Scenario behavior, its representation in the target BPMN model, and at least one supplied Test Case.

- Textual similarity, arbitrary external links, or unsupported associations do not establish it.
- Structural Traceability ≠ Semantic Validation, and it is **not semantic validation evidence by itself**; complete step-level validation is not required at this stage.
- Partial coverage is analytical context and may feed Semantic Validation Insufficiency, not automatically a Traceability Gap (ADR-0014).

## Analysis terms

### Candidate Relationship

A pre-analysis hypothesis that a Test Case may be relevant to a Scenario. Not a validated relationship; proposal by similarity/matching/LLM does not establish validation.

### Validation Claim

An internally formulated, evaluable proposition that a Test Case or combination provides relevant and sufficiently strong evidence for validating a Scenario within a scope and artifact state.

- Subject: one concrete Scenario (plain Scenario or Scenario Instance).
- Decomposition/cardinality per Scenario: deferred.

### Validation Assessment

The analytical conclusion produced by evaluating a Validation Claim against available evidence. Exact status vocabulary: deferred.

### Analytical Validation Relationship

The analyzed Scenario–Test relationship in the context of the target Process model, Analysis Scope, and artifact state:

```text
Scenario behavior -> representation in the BPMN model -> Test Case(s) -> available evidence
```

- May have a positive, insufficient, or otherwise unresolved analytical outcome.
- Candidate Relationship ≠ Analytical Validation Relationship ≠ External Scenario–Test Link (ADR-0014).

### Scenario–Test Relationship

Umbrella term for a relationship between a Scenario and one or more Test Cases; takes the candidate, analytical, or external-link form. Never automatically semantic validation.

## Staged validation-failure taxonomy

Staged, with stop branches — not simultaneous labels (ADR-0012):

```text
Specified behavior
  -> Represented?                       No -> Representation Gap (stop)
  -> Structurally traced?               No -> Traceability Gap (stop)
  -> Sufficient semantic evidence?      No -> Semantic Validation Insufficiency (stop)
  -> Validated (relative to available evidence)
```

- **Representation Gap** — supplied behavioral specification not sufficiently represented in the process model(s); relative to the scope, not absolute truth.
- **Traceability Gap** — represented behavior lacks a defensible model-grounded structural relation to supplied tests.
- **Semantic Validation Insufficiency** — represented and structurally traced, but evidence insufficient to establish that the test validates the specified behavior. Replaces the provisional "semantic validation gap"; not broadened.
- **MBTT** — research interpretation corresponding exactly to the third failure stage. Not a persisted status; explanations may name the correspondence. Not applicable to representation or traceability failures.
- **Validated** — sufficient evidence relative to Scenario, declared BPMN artifact state, available Test Cases/evidence, and scope. Not absolute stakeholder correctness.

V0 has no Contradictory Evidence or Validation Contradiction concept, no contradiction taxonomy, and no artifact-repair adjudication. If evidence is insufficient, the behavior is not established as validated.

Graph query findings and provisional evidence candidates do not by themselves satisfy the semantic-validation stage, and an empty finding is not proof of a gap or absence.

## Result and link terms

### Analysis Result

Persisted, immutable, run-addressable analytical output for a scope, recording the UKG version and analysis-method/query provenance. Not an External Scenario–Test Link; status vocabulary deferred. May expose graph query findings, artifact processing records, and provisional evidence candidates separately from assessments.

### External Scenario–Test Link

A persisted, user-facing Scenario–Test relationship owned and lifecycle-managed by the external subsystem. Analysis Result ≠ External Link; link-mutation authority remains deferred.

## Established relationships/cardinalities

- Requirement may be illustrated by multiple Scenarios (research context only).
- Feature groups Scenarios; never a validation subject.
- Scenario Outline + 1 Example Row = 1 Scenario Instance.
- Scenario ↔ Test Case: many-to-many (no one-to-one assumption); eventual validation relationships may be collective across multiple Test Cases.
- Test Case 1 → 0..* external Test Executions (future extension; not current prototype input).
- Three source KGs → integration → 1 versioned UKG.
- UKG 1 → 0..* read-only validation queries → query findings.
- Query findings → provisional evidence candidates; not automatically validation evidence.
- Analysis Scope: exactly 1 target Process at 1 authoritative revision; 0..* supporting Processes; declared Scenario/Test sets; evidence.
- Validation Claim subject: exactly 1 concrete Scenario; claim decomposition deferred.
- Analytical Validation Relationship: 1 Scenario ↔ 1..* Test Cases, grounded in the target model and artifact state.
- Taxonomy: exactly one failure stage per behavior (first failing stage).

## Rejected synonyms

- Requirement = Scenario
- Feature = Process
- Feature = reasoning/validation entity
- Process = BPMN artifact
- Scenario Outline = Example Row = Scenario Instance
- Scenario = Scenario Instance (unconditionally)
- Scenario = Test Case
- Test Case = Test Execution
- Analysis Signal = Validation Evidence
- Graph connectivity / query result = Validation Evidence
- Source KG = UKG
- KG integration = co-locating artifact nodes under one version
- Candidate Relationship = Analytical/validated relationship
- Validation Claim = Validation Assessment
- Analysis Result = External Validation Link
- Analytical Validation Relationship = External Validation Link
- Structural Traceability = Semantic Validation
- Representation Gap = Traceability Gap = Semantic Validation Insufficiency
- MBTT = Traceability Gap or any missing test
- Verification = Validation
- Validated = absolute stakeholder correctness
- Fixture mapping = discovered scientific relationship

## Unresolved/deferred domain questions

- Final Model/Scenario/Test/UKG schemas and integration/alignment algorithms beyond explicit fixtures.
- Query generation strategy and query catalogue.
- Validation Claim decomposition/cardinality per Scenario; collective many-to-many evidence.
- Evidence model, evidence-source selection, and sufficiency criteria.
- External test execution/runtime observation ingestion (future extension; ADR-0023).
- What makes a structural correspondence "defensible"; directionality/multiplicity of trace relations.
- How partial representation/trace coverage is recorded as analytical context.
- Precise relation between Analytical Validation Relationship and the Claim/Assessment pair.
- Whether/how established validation relationships are materialised (UKG edges, results, or other).
- Persisted status vocabulary; explanation structure.
- Whether/how Requirements become traceable inputs later.
- External link lifecycle and mutation authority.
- Composite/application-level scopes, reusable scenarios/tests.
- Whether model-quality findings from external tools could enter as context.
- Add `fig_Validation_Fail_Taxonomy.pdf` for source cross-checking.
