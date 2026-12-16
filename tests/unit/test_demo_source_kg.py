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
    assert "mappings_total=4" in output
    assert "mappings_expresses=2" in output
    assert "mappings_exercises=1" in output
    assert "mappings_checks=1" in output
    assert "model_elements=4" in output
    assert "model_flows=3" in output
    assert "scenario_steps=4" in output
    assert "test_steps=2" in output
    assert "assertions=1" in output
    assert (
        "UKG construction completed in memory; Neo4j persistence, "
        "Cypher analysis, and requirements validation have not been performed."
    ) in output
    assert "Neo4j connectivity:" not in output
