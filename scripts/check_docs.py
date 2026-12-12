"""문서 간 참조가 깨지지 않았는지 기계적으로 검사한다.

검사 항목:
- 상대 링크의 파일과 ``#anchor``가 실제로 존재한다(GitHub heading slug와 ``<a id>`` 기준).
- 문서에서 참조한 ``DEC-XXXX``가 ``docs/DECISIONS.md``에 정의돼 있다.
- ``docs/adr/ADR-XXXX-*.md`` 파일마다 ``DECISIONS.md``에 같은 번호의 DEC 행이 있다.
- ``docs/TASKS.md``의 작업 ID가 중복되지 않고 상태값이 허용된 값이다.

사용법: ``python scripts/check_docs.py`` (문제가 있으면 목록을 출력하고 종료 코드 1)
"""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

REPO_ROOT = Path(__file__).resolve().parents[1]

# 기록 문서는 당시 상태를 보존하므로 링크 검사에서 제외한다.
EXCLUDED_DIRS = ("docs/archive/",)

TASK_STATUSES = {"TODO", "IN PROGRESS", "DONE", "BLOCKED", "CANCELLED"}

LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
ANCHOR_ID_RE = re.compile(r"<a\s+(?:id|name)=\"([^\"]+)\"", re.IGNORECASE)
FENCE_RE = re.compile(r"^\s*(```|~~~)")
# `\b`는 "DEC-0028의"처럼 한글 조사가 붙으면 경계로 보지 않으므로 숫자 뒤만 막는다.
DEC_REF_RE = re.compile(r"(?<![\w-])DEC-(\d{4})(?!\d)")
# DEC는 표 행(`| `DEC-0001` | ...`)이나 짧은 결정 제목(`### DEC-0028 · ...`)으로 정의된다.
DEC_ROW_RE = re.compile(r"^(?:\|\s*`?|#{2,4}\s+)DEC-(\d{4})\b", re.MULTILINE)
ADR_FILE_RE = re.compile(r"^ADR-(\d{4})-.+\.md$")
TASK_ROW_RE = re.compile(r"^\|\s*([A-Z]+-\d+)\s*\|\s*(P\d)\s*\|\s*([^|]+?)\s*\|", re.MULTILINE)


def markdown_files(root: Path) -> list[Path]:
    files = [*root.glob("*.md"), *root.glob("docs/**/*.md"), *root.glob("*/README.md")]
    files += root.glob("*/*/README.md")
    result = []
    for path in sorted(set(files)):
        rel = path.relative_to(root).as_posix()
        if any(rel.startswith(prefix) for prefix in EXCLUDED_DIRS):
            continue
        if any(part in {"node_modules", ".venv"} for part in path.parts):
            continue
        result.append(path)
    return result


def strip_code(text: str) -> str:
    """펜스 코드 블록과 인라인 코드를 지워 그 안의 링크·ID를 검사하지 않는다."""
    lines = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            lines.append("")
            continue
        lines.append("" if in_fence else re.sub(r"`[^`]*`", "", line))
    return "\n".join(lines)


def github_slug(heading: str) -> str:
    text = re.sub(r"<[^>]+>", "", heading)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "").strip().lower()
    kept = []
    for char in text:
        if char in (" ", "-", "_"):
            kept.append(char)
        elif unicodedata.category(char)[0] in ("L", "N", "M"):
            kept.append(char)
    return "".join(kept).replace(" ", "-")


def anchors_of(path: Path, cache: dict[Path, set[str]]) -> set[str]:
    if path not in cache:
        anchors: set[str] = set()
        counts: dict[str, int] = {}
        text = path.read_text(encoding="utf-8")
        anchors.update(ANCHOR_ID_RE.findall(text))
        in_fence = False
        for line in text.splitlines():
            if FENCE_RE.match(line):
                in_fence = not in_fence
                continue
            match = None if in_fence else HEADING_RE.match(line)
            if match:
                slug = github_slug(match.group(2))
                seen = counts.get(slug, 0)
                anchors.add(slug if seen == 0 else f"{slug}-{seen}")
                counts[slug] = seen + 1
        cache[path] = anchors
    return cache[path]


def check_links(root: Path, files: list[Path]) -> list[str]:
    problems = []
    cache: dict[Path, set[str]] = {}
    for path in files:
        rel = path.relative_to(root).as_posix()
        text = strip_code(path.read_text(encoding="utf-8"))
        targets = LINK_RE.findall(text) + IMAGE_RE.findall(text)
        for target in targets:
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                continue
            file_part, _, anchor = target.partition("#")
            file_part = unquote(file_part)
            dest = path if not file_part else (path.parent / file_part).resolve()
            if not dest.exists():
                problems.append(f"{rel}: 링크 대상 없음 → {target}")
                continue
            if anchor and dest.suffix == ".md":
                if unquote(anchor) not in anchors_of(dest, cache):
                    problems.append(f"{rel}: anchor 없음 → {target}")
    return problems


def check_decisions(root: Path, files: list[Path]) -> list[str]:
    decisions = root / "docs" / "DECISIONS.md"
    if not decisions.exists():
        return ["docs/DECISIONS.md 없음"]
    decisions_text = decisions.read_text(encoding="utf-8")
    defined = set(DEC_ROW_RE.findall(decisions_text))
    problems = []
    for path in files:
        rel = path.relative_to(root).as_posix()
        for number in sorted(set(DEC_REF_RE.findall(path.read_text(encoding="utf-8")))):
            if number not in defined:
                problems.append(f"{rel}: DECISIONS.md에 없는 DEC-{number} 참조")
    # ADR 번호와 DEC 번호는 DEC-0028 이후 어긋나므로(DEC-0032 ↔ ADR-0028) 번호가 아니라
    # DECISIONS.md가 ADR 파일을 링크하는지로 대응을 확인한다.
    adr_dir = root / "docs" / "adr"
    for adr in sorted(adr_dir.glob("ADR-*.md")):
        if ADR_FILE_RE.match(adr.name) and f"adr/{adr.name}" not in decisions_text:
            problems.append(f"docs/adr/{adr.name}: DECISIONS.md가 이 ADR을 링크하지 않음")
    return problems


def check_tasks(root: Path) -> list[str]:
    tasks = root / "docs" / "TASKS.md"
    if not tasks.exists():
        return ["docs/TASKS.md 없음"]
    problems = []
    seen: set[str] = set()
    for task_id, _priority, status in TASK_ROW_RE.findall(tasks.read_text(encoding="utf-8")):
        if task_id in seen:
            problems.append(f"docs/TASKS.md: 작업 ID 중복 {task_id}")
        seen.add(task_id)
        if status not in TASK_STATUSES:
            problems.append(f"docs/TASKS.md: {task_id} 상태값 '{status}'은 허용되지 않음")
    return problems


def run(root: Path = REPO_ROOT) -> list[str]:
    files = markdown_files(root)
    return check_links(root, files) + check_decisions(root, files) + check_tasks(root)


def main() -> int:
    problems = run()
    for problem in problems:
        print(problem)
    if problems:
        print(f"\n문서 검사 실패: {len(problems)}건", file=sys.stderr)
        return 1
    print("문서 검사 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
