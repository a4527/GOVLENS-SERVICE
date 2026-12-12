"""scripts/check_docs.py가 깨진 문서 참조를 잡고 정상 문서는 통과시키는지 확인한다."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_docs  # noqa: E402

DECISIONS = """# 결정 목록

| 결정 ID | 결정 | 상태 | ADR | 대체 관계 |
| --- | --- | --- | --- | --- |
| `DEC-0001` | 첫 결정 | Accepted | [ADR-0001](adr/ADR-0001-first.md) | — |

### DEC-0002 · 짧은 결정

- 결정일: 2026-12-06
"""

TASKS = """# 작업 목록

| ID | 우선순위 | 상태 | 작업 / 완료 기준 |
| --- | --- | --- | --- |
| D-01 | P0 | DONE | [DEC-0001](DECISIONS.md#결정-목록) |
| D-02 | P1 | IN PROGRESS | 진행 중 |
"""


class CheckDocsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs" / "adr").mkdir(parents=True)
        self.write("docs/DECISIONS.md", DECISIONS)
        self.write("docs/TASKS.md", TASKS)
        self.write("docs/adr/ADR-0001-first.md", "# ADR-0001\n")
        self.write("README.md", "[작업](docs/TASKS.md#작업-목록) · DEC-0002\n")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_consistent_docs_pass(self):
        self.assertEqual(check_docs.run(self.root), [])

    def test_missing_link_target_is_reported(self):
        self.write("README.md", "[없음](docs/NOPE.md)\n")
        self.assertEqual(len(check_docs.run(self.root)), 1)

    def test_missing_anchor_is_reported(self):
        self.write("README.md", "[없음](docs/TASKS.md#없는-절)\n")
        self.assertIn("anchor", check_docs.run(self.root)[0])

    def test_explicit_anchor_and_duplicate_heading_slugs_resolve(self):
        self.write("docs/A.md", '<a id="custom"></a>\n# 같은 제목\n# 같은 제목\n')
        self.write("README.md", "[a](docs/A.md#custom) [b](docs/A.md#같은-제목-1)\n")
        self.assertEqual(check_docs.run(self.root), [])

    def test_links_inside_code_are_ignored(self):
        self.write("README.md", "`[x](missing.md)`\n\n```\n[y](missing.md)\n```\n")
        self.assertEqual(check_docs.run(self.root), [])

    def test_undefined_decision_reference_is_reported(self):
        self.write("README.md", "DEC-0099를 따른다\n")
        self.assertIn("DEC-0099", check_docs.run(self.root)[0])

    def test_adr_not_linked_from_decisions_is_reported(self):
        self.write("docs/adr/ADR-0002-orphan.md", "# ADR-0002\n")
        self.assertIn("ADR-0002-orphan.md", check_docs.run(self.root)[0])

    def test_duplicate_task_id_and_unknown_status_are_reported(self):
        self.write("docs/TASKS.md", TASKS + "| D-01 | P2 | WIP | 중복 |\n")
        problems = check_docs.run(self.root)
        self.assertEqual(len(problems), 2)

    def test_archive_is_not_link_checked(self):
        self.write("docs/archive/OLD.md", "[옛 링크](GONE.md)\n")
        self.assertEqual(check_docs.run(self.root), [])

    def test_repository_docs_pass(self):
        self.assertEqual(check_docs.run(ROOT), [])


if __name__ == "__main__":
    unittest.main()
