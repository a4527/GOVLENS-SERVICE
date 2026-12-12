"""scripts/verify.py의 경로 선택이 CI 워크플로의 paths 필터와 어긋나지 않는지 확인한다."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import verify  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"


def workflow_paths(name: str) -> set[str]:
    """``on.pull_request.paths`` 목록을 읽는다(PyYAML 없이 이 저장소의 형식만 지원)."""
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    block = re.search(r"^\s+paths:\n((?:\s+- .+\n)+)", text, re.MULTILINE)
    if block is None:
        raise AssertionError(f"{name}에 paths 필터가 없다")
    return {line.split("- ", 1)[1].strip().strip('"') for line in block.group(1).splitlines()}


class GlobMatchingTest(unittest.TestCase):
    def test_double_star_matches_any_depth_including_root(self):
        self.assertTrue(verify.matches("setup.py", "**/*.py"))
        self.assertTrue(verify.matches("apps/backend/x/y.py", "**/*.py"))
        self.assertFalse(verify.matches("apps/backend/y.pyc", "**/*.py"))

    def test_single_star_does_not_cross_directories(self):
        self.assertTrue(verify.matches("README.md", "*.md"))
        self.assertFalse(verify.matches("docs/PRD.md", "*.md"))

    def test_trailing_double_star_matches_everything_below(self):
        self.assertTrue(verify.matches("docs/adr/ADR-0001-x.md", "docs/**"))
        self.assertFalse(verify.matches("docsx/a.md", "docs/**"))


class GroupSelectionTest(unittest.TestCase):
    def names(self, *paths: str) -> list[str]:
        return [g.name for g in verify.select_groups(list(paths))]

    def test_python_change_selects_python_only(self):
        self.assertEqual(self.names("apps/backend/handler.py"), ["python"])

    def test_agent_guide_change_selects_docs_lint(self):
        self.assertEqual(self.names("AGENTS.md"), ["docs"])

    def test_frontend_change_selects_frontend(self):
        self.assertIn("frontend", self.names("apps/frontend/src/App.tsx"))
        self.assertNotIn("python", self.names("apps/frontend/src/App.tsx"))

    def test_cloudformation_template_selects_cloudformation(self):
        self.assertEqual(
            self.names("infrastructure/cloudformation/platform-foundation.yaml"),
            ["cloudformation"],
        )

    def test_terraform_template_selects_terraform(self):
        self.assertEqual(
            self.names("templates/workload-terraform-repository/main.tf"), ["terraform"]
        )


class WorkflowParityTest(unittest.TestCase):
    def test_group_paths_equal_workflow_paths(self):
        for group in verify.GROUPS:
            if group.workflow is None:
                continue
            with self.subTest(group=group.name):
                self.assertEqual(
                    set(group.paths),
                    workflow_paths(group.workflow),
                    f"scripts/verify.py의 {group.name} 경로를 {group.workflow}와 맞춘다",
                )


if __name__ == "__main__":
    unittest.main()
