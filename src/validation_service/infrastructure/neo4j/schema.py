"""Idempotent Neo4j schema initialization for V0 UKG persistence."""

from __future__ import annotations

from validation_service.infrastructure.neo4j.connection import Neo4jConnection

UKG_SCHEMA_STATEMENTS = (
    """
    CREATE CONSTRAINT ukg_version_id_unique IF NOT EXISTS
    FOR (n:UkgVersion) REQUIRE n.version_id IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_version_state_key_unique IF NOT EXISTS
    FOR (n:UkgVersion) REQUIRE n.state_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_process_model_key_unique IF NOT EXISTS
    FOR (n:ProcessModel) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_model_element_key_unique IF NOT EXISTS
    FOR (n:ModelElement) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_scenario_key_unique IF NOT EXISTS
    FOR (n:Scenario) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_scenario_step_key_unique IF NOT EXISTS
    FOR (n:ScenarioStep) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_test_case_key_unique IF NOT EXISTS
    FOR (n:TestCase) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_test_step_key_unique IF NOT EXISTS
    FOR (n:TestStep) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_assertion_key_unique IF NOT EXISTS
    FOR (n:Assertion) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE CONSTRAINT ukg_artifact_key_unique IF NOT EXISTS
    FOR (n:Artifact) REQUIRE n.version_local_key IS UNIQUE
    """,
    """
    CREATE INDEX ukg_process_model_version_idx IF NOT EXISTS
    FOR (n:ProcessModel) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_model_element_version_idx IF NOT EXISTS
    FOR (n:ModelElement) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_scenario_version_idx IF NOT EXISTS
    FOR (n:Scenario) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_scenario_step_version_idx IF NOT EXISTS
    FOR (n:ScenarioStep) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_test_case_version_idx IF NOT EXISTS
    FOR (n:TestCase) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_test_step_version_idx IF NOT EXISTS
    FOR (n:TestStep) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_assertion_version_idx IF NOT EXISTS
    FOR (n:Assertion) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_artifact_version_idx IF NOT EXISTS
    FOR (n:Artifact) ON (n.version_id)
    """,
    """
    CREATE INDEX ukg_artifact_revision_idx IF NOT EXISTS
    FOR (n:Artifact) ON (n.kind, n.artifact_id, n.revision)
    """,
)


def initialize_ukg_schema(connection: Neo4jConnection) -> None:
    """Apply the idempotent V0 constraints and indexes without dropping data."""
    driver = connection.connect()
    with driver.session() as session:
        for statement in UKG_SCHEMA_STATEMENTS:
            session.run(statement).consume()


__all__ = ["UKG_SCHEMA_STATEMENTS", "initialize_ukg_schema"]
