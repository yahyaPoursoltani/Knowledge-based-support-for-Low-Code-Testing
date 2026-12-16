"""Static architecture checks for the pure domain/application layers."""

from __future__ import annotations

import ast
from pathlib import Path

DOMAIN_FORBIDDEN = (
    "neo4j",
    "fastapi",
    "pydantic",
    "validation_service.application",
    "validation_service.analysis",
    "validation_service.api",
    "validation_service.bootstrap",
    "validation_service.cli",
    "validation_service.infrastructure",
    "validation_service.ingestion",
)
APPLICATION_FORBIDDEN = (
    "neo4j",
    "fastapi",
    "pydantic",
    "validation_service.analysis",
    "validation_service.api",
    "validation_service.bootstrap",
    "validation_service.cli",
    "validation_service.infrastructure",
    "validation_service.ingestion",
)
INGESTION_FORBIDDEN = (
    "neo4j",
    "fastapi",
    "pydantic",
    "validation_service.analysis",
    "validation_service.api",
    "validation_service.application",
    "validation_service.bootstrap",
    "validation_service.cli",
    "validation_service.infrastructure",
)
ANALYSIS_FORBIDDEN = (
    "neo4j",
    "fastapi",
    "pydantic",
    "validation_service.api",
    "validation_service.bootstrap",
    "validation_service.cli",
    "validation_service.infrastructure",
    "validation_service.ingestion",
)


def _imports(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append((node.lineno, node.module))
    return found


def _iter_layer_files(layer: str) -> list[Path]:
    root = Path(__file__).resolve().parents[2] / "src" / "validation_service"
    return sorted((root / layer).rglob("*.py"))


def _assert_no_forbidden_imports(layer: str, forbidden: tuple[str, ...]) -> None:
    for path in _iter_layer_files(layer):
        for lineno, module in _imports(path):
            if any(module == item or module.startswith(f"{item}.") for item in forbidden):
                raise AssertionError(f"{path.name}:{lineno} imports forbidden module {module}")


def test_domain_does_not_import_outer_layers_or_frameworks() -> None:
    _assert_no_forbidden_imports("domain", DOMAIN_FORBIDDEN)


def test_application_does_not_import_infrastructure_or_web_frameworks() -> None:
    _assert_no_forbidden_imports("application", APPLICATION_FORBIDDEN)


def test_ingestion_does_not_import_outer_layers_or_frameworks() -> None:
    _assert_no_forbidden_imports("ingestion", INGESTION_FORBIDDEN)


def test_analysis_does_not_import_outer_layers_or_ingestion() -> None:
    _assert_no_forbidden_imports("analysis", ANALYSIS_FORBIDDEN)
