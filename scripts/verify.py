"""변경된 파일에 해당하는 검증만 로컬에서 실행한다.

검사 그룹과 경로 조건은 `.github/workflows/`의 ``paths`` 필터와 같게 유지한다. 워크플로의 경로를
바꾸면 아래 ``GROUPS``도 같은 변경에서 고친다(``tests/unit/test_verify_script.py``가 대조한다).

사용법:
    .venv/bin/python scripts/verify.py            # origin/main 대비 변경 + 작업 트리 변경
    .venv/bin/python scripts/verify.py --all      # 모든 그룹
    .venv/bin/python scripts/verify.py --list     # 실행하지 않고 고른 그룹과 명령만 출력
    .venv/bin/python scripts/verify.py --base main
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


@dataclass(frozen=True)
class Group:
    name: str
    workflow: str | None
    paths: tuple[str, ...]
    commands: tuple[tuple[str, ...], ...]
    requires: tuple[str, ...] = field(default=())


def _unittest(directory: str, pattern: str = "test_*.py") -> tuple[str, ...]:
    return (PY, "-m", "unittest", "discover", "-s", directory, "-p", pattern)


GROUPS: tuple[Group, ...] = (
    Group(
        name="python",
        workflow="python-checks.yml",
        paths=(
            "**/*.py",
            "packages/contracts/**",
            "tests/contract/**",
            "fixtures/**",
            "README.md",
            "docs/**",
            "pyproject.toml",
            "requirements-dev.txt",
            "apps/backend/requirements.txt",
            ".github/workflows/python-checks.yml",
        ),
        commands=(
            (PY, "-m", "ruff", "check", "."),
            (PY, "-m", "ruff", "format", "--check", "."),
            (PY, "scripts/check_docs.py"),
            _unittest("tests/unit"),
            _unittest("tests/contract"),
            _unittest("tests/integration"),
            _unittest("tests/security"),
        ),
    ),
    Group(
        name="docs",
        workflow=None,
        # python 그룹이 고르지 않는 루트·하위 README와 에이전트 안내 문서 변경도 링크를 검사한다.
        paths=("*.md", "**/*.md"),
        commands=((PY, "scripts/check_docs.py"),),
    ),
    Group(
        name="frontend",
        workflow="frontend-checks.yml",
        paths=(
            "apps/frontend/**",
            ".github/workflows/frontend-checks.yml",
            ".github/workflows/deploy-frontend.yml",
        ),
        commands=(
            ("npm", "--prefix", "apps/frontend", "ci"),
            ("npm", "--prefix", "apps/frontend", "run", "build"),
            ("npm", "--prefix", "apps/frontend", "test"),
        ),
        requires=("npm",),
    ),
    Group(
        name="cloudformation",
        workflow="cloudformation-checks.yml",
        paths=(
            "infrastructure/cloudformation/**",
            "infrastructure/parameters/**",
            "tests/security/test_cloudformation_security.py",
            ".github/workflows/deploy-platform-foundation.yml",
            ".github/workflows/deploy-frontend.yml",
            ".github/workflows/lambda-package.yml",
            "scripts/package-lambda.sh",
            "requirements-dev.txt",
            "requirements-dev.lock.txt",
            ".github/workflows/cloudformation-checks.yml",
        ),
        commands=(
            (
                "cfn-lint",
                "--non-zero-exit-code",
                "error",
                "infrastructure/cloudformation/platform-foundation.yaml",
                "infrastructure/cloudformation/platform-bootstrap.yaml",
                "infrastructure/cloudformation/workload-onboarding.yaml",
            ),
            _unittest("tests/security", "test_cloudformation_security.py"),
        ),
        requires=("cfn-lint",),
    ),
    Group(
        name="terraform",
        workflow=None,
        # CI 워크플로가 없는 고객 저장소 템플릿. fmt만 확인한다(validate는 provider init이 필요하다).
        paths=("templates/**/*.tf", "fixtures/terraform/**/*.tf"),
        commands=(("terraform", "fmt", "-check", "-recursive", "templates"),),
        requires=("terraform",),
    ),
)


@cache
def _glob_regex(pattern: str) -> re.Pattern[str]:
    """GitHub Actions ``paths`` 필터의 ``*``·``**`` 의미로 패턴을 정규식으로 바꾼다."""
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(path: str, pattern: str) -> bool:
    return _glob_regex(pattern).match(path) is not None


def select_groups(changed: list[str]) -> list[Group]:
    return [g for g in GROUPS if any(matches(p, pat) for p in changed for pat in g.paths)]


def _git_lines(*args: str) -> list[str]:
    result = subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} 실패: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line]


def changed_files(base: str) -> list[str]:
    files = set(_git_lines("diff", "--name-only", f"{base}...HEAD"))
    files.update(_git_lines("diff", "--name-only", "HEAD"))
    files.update(_git_lines("ls-files", "--others", "--exclude-standard"))
    return sorted(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--all", action="store_true", help="모든 검사 그룹 실행")
    parser.add_argument("--list", action="store_true", help="실행하지 않고 고른 명령만 출력")
    parser.add_argument("--base", default="origin/main", help="비교 기준 ref (기본 origin/main)")
    args = parser.parse_args(argv)

    if args.all:
        groups = list(GROUPS)
    else:
        changed = changed_files(args.base)
        if not changed:
            print(f"{args.base} 대비 변경된 파일이 없다.")
            return 0
        groups = select_groups(changed)
        print(
            f"변경 파일 {len(changed)}개 → 검사 그룹: {', '.join(g.name for g in groups) or '없음'}"
        )

    # python 그룹이 이미 문서 검사를 포함하면 docs 그룹은 중복이다.
    if any(g.name == "python" for g in groups):
        groups = [g for g in groups if g.name != "docs"]

    failed: list[str] = []
    skipped: list[str] = []
    for group in groups:
        missing = [tool for tool in group.requires if shutil.which(tool) is None]
        print(f"\n== {group.name}" + (f" ({group.workflow})" if group.workflow else ""))
        if missing:
            print(f"   건너뜀: {', '.join(missing)} 없음")
            skipped.append(group.name)
            continue
        for command in group.commands:
            display = " ".join("python" if part == PY else part for part in command)
            print(f"$ {display}")
            if args.list:
                continue
            if subprocess.run(command, cwd=REPO_ROOT, check=False).returncode != 0:
                failed.append(f"{group.name}: {display}")
                break

    print()
    if skipped:
        print(f"도구가 없어 건너뛴 그룹: {', '.join(skipped)} (CI에서는 실행된다)")
    if failed:
        print("실패:\n  " + "\n  ".join(failed))
        return 1
    if not args.list:
        print("검증 통과" if groups else "실행할 검사가 없다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
