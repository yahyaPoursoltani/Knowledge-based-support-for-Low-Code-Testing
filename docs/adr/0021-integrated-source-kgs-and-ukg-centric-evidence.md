# ADR-0021: Integrated three-source KGs and UKG-centric evidence discovery

- **Status:** Accepted
- **Date:** 2026-12-01
- **Scope:** Research architecture — Knowledge-Based Validation Service prototype
- **Related:** ADR-0001, ADR-0004, ADR-0005, ADR-0012, ADR-0014, ADR-0017, ADR-0019, ADR-0022, ADR-0023

## Context

Earlier documentation established a persistent, versioned Unified Knowledge Graph (UKG) and deferred its schema and query mechanism. The researcher has now clarified that the UKG is the central scientific artefact, not a persistence convenience:

```text
Test Case Artifacts      -> Test Case KG
Behavioral Scenarios     -> Scenario KG
BPMN and other models    -> Model KG
Three source KGs         -> Knowledge Graph Integration -> UKG
UKG -> Cypher query execution -> query findings
    -> behavioural validation evidence discovery
    -> evidence sufficiency assessment
    -> (eventual) established validation relationships
```

Treating the UKG as a collection of artifact snapshots would omit the integration that makes cross-artifact validation analysis possible. Treating query results as evidence would conflate structural navigation with scientific validation.

## Decision

1. **Three logical source knowledge graphs** are constructed from the supplied artifact families: Model KG, Scenario KG, and Test KG. They are logical graphs with provenance; they do not require three databases, services, or deployments. Neo4j may host all of them.

2. **Knowledge graph integration precedes the UKG.** Integration creates meaningful cross-source relationships. Source identity, revision, provenance, and the distinction between extracted facts and inferred relationships must be retained. Attaching unrelated nodes to a shared version node is not integration.

3. **The UKG is an explicit integrated graph**, not a JSON snapshot collection. It is versioned and is the object against which validation-oriented queries run.

4. **Graph querying is a shared analytical capability.** It may eventually support Candidate Discovery, Structural Traceability, and Validation Assessment. In V0 only Structural Traceability consumes the query port; this is not a permanent assignment. Query execution is not synonymous with evidence discovery or validation.

5. **Cypher is the central analytical query language for the thesis.** For V0 one predefined, parameterized, read-only query is sufficient. Automatic query generation, LLM-assisted Cypher, and text-to-Cypher are deferred. Query intent lives in the application/analysis layer; Cypher text and driver calls remain in infrastructure adapters.

6. **Query findings are not validation evidence by themselves.** They may be used to derive provisional behavioural evidence candidates. Evidence sufficiency remains a separate assessment. Query success, a non-empty path, or a failed/empty query does not establish validation, traceability, or absence of behaviour.

7. **Version isolation is mandatory.** Every validation query must be anchored to exactly one UKG version and must not traverse into nodes or integration relationships of another version. V0 uses version-local nodes/relationships and root-anchored traversals; cross-version node sharing is prohibited.

8. **The first slice uses explicit fixture mappings** for integration, clearly labelled as replaceable research fixture data. It does not perform automatic alignment, does not infer unsupported equivalence, and does not present fixture mappings as discovered relationships. The external subsystem is not required to construct thesis-specific graph semantics.

9. **The staged validation taxonomy is preserved** (ADR-0012, ADR-0014): representation, structural traceability, semantic validation evidence, validated relative to available evidence. Graph connectivity or a successful Cypher execution is never a `VALIDATES` relationship.

10. **V0 does not establish validation relationships.** Its assessments remain `not_assessed` where the required scientific reasoning is not implemented. Materialisation of eventual validation relationships remains deferred.

## Clarification: UKG construction vs. UKG analysis

Graph integration constructs the UKG from the three source KGs. Analytical Cypher queries are then executed **against the already constructed UKG** as read-only consumers: they discover structural/behavioral relationships, paths, correspondences, and evidence; they do not construct the UKG and do not mutate it.

The UKG must not be pre-populated with validation conclusions that the research is expected to discover. Integration mappings are not established validation relationships, and structural correspondence alone is not sufficient validation evidence. Analysis findings are assessed separately from the UKG and persisted as Analysis Results.

UKG construction identity remains independent of analysis-method/query versions (ADR-0022).

## Consequences

- The first slice must persist actual source graph nodes/relationships and integration edges, then query them.
- A temporary graph placement-holder model is required; it is not the final ontology.
- Query findings must carry source provenance and mapping basis.
- Empty query results must be reported as findings/diagnostics, not as absence or insufficiency.
- Analysis Results must record the analysis method/query provenance separately from UKG construction provenance.
- Future alignment, query generation, evidence sufficiency, and relationship materialisation can be added without redesigning orchestration.

## Alternatives considered

- **Snapshot-only UKG** — simple persistence, but no real cross-source graph or analytical querying. Rejected.
- **Three independent graphs only** — preserves source structure but omits the integration that defines the UKG. Rejected.
- **Direct Scenario–Test similarity** — bypasses modelled behaviour and the UKG. Rejected.
- **Query success as evidence** — conflates graph navigation with validation. Rejected.
- **Three separate Neo4j databases/services** — unnecessary given the prototype scope; physical storage remains an implementation decision.

## Open questions

- Final source-graph and UKG ontology.
- Integration/alignment algorithms beyond explicit fixtures.
- Query generation strategy and query catalogue.
- Evidence sufficiency criteria and MBTT detection.
- Whether and how established validation relationships are materialised.
- Exact physical version isolation mechanism and migration strategy.
