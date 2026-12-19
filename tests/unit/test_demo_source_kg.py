"""Extended source-KG and in-memory UKG demo tests."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_SCRIPT = REPO_ROOT / "scripts" / "demo_source_kg.py"


def test_extended_demo_executes_without_neo4j() -> None:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, str(DEMO_SCRIPT)],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    output = completed.stdout
    assert "=== Input verification ===" in output
    assert "=== Model KG ===" in output
    assert "=== Scenario KG ===" in output
    assert "=== Test KG ===" in output
    assert "=== UKG version ===" in output
    assert "=== Integration mappings ===" in output
    assert "=== Unmapped artifacts ===" in output
    assert "=== Integration diagnostics ===" in output
    assert "=== UKG summary ===" in output
    assert "=== Analysis run ===" in output
    assert "=== Analysis method ===" in output
    assert "=== Candidate discovery ===" in output
    assert "=== Query findings ===" in output
    assert "=== Structural traceability ===" in output
    assert "=== Evidence candidates ===" in output
    assert "=== Validation assessment ===" in output
    assert "=== Analysis result summary ===" in output
    assert "mappings_total=4" in output
    assert "mappings_expresses=2" in output
    assert "mappings_exercises=1" in output
    assert "mappings_checks=1" in output
    assert "model_elements=4" in output
    assert "model_flows=3" in output
    assert "scenario_steps=4" in output
    assert "test_steps=2" in output
    assert "assertions=1" in output
    assert "query_findings=1" in output
    assert "candidates=0" in output
    assert "structural_findings=1" in output
    assert "evidence_candidates=1" in output
    assert "assessments=1" in output
    assert "outcome=not_assessed" in output
    assert "QueryFinding:" in output
    assert "StructuralFinding:" in output
    assert "EvidenceCandidate:" in output
    assert "ValidationAssessment:" in output
    assert "V0 Candidate Discovery is an unimplemented placeholder" in output
    assert (
        "UKG construction and limited in-memory structural analysis completed; "
        "real Cypher execution and Neo4j persistence were not performed, and "
        "scientific requirements validation was not established."
    ) in output
    assert "Neo4j connectivity:" not in output


def test_extended_demo_delegates_to_shared_application_workflow() -> None:
    source = DEMO_SCRIPT.read_text(encoding="utf-8")
    assert "create_in_memory_application" in source
    assert "application.analyze(request)" in source
    for forbidden in (
        "SourceKnowledgeGraphBuilder",
        "KnowledgeGraphIntegrator",
        "InMemoryQueryAdapter",
        "CandidateDiscoveryStage",
        "StructuralTraceabilityStage",
        "ValidationAssessmentStage",
        "ElementTreeBpmnParser",
        "LineGherkinParser",
        "JsonTestCaseParser",
        "build_ukg_version",
        "verify_analysis_request",
    ):
        assert forbidden not in source


def test_demo_supports_explicit_neo4j_persistence_mode() -> None:
    source = DEMO_SCRIPT.read_text(encoding="utf-8")
    assert "--neo4j" in source
    assert "construct_and_persist_ukg(request)" in source
    assert "application.get_ukg(version.version_id)" in source
    assert "round-trip UKG verification failed" in source
    assert "http://localhost:7474/browser/" in source
    assert ":param version_id" in source
    assert "_run_in_memory_demo" in source


def test_demo_supports_explicit_neo4j_analysis_mode() -> None:
    source = DEMO_SCRIPT.read_text(encoding="utf-8")
    assert "--neo4j" in source
    assert "--analyze" in source
    assert "application.analyze_persisted_ukg(request)" in source
    assert "execution_backend=neo4j_cypher" in source
    assert "analytical_matching=persisted_neo4j_ukg" in source
    assert "used_in_memory_ukg_for_matching=False" in source
    assert "SCENARIO_TEST_VISUALIZATION_CYPHER" in source
    assert "outcome=not_assessed" not in source
    assert "_run_neo4j_analysis_demo" in source


def test_demo_rejects_unsupported_argument_combinations() -> None:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run(
        [sys.executable, str(DEMO_SCRIPT), "--analyze"],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode != 0
    assert "usage: demo_source_kg.py [--neo4j [--analyze]]" in completed.stderr


def test_in_memory_demo_path_does_not_load_neo4j_driver() -> None:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    code = (
        "import runpy, sys; "
        "runpy.run_path(sys.argv[1], run_name='__main__'); "
        "assert 'neo4j' not in sys.modules"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code, str(DEMO_SCRIPT)],
        cwd=REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "=== UKG summary ===" in completed.stdout
