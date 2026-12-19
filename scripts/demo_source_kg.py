r"""Step 2/3A/3B/3C/4A/4B demo: in-memory, Neo4j persistence, and analysis modes.

Run the in-memory demonstration without Neo4j:

    .\.venv\Scripts\python.exe scripts\demo_source_kg.py

Run the persistence-enabled demonstration (requires local Neo4j settings):

    .\.venv\Scripts\python.exe scripts\demo_source_kg.py --neo4j

Run real read-only analytical Cypher against the persisted UKG (requires Neo4j):

    .\.venv\Scripts\python.exe scripts\demo_source_kg.py --neo4j --analyze
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from validation_service.analysis.fixtures.loan_approval import (
    LOAN_APPROVAL_FIXTURE_MAPPINGS,
)
from validation_service.application.analysis_orchestrator import (
    AnalysisWorkflowResult,
    PersistedAnalysisWorkflowResult,
    PersistedUkgResult,
    UkgConstructionResult,
)
from validation_service.application.ports.analysis import (
    SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME,
    SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION,
    STRUCTURAL_QUERY_BASIS,
)
from validation_service.application.request import AnalysisRequest, RawArtifact
from validation_service.bootstrap import (
    create_in_memory_application,
    create_neo4j_application,
    create_neo4j_connection,
)
from validation_service.domain.analysis import AnalysisResult
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactKind,
    Provenance,
    TargetProcessRef,
)
from validation_service.domain.graph import MappingRelation, UkgGraph

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = REPO_ROOT / "data" / "sample" / "loan-approval"


def _read(name: str) -> str:
    return (SAMPLE_DIR / name).read_text(encoding="utf-8")


def _build_sample_request() -> AnalysisRequest:
    scope = AnalysisScope(
        scope_id="demo-scope-1",
        target_process=TargetProcessRef(process_id="loan-process", revision="r1"),
    )
    return AnalysisRequest(
        scope=scope,
        bpmn=RawArtifact(
            kind=ArtifactKind.BPMN,
            artifact_id="loan-bpmn",
            revision="r1",
            content=_read("loan-approval.bpmn"),
        ),
        scenarios=(
            RawArtifact(
                kind=ArtifactKind.SCENARIO,
                artifact_id="S1",
                revision="r1",
                content=_read("scenario.feature"),
            ),
        ),
        test_cases=(
            RawArtifact(
                kind=ArtifactKind.TEST_CASE,
                artifact_id="T1",
                revision="r1",
                content=_read("test-case.json"),
            ),
        ),
    )


def _provenance_text(provenance: Provenance) -> str:
    artifact = provenance.artifact
    return (
        f"{artifact.kind.value}:{artifact.artifact_id}@{artifact.revision} "
        f"content_hash={provenance.content_hash}"
    )


def _print_construction_result(construction_result: UkgConstructionResult) -> None:
    """Print the existing source-KG and UKG construction output sections."""
    input_verification = construction_result.input_verification
    source_kg_result = construction_result.source_kg_result
    integration_result = construction_result.integration_result
    ukg = construction_result.ukg

    print("=== Input verification ===")
    print(f"errors={input_verification.errors}")
    print(f"diagnostics={input_verification.diagnostics}")

    model = source_kg_result.model_graph.process_model
    print("\n=== Model KG ===")
    print(
        "ProcessModel: "
        f"external_process={model.external_process_id}@{model.external_process_revision} "
        f"bpmn_artifact={model.bpmn_artifact_id}@{model.bpmn_artifact_revision} "
        f"internal_process={model.bpmn_internal_process_id} "
        f"name={model.name!r}"
    )
    print(f"process provenance: {_provenance_text(model.provenance)}")
    for element in model.elements:
        print(
            "  element: "
            f"id={element.element_id} "
            f"type={element.element_type} "
            f"name={element.name!r} "
            f"source_local_id={element.source_local_id!r}"
        )
        print(f"    provenance: {_provenance_text(element.provenance)}")
    for flow in model.flows:
        print(
            "  flow: "
            f"id={flow.flow_id} "
            f"{flow.source_element_id} -> {flow.target_element_id} "
            f"condition={flow.condition!r} "
            f"source_local_id={flow.source_local_id!r}"
        )
        print(f"    provenance: {_provenance_text(flow.provenance)}")

    print("\n=== Scenario KG ===")
    for scenario in source_kg_result.scenario_graph.scenarios:
        print(
            "Scenario: "
            f"id={scenario.scenario_id}@{scenario.revision} "
            f"name={scenario.name!r}"
        )
        print(f"  provenance: {_provenance_text(scenario.provenance)}")
        for step in scenario.steps:
            print(
                "  step: "
                f"id={step.step_id} position={step.position} "
                f"clause={step.clause.value} text={step.text!r}"
            )
            print(f"    provenance: {_provenance_text(step.provenance)}")

    print("\n=== Test KG ===")
    for test_case in source_kg_result.test_graph.test_cases:
        print(
            "TestCase: "
            f"id={test_case.test_id}@{test_case.revision} "
            f"name={test_case.name!r} "
            f"inputs={test_case.inputs} "
            f"preconditions={test_case.preconditions}"
        )
        print(f"  provenance: {_provenance_text(test_case.provenance)}")
        for step in test_case.steps:
            print(
                "  step: "
                f"id={step.step_id} position={step.position} "
                f"action={step.action!r} source_local_id={step.source_local_id!r}"
            )
            print(f"    provenance: {_provenance_text(step.provenance)}")
        for assertion in test_case.assertions:
            print(
                "  assertion: "
                f"id={assertion.assertion_id} "
                f"expression={assertion.expression!r} "
                f"source_local_id={assertion.source_local_id!r}"
            )
            print(f"    provenance: {_provenance_text(assertion.provenance)}")

    print("\n=== Artifact processing inventory ===")
    for state in source_kg_result.artifact_states:
        print(
            "ArtifactState: "
            f"kind={state.identity.kind.value} "
            f"id={state.identity.artifact_id}@{state.identity.revision} "
            f"status={state.status.value} "
            f"content_hash={state.content_hash} "
            f"diagnostics={[diagnostic.code for diagnostic in state.diagnostics]}"
        )

    print("\n=== Source KG construction diagnostics (new only) ===")
    print(source_kg_result.diagnostics)

    print("\n=== UKG version ===")
    version = ukg.version
    print(
        "UkgVersion: "
        f"version_id={version.version_id} "
        f"state_key={version.state_key} "
        f"construction_version={version.construction_version} "
        f"schema_version={version.schema_version}"
    )

    print("\n=== Integration mappings ===")
    for mapping in ukg.integration_mappings:
        print(
            "IntegrationMapping: "
            f"id={mapping.mapping_id} "
            f"relation={mapping.relation.value} "
            f"source={mapping.source_element_id} "
            f"target={mapping.target_model_element_id} "
            f"basis={mapping.basis} "
            f"inferred={mapping.inferred}"
        )
        for provenance in mapping.provenance:
            print(f"  provenance: {_provenance_text(provenance)}")

    print("\n=== Unmapped artifacts ===")
    print(
        tuple(
            f"{identity.kind.value}:{identity.artifact_id}@{identity.revision}"
            for identity in integration_result.unmapped_artifacts
        )
    )

    print("\n=== Integration diagnostics ===")
    print(integration_result.diagnostics)

    print("\n=== UKG summary ===")
    ukg_model = ukg.model_graph.process_model
    ukg_scenarios = ukg.scenario_graph.scenarios
    ukg_tests = ukg.test_graph.test_cases
    print(f"ukg_version_id={version.version_id}")
    print(f"state_key={version.state_key}")
    print(f"construction_version={version.construction_version}")
    print(f"schema_version={version.schema_version}")
    print(f"model_elements={len(ukg_model.elements)}")
    print(f"model_flows={len(ukg_model.flows)}")
    print(f"scenarios={len(ukg_scenarios)}")
    print(f"scenario_steps={sum(len(scenario.steps) for scenario in ukg_scenarios)}")
    print(f"test_cases={len(ukg_tests)}")
    print(f"test_steps={sum(len(test_case.steps) for test_case in ukg_tests)}")
    print(
        f"assertions={sum(len(test_case.assertions) for test_case in ukg_tests)}"
    )
    for relation in MappingRelation:
        count = sum(
            1 for mapping in ukg.integration_mappings if mapping.relation is relation
        )
        print(f"mappings_{relation.value}={count}")
    print(f"mappings_total={len(ukg.integration_mappings)}")


def _print_analysis_sections(analysis_result: AnalysisResult) -> None:
    print("\n=== Analysis run ===")
    print(
        "AnalysisRun: "
        f"run_id={analysis_result.run_id} "
        f"scope_id={analysis_result.scope_id} "
        f"outcome={analysis_result.outcome.value} "
        f"ukg_version_id={analysis_result.ukg_version_id} "
        f"ukg_state_key={analysis_result.ukg_state_key}"
    )

    print("\n=== Analysis method ===")
    print(f"analysis_method_version={analysis_result.analysis_method_version}")
    print(f"query_name={SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME}")
    print(f"query_version={SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION}")
    print(f"query_basis={STRUCTURAL_QUERY_BASIS}")

    print("\n=== Candidate discovery ===")
    if not analysis_result.candidates:
        print("candidates=()")
        print(
            "V0 Candidate Discovery is an unimplemented placeholder; "
            "empty output is not a negative scientific claim."
        )
    else:
        for candidate in analysis_result.candidates:
            print(
                "CandidateRelationship: "
                f"scenario={candidate.scenario_id}@{candidate.scenario_revision} "
                f"test={candidate.test_id}@{candidate.test_revision} "
                f"basis={candidate.basis}"
            )
            for provenance in candidate.provenance:
                print(f"  provenance: {_provenance_text(provenance)}")

    print("\n=== Query findings ===")
    for finding in analysis_result.query_findings:
        print(
            "QueryFinding: "
            f"id={finding.finding_id} "
            f"query={finding.query_name}@{finding.query_version} "
            f"ukg_version_id={finding.ukg_version_id} "
            f"scenario={finding.scenario_id}@{finding.scenario_revision} "
            f"test={finding.test_id}@{finding.test_revision} "
            f"scenario_step_ids={finding.scenario_step_ids} "
            f"model_element_ids={finding.model_element_ids} "
            f"test_step_ids={finding.test_step_ids} "
            f"assertion_ids={finding.assertion_ids} "
            f"mapping_ids={finding.mapping_ids} "
            f"basis={finding.basis}"
        )
        for provenance in finding.provenance:
            print(f"  provenance: {_provenance_text(provenance)}")

    print("\n=== Structural traceability ===")
    for finding in analysis_result.structural_findings:
        print(
            "StructuralFinding: "
            f"scenario={finding.scenario_id}@{finding.scenario_revision} "
            f"test={finding.test_id}@{finding.test_revision} "
            f"model_element_ids={finding.model_element_ids} "
            f"mapping_ids={finding.mapping_ids} "
            f"basis={finding.basis}"
        )
        for provenance in finding.provenance:
            print(f"  provenance: {_provenance_text(provenance)}")

    print("\n=== Evidence candidates ===")
    for evidence in analysis_result.evidence_candidates:
        print(
            "EvidenceCandidate: "
            f"id={evidence.evidence_id} "
            f"scenario={evidence.scenario_id}@{evidence.scenario_revision} "
            f"test={evidence.test_id}@{evidence.test_revision} "
            f"source_finding_ids={evidence.source_finding_ids} "
            f"basis={evidence.basis} "
            f"description={evidence.description!r}"
        )
        for provenance in evidence.provenance:
            print(f"  provenance: {_provenance_text(provenance)}")

    print("\n=== Validation assessment ===")
    for assessment in analysis_result.assessments:
        print(
            "ValidationAssessment: "
            f"scenario={assessment.scenario_id}@{assessment.scenario_revision} "
            f"outcome={assessment.outcome.value} "
            f"candidate_test_ids={assessment.candidate_test_ids} "
            f"evidence_candidate_ids={assessment.evidence_candidate_ids} "
            f"explanation={assessment.explanation!r}"
        )

    print("\n=== Analysis result summary ===")
    print(f"run_id={analysis_result.run_id}")
    print(f"scope_id={analysis_result.scope_id}")
    print(f"outcome={analysis_result.outcome.value}")
    print(f"analysis_method_version={analysis_result.analysis_method_version}")
    print(f"ukg_version_id={analysis_result.ukg_version_id}")
    print(f"ukg_state_key={analysis_result.ukg_state_key}")
    print(f"query_findings={len(analysis_result.query_findings)}")
    print(f"candidates={len(analysis_result.candidates)}")
    print(f"structural_findings={len(analysis_result.structural_findings)}")
    print(f"evidence_candidates={len(analysis_result.evidence_candidates)}")
    print(f"assessments={len(analysis_result.assessments)}")
    print(f"diagnostics={len(analysis_result.diagnostics)}")
    print(f"limitations={analysis_result.limitations}")
    print(f"artifact_states={len(analysis_result.artifact_states)}")


def _print_result(result: AnalysisWorkflowResult) -> None:
    """Print the complete in-memory construction and analytical workflow outputs."""
    _print_construction_result(result.construction_result)
    _print_analysis_sections(result.analysis_result)
    print(
        "\nUKG construction and limited in-memory structural analysis completed; "
        "real Cypher execution and Neo4j persistence were not performed, and "
        "scientific requirements validation was not established."
    )


def _analysis_visualization_query(version_id: str) -> str:
    from validation_service.application.query_semantics import (
        ACTIVITY_MODEL_ELEMENT_TYPES,
        OUTCOME_MODEL_ELEMENT_TYPES,
    )
    from validation_service.infrastructure.neo4j.query_adapter import (
        SCENARIO_TEST_VISUALIZATION_CYPHER,
    )

    parameters = "\n".join(
        [
            f":param version_id => '{version_id}';",
            f":param basis => '{STRUCTURAL_QUERY_BASIS}';",
            ":param activity_types => "
            + json.dumps(sorted(ACTIVITY_MODEL_ELEMENT_TYPES))
            + ";",
            ":param outcome_types => "
            + json.dumps(sorted(OUTCOME_MODEL_ELEMENT_TYPES))
            + ";",
        ]
    )
    return parameters + "\n\n" + SCENARIO_TEST_VISUALIZATION_CYPHER.strip()


def _print_persisted_analysis_result(
    result: PersistedAnalysisWorkflowResult,
) -> None:
    _print_construction_result(result.construction_result)
    print("\n=== UKG persistence ===")
    version = result.persistence_result.ukg_version
    print(f"version_id={version.version_id}")
    print(f"state_key={version.state_key}")
    print(f"outcome={result.persistence_result.outcome.value}")
    print(f"integrity_diagnostics={result.persistence_result.diagnostics}")

    print("\n=== Analytical query execution ===")
    print("execution_backend=neo4j_cypher")
    print("analytical_matching=persisted_neo4j_ukg")
    print(f"query_name={SCENARIO_TEST_CORRESPONDENCE_QUERY_NAME}")
    print(f"query_version={SCENARIO_TEST_CORRESPONDENCE_QUERY_VERSION}")
    print(f"query_basis={STRUCTURAL_QUERY_BASIS}")
    print(f"ukg_version_id={version.version_id}")
    print("used_in_memory_ukg_for_matching=False")
    print(f"query_findings={len(result.analysis_result.query_findings)}")

    _print_analysis_sections(result.analysis_result)

    print("\n=== Neo4j Browser analytical visualization ===")
    print("Paste the following parameter commands and read-only query:")
    print(_analysis_visualization_query(version.version_id))

    print(
        "\nAnalytical Cypher query executed against the persisted Neo4j UKG; "
        "structural matching did not use the in-memory UKG, Candidate Discovery "
        "remains an empty placeholder, evidence is provisional, validation was "
        "not assessed, and no VALIDATES relationship was created."
    )


def _browser_queries(version_id: str) -> str:
    lines = [
        f":param version_id => '{version_id}';",
        "",
        "// A. List stored UKG versions",
        "MATCH (v:UkgVersion)",
        "RETURN v.version_id AS version_id, v.state_key AS state_key,",
        "       v.construction_version AS construction_version,",
        "       v.schema_version AS schema_version,",
        "       v.domain_digest AS domain_digest",
        "ORDER BY v.version_id;",
        "",
        "// B. Display complete selected UKG",
        "MATCH (a {version_id: $version_id})",
        "OPTIONAL MATCH (a)-[r {version_id: $version_id}]",
        "  ->(b {version_id: $version_id})",
        "RETURN a, r, b;",
        "",
        "// C. Display Model KG",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_MODEL {version_id: $version_id}]->(pm:ProcessModel)",
        "WHERE pm.version_id = $version_id",
        "MATCH (pm)-[:HAS_ELEMENT {version_id: $version_id}]->(el:ModelElement)",
        "WHERE el.version_id = $version_id",
        "OPTIONAL MATCH (el)-[flow:FLOWS_TO {version_id: $version_id}]",
        "  ->(next:ModelElement {version_id: $version_id})",
        "RETURN pm, el, flow, next",
        "ORDER BY el.position;",
        "",
        "// D. Display Scenario KG",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_SCENARIO {version_id: $version_id}]->(s:Scenario)",
        "WHERE s.version_id = $version_id",
        "OPTIONAL MATCH (s)-[:HAS_STEP {version_id: $version_id}]",
        "  ->(step:ScenarioStep {version_id: $version_id})",
        "RETURN s, step",
        "ORDER BY s.position, step.position;",
        "",
        "// E. Display Test KG",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_TEST {version_id: $version_id}]->(t:TestCase)",
        "WHERE t.version_id = $version_id",
        "OPTIONAL MATCH (t)-[:HAS_STEP {version_id: $version_id}]",
        "  ->(ts:TestStep {version_id: $version_id})",
        "OPTIONAL MATCH (t)-[:HAS_ASSERTION {version_id: $version_id}]",
        "  ->(a:Assertion {version_id: $version_id})",
        "RETURN t, ts, a",
        "ORDER BY t.position, ts.position, a.position;",
        "",
        "// F. Display cross-source integration relationships",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_SCENARIO {version_id: $version_id}]->(s:Scenario)",
        "WHERE s.version_id = $version_id",
        "MATCH (s)-[:HAS_STEP {version_id: $version_id}]",
        "  ->(start:ScenarioStep {version_id: $version_id})",
        "MATCH (start)-[r:EXPRESSES {version_id: $version_id}]",
        "  ->(target:ModelElement {version_id: $version_id})",
        "RETURN start, r, target",
        "UNION ALL",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_TEST {version_id: $version_id}]->(t:TestCase)",
        "WHERE t.version_id = $version_id",
        "MATCH (t)-[:HAS_STEP {version_id: $version_id}]",
        "  ->(start:TestStep {version_id: $version_id})",
        "MATCH (start)-[r:EXERCISES {version_id: $version_id}]",
        "  ->(target:ModelElement {version_id: $version_id})",
        "RETURN start, r, target",
        "UNION ALL",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_TEST {version_id: $version_id}]->(t:TestCase)",
        "WHERE t.version_id = $version_id",
        "MATCH (t)-[:HAS_ASSERTION {version_id: $version_id}]",
        "  ->(start:Assertion {version_id: $version_id})",
        "MATCH (start)-[r:CHECKS {version_id: $version_id}]",
        "  ->(target:ModelElement {version_id: $version_id})",
        "RETURN start, r, target;",
        "",
        "// G. Inspect artifact provenance and mapping properties",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_ARTIFACT {version_id: $version_id}]->(a:Artifact)",
        "WHERE a.version_id = $version_id",
        "RETURN a.artifact_id, a.kind, a.revision, a.content_hash, a.status,",
        "       a.external_process_id, a.bpmn_internal_process_id,",
        "       a.diagnostics_json;",
        "",
        "MATCH (v:UkgVersion {version_id: $version_id})",
        "MATCH (v)-[:HAS_SCENARIO {version_id: $version_id}]->(s:Scenario)",
        "WHERE s.version_id = $version_id",
        "MATCH (s)-[:HAS_STEP {version_id: $version_id}]",
        "  ->(step:ScenarioStep {version_id: $version_id})",
        "MATCH (step)-[r:EXPRESSES {version_id: $version_id}]",
        "  ->(m:ModelElement {version_id: $version_id})",
        "RETURN r.mapping_id, r.basis, r.inferred, r.provenance_json,",
        "       step.step_id, m.element_id;",
        "",
        "// H. Count nodes and relationships for selected version",
        "MATCH (n) WHERE n.version_id = $version_id",
        "UNWIND labels(n) AS label",
        "RETURN 'node' AS kind, label AS name, count(*) AS count",
        "UNION ALL",
        "MATCH ()-[r]->() WHERE r.version_id = $version_id",
        "RETURN 'relationship' AS kind, type(r) AS name, count(*) AS count",
        "ORDER BY kind, name;",
        "",
        "// I. Detect unexpected cross-version relationships",
        "MATCH (a)-[r]->(b)",
        "WHERE a.version_id = $version_id",
        "   OR b.version_id = $version_id",
        "   OR r.version_id = $version_id",
        "WITH a, r, b",
        "WHERE coalesce(a.version_id, '') <> $version_id",
        "   OR coalesce(b.version_id, '') <> $version_id",
        "   OR coalesce(r.version_id, '') <> $version_id",
        "RETURN a, r, b;",
    ]
    return "\n".join(lines)


def _print_neo4j_persistence_result(
    persisted: PersistedUkgResult,
    stored_ukg: UkgGraph,
) -> None:
    """Print persistence/retrieval status plus Browser inspection instructions."""
    _print_construction_result(persisted.construction_result)
    version = persisted.persistence_result.ukg_version
    print("\n=== UKG persistence ===")
    print(f"version_id={version.version_id}")
    print(f"state_key={version.state_key}")
    print(f"outcome={persisted.persistence_result.outcome.value}")
    print(f"integrity_diagnostics={persisted.persistence_result.diagnostics}")
    print(f"retrieved_graph_equals_constructed={stored_ukg == persisted.construction_result.ukg}")
    model = stored_ukg.model_graph.process_model
    scenarios = stored_ukg.scenario_graph.scenarios
    tests = stored_ukg.test_graph.test_cases
    print(f"retrieved_model_elements={len(model.elements)}")
    print(f"retrieved_model_flows={len(model.flows)}")
    print(f"retrieved_scenarios={len(scenarios)}")
    print(f"retrieved_scenario_steps={sum(len(scenario.steps) for scenario in scenarios)}")
    print(f"retrieved_test_cases={len(tests)}")
    print(f"retrieved_test_steps={sum(len(test_case.steps) for test_case in tests)}")
    print(f"retrieved_assertions={sum(len(test_case.assertions) for test_case in tests)}")
    print(f"retrieved_artifact_states={len(stored_ukg.artifact_states)}")
    print(f"retrieved_mappings={len(stored_ukg.integration_mappings)}")

    print("\n=== Neo4j Browser inspection ===")
    print("Browser URL: http://localhost:7474/browser/")
    print("Bolt URI: bolt://localhost:7687")
    print("Use NEO4J_USER / NEO4J_PASSWORD from .env or the process environment.")
    print("Paste the following parameter command and read-only queries:")
    print(_browser_queries(version.version_id))

    print(
        "\nUKG persistence and retrieval completed in Neo4j; the in-memory "
        "analysis pipeline was not run in persistence-only mode, real Cypher "
        "analysis was not performed, and scientific requirements validation "
        "was not established."
    )


def _run_in_memory_demo() -> None:
    request = _build_sample_request()
    application = create_in_memory_application(
        fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS,
    )
    result = application.analyze(request)
    _print_result(result)


def _run_neo4j_demo() -> None:
    request = _build_sample_request()
    with create_neo4j_connection() as connection:
        application = create_neo4j_application(
            connection=connection,
            fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS,
        )
        persisted = application.construct_and_persist_ukg(request)
        version = persisted.persistence_result.ukg_version
        stored_ukg = application.get_ukg(version.version_id)
        if stored_ukg is None:
            raise RuntimeError("persisted UKG version could not be retrieved")
        if stored_ukg != persisted.construction_result.ukg:
            raise RuntimeError("round-trip UKG verification failed")
        _print_neo4j_persistence_result(persisted, stored_ukg)


def _run_neo4j_analysis_demo() -> None:
    request = _build_sample_request()
    with create_neo4j_connection() as connection:
        application = create_neo4j_application(
            connection=connection,
            fixture_mappings=LOAN_APPROVAL_FIXTURE_MAPPINGS,
        )
        result = application.analyze_persisted_ukg(request)
        _print_persisted_analysis_result(result)


def _parse_demo_mode(args: list[str]) -> str:
    if not args:
        return "in_memory"
    if args == ["--neo4j"]:
        return "neo4j_persistence"
    if args == ["--neo4j", "--analyze"]:
        return "neo4j_analysis"
    raise SystemExit("usage: demo_source_kg.py [--neo4j [--analyze]]")


def main() -> None:
    """Run in-memory, persistence-only, or persisted-analysis demo modes."""
    args = sys.argv[1:]
    if args:
        try:
            first_is_script = Path(args[0]).resolve() == Path(__file__).resolve()
        except OSError:
            first_is_script = False
        if first_is_script:
            args = args[1:]
    mode = _parse_demo_mode(args)
    if mode == "neo4j_analysis":
        _run_neo4j_analysis_demo()
    elif mode == "neo4j_persistence":
        _run_neo4j_demo()
    else:
        _run_in_memory_demo()


if __name__ == "__main__":
    main()
