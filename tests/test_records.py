import hashlib
import json

import pytest

from axiom_hive.domain.errors import ValidationError
from axiom_hive.domain.models import Claim, Operator
from axiom_hive.extensions import db
from axiom_hive.services.records import RecordService


@pytest.fixture()
def record_context(app):
    db.create_all()
    contributor = Operator(
        name="Contributor",
        roles=["contributor", "reviewer"],
    )
    reviewer = Operator(name="Independent reviewer", roles=["reviewer"])
    db.session.add_all([contributor, reviewer])
    db.session.commit()
    service = RecordService()
    project = service.create_project(
        contributor.id,
        name="Reference project",
        purpose="Preserve evidence and review lineage.",
    )
    return service, contributor, reviewer, project


def test_evidence_and_claim_keep_source_and_interpretation_separate(record_context):
    service, contributor, _reviewer, project = record_context
    evidence = service.add_evidence(
        contributor.id,
        project.id,
        title="Official statement",
        source_kind="official-document",
        source_locator="fixture://document/1",
        source_text="A source statement.",
        provenance_notes="Supplied as a test fixture.",
    )
    claim = service.add_claim(
        contributor.id,
        project.id,
        statement="A source statement.",
        interpretation="This interpretation is not the source.",
        uncertainty="No independent corroboration is supplied.",
        evidence_ids=[evidence.id],
    )

    expected_hash = hashlib.sha256(
        json.dumps(
            {
                "source_kind": "official-document",
                "source_locator": "fixture://document/1",
                "source_text": "A source statement.",
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    assert evidence.content_hash == expected_hash
    assert claim.statement != claim.interpretation
    assert claim.evidence_links[0].evidence.id == evidence.id


def test_claim_correction_preserves_original_and_links(record_context):
    service, contributor, reviewer, project = record_context
    evidence = service.add_evidence(
        contributor.id,
        project.id,
        title="Source",
        source_kind="document",
        source_locator="fixture://2",
        source_text="First wording.",
    )
    original = service.add_claim(
        contributor.id,
        project.id,
        statement="Original wording.",
        interpretation="Original interpretation.",
        evidence_ids=[evidence.id],
    )
    correction = service.propose_correction(
        contributor.id,
        target_kind="claim",
        target_id=original.id,
        proposed_replacement="Corrected wording.",
        reason="Review identified a wording mismatch.",
    )

    service.review_correction(reviewer.id, correction.id, accept=True)
    db.session.refresh(original)
    replacement = db.session.get(Claim, original.superseded_by_id)

    assert original.statement == "Original wording."
    assert original.status == "superseded"
    assert replacement is not None
    assert replacement.statement == "Corrected wording."
    assert replacement.evidence_links[0].evidence_id == evidence.id


def test_unresolved_project_requirements_are_explicit(record_context):
    service, contributor, _reviewer, project = record_context
    record = service.add_requirements(
        contributor.id,
        project.id,
        {
            "project_name": project.name,
            "objective": "Document a bounded local workspace.",
            "acceptance_criteria": ["A clean local setup succeeds."],
            "unresolved_items": [
                "Deployment target",
                "Release approver",
                "Applicable retention rules",
            ],
        },
    )

    assert record.version == 1
    assert "Release approver" in record.data["unresolved_items"]
    with pytest.raises(ValidationError):
        service.add_requirements(
            contributor.id,
            project.id,
            {
                "project_name": project.name,
                "objective": "Invalid extension",
                "unstated_requirement": True,
            },
        )


def test_code_generation_record_requires_reviewable_steps(record_context):
    service, contributor, _reviewer, project = record_context
    record = service.add_code_generation_record(
        contributor.id,
        project.id,
        {
            "objective": "Add a bounded schema validator.",
            "target_repository": "local reference workspace",
            "target_paths": ["axiom_hive/schemas"],
            "steps": [
                {
                    "action": "Add schema model",
                    "method": "Implement a Pydantic model with strict fields",
                    "objective": "Reject unstated fields",
                }
            ],
            "test_and_acceptance_criteria": ["Invalid fields are rejected."],
            "unresolved_items": ["Human approver name"],
        },
    )

    assert record.data["approval_state"] == "not_requested"
    assert record.data["steps"][0]["requires_approval"] is True

    with pytest.raises(ValidationError):
        service.add_code_generation_record(
            contributor.id,
            project.id,
            {
                "objective": "Incomplete task",
                "target_repository": "local reference workspace",
                "steps": [
                    {
                        "action": "TBD",
                        "method": "TBD",
                        "objective": "TBD",
                    }
                ],
            },
        )


def test_separate_tag_systems_remain_separate(record_context):
    service, contributor, _reviewer, project = record_context
    discussion = service.classify(
        contributor.id,
        target_kind="project",
        target_id=project.id,
        tag_system="discussion_summary",
        tag_value="A",
        description="Initial topic",
    )
    preference = service.classify(
        contributor.id,
        target_kind="project",
        target_id=project.id,
        tag_system="save_preference",
        tag_value="A/A",
        description="Initial scope according to the save preference",
    )

    assert discussion.tag_system != preference.tag_system
    assert discussion.tag_value == "A"
    assert preference.tag_value == "A/A"


def test_evidence_review_changes_state_without_source_text(record_context):
    service, contributor, reviewer, project = record_context
    evidence = service.add_evidence(
        contributor.id,
        project.id,
        title="Source",
        source_kind="document",
        source_locator="fixture://3",
        source_text="Unchanged source text.",
    )

    service.verify_evidence(
        reviewer.id,
        evidence.id,
        state="verified",
        notes="The supplied locator and source text were checked.",
    )

    assert evidence.verification_state == "verified"
    assert evidence.source_text == "Unchanged source text."


def test_review_rejects_unknown_or_cross_project_target(record_context):
    service, contributor, reviewer, project = record_context
    other = service.create_project(
        contributor.id,
        name="Other project",
        purpose="Verify review target isolation.",
    )
    evidence = service.add_evidence(
        contributor.id,
        project.id,
        title="Source",
        source_kind="document",
        source_locator="fixture://review",
        source_text="Source text.",
    )

    with pytest.raises(ValidationError, match="different project"):
        service.add_review(
            reviewer.id,
            other.id,
            target_kind="evidence",
            target_id=evidence.id,
            findings="Cross-project review.",
            checks=[],
            recommendation="Reject.",
        )
    with pytest.raises(ValidationError, match="not supported"):
        service.add_review(
            reviewer.id,
            project.id,
            target_kind="arbitrary",
            target_id=evidence.id,
            findings="Unknown target.",
            checks=[],
            recommendation="Reject.",
        )
