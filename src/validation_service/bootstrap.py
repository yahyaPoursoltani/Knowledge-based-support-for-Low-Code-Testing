"""Composition root: plain-Python wiring of application and infrastructure adapters."""

from __future__ import annotations

from typing import TYPE_CHECKING

from validation_service.analysis.candidate_discovery import CandidateDiscoveryStage
from validation_service.analysis.in_memory_query import InMemoryQueryAdapter
from validation_service.analysis.knowledge_graph_integration import (
    FixtureMappingSpec,
    KnowledgeGraphIntegrator,
)
from validation_service.analysis.structural_traceability import (
    StructuralTraceabilityStage,
)
from validation_service.analysis.validation_assessment import ValidationAssessmentStage
from validation_service.application.analysis_orchestrator import (
    AnalysisExecutionMode,
    AnalysisOrchestrator,
)
from validation_service.application.analysis_run_ids import UuidAnalysisRunIdGenerator
from validation_service.application.ports.analysis import ReadOnlyAnalyticalQueryPort
from validation_service.application.ports.persistence import UkgRepositoryPort
from validation_service.infrastructure.parsers.bpmn_xml import ElementTreeBpmnParser
from validation_service.infrastructure.parsers.gherkin import LineGherkinParser
from validation_service.infrastructure.parsers.test_json import JsonTestCaseParser
from validation_service.ingestion.source_kg_builder import SourceKnowledgeGraphBuilder

if TYPE_CHECKING:
    from validation_service.infrastructure.config import Neo4jSettings
    from validation_service.infrastructure.neo4j.connection import Neo4jConnection


def _build_application(
    *,
    fixture_mappings: tuple[FixtureMappingSpec, ...],
    ukg_repository: UkgRepositoryPort | None = None,
    query_adapter: ReadOnlyAnalyticalQueryPort | None = None,
    execution_mode: AnalysisExecutionMode = AnalysisExecutionMode.IN_MEMORY,
) -> AnalysisOrchestrator:
    source_kg_builder = SourceKnowledgeGraphBuilder(
        bpmn_parser=ElementTreeBpmnParser(),
        gherkin_parser=LineGherkinParser(),
        test_case_parser=JsonTestCaseParser(),
    )
    knowledge_graph_integrator = KnowledgeGraphIntegrator(
        fixture_mappings=fixture_mappings,
    )
    query_port = query_adapter if query_adapter is not None else InMemoryQueryAdapter()
    return AnalysisOrchestrator(
        source_kg_builder=source_kg_builder,
        knowledge_graph_integrator=knowledge_graph_integrator,
        candidate_discovery=CandidateDiscoveryStage(),
        structural_traceability=StructuralTraceabilityStage(
            query_port=query_port,
        ),
        validation_assessment=ValidationAssessmentStage(),
        run_id_generator=UuidAnalysisRunIdGenerator(),
        ukg_repository=ukg_repository,
        execution_mode=execution_mode,
    )


def create_in_memory_application(
    *,
    fixture_mappings: tuple[FixtureMappingSpec, ...] = (),
) -> AnalysisOrchestrator:
    """Wire the concrete in-memory application workflow without Neo4j."""
    return _build_application(fixture_mappings=fixture_mappings)


def create_neo4j_application(
    *,
    connection: Neo4jConnection,
    fixture_mappings: tuple[FixtureMappingSpec, ...] = (),
) -> AnalysisOrchestrator:
    """Wire the shared application with Neo4j persistence and analytical querying."""
    from validation_service.infrastructure.neo4j.query_adapter import Neo4jQueryAdapter
    from validation_service.infrastructure.neo4j.schema import initialize_ukg_schema
    from validation_service.infrastructure.neo4j.ukg_repository import (
        Neo4jUkgRepository,
    )

    initialize_ukg_schema(connection)
    return _build_application(
        fixture_mappings=fixture_mappings,
        ukg_repository=Neo4jUkgRepository(connection),
        query_adapter=Neo4jQueryAdapter(connection),
        execution_mode=AnalysisExecutionMode.PERSISTED_UKG,
    )


def initialize_neo4j_schema(connection: Neo4jConnection) -> None:
    """Apply the idempotent Neo4j persistence schema explicitly."""
    from validation_service.infrastructure.neo4j.schema import initialize_ukg_schema

    initialize_ukg_schema(connection)


def create_neo4j_settings() -> Neo4jSettings:
    """Read Neo4j settings from the process environment."""
    from validation_service.infrastructure.config import Neo4jSettings

    return Neo4jSettings.from_env()


def create_neo4j_connection(settings: Neo4jSettings | None = None) -> Neo4jConnection:
    """Construct a Neo4j connection for the connectivity smoke test."""
    from validation_service.infrastructure.neo4j.connection import Neo4jConnection

    return Neo4jConnection(settings or create_neo4j_settings())


__all__ = [
    "create_in_memory_application",
    "create_neo4j_application",
    "create_neo4j_connection",
    "create_neo4j_settings",
    "initialize_neo4j_schema",
]
