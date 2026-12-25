import pytest

from axiom_hive import create_app
from axiom_hive.domain.errors import WorkflowError
from axiom_hive.domain.models import Claim, Evaluation, Evidence, Operator
from axiom_hive.extensions import db
from axiom_hive.services.evaluations import EvaluationService
from axiom_hive.services.records import RecordService


def test_evaluation_is_disabled_by_default(app):
    db.create_all()
    operator = Operator(name="Contributor", roles=["contributor"])
    db.session.add(operator)
    db.session.commit()
    project = RecordService().create_project(
        operator.id, name="Evaluation project", purpose="Check configuration."
    )

    with pytest.raises(WorkflowError, match="disabled"):
        EvaluationService().run_fixture(
            operator.id,
            project.id,
            {
                "model_identifier": "fixture-v1",
                "prompt_reference": "fixture://prompt/1",
                "input_data": {"candidate_output": "output"},
            },
        )


def test_fixture_evaluation_records_provenance_without_promoting_records(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "EVALUATIONS_ENABLED": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'evaluation.sqlite'}",
        }
    )
    with app.app_context():
        db.create_all()
        contributor = Operator(name="Contributor", roles=["contributor"])
        reviewer = Operator(name="Reviewer", roles=["reviewer"])
        db.session.add_all([contributor, reviewer])
        db.session.commit()
        records = RecordService()
        project = records.create_project(
            contributor.id,
            name="Evaluation project",
            purpose="Record one fixture evaluation.",
        )
        evidence = records.add_evidence(
            contributor.id,
            project.id,
            title="Source",
            source_kind="document",
            source_locator="fixture://evidence",
            source_text="Source material.",
        )
        claim = records.add_claim(
            contributor.id,
            project.id,
            statement="A reviewable claim.",
            evidence_ids=[evidence.id],
        )
        evaluation = EvaluationService().run_fixture(
            contributor.id,
            project.id,
            {
                "model_identifier": "fixture-model-v1",
                "prompt_reference": "fixture://prompt/1",
                "input_data": {"candidate_output": "review result"},
                "rubric": {"expected_output": "review result"},
            },
        )

        assert evaluation.scores == {"exact_match": 1.0}
        assert evaluation.provenance["network_accessed"] is False
        assert evaluation.provenance["automatic_promotion"] is False
        assert evidence.verification_state == "unverified"
        assert claim.status == "draft"

        EvaluationService().review(
            reviewer.id,
            evaluation.id,
            state="approved",
            notes="Reviewed as a fixture result only.",
        )
        assert evaluation.review_state == "approved"
        assert db.session.query(Evaluation).count() == 1
        assert db.session.get(Evidence, evidence.id).verification_state == "unverified"
        assert db.session.get(Claim, claim.id).status == "draft"
