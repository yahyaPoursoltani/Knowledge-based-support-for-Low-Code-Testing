"""Source-independent construction of Model, Scenario, and Test source KGs.

The Source Knowledge Graph Builder coordinates artifact parsers and builds the
three source graph representations only. It does not integrate them, construct a
UKG, execute Cypher, or perform requirements validation.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from validation_service.domain.artifacts import (
    AnalysisScope,
    ArtifactIdentity,
    ArtifactKind,
    ArtifactProcessingStatus,
    ArtifactState,
    Diagnostic,
    ExecutionObservation,
    Provenance,
    RawArtifact,
)
from validation_service.domain.graph import (
    ModelGraph,
    Scenario,
    ScenarioGraph,
    TestCase,
    TestExecution,
    TestGraph,
)
from validation_service.domain.hashing import sha256_content_hash
from validation_service.ingestion.contracts import (
    ArtifactParseError,
    BpmnParser,
    ExecutionObservationParser,
    GherkinParser,
    TestCaseParser,
)
from validation_service.ingestion.identities import execution_id


@dataclass(frozen=True, slots=True)
class SourceKnowledgeGraphBuildResult:
    """Three source graphs plus processing inventory and new diagnostics."""

    model_graph: ModelGraph
    scenario_graph: ScenarioGraph
    test_graph: TestGraph
    artifact_states: tuple[ArtifactState, ...]
    diagnostics: tuple[Diagnostic, ...]


def _prior_for(
    prior: tuple[Diagnostic, ...],
    kind: ArtifactKind,
    artifact_id: str,
    revision: str | None = None,
) -> tuple[Diagnostic, ...]:
    return tuple(
        diagnostic
        for diagnostic in prior
        if diagnostic.artifact_kind is kind
        and diagnostic.artifact_id == artifact_id
        and (revision is None or diagnostic.revision in (None, revision))
    )


def _has_code(
    diagnostics: tuple[Diagnostic, ...],
    code: str,
    artifact_id: str,
) -> bool:
    return any(
        diagnostic.code == code and diagnostic.artifact_id == artifact_id
        for diagnostic in diagnostics
    )


def _diagnostic(
    code: str,
    message: str,
    kind: ArtifactKind,
    artifact_id: str,
    revision: str | None,
) -> Diagnostic:
    return Diagnostic(
        code=code,
        message=message,
        artifact_kind=kind,
        artifact_id=artifact_id or None,
        revision=revision or None,
    )


def _sort_key(diagnostic: Diagnostic) -> tuple[str, str, str, str, str]:
    return (
        diagnostic.code,
        diagnostic.artifact_kind.value if diagnostic.artifact_kind else "",
        diagnostic.artifact_id or "",
        diagnostic.revision or "",
        diagnostic.message,
    )


def _add_observation_diagnostic(
    diagnostics: list[Diagnostic],
    new_diagnostics: list[Diagnostic],
    observation: ExecutionObservation,
    code: str,
    message: str,
) -> None:
    if _has_code(tuple(diagnostics), code, observation.observation_id):
        return
    diagnostic = _diagnostic(
        code,
        message,
        ArtifactKind.EXECUTION_OBSERVATION,
        observation.observation_id,
        observation.revision,
    )
    diagnostics.append(diagnostic)
    new_diagnostics.append(diagnostic)


class SourceKnowledgeGraphBuilder:
    """Coordinate source artifact processing and construct source knowledge graphs.

    "Builder" describes the domain responsibility of constructing the Model,
    Scenario, and Test KGs; it does not imply the GoF Builder pattern. This
    component does not integrate source graphs, construct a UKG, execute Cypher,
    validate requirements, or assess evidence sufficiency.
    """

    def __init__(
        self,
        bpmn_parser: BpmnParser,
        gherkin_parser: GherkinParser,
        test_case_parser: TestCaseParser,
        observation_parser: ExecutionObservationParser,
    ) -> None:
        self._bpmn_parser = bpmn_parser
        self._gherkin_parser = gherkin_parser
        self._test_case_parser = test_case_parser
        self._observation_parser = observation_parser

    def build(
        self,
        *,
        scope: AnalysisScope,
        bpmn: RawArtifact,
        scenarios: tuple[RawArtifact, ...],
        test_cases: tuple[RawArtifact, ...],
        observations: tuple[ExecutionObservation, ...] = (),
        prior_diagnostics: tuple[Diagnostic, ...] = (),
    ) -> SourceKnowledgeGraphBuildResult:
        """Build source graphs and artifact processing records.

        BPMN structural failures raise ``BpmnParseError``. Scenario/Test/observation
        failures are recorded as artifact diagnostics. ``prior_diagnostics`` are
        request-validation diagnostics, reused rather than duplicated.
        """
        model_graph = self._bpmn_parser.parse(bpmn, scope)
        bpmn_identity = ArtifactIdentity(
            ArtifactKind.BPMN, bpmn.artifact_id, bpmn.revision
        )
        artifact_states: list[ArtifactState] = [
            ArtifactState(
                identity=bpmn_identity,
                content_hash=sha256_content_hash(bpmn.content),
                status=ArtifactProcessingStatus.GRAPH_REPRESENTED,
            )
        ]
        new_diagnostics: list[Diagnostic] = []

        parsed_scenarios: list[Scenario] = []
        for artifact in scenarios:
            identity = ArtifactIdentity(
                ArtifactKind.SCENARIO, artifact.artifact_id, artifact.revision
            )
            content_hash = sha256_content_hash(artifact.content)
            prior = _prior_for(
                prior_diagnostics,
                ArtifactKind.SCENARIO,
                artifact.artifact_id,
                artifact.revision,
            )
            diagnostics = list(prior)
            if not artifact.content:
                if not _has_code(prior, "missing_artifact_content", artifact.artifact_id):
                    diagnostic = _diagnostic(
                        "missing_artifact_content",
                        "scenario has no raw content and cannot be analyzed",
                        ArtifactKind.SCENARIO,
                        artifact.artifact_id,
                        artifact.revision,
                    )
                    diagnostics.append(diagnostic)
                    new_diagnostics.append(diagnostic)
                artifact_states.append(
                    ArtifactState(
                        identity=identity,
                        content_hash=content_hash,
                        status=ArtifactProcessingStatus.DIAGNOSTIC_ONLY,
                        diagnostics=tuple(diagnostics),
                    )
                )
                continue
            try:
                parsed = self._gherkin_parser.parse(artifact)
            except ArtifactParseError as exc:
                diagnostic = _diagnostic(
                    exc.code,
                    exc.message,
                    ArtifactKind.SCENARIO,
                    artifact.artifact_id,
                    artifact.revision,
                )
                new_diagnostics.append(diagnostic)
                artifact_states.append(
                    ArtifactState(
                        identity=identity,
                        content_hash=content_hash,
                        status=ArtifactProcessingStatus.DIAGNOSTIC_ONLY,
                        diagnostics=tuple((*diagnostics, diagnostic)),
                    )
                )
                continue
            parsed_scenarios.append(parsed)
            artifact_states.append(
                ArtifactState(
                    identity=identity,
                    content_hash=content_hash,
                    status=ArtifactProcessingStatus.GRAPH_REPRESENTED,
                    diagnostics=tuple(diagnostics),
                )
            )

        parsed_tests: dict[tuple[str, str], TestCase] = {}
        for artifact in test_cases:
            identity = ArtifactIdentity(
                ArtifactKind.TEST_CASE, artifact.artifact_id, artifact.revision
            )
            content_hash = sha256_content_hash(artifact.content)
            prior = _prior_for(
                prior_diagnostics,
                ArtifactKind.TEST_CASE,
                artifact.artifact_id,
                artifact.revision,
            )
            diagnostics = list(prior)
            if not artifact.content:
                if not _has_code(prior, "missing_artifact_content", artifact.artifact_id):
                    diagnostic = _diagnostic(
                        "missing_artifact_content",
                        "test case has no raw content and cannot be analyzed",
                        ArtifactKind.TEST_CASE,
                        artifact.artifact_id,
                        artifact.revision,
                    )
                    diagnostics.append(diagnostic)
                    new_diagnostics.append(diagnostic)
                artifact_states.append(
                    ArtifactState(
                        identity=identity,
                        content_hash=content_hash,
                        status=ArtifactProcessingStatus.DIAGNOSTIC_ONLY,
                        diagnostics=tuple(diagnostics),
                    )
                )
                continue
            try:
                parsed = self._test_case_parser.parse(artifact)
            except ArtifactParseError as exc:
                diagnostic = _diagnostic(
                    exc.code,
                    exc.message,
                    ArtifactKind.TEST_CASE,
                    artifact.artifact_id,
                    artifact.revision,
                )
                new_diagnostics.append(diagnostic)
                artifact_states.append(
                    ArtifactState(
                        identity=identity,
                        content_hash=content_hash,
                        status=ArtifactProcessingStatus.DIAGNOSTIC_ONLY,
                        diagnostics=tuple((*diagnostics, diagnostic)),
                    )
                )
                continue
            parsed_tests[(parsed.test_id, parsed.revision)] = parsed
            artifact_states.append(
                ArtifactState(
                    identity=identity,
                    content_hash=content_hash,
                    status=ArtifactProcessingStatus.GRAPH_REPRESENTED,
                    diagnostics=tuple(diagnostics),
                )
            )

        observation_counts: dict[str, int] = {}
        for observation in observations:
            observation_counts[observation.observation_id] = (
                observation_counts.get(observation.observation_id, 0) + 1
            )

        executions: dict[tuple[str, str], list[TestExecution]] = {}
        for observation in observations:
            identity = ArtifactIdentity(
                ArtifactKind.EXECUTION_OBSERVATION,
                observation.observation_id,
                observation.revision,
            )
            content_hash = sha256_content_hash(observation.content)
            prior = _prior_for(
                prior_diagnostics,
                ArtifactKind.EXECUTION_OBSERVATION,
                observation.observation_id,
                observation.revision,
            )
            diagnostics = list(prior)
            diagnostic_only = bool(prior)

            if not all(
                isinstance(value, str) and value.strip()
                for value in (
                    observation.observation_id,
                    observation.test_id,
                    observation.test_revision,
                    observation.revision,
                    observation.content,
                )
            ):
                diagnostic_only = True
                _add_observation_diagnostic(
                    diagnostics,
                    new_diagnostics,
                    observation,
                    "incomplete_execution_observation",
                    "execution observation is incomplete",
                )

            if observation_counts.get(observation.observation_id, 0) > 1:
                diagnostic_only = True
                duplicate_prior = next(
                    (
                        diagnostic
                        for diagnostic in prior_diagnostics
                        if diagnostic.code == "duplicate_execution_observation"
                        and diagnostic.artifact_id == observation.observation_id
                    ),
                    None,
                )
                if duplicate_prior is not None:
                    if duplicate_prior not in diagnostics:
                        diagnostics.append(duplicate_prior)
                else:
                    _add_observation_diagnostic(
                        diagnostics,
                        new_diagnostics,
                        observation,
                        "duplicate_execution_observation",
                        "duplicate execution observation identity",
                    )

            test_key = (observation.test_id, observation.test_revision)
            if not diagnostic_only and test_key not in parsed_tests:
                diagnostic_only = True
                _add_observation_diagnostic(
                    diagnostics,
                    new_diagnostics,
                    observation,
                    "test_case_not_graph_represented",
                    "referenced test case revision is not represented by a source graph",
                )

            outcome: str | None = None
            if not diagnostic_only:
                try:
                    outcome = self._observation_parser.parse(observation)
                except ArtifactParseError as exc:
                    diagnostic_only = True
                    _add_observation_diagnostic(
                        diagnostics,
                        new_diagnostics,
                        observation,
                        exc.code,
                        exc.message,
                    )

            if diagnostic_only:
                artifact_states.append(
                    ArtifactState(
                        identity=identity,
                        content_hash=content_hash,
                        status=ArtifactProcessingStatus.DIAGNOSTIC_ONLY,
                        diagnostics=tuple(diagnostics),
                    )
                )
                continue

            file_provenance = Provenance(
                artifact=ArtifactIdentity(
                    ArtifactKind.EXECUTION_OBSERVATION,
                    observation.observation_id,
                    observation.revision,
                ),
                content_hash=content_hash,
            )
            execution = TestExecution(
                execution_id=execution_id(
                    observation.test_id,
                    observation.test_revision,
                    observation.observation_id,
                    observation.revision,
                ),
                test_id=observation.test_id,
                test_revision=observation.test_revision,
                observation_revision=observation.revision,
                outcome=outcome,
                content=observation.content,
                provenance=file_provenance,
                source_local_id=observation.observation_id,
            )
            executions.setdefault(test_key, []).append(execution)
            artifact_states.append(
                ArtifactState(
                    identity=identity,
                    content_hash=content_hash,
                    status=ArtifactProcessingStatus.GRAPH_REPRESENTED,
                    diagnostics=tuple(diagnostics),
                )
            )

        updated_tests: list[TestCase] = []
        for key, test_case in sorted(parsed_tests.items()):
            test_executions = tuple(
                sorted(
                    executions.get(key, ()),
                    key=lambda item: (item.execution_id, item.observation_revision),
                )
            )
            updated_tests.append(replace(test_case, executions=test_executions))

        artifact_states.sort(
            key=lambda state: (
                state.identity.kind.value,
                state.identity.artifact_id,
                state.identity.revision,
                state.content_hash,
            )
        )
        deduped_diagnostics = {
            (
                diagnostic.code,
                diagnostic.artifact_kind.value if diagnostic.artifact_kind else "",
                diagnostic.artifact_id or "",
                diagnostic.revision or "",
                diagnostic.message,
            ): diagnostic
            for diagnostic in new_diagnostics
        }
        new_diagnostics = list(deduped_diagnostics.values())
        new_diagnostics.sort(key=_sort_key)

        return SourceKnowledgeGraphBuildResult(
            model_graph=model_graph,
            scenario_graph=ScenarioGraph(
                tuple(sorted(parsed_scenarios, key=lambda item: (item.scenario_id, item.revision)))
            ),
            test_graph=TestGraph(tuple(updated_tests)),
            artifact_states=tuple(artifact_states),
            diagnostics=tuple(new_diagnostics),
        )


__all__ = ["SourceKnowledgeGraphBuilder", "SourceKnowledgeGraphBuildResult"]
