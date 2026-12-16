"""Explicit loan-approval fixture declarations for Step 3A.

These are replaceable research-fixture assumptions, not discovered scientific
relationships. The content hashes bind the declarations to the exact supplied
artifact content states.
"""

from validation_service.analysis.knowledge_graph_integration import (
    FixtureArtifactBinding,
    FixtureMappingSpec,
)
from validation_service.domain.artifacts import ArtifactIdentity, ArtifactKind
from validation_service.domain.graph import MappingRelation

BPMN_LOAN_R1 = FixtureArtifactBinding(
    identity=ArtifactIdentity(ArtifactKind.BPMN, "loan-bpmn", "r1"),
    content_hash="8a46d32cedcfe778cdfe6848d01c4eb3dc0de842873590ce2f0c06492cccc7c5",
)

SCENARIO_S1_R1 = FixtureArtifactBinding(
    identity=ArtifactIdentity(ArtifactKind.SCENARIO, "S1", "r1"),
    content_hash="22b841a4f78f5897fef4cfa2d5652bf4e6ec9715bd9ad3cfc26ba36dbfb872d8",
)

TEST_T1_R1 = FixtureArtifactBinding(
    identity=ArtifactIdentity(ArtifactKind.TEST_CASE, "T1", "r1"),
    content_hash="d672f926619cf729e4c439e1262dc8499c1e25036b44e2f203d9956f979b2a75",
)

LOAN_APPROVAL_FIXTURE_MAPPINGS = (
    FixtureMappingSpec(
        mapping_id="fixture-loan-approval-s1-when-eligibility-check",
        relation=MappingRelation.EXPRESSES,
        source_element_id="scenario/S1@r1/step/2",
        target_model_element_id="model/loan-bpmn@r1/element/check-eligibility",
        source_artifact=SCENARIO_S1_R1,
        target_artifact=BPMN_LOAN_R1,
    ),
    FixtureMappingSpec(
        mapping_id="fixture-loan-approval-t1-step-eligibility-check",
        relation=MappingRelation.EXERCISES,
        source_element_id="test/T1@r1/step/0",
        target_model_element_id="model/loan-bpmn@r1/element/check-eligibility",
        source_artifact=TEST_T1_R1,
        target_artifact=BPMN_LOAN_R1,
    ),
    FixtureMappingSpec(
        mapping_id="fixture-loan-approval-s1-then-approved",
        relation=MappingRelation.EXPRESSES,
        source_element_id="scenario/S1@r1/step/3",
        target_model_element_id="model/loan-bpmn@r1/element/approved",
        source_artifact=SCENARIO_S1_R1,
        target_artifact=BPMN_LOAN_R1,
    ),
    FixtureMappingSpec(
        mapping_id="fixture-loan-approval-t1-assertion-approved",
        relation=MappingRelation.CHECKS,
        source_element_id="test/T1@r1/assertion/0",
        target_model_element_id="model/loan-bpmn@r1/element/approved",
        source_artifact=TEST_T1_R1,
        target_artifact=BPMN_LOAN_R1,
    ),
)

__all__ = [
    "BPMN_LOAN_R1",
    "LOAN_APPROVAL_FIXTURE_MAPPINGS",
    "SCENARIO_S1_R1",
    "TEST_T1_R1",
]
