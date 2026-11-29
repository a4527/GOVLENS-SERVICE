"""Keep the README architecture image in sync with its generator and approved models.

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
COMMITTED_SVG = REPO_ROOT / "docs" / "design" / "architecture" / "architecture.svg"


class ArchitectureDiagramTest(unittest.TestCase):
    """Regenerate the diagram into a temp file and compare it with the committed image."""

    def test_committed_svg_matches_generator_output(self) -> None:
        with TemporaryDirectory() as directory:
            generated = Path(directory) / "architecture.svg"
            subprocess.run(
                [sys.executable, str(SCRIPT_PATH), str(generated)],
                check=True,
                capture_output=True,
            )
            self.assertEqual(
                generated.read_text(encoding="utf-8"),
                COMMITTED_SVG.read_text(encoding="utf-8"),
                "architecture.svg is stale: run python scripts/generate_architecture_diagram.py",
            )

    def test_svg_shows_each_approved_role_model(self) -> None:
        svg = COMMITTED_SVG.read_text(encoding="utf-8")
        names = {
            "amazon.nova-lite-v1:0": "Nova Lite",
            "us.anthropic.claude-sonnet-4-5-20250929-v1:0": "Claude Sonnet 4.5",
        }
        for role in ("parent", "assessment", "remediation"):
            profile = REPO_ROOT / "fixtures" / "m1" / f"{role}_model_profile.json"
            model_id = json.loads(profile.read_text(encoding="utf-8"))["model_id"]
            with self.subTest(role=role):
                self.assertIn(f">{names[model_id]}</text>", svg)


if __name__ == "__main__":
    unittest.main()
