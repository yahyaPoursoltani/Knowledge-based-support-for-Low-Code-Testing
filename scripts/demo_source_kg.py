r"""Step 2 demo: deterministic extraction of three source knowledge graphs.

Run from the repository root with the project virtual environment:

    .\.venv\Scripts\python.exe scripts\demo_source_kg.py

No Neo4j, Docker, or additional dependencies are required.
"""

from __future__ import annotations

from pathlib import Path

from validation_service.application.request import (
    AnalysisRequest,
    ExecutionObservation,
    RawArtifact,
    validate_analysis_request,
)
from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactKind,
    Provenance,
    TargetProcessRef,
)
from validation_service.infrastructure.parsers.bpmn_xml import ElementTreeBpmnParser
from validation_service.infrastructure.parsers.execution_observation import (
    JsonExecutionObservationParser,
)
from validation_service.infrastructure.parsers.gherkin import LineGherkinParser
from validation_service.infrastructure.parsers.test_json import JsonTestCaseParser
from validation_service.ingestion.source_kg_builder import SourceKnowledgeGraphBuilder

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = REPO_ROOT / "data" / "sample" / "loan-approval"


def _read(name: str) -> str:
    return (SAMPLE_DIR / name).read_text(encoding="utf-8")


def _provenance_text(provenance: Provenance) -> str:
    artifact = provenance.artifact
    return (
        f"{artifact.kind.value}:{artifact.artifact_id}@{artifact.revision} "
        f"content_hash={provenance.content_hash}"
    )


def main() -> None:
    """Build the sample request and print the extracted source graphs."""
    scope = AnalysisScope(
        scope_id="demo-scope-1",
        target_process=TargetProcessRef(process_id="loan-process", revision="r1"),
    )
    request = AnalysisRequest(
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
        execution_observations=(
            ExecutionObservation(
                observation_id="O1",
                test_id="T1",
                test_revision="r1",
                revision="r1",
                content=_read("execution-observation.json"),
            ),
        ),
    )

    validation = validate_analysis_request(request)
    validation.require_valid()

    source_kg_builder = SourceKnowledgeGraphBuilder(
        bpmn_parser=ElementTreeBpmnParser(),
        gherkin_parser=LineGherkinParser(),
        test_case_parser=JsonTestCaseParser(),
        observation_parser=JsonExecutionObservationParser(),
    )
    source_kg_result = source_kg_builder.build(
        scope=request.scope,
        bpmn=request.bpmn,
        scenarios=request.scenarios,
        test_cases=request.test_cases,
        observations=request.execution_observations,
        prior_diagnostics=validation.diagnostics,
    )

    print("=== Request validation ===")
    print(f"errors={validation.errors}")
    print(f"diagnostics={validation.diagnostics}")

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
        for execution in test_case.executions:
            print(
                "  execution: "
                f"id={execution.execution_id} "
                f"test={execution.test_id}@{execution.test_revision} "
                f"observation_revision={execution.observation_revision} "
                f"outcome={execution.outcome!r} "
                f"content={execution.content!r}"
            )
            print(f"    provenance: {_provenance_text(execution.provenance)}")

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
    print("\nThis demo constructs source graphs only: no UKG, Cypher, or validation.")


if __name__ == "__main__":
    main()

