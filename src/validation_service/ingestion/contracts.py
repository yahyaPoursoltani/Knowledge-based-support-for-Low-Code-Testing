"""Parser contracts for deterministic source-graph construction.

Concrete BPMN/Gherkin/JSON parsing lives in infrastructure. These Protocols keep
ingestion/application free of XML/JSON/parser-library dependencies.
"""

from __future__ import annotations

from typing import Protocol

from validation_service.domain.artifacts import (
    AnalysisScope,
    ExecutionObservation,
    RawArtifact,
)
from validation_service.domain.graph import ModelGraph, Scenario, TestCase


class ArtifactParseError(ValueError):
    """Artifact-level parse/representation failure with a stable code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class BpmnParseError(ArtifactParseError):
    """Fatal structural BPMN failure for the supported first-slice subset."""


class BpmnParser(Protocol):
    """Construct a Model KG fragment from one BPMN artifact."""

    def parse(self, artifact: RawArtifact, scope: AnalysisScope) -> ModelGraph:
        """Parse and return a ModelGraph or raise ``BpmnParseError``."""


class GherkinParser(Protocol):
    """Construct one Scenario representation from a per-scenario Gherkin snippet."""

    def parse(self, artifact: RawArtifact) -> Scenario:
        """Parse and return a Scenario or raise ``ArtifactParseError``."""


class TestCaseParser(Protocol):
    """Construct one Test Case representation from a raw Test JSON artifact."""

    def parse(self, artifact: RawArtifact) -> TestCase:
        """Parse and return a TestCase or raise ``ArtifactParseError``."""


class ExecutionObservationParser(Protocol):
    """Extract a supplied outcome from an execution observation payload."""

    def parse(self, observation: ExecutionObservation) -> str | None:
        """Return the supplied outcome, or None when the payload has none."""


__all__ = [
    "ArtifactParseError",
    "BpmnParseError",
    "BpmnParser",
    "ExecutionObservationParser",
    "GherkinParser",
    "TestCaseParser",
]
