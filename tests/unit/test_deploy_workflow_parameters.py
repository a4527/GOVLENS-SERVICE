"""Every settable CloudFormation parameter must be reachable from the deploy workflow.

A parameter that the template declares but the workflow never passes is unsettable: the stack
keeps its `Default`, and a feature that reads it stays fail-closed forever with no way to turn
it on. That is how `DeploymentRuntimeJson`, `DeploymentGitHubSecretArns`, and
`PolicyAuthoringModelProfileJson` sat at `""` while three merged features (PR write, apply-target
commit resolution, policy candidate extraction) were documented as "wired" (2026-09-03).

The check is a set comparison, so adding a parameter to the template without a way to supply it
fails here rather than during a live demo. Parameters the workflow computes itself are listed
explicitly below, with the reason they are not operator inputs.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[2]
TEMPLATE = ROOT / "infrastructure" / "cloudformation" / "platform-foundation.yaml"
WORKFLOW = ROOT / ".github" / "workflows" / "deploy-platform-foundation.yml"

#: 워크플로가 직접 계산해 넘기는 값. 운영자가 고를 수 있는 입력이 아니다.
_DERIVED_PARAMETERS = {
    "ProjectName",  # workflow_dispatch input
    "Environment",  # workflow_dispatch input (stack_environment)
    "LambdaCodeS3Bucket",  # workflow_dispatch input
    "LambdaCodeS3Key",  # prepare-artifact job output
    "LambdaCodeS3ObjectVersion",  # prepare-artifact job output
    "AssessmentScopeJson",  # workflow_dispatch input
    "FrontendSpaBucketName",  # protected Environment variable
    "FrontendDistributionId",  # protected Environment variable
    "FrontendDeploymentEnvironment",  # artifact approval Environment input
    "GitHubOidcSubjectPrefix",  # protected Environment OIDC subject prefix
}


def _template_parameters() -> set[str]:
    text = TEMPLATE.read_text(encoding="utf-8")
    block = text.split("\nParameters:", 1)[1].split("\nRules:", 1)[0]
    return set(re.findall(r"^  ([A-Za-z0-9]+):$", block, re.M))


def _workflow_parameter_overrides() -> set[str]:
    text = WORKFLOW.read_text(encoding="utf-8")
    return set(re.findall(r'"([A-Za-z0-9]+)=\$', text))


class DeployWorkflowParameterCoverageTest(unittest.TestCase):
    def test_every_template_parameter_is_passed_by_the_deploy_workflow(self) -> None:
        missing = _template_parameters() - _workflow_parameter_overrides()
        self.assertEqual(
            missing,
            set(),
            "these parameters are declared but unsettable: the stack keeps their Default "
            f"and any feature reading them stays fail-closed — {sorted(missing)}",
        )

    def test_derived_parameters_are_still_passed(self) -> None:
        """계산된 값도 override로 나가야 한다 — 목록이 낡으면 이 테스트가 먼저 깨진다."""
        self.assertTrue(_DERIVED_PARAMETERS <= _workflow_parameter_overrides())

    def test_the_deployment_pair_is_validated_before_cloudformation(self) -> None:
        """둘 중 하나만 설정한 배포는 CloudFormation Rule 전에 이름을 밝히고 멈춘다."""
        text = WORKFLOW.read_text(encoding="utf-8")
        for guard in (
            "DEPLOYMENT_RUNTIME_JSON is required alongside",
            "DEPLOYMENT_GITHUB_SECRET_ARNS is required alongside",
        ):
            with self.subTest(guard=guard):
                # 실패 메시지에 워크플로 전문을 싣지 않는다.
                self.assertTrue(guard in text, f"deploy workflow does not guard: {guard}")

    def test_the_frontend_target_pair_is_validated_before_cloudformation(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        for guard in (
            "FRONTEND_SPA_BUCKET_NAME is required alongside",
            "FRONTEND_DISTRIBUTION_ID is required alongside",
        ):
            with self.subTest(guard=guard):
                self.assertIn(guard, text)

    def test_credentials_come_from_oidc_not_static_keys(self) -> None:
        """배포는 OIDC로 role을 assume한다. 장기 access key는 어디에도 없다."""
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("id-token: write", text)
        self.assertIn("role-to-assume:", text)
        for forbidden in (
            "aws-access-key-id",
            "aws-secret-access-key",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
        ):
            with self.subTest(forbidden=forbidden):
                self.assertTrue(
                    forbidden not in text, f"deploy workflow references a static key: {forbidden}"
                )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()


class DeployOnMainTest(unittest.TestCase):
    """main 병합 자동 배포가 수동 배포와 같은 단계·입력·두 승인을 거친다(DEC-0040)."""

    def setUp(self) -> None:
        import yaml

        self.foundation = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        self.on_main = yaml.safe_load(
            (WORKFLOW.parent / "deploy-on-main.yml").read_text(encoding="utf-8")
        )
        # PyYAML은 `on`을 True로 읽는다.
        self.triggers = self.foundation.get("on", self.foundation.get(True))

    def test_reusable_inputs_match_the_manual_inputs(self) -> None:
        manual = self.triggers["workflow_dispatch"]["inputs"]
        reusable = self.triggers["workflow_call"]["inputs"]
        self.assertEqual(set(manual), set(reusable))

    def test_auto_deploy_passes_every_required_input_and_keeps_both_approvals(self) -> None:
        job = self.on_main["jobs"]["deploy"]
        self.assertEqual(job["uses"], "./.github/workflows/deploy-platform-foundation.yml")
        reusable = self.triggers["workflow_call"]["inputs"]
        required = {name for name, spec in reusable.items() if spec.get("required")}
        self.assertLessEqual(required, set(job["with"]))
        self.assertEqual(job["with"]["environment"], "platform-artifact")
        self.assertEqual(job["with"]["artifact_approval_environment"], "platform-deploy")
        self.assertIn("AUTO_DEPLOY_ENABLED", job["if"])
        # 없으면 live 배포가 보호 값(ASSESSMENT_RUNTIME_JSON 등) 없음으로 멈춘다.
        self.assertEqual(job["secrets"], "inherit")

    def test_runs_only_on_main_and_never_cancels_a_running_deploy(self) -> None:
        triggers = self.on_main.get("on", self.on_main.get(True))
        self.assertEqual(triggers["push"]["branches"], ["main"])
        self.assertIn(
            "infrastructure/cloudformation/platform-foundation.yaml", triggers["push"]["paths"]
        )
        self.assertFalse(self.on_main["concurrency"]["cancel-in-progress"])
