import unittest
from pathlib import Path
from unittest.mock import Mock

from agent.runtime.github_tool import IaCDocument
from apps.backend.assessment.initial_iac import InitialIaCEvaluator, InitialTerraformFacts
from apps.backend.assessment.release_quality import load_approved_model_profile
from apps.backend.policy import PolicyContext
from apps.backend.policy.registry import load_rule_registry
from packages.contracts import (
    AssessmentPhase,
    DecisionSource,
    EvaluationPerspective,
    EvaluationStatus,
)

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
BUCKET = 'resource "aws_s3_bucket" "logs" { bucket = "company-logs" }'
ACCESS = """
resource "aws_s3_bucket_public_access_block" "logs" {
  bucket = aws_s3_bucket.logs.id
  block_public_acls = true
  ignore_public_acls = true
  block_public_policy = true
  restrict_public_buckets = false
}
"""


class InitialIaCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = {rule.rule_id: rule for rule in load_rule_registry(FIXTURES / "rules").rules}
        cls.profile = load_approved_model_profile(
            FIXTURES / "model-profiles/assessment_model_profile.json"
        )

    def evaluate(self, files, rule_id, resource_id, *, address=None, complete_hcl=True):
        rule = self.rules[rule_id]
        context = PolicyContext(
            policy_profile_id="test-profile",
            policy_profile_version="v1",
            phase=AssessmentPhase.INITIAL,
            resource_type=rule.resource_types[0],
            rules=(rule,),
        )
        snapshot = IaCDocument(
            customer_id="test-customer",
            repository_id="test-repo",
            commit_sha="a" * 40,
            files=files,
            complete_hcl=complete_hcl,
        )
        fallback = Mock()
        evaluator = InitialIaCEvaluator(
            fallback, InitialTerraformFacts.from_document(snapshot), terraform_address=address
        )
        result = evaluator.evaluate(
            resource_id=resource_id, rule=rule, context=context, model_profile=self.profile
        )
        return result, fallback

    def test_bucket_uses_all_four_literals_and_cites_the_linked_block(self):
        result, model = self.evaluate(
            (("main.tf", BUCKET), ("access.tf", ACCESS)), "S3-PUBLIC-001", "company-logs"
        )
        model.evaluate.assert_not_called()
        self.assertIs(result.decided_by, DecisionSource.CODE)
        self.assertIs(result.perspective, EvaluationPerspective.IAC)
        self.assertIs(result.status, EvaluationStatus.FAIL)
        self.assertEqual((result.observed_satisfied, result.observed_total), (3, 4))
        self.assertIn(
            "terraform:access.tf#aws_s3_bucket_public_access_block.logs", result.evidence_references
        )

    def test_incomplete_or_ambiguous_bucket_configuration_uses_the_model(self):
        for files, complete_hcl in (
            ((("main.tf", BUCKET + ACCESS),), False),
            ((("main.tf", BUCKET + ACCESS.replace(" = false", " = var.restrict")),), True),
            (
                (("main.tf", BUCKET + ACCESS.replace("  restrict_public_buckets = false", "")),),
                True,
            ),
            ((("main.tf", BUCKET + ACCESS), ("bucket_override.tf", BUCKET)), True),
            ((("main.tf", BUCKET + ACCESS), ("modules/other/main.tf", ACCESS)), False),
            (
                (
                    (
                        "main.tf",
                        BUCKET
                        + ACCESS.replace(
                            "  restrict_public_buckets = false",
                            "  count = 0\n  restrict_public_buckets = false",
                        ),
                    ),
                ),
                True,
            ),
            (
                (
                    (
                        "main.tf",
                        BUCKET
                        + ACCESS.replace(
                            "  restrict_public_buckets = false",
                            "  restrict_public_buckets = true\n  restrict_public_buckets = false",
                        ),
                    ),
                ),
                True,
            ),
        ):
            with self.subTest(files=files, complete_hcl=complete_hcl):
                result, model = self.evaluate(
                    files, "S3-PUBLIC-001", "company-logs", complete_hcl=complete_hcl
                )
                model.evaluate.assert_called_once()
                self.assertIs(result, model.evaluate.return_value)

    def test_rds_evaluates_only_the_identified_instance(self):
        files = (
            (
                "main.tf",
                """
resource "aws_db_instance" "other" {
  identifier = "other-db"
  storage_encrypted = false
}
resource "aws_db_instance" "target" {
  identifier = "approved-db"
  storage_encrypted = true
}
""",
            ),
        )
        result, model = self.evaluate(files, "RDS-ENCRYPT-001", "approved-db")
        model.evaluate.assert_not_called()
        self.assertIs(result.status, EvaluationStatus.PASS)
        self.assertIn("terraform:main.tf#aws_db_instance.target", result.evidence_references)

    def test_operator_address_binds_dynamic_identity_without_evaluating_it(self):
        files = (("main.tf", BUCKET.replace('"company-logs"', "var.bucket_name") + ACCESS),)
        result, model = self.evaluate(
            files, "S3-PUBLIC-001", "company-logs", address="aws_s3_bucket.logs"
        )
        model.evaluate.assert_not_called()
        self.assertIs(result.status, EvaluationStatus.FAIL)
