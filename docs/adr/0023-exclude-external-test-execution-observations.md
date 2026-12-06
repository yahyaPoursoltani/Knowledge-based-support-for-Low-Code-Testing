# ADR-0023: Exclude external test execution observations from the current prototype

- **Status:** Accepted
- **Date:** 2026-12-01
- **Scope:** Knowledge-Based Validation Service — current thesis prototype
- **Related:** ADR-0002, ADR-0003, ADR-0006, ADR-0018, ADR-0021, ADR-0022

## Context

The prototype accepts BPMN models, behavioral scenarios, and Test Case definitions and constructs three source knowledge graphs for later UKG integration and graph-based analysis.

Earlier prototype code also accepted externally supplied test execution observations and associated them with Test Cases. The primary research objective does not require actual test execution, runtime monitoring, or concrete pass/fail outcomes. Test execution has been delegated to separate undergraduate projects whose availability is uncertain. Keeping observation ingestion added domain, request, parser, identity, builder, demo, and test complexity without contributing to the source-graph research question.

## Problem statement

Should the current thesis prototype include external runtime observations as an input source?

## Research scope

The prototype remains centred on:

```text
BPMN models + behavioral scenarios + Test Case definitions
  -> Source KG construction (Model KG + Scenario KG + Test KG)
  -> source KG integration and UKG construction
  -> Cypher-based analysis of the existing UKG
  -> graph-derived behavioral evidence
  -> validation assessment
```

Graph-derived behavioral evidence remains essential. External runtime observations are not required for it, and absence of runtime observations must not be treated as absence of validation evidence.

## Decision

Select **alternative 3**: remove externally supplied test execution observations from the current prototype and defer runtime observation support to future work.

The active input contract contains exactly the three primary knowledge sources. The prototype does not require an execution engine, an operational low-code application, runtime traces, execution logs, concrete Passed/Failed outcomes, or deliverables from external projects.

## Considered alternatives

1. **Retain external observations as optional input.** Preserves a possible evidence channel, but keeps a large unused capability and implies a dependency on uncertain external execution projects.
2. **Make external observations mandatory.** Maximizes empirical runtime evidence, but makes the thesis prototype unevaluable without external deliverables.
3. **Remove observations from the current prototype and defer them.** Keeps the prototype independently implementable/evaluable and preserves the research focus on graph-derived evidence. **Selected.**

Selection of alternative 3 is accompanied by a targeted research-document compatibility review. The local proposal and SoSyM article were reviewed with targeted searches; no requirement was found that the current prototype must ingest runtime observations. This is not a claim of complete formal verification of all research documents.

## Benefits

- Independent implementation and evaluation without external execution projects.
- Smaller input contract, domain model, parser surface, builder, demo, and test suite.
- Clear separation between graph-derived behavioral evidence and observed runtime behavior.
- No accidental claim that a model-derived path or assertion is an actual execution trace.
- UKG/source-KG scope stays focused on model, scenario, and test knowledge.

## Limitations

- No empirical runtime evidence is available in the current prototype.
- Future validation assessment must not be derived from fabricated or synthetic execution results.
- If runtime observations are reintroduced, the removed implementation can be consulted in Git history, but no compatibility interfaces are retained.
- The UKG construction identity changes for the same three artifacts because the observation component was removed from the state-key schema.

## Consequences for domain models and application contracts

- Removed: `ExecutionObservation`, `TestExecution`, `ArtifactKind.EXECUTION_OBSERVATION`, observation identities/provenance/associations, the `executions` field of `TestCase`, and the `execution_observations` field of `AnalysisRequest`.
- Removed observation-specific validation rules and diagnostics.
- Test Case definitions, steps, assertions, inputs, preconditions, provenance, and identities remain.
- No replacement runtime-observation abstraction, feature flag, or disabled placeholder is introduced.

## Consequences for source KG construction and identity

- `SourceKnowledgeGraphBuilder` depends on exactly three parsers and accepts BPMN, scenarios, and Test Cases.
- The builder still produces `ModelGraph`, `ScenarioGraph`, and `TestGraph` with artifact states and diagnostics; the processing inventory contains only supplied artifacts.
- Removed: observation parser contract/implementation, observation processing loop, execution association, and observation artifact states.
- `UKG_STATE_KEY_SCHEMA` moves to `ukg-state-key-v2`; the key no longer includes an execution-observation collection. Callers must use a new `ukg_construction_version` for this construction behaviour rather than reusing a version produced with runtime-observation support.
- Content hashing and identity for the three remaining artifacts are unchanged. Analysis-method provenance remains separate from UKG construction identity (ADR-0022).

## Relationship to previous ADRs

- **ADR-0002 / ADR-0003:** their clauses treating “available test/execution evidence” as part of the current input are superseded for this prototype. Self-contained inputs, external artifact identities, and three primary artifact families remain.
- **ADR-0006:** missing/insufficient evidence remains a legitimate diagnostic/limitation; the absence of runtime observations is not reinterpreted as absence of behavior or validation.
- **ADR-0018:** execution-evidence JSON as a native input representation is deferred for this prototype; BPMN XML, Gherkin, and Test JSON ingestion remain.
- **ADR-0021:** the UKG, graph querying, graph-derived evidence, and validation assessment remain in scope. This ADR does not alter them.
- **ADR-0022:** UKG identity still separates artifact content state, construction version, analysis-method version, and run ID. The state-key schema version and construction-version requirement change as noted above.

Historical ADR bodies are not rewritten; this ADR identifies the affected sections.

## Future extension possibilities

External runtime observations may be reintroduced as a future capability under a new explicit architectural decision. The Git history containing the removed implementation may be consulted. No speculative interfaces, unused classes, disabled parsers, empty placeholders, feature flags, or compatibility wrappers are retained now.
