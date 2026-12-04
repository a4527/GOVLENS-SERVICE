"""Keep the architecture images in sync with their generators and approved models.

그림의 역할별 모델명은 승인된 Model Profile fixture와 Policy Authoring IAM allow-list에서
읽는다. Profile을 바꾸고 그림을 다시 만들지 않으면 커밋된 SVG와 생성 결과가 달라 실패한다.
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO_ROOT = Path(__file__).parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "generate_architecture_diagram.py"
ARCH_DIR = REPO_ROOT / "docs" / "design" / "architecture"
COMMITTED_SVG = ARCH_DIR / "architecture.svg"
DEPLOYMENT_SCRIPT = REPO_ROOT / "scripts" / "generate_deployment_diagrams.py"
DEPLOYMENT_SVGS = ("deployment-path.svg", "runtime-security.svg")
POLICY_SCRIPT = REPO_ROOT / "scripts" / "generate_policy_rule_diagram.py"
SETUP_FLOW_SCRIPT = REPO_ROOT / "scripts" / "generate_setup_flow_diagram.py"
API_RUNTIME_SCRIPT = REPO_ROOT / "scripts" / "generate_api_runtime_diagram.py"
OBSERVABILITY_SCRIPT = REPO_ROOT / "scripts" / "generate_observability_diagram.py"
SCENARIO_SCRIPT = REPO_ROOT / "scripts" / "generate_scenario_diagrams.py"
SCENARIO_SVGS = (
    "scenario-0-policy-authoring.svg",
    "scenario-1-orchestrate.svg",
    "scenario-2-assessment.svg",
    "scenario-3-remediation.svg",
    "scenario-4a-deployment-plan.svg",
    "scenario-4b-deployment-apply.svg",
    "scenario-5-verification.svg",
)


class ArchitectureDiagramTest(unittest.TestCase):
    """Regenerate each diagram into a temp dir and compare it with the committed image."""

    def test_committed_svg_matches_generator_output(self) -> None:
        for script, image in (
            (SCRIPT_PATH, COMMITTED_SVG),
            (POLICY_SCRIPT, ARCH_DIR / "policy-rule-flow.svg"),
            (SETUP_FLOW_SCRIPT, ARCH_DIR / "customer-setup-flow.svg"),
            (API_RUNTIME_SCRIPT, ARCH_DIR / "api-runtime-lifecycle.svg"),
            (OBSERVABILITY_SCRIPT, ARCH_DIR / "alarms-traces-metrics.svg"),
        ):
            with self.subTest(svg=image.name), TemporaryDirectory() as directory:
                generated = Path(directory) / image.name
                subprocess.run(
                    [sys.executable, str(script), str(generated)],
                    check=True,
                    capture_output=True,
                )
                self.assertEqual(
                    generated.read_text(encoding="utf-8"),
                    image.read_text(encoding="utf-8"),
                    f"{image.name} is stale: run python scripts/{script.name}",
                )

    def test_committed_scenario_svgs_match_generator_output(self) -> None:
        with TemporaryDirectory() as directory:
            subprocess.run(
                [sys.executable, str(SCENARIO_SCRIPT), directory],
                check=True,
                capture_output=True,
            )
            for name in SCENARIO_SVGS:
                with self.subTest(svg=name):
                    self.assertEqual(
                        (Path(directory) / name).read_text(encoding="utf-8"),
                        (ARCH_DIR / name).read_text(encoding="utf-8"),
                        f"{name} is stale: run python scripts/generate_scenario_diagrams.py",
                    )

    def test_committed_deployment_svgs_match_generator_output(self) -> None:
        with TemporaryDirectory() as directory:
            subprocess.run(
                [sys.executable, str(DEPLOYMENT_SCRIPT), directory],
                check=True,
                capture_output=True,
            )
            for name in DEPLOYMENT_SVGS:
                with self.subTest(svg=name):
                    self.assertEqual(
                        (Path(directory) / name).read_text(encoding="utf-8"),
                        (ARCH_DIR / name).read_text(encoding="utf-8"),
                        f"{name} is stale: run python scripts/generate_deployment_diagrams.py",
                    )

    def test_svg_shows_each_approved_role_model(self) -> None:
        svg = COMMITTED_SVG.read_text(encoding="utf-8")
        names = {
            "amazon.nova-lite-v1:0": "Nova Lite",
            "us.anthropic.claude-sonnet-4-5-20250929-v1:0": "Claude Sonnet 4.5",
            "us.anthropic.claude-haiku-5-5": "Claude Haiku 5.5",
            "us.anthropic.claude-sonnet-5-5": "Claude Sonnet 5.5",
        }
        for role in ("parent", "assessment", "remediation"):
            profile = REPO_ROOT / "fixtures" / "model-profiles" / f"{role}_model_profile.json"
            model_id = json.loads(profile.read_text(encoding="utf-8"))["model_id"]
            with self.subTest(role=role):
                self.assertIn(f">{names[model_id]}</text>", svg)


if __name__ == "__main__":
    unittest.main()
