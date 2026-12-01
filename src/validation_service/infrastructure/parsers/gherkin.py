"""Minimal deterministic parser for one plain Gherkin scenario snippet."""

from __future__ import annotations

import re

from validation_service.domain.artifacts import (
    ArtifactIdentity,
    ArtifactKind,
    Provenance,
    RawArtifact,
)
from validation_service.domain.graph import Scenario, ScenarioClause, ScenarioStep
from validation_service.domain.hashing import sha256_content_hash
from validation_service.ingestion.contracts import ArtifactParseError
from validation_service.ingestion.identities import scenario_step_id

_STEP_PATTERN = re.compile(r"^(Given|When|Then|And|But)\s+(.+)$")
_CLAUSE_BY_KEYWORD = {
    "Given": ScenarioClause.GIVEN,
    "When": ScenarioClause.WHEN,
    "Then": ScenarioClause.THEN,
}


class LineGherkinParser:
    """Parse a snippet containing exactly one plain Scenario.

    Scenario Outlines, Backgrounds, Examples/tables, and multi-scenario snippets
    are unsupported in V0 and produce artifact-level parse errors.
    """

    def parse(self, artifact: RawArtifact) -> Scenario:
        """Return a Scenario or raise ``ArtifactParseError``."""
        if artifact.kind is not ArtifactKind.SCENARIO:
            raise ArtifactParseError("invalid_artifact_kind", "artifact is not a scenario")
        if not artifact.content:
            raise ArtifactParseError("empty_scenario_content", "scenario content is empty")

        scenario_name: str | None = None
        steps: list[ScenarioStep] = []
        current_clause: ScenarioClause | None = None

        for raw_line in artifact.content.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or line.startswith("@"):
                continue
            if line.startswith("Feature:"):
                if scenario_name is not None:
                    raise ArtifactParseError(
                        "unsupported_feature_placement",
                        "Feature must appear before the Scenario",
                    )
                continue
            if line.startswith(("Scenario Outline:", "Scenario Template:")):
                raise ArtifactParseError(
                    "unsupported_scenario_outline",
                    "Scenario Outline is not supported in V0",
                )
            if line.startswith("Background:"):
                raise ArtifactParseError(
                    "unsupported_background",
                    "Background is not supported in V0",
                )
            if line.startswith("Scenario:"):
                if scenario_name is not None:
                    raise ArtifactParseError(
                        "multiple_scenarios",
                        "exactly one Scenario is supported per artifact",
                    )
                scenario_name = line.removeprefix("Scenario:").strip()
                if not scenario_name:
                    raise ArtifactParseError(
                        "missing_scenario_name", "Scenario has no name"
                    )
                continue

            match = _STEP_PATTERN.match(line)
            if match is None:
                raise ArtifactParseError(
                    "unsupported_gherkin_syntax",
                    f"unsupported Gherkin line: {line!r}",
                )
            if scenario_name is None:
                raise ArtifactParseError(
                    "step_before_scenario", "a step appears before the Scenario"
                )
            keyword, text = match.group(1), match.group(2).strip()
            if keyword in ("And", "But"):
                if current_clause is None:
                    raise ArtifactParseError(
                        "continuation_without_clause",
                        "And/But has no preceding Given/When/Then clause",
                    )
                clause = current_clause
            else:
                clause = _CLAUSE_BY_KEYWORD[keyword]
                current_clause = clause
            steps.append(
                ScenarioStep(
                    step_id=scenario_step_id(
                        artifact.artifact_id, artifact.revision, len(steps)
                    ),
                    position=len(steps),
                    clause=clause,
                    text=text,
                    provenance=Provenance(
                        artifact=ArtifactIdentity(
                            ArtifactKind.SCENARIO,
                            artifact.artifact_id,
                            artifact.revision,
                        ),
                        content_hash=sha256_content_hash(artifact.content),
                    ),
                )
            )

        if scenario_name is None:
            raise ArtifactParseError("missing_scenario", "no Scenario found")

        identity = ArtifactIdentity(
            ArtifactKind.SCENARIO, artifact.artifact_id, artifact.revision
        )
        return Scenario(
            scenario_id=artifact.artifact_id,
            revision=artifact.revision,
            name=scenario_name,
            steps=tuple(steps),
            provenance=Provenance(
                artifact=identity,
                content_hash=sha256_content_hash(artifact.content),
            ),
        )


__all__ = ["LineGherkinParser"]
