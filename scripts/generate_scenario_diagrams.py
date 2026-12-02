"""Generate the scenario flow diagrams in docs/design/architecture/scenario-*.svg.

Each image is the structure diagram (`generate_architecture_diagram.py`) with everything that does
not take part in one scenario faded out and that scenario's data flow drawn over it: one numbered
line per step, light red for the first step and darker for each later one, plus a step list below.
Coordinates are the structure diagram's layout constants (`R2`..`R5`, `QX`, `WX`, `IX` ...);
change them together with the structure diagram.

    python scripts/generate_scenario_diagrams.py [output_dir]
"""

import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

import diagram_kit as kit
from diagram_kit import MUTED, add, box, route, text

REPO = Path(__file__).resolve().parents[1]
BASE_SCRIPT = REPO / "scripts" / "generate_architecture_diagram.py"
DEFAULT_DIR = REPO / "docs" / "design" / "architecture"

# ---- layout constants shared with generate_architecture_diagram.py
W, H = 1300, 1110  # structure diagram canvas
R2, R3, R4, R5 = 460, 600, 740, 862
QX, WX, BUS = 700, 880, 620
IX, BW = 1160, 210
EBX = IX - 40
BX, TX = 1030, 1190
IACX = 1025
REPO_Y = (R3 + R4) / 2
WL_Y = R5 + 62
GAP23 = (R2 + R3) / 2

HL = "#E02424"
SW = 3
PANEL_Y = 1124
KO_FONT = "'Noto Sans KR', 'Malgun Gothic', 'Apple SD Gothic Neo', "
DB_TIP = 306  # arrow tip inside the DynamoDB box


def step_colors(n: int) -> list[str]:
    """Light red for step 1 → dark red for the last step, so the order reads without numbers."""
    start, end = (248, 113, 113), (127, 29, 29)
    return [
        "#"
        + "".join(
            f"{round(a + (b - a) * i / max(n - 1, 1)):02X}" for a, b in zip(start, end, strict=True)
        )
        for i in range(n)
    ]


def darker(color: str, keep: float = 0.78) -> str:
    return "#" + "".join(f"{round(int(color[i : i + 2], 16) * keep):02X}" for i in (1, 3, 5))


def number(x, y, n, color, anchor="middle"):
    """Step number beside its line in the line's colour, on a white outline for legibility."""
    common = f'x="{x}" y="{y}" text-anchor="{anchor}" font-size="17" font-weight="800"'
    add(
        f'<text {common} fill="#FFFFFF" stroke="#FFFFFF" stroke-width="5" '
        f'stroke-linejoin="round">{n}</text>'
    )
    add(f'<text {common} fill="{darker(color)}">{n}</text>')


class Flow:
    """Drawing handle passed to a scenario: lines and numbers in the step's colour."""

    def __init__(self, colors: list[str]) -> None:
        self.colors = colors
        self._numbers: list[tuple] = []

    def line(self, n, pts, **kw):
        kw.setdefault("sw", SW)
        route(pts, color=self.colors[n - 1], **kw)

    def num(self, n, x, y, anchor="middle"):
        self._numbers.append((x, y, n, self.colors[n - 1], anchor))

    def cover(self, x, y, w, h):
        add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#FFFFFF"/>')

    def gate(self, x, y):
        kit.gate(x, y, r=11)

    def finish(self):
        for args in self._numbers:  # after every line, so no later halo hides a number
            number(*args)


# ---- shared geometry -------------------------------------------------------------------------
def ask(f: Flow, n: int) -> None:
    """User -> React -> API Gateway -> Domain API (explicit request), one unbroken line."""
    f.line(n, [(108, 150), (245, 150), (245, 400), (400, 400)])
    f.num(n, 258, 345, anchor="start")


def domain_to_db(f: Flow, n: int, lane: int, entry: int, **kw) -> None:
    """Domain API -> DynamoDB through the gap left of the API group (one lane per line)."""
    f.line(n, [(416, 414), (lane, 414), (lane, entry), (DB_TIP, entry)], **kw)
    f.num(n, lane - 8, 490, anchor="end")


def to_worker(f: Flow, n: int, row: int) -> None:
    """Domain API -> WorkflowTask bus -> queue -> worker, one line through the queue icon."""
    f.line(n, [(458, 400), (BUS, 400), (BUS, row), (WX - 36, row)])
    f.num(n, 585, 420)


# ---- focus rings (un-faded nodes) ------------------------------------------------------------
REACT = (230, 135, 130, 120)
APIGW = (230, 420, 130, 110)
DOMAIN = (430, 425, 110, 120)
DYNAMO = (170, 610, 284, 104)
BEDROCK = (BX, 150, 130, 104)
PCT = (TX, 150, 160, 104)
WORKLOAD = (1160, WL_Y + 79, 216, 158)
REPO_NODE = (IX, REPO_Y, 210, 54)
ACTIONS = (IX, R4, 210, 54)
GITHUB_APP = (IX, R3, 210, 54)
AWS_TOOL = (IX, R2 + 10, 200, 112)
S3_ARTIFACT = (170, 728, 284, 72)
R1 = 320  # Policy Authoring lane


def queue_worker(row: int):
    return (QX, row, 60, 60), (WX, row, 70, 70)


# ---- scenarios -------------------------------------------------------------------------------
def flow_orchestrate(f: Flow) -> None:
    # 1 user -> React -> API Gateway -> /orchestrate -> Parent Router (one line)
    f.line(1, [(108, 150), (245, 150), (245, 400), (300, 400), (300, 166), (400, 166)])
    f.num(1, 258, 345, anchor="start")
    # 2 JWT authorizer verifies the token with Cognito
    f.line(2, [(204, 400), (106, 400)])
    f.num(2, 155, 420)
    # 3 Parent Router -> Bedrock -> Policy Context Tool, one straight line
    f.line(3, [(458, 130), (TX - 26, 130)])
    f.num(3, 880, 120)
    # 4 answer / proposal back to the screen (no Job is created)
    f.line(4, [(402, 134), (266, 134)])
    f.num(4, 392, 130)


def flow_assessment(f: Flow) -> None:
    ask(f, 1)
    domain_to_db(f, 2, 352, 570)
    to_worker(f, 3, R2)
    # 4 Policy Context Tool: the Profile's Rules only
    f.line(4, [(WX + 36, R2 - 20), (1020, R2 - 20), (1020, 262), (TX, 262), (TX, 244)])
    f.num(4, 1034, 330, anchor="start")
    # 5 IaC read (GET) from the repository
    f.line(
        5,
        [(WX + 36, R2 + 20), (IACX, R2 + 20), (IACX, REPO_Y), (IX - BW / 2, REPO_Y)],
        dash="2 5",
        sw=2.6,
    )
    f.num(5, 1038, 522, anchor="start")
    # 6 AWS Resource Tool -> customer workload (read-only), one line through the tool
    f.cover(WX + 32, R2 + 1, IX - 27 - WX - 32, 15)
    f.line(6, [(WX + 36, R2 - 6), (IX - 27, R2 - 6)], end=False)
    f.line(6, [(IX + 27, R2 - 6), (1268, R2 - 6), (1268, WL_Y - 2)])
    f.num(6, 1090, R2 - 14)
    # 7 Bedrock: only what code could not decide
    f.line(7, [(WX + 36, R2 - 34), (BX - 30, R2 - 34), (BX - 30, 244)])
    f.num(7, 960, R2 - 42)
    # 8 judgements, Findings, report -> DynamoDB
    f.line(8, [(WX, R2 + 30), (WX, 514), (363, 514), (363, 600), (DB_TIP, 600)], halo=True)
    f.num(8, 560, 506)


def flow_remediation(f: Flow) -> None:
    ask(f, 1)
    domain_to_db(f, 2, 352, 570)
    to_worker(f, 3, R3)
    # 4 current IaC (GET)
    f.line(
        4,
        [(WX + 36, R3 + 22), (IACX, R3 + 22), (IACX, REPO_Y), (IX - BW / 2, REPO_Y)],
        dash="2 5",
        sw=2.6,
    )
    f.num(4, 960, R3 + 40)
    # 5 Bedrock writes the Terraform patch
    f.line(5, [(WX + 36, R3 - 14), (BX - 30, R3 - 14), (BX - 30, 244)])
    f.num(5, 960, R3 - 22)
    # 6 GitHub App: branch · commit · PR (through the App card, down to the repository)
    f.line(6, [(WX + 36, R3 + 10), (IX, R3 + 10), (IX, REPO_Y - 27)])
    f.num(6, 1000, R3 + 6)
    # 7 DynamoDB: read the context, write the result and PR facts. The line leaves the worker
    # downward and runs under the Deployment lane so it crosses no other line.
    f.line(
        7,
        [
            (WX, R3 + 30),
            (WX, 666),
            (947, 666),
            (947, 808),
            (363, 808),
            (363, 600),
            (DB_TIP, 600),
        ],
        start=True,
    )
    f.num(7, 650, 800)


def flow_deploy_plan(f: Flow) -> None:
    ask(f, 1)
    domain_to_db(f, 2, 352, 570)
    to_worker(f, 3, R4)
    # 4 plan dispatch and polling until the run ends
    f.line(4, [(WX + 36, R4 + 10), (IX - BW / 2, R4 + 10)], start=True)
    f.num(4, 935, R4 + 32)
    # 5 the plan job reads the repository at the target commit
    f.line(5, [(IX, REPO_Y + 27), (IX, R4 - 27)])
    f.num(5, IX + 12, (REPO_Y + R4) / 2 + 6, anchor="start")
    # 6 plan facts (commit_sha · plan_hash) and the readiness verdict -> DynamoDB
    f.line(
        6, [(WX - 14, R4 + 36), (WX - 14, 808), (341, 808), (341, 630), (DB_TIP, 630)], halo=True
    )
    f.num(6, 780, 828)


def flow_deploy_apply(f: Flow) -> None:
    ask(f, 1)
    f.gate(330, 400)
    domain_to_db(f, 2, 352, 570)
    to_worker(f, 3, R4)
    # 4 re-verify: approved commit_sha / plan_hash against the stored plan facts
    f.line(
        4,
        [(WX - 14, R4 + 36), (WX - 14, 808), (341, 808), (341, 630), (DB_TIP, 630)],
        start=True,
        halo=True,
    )
    f.num(4, 780, 828)
    # 5 apply dispatch (second approval: GitHub Environment reviewers)
    f.line(5, [(WX + 36, R4 + 10), (IX - BW / 2, R4 + 10)])
    f.num(5, 935, R4 + 32)
    # 6 the approved apply: the only write to the customer workload
    f.line(6, [(IX + 60, R4 + 27), (IX + 60, WL_Y - 2)])
    f.num(6, IX + 46, 872, anchor="end")


def flow_verification(f: Flow) -> None:
    # 1 GitHub Actions -> EventBridge
    f.line(1, [(EBX, R4 + 26), (EBX, R5 - 28)])
    f.num(1, EBX + 24, (R4 + R5) // 2 + 24)
    # 2 EventBridge -> Apply Completion
    f.line(2, [(EBX - 28, R5), (WX + 40, R5)])
    f.num(2, 1000, R5 + 30)
    # 3 Apply Completion -> DynamoDB (reserve run_id)
    f.line(3, [(WX, R5 + 34), (WX, 897), (330, 897), (330, 655), (DB_TIP, 655)])
    f.num(3, 600, 888)
    # 4 Deployment queue -> worker
    f.line(4, [(WX - 40, R5), (QX - 10, R5), (QX - 10, R4 + 30)])
    f.line(4, [(QX + 28, R4), (WX - 36, R4)])
    f.num(4, QX - 22, R5 - 30)
    # 5 worker <-> GitHub Actions: re-read the run
    f.line(5, [(WX + 36, R4 + 10), (IX - BW / 2, R4 + 10)], start=True)
    f.num(5, 930, R4 + 32)
    # 6 Deployment worker -> DynamoDB: confirm the reservation as VERIFIED
    f.line(
        6, [(WX - 14, R4 + 36), (WX - 14, 808), (341, 808), (341, 630), (DB_TIP, 630)], halo=True
    )
    f.num(6, 780, 828)
    # 7 worker -> Assessment queue (re-assess)
    f.line(
        7,
        [
            (WX - 20, R4 - 36),
            (WX - 20, (R3 + R4) / 2),
            (805, (R3 + R4) / 2),
            (805, GAP23),
            (QX - 10, GAP23),
            (QX - 10, R2 + 30),
        ],
    )
    f.line(7, [(QX + 28, R2), (WX - 36, R2)])
    f.num(7, 748, GAP23 - 6)
    # 8 Assessment worker reads the real AWS (read-only) and Terraform
    f.cover(WX + 32, R2 + 1, IX - 27 - WX - 32, 15)
    f.line(8, [(WX + 36, R2 - 6), (IX - 27, R2 - 6)], end=False)
    f.line(8, [(IX + 27, R2 - 6), (1268, R2 - 6), (1268, WL_Y - 2)])
    f.line(
        8,
        [(WX + 36, R2 + 20), (IACX, R2 + 20), (IACX, REPO_Y), (IX - BW / 2, REPO_Y)],
        dash="2 5",
        sw=2.6,
    )
    f.num(8, 1090, R2 - 14)
    # 9 judgement: one line to Bedrock
    f.line(9, [(WX + 36, R2 - 26), (BX - 30, R2 - 26), (BX - 30, 244)])
    f.num(9, 960, R2 - 34)
    # 10 Assessment worker -> DynamoDB: the new Assessment
    f.line(10, [(WX, R2 + 30), (WX, 514), (363, 514), (363, 600), (DB_TIP, 600)], halo=True)
    f.num(10, 560, 506)
    # 11 user -> API Gateway -> Domain API -> DynamoDB: compare both Assessments in code
    f.line(
        11,
        [
            (108, 150),
            (245, 150),
            (245, 400),
            (416, 400),
            (416, 414),
            (352, 414),
            (352, 570),
            (DB_TIP, 570),
        ],
    )
    f.num(11, 344, 490, anchor="end")


def flow_policy_authoring(f: Flow) -> None:
    """Lane order (left → right: 8, 7, 3) and the worker's S3 read entering S3 from below keep
    the lines to DynamoDB and S3 down to one crossing (7 over 3, drawn with a halo)."""
    # 1 every admin request (upload · process · extract · approve) takes the same API path
    ask(f, 1)
    # 2 the browser PUTs the original straight to S3 with the one-time presigned URL
    f.line(2, [(197, 177), (32, 177), (32, 712), (36, 712)])
    f.num(2, 44, 300, anchor="start")
    # 3 Domain API re-reads the original (checksum · version), parses, stores the normalized doc
    f.line(3, [(402, 428), (363, 428), (363, 745), (DB_TIP, 745)], start=True)
    f.num(3, 375, 700, anchor="start")
    # 4 the extraction request is recorded, then sent to the Policy Authoring queue
    to_worker(f, 4, R1)
    # 5 the worker reads the normalized units (not the original): down the queue side, under the
    #   workflow group, up into S3 from below
    f.line(
        5,
        [
            (WX + 10, R1 + 28),
            (WX + 10, 396),
            (646, 396),
            (646, 880),
            (290, 880),
            (290, 764),
        ],
    )
    f.num(5, 520, 872)
    # 6 Bedrock proposes candidates inside the code-owned Control Catalog
    f.line(6, [(WX + 36, R1 - 8), (BX - 30, R1 - 8), (BX - 30, 244)])
    f.num(6, 1014, R1 - 2, anchor="start")
    # 7 candidates · unsupported · rejected and the run manifest -> DynamoDB
    f.line(
        7,
        [
            (WX - 10, R1 + 28),
            (WX - 10, 384),
            (634, 384),
            (634, 524),
            (352, 524),
            (352, 610),
            (DB_TIP, 610),
        ],
        halo=True,
    )
    f.num(7, 560, 516)
    # 8 a person approves: Rules · approval · Profile version -> DynamoDB
    f.line(8, [(402, 412), (341, 412), (341, 580), (DB_TIP, 580)])
    f.gate(341, 465)
    f.num(8, 331, 515, anchor="end")


@dataclass(frozen=True)
class Scenario:
    file: str
    title: str
    steps: tuple[tuple[str, str], ...]
    focus: tuple[tuple[int, int, int, int], ...]
    flow: Callable[[Flow], None]
    note: str = ""
    #: DynamoDB rows for the empty lower-left area: (step, kind, key, what). `kind` is one of
    #: DB_KINDS. Every key was checked against `docs/design/DATABASE.md` and the repositories.
    db: tuple[tuple[int, str, str, str], ...] = ()
    db_note: str = ""


SCENARIOS = (
    Scenario(
        "scenario-0-policy-authoring.svg",
        "시나리오 0 · 정책 등록 (Policy Authoring)",
        (
            (
                "관리자가 콘솔에서 요청 (업로드 · 처리 · 추출 · 승인 모두 이 경로)",
                "API Gateway JWT 검증 → Domain API · 정책 관리 권한 필요",
            ),
            (
                "브라우저가 서명 URL로 원본을 S3에 직접 업로드",
                "판본 ID · S3 key는 서버가 발급 · URL은 1회용 · 15분",
            ),
            (
                "Domain API가 원본을 다시 읽어 검증하고 형식별로 파싱",
                "checksum · S3 version 고정 → 정규화본(문단·표·행 단위)을 S3에 따로 저장",
            ),
            (
                "추출 요청을 DynamoDB에 먼저 기록하고 정책 추출 큐로 보냄",
                "큐 → Policy Authoring Worker Lambda",
            ),
            (
                "Worker가 S3에서 정규화본을 읽음",
                "원본 파일이 아니라 정규화 unit(텍스트 · 위치 · 해시)",
            ),
            (
                "Bedrock이 Catalog 안에서 Rule 후보를 제안",
                "청크마다 최대 3회 · 판정·점수는 만들지 않음",
            ),
            (
                "후보 · 미지원 · 거절 결과를 DynamoDB에 저장",
                "청크 하나라도 실패하면 문서 전체 실패 (부분 결과 없음)",
            ),
            (
                "사람이 후보를 검토 · 승인하고 Profile 판본을 게시",
                "승인 전 후보는 평가에 쓰이지 않음 · 평가는 게시된 판본을 고정",
            ),
        ),
        (REACT, APIGW, DOMAIN, *queue_worker(R1), BEDROCK, DYNAMO, S3_ARTIFACT),
        flow_policy_authoring,
        "Catalog(평가 가능한 통제 목록)는 코드에 있어 DB를 읽지 않아요. 다음: 시나리오 2 평가는 게시된 Profile로 시작해요.",
    ),
    Scenario(
        "scenario-1-orchestrate.svg",
        "시나리오 1 · 자연어 질문 (/orchestrate)",
        (
            (
                "사용자가 자연어로 질문 (JWT를 달고 /orchestrate 호출)",
                "API Gateway를 거쳐 Parent Router로 전달",
            ),
            ("API Gateway의 JWT authorizer가 Cognito로 토큰 검증", "통과해야 API Lambda에 도달"),
            (
                "Parent Router가 Bedrock으로 의도를 해석하고 정책 근거를 조회",
                "정책 질문이면 Policy Context Tool이 Profile의 Rule만 제공 · 동기 최대 30초",
            ),
            ("답변 또는 Workflow 제안만 화면에 돌려줌", "Job을 만들지 않음"),
        ),
        (
            (75, 170, 110, 120),
            REACT,
            APIGW,
            (75, 420, 100, 110),
            (430, 165, 130, 120),
            BEDROCK,
            PCT,
        ),
        flow_orchestrate,
        "사용자가 제안을 확인하면 그때 명시적 요청이 나가고 시나리오 2~4가 시작돼요.",
    ),
    Scenario(
        "scenario-2-assessment.svg",
        "시나리오 2 · 평가 (Initial Assessment)",
        (
            (
                "사용자가 평가 요청 (Profile · Repository · Account)",
                "API Gateway를 거쳐 Domain API로",
            ),
            ("Domain API가 범위를 확인하고 Job + Outbox를 저장", "DynamoDB"),
            ("WorkflowTask를 Assessment 큐로 보내 Worker가 받음", "큐 → Assessment Worker Lambda"),
            (
                "Policy Context Tool이 Profile 버전을 고정하고 Rule만 전달",
                "Catalog에서 그 Profile의 Rule + SourceReference",
            ),
            ("Terraform 코드를 읽음", "GitHub GET · 읽기 전용"),
            ("AWS Resource Tool로 실제 AWS를 읽음", "읽기 전용 AssumeRole"),
            ("코드로 판정 못 한 해석만 Bedrock에 맡김", "사실은 코드가 판정"),
            (
                "판정 · Finding · report를 DynamoDB에 저장",
                "남은 시간이 3분이면 checkpoint 저장 후 다시 큐에 넣음",
            ),
        ),
        (
            REACT,
            APIGW,
            DOMAIN,
            *queue_worker(R2),
            PCT,
            BEDROCK,
            AWS_TOOL,
            REPO_NODE,
            WORKLOAD,
            DYNAMO,
        ),
        flow_assessment,
        "IaC · AWS snapshot의 S3 저장은 아직 planned예요.",
    ),
    Scenario(
        "scenario-3-remediation.svg",
        "시나리오 3 · 조치 PR (Remediation)",
        (
            ("사용자가 Finding 조치를 요청", "API Gateway를 거쳐 Domain API로"),
            ("Domain API가 대상·예외를 확인하고 context · Job + Outbox를 저장", "DynamoDB"),
            (
                "WorkflowTask를 Remediation 큐로 보내 Worker가 받음",
                "큐 → Remediation Worker Lambda",
            ),
            ("현재 Terraform 코드를 읽음", "GitHub GET · 읽기 전용"),
            ("Bedrock이 Terraform patch를 생성", "Remediation Model Profile"),
            ("GitHub App으로 branch · commit · PR 생성", "AWS는 직접 바꾸지 않고 PR까지만"),
            ("DynamoDB에서 context를 읽고 결과 · PR 사실을 기록", "patch의 S3 저장은 planned"),
        ),
        (REACT, APIGW, DOMAIN, *queue_worker(R3), BEDROCK, GITHUB_APP, REPO_NODE, DYNAMO),
        flow_remediation,
    ),
    Scenario(
        "scenario-4a-deployment-plan.svg",
        "시나리오 4-1 · 배포 plan (승인 전)",
        (
            ("사용자가 배포 요청 (머지된 commit 기준)", "API Gateway를 거쳐 Domain API로"),
            ("Domain API가 Deployment · Job + Outbox를 저장", "DynamoDB"),
            (
                "RUN_DEPLOYMENT 작업이 Deployment 큐로 가서 Worker가 받음",
                "Deployment Worker는 모델을 호출하지 않음",
            ),
            (
                "Worker가 GitHub Actions에 plan을 dispatch하고 끝날 때까지 조회",
                "OIDC · plan 전용 Role",
            ),
            ("plan job이 대상 commit의 Terraform 코드를 읽음", "Terraform Repo"),
            (
                "plan 사실(commit_sha · plan_hash)과 readiness 판정을 DynamoDB에 저장",
                "코드가 판정 · 승인 대기(WAITING_APPROVAL)",
            ),
        ),
        (REACT, APIGW, DOMAIN, *queue_worker(R4), ACTIONS, REPO_NODE, DYNAMO),
        flow_deploy_plan,
        "plan 결과의 S3 저장은 planned예요. 파괴적 변경이 있으면 승인 화면 전에 MANUAL_REVIEW로 막혀요. 다음: 4-2 승인과 apply",
    ),
    Scenario(
        "scenario-4b-deployment-apply.svg",
        "시나리오 4-2 · 사람 승인 → apply",
        (
            ("사람이 plan을 보고 승인 (Govlens 승인)", "API Gateway를 거쳐 Domain API로"),
            ("Domain API가 승인 기록과 Outbox를 저장", "DynamoDB"),
            (
                "PLAN_COMPLETED 작업이 Deployment 큐로 가서 Worker가 받음",
                "승인은 apply를 직접 실행하지 않음",
            ),
            (
                "Worker가 승인된 commit_sha · plan_hash를 저장된 plan 사실과 다시 대조",
                "다르면 apply하지 않음",
            ),
            (
                "대조가 맞으면 GitHub Actions에 apply를 dispatch",
                "GitHub Environment reviewers의 2차 승인",
            ),
            ("승인된 apply가 고객 workload를 변경", "플랫폼에서 고객 리소스를 바꾸는 유일한 경로"),
        ),
        (
            REACT,
            APIGW,
            DOMAIN,
            *queue_worker(R4),
            ACTIONS,
            WORKLOAD,
            DYNAMO,
            (1030, 750, 30, 30),
            (1220, 798, 30, 30),
        ),
        flow_deploy_apply,
        "다음: 시나리오 5 (apply 이후 검증)",
    ),
    Scenario(
        "scenario-5-verification.svg",
        "시나리오 5 · apply 이후 검증 (Post-Deploy Verification)",
        (
            (
                "apply가 끝나면 GitHub Actions가 완료 신호를 보냄",
                "deployment_id · commit · plan_hash · run_id",
            ),
            ("EventBridge가 Apply Completion Lambda를 호출", "신호일 뿐 정본이 아님 (ADR-0019 §7)"),
            ("DynamoDB에 run_id만 예약 기록", "status = PENDING_VERIFICATION"),
            ("Deployment 큐에 APPLY_COMPLETED 작업 전송", "큐에는 job_id·revision·command만 담김"),
            (
                "Worker가 run_id로 GitHub 실행 기록을 다시 읽고 대조",
                "workflow·commit·결과·plan 해시 · 불일치면 MANUAL_REVIEW",
            ),
            ("일치하면 같은 item을 VERIFIED로 확정", "검증된 WorkflowRunFacts를 DynamoDB에 기록"),
            (
                "Assessment 큐로 Post-Deploy 재평가 작업 전송",
                "원 Assessment와 같은 Rule 목록·Model Profile",
            ),
            (
                "Assessment Worker가 실제 AWS(읽기 전용)와 Terraform을 읽음",
                "AWS는 읽기 전용 AssumeRole · IAC / AWS_ACTUAL / DRIFT",
            ),
            (
                "판정: 사실은 코드가, 해석만 Bedrock이",
                "Policy Context Tool이 Profile의 Rule만 골라 전달",
            ),
            (
                "Assessment Worker가 새 Assessment를 DynamoDB에 저장",
                "phase · source_assessment_id · deployment_id · 원 결과는 덮어쓰지 않음",
            ),
            (
                "사용자가 결과를 열면 Domain API가 코드로 전후 비교",
                "원본·검증 두 Assessment를 읽어 비교 · 모델 호출 없음 · 비교 결과는 저장 안 함",
            ),
        ),
        (
            (IX, R4, 210, 54),
            (EBX - 15, R5 + 8, 110, 84),
            (WX, R5 - 4, 130, 84),
            *queue_worker(R4),
            *queue_worker(R2),
            AWS_TOOL,
            REPO_NODE,
            BEDROCK,
            WORKLOAD,
            DYNAMO,
            REACT,
            APIGW,
            DOMAIN,
        ),
        flow_verification,
    ),
)


# ---- DynamoDB data per scenario ---------------------------------------------------------------
# (step, kind, key, what). Keys are the SK of `docs/design/DATABASE.md`; {…} is an id.
DB_DATA: dict[str, tuple[tuple[tuple[int, str, str, str], ...], str]] = {
    "scenario-0-policy-authoring.svg": (
        (
            (
                1,
                "생성",
                "POLICY_INGESTION#{sid}#VERSION#{ver}",
                "업로드 세션 · UPLOAD_PENDING · 같은 판본은 다시 못 만듦",
            ),
            (
                3,
                "변경",
                "POLICY_INGESTION#{sid}#VERSION#{ver}",
                "S3 version · checksum 고정 · READY 또는 REVIEW_REQUIRED",
            ),
            (
                4,
                "생성",
                "POLICY_SOURCE#{sid}#VERSION#{ver}#REQUEST",
                "authoring_run_id 고정 (재시도가 같은 실행이 됨)",
            ),
            (
                7,
                "생성",
                "POLICY_SOURCE#…#CANDIDATE# · #UNSUPPORTED#",
                "결과마다 한 item · key는 요구사항 digest (#REJECTED# 포함)",
            ),
            (7, "생성", "POLICY_SOURCE#…#AUTHORING", "실행 manifest · 검토와 승인은 READY만 읽음"),
            (
                8,
                "생성",
                "RULE#{rule}#VERSION#{v} · …#APPROVAL · AUDIT#",
                "승인한 Rule · 승인 기록 (검증된 판본에만 조건부)",
            ),
            (
                8,
                "생성",
                "POLICY_PROFILE#{p}#VERSION#{v}",
                "불변 판본 + 현재 판본 포인터 POLICY_PROFILE#{p} 변경",
            ),
        ),
        "",
    ),
    "scenario-1-orchestrate.svg": (
        (
            (
                3,
                "읽기",
                "RULE#… · POLICY_PROFILE#…",
                "Policy Context Tool이 승인된 Rule·Profile만 읽음",
            ),
        ),
        "저장하는 데이터 없음: Job·Outbox를 만들지 않고 제안만 돌려줘요.",
    ),
    "scenario-2-assessment.svg": (
        (
            (
                2,
                "생성",
                "ASSESSMENT#{id} · JOB#{id} · OUTBOX#JOB#{id}",
                "한 트랜잭션 · phase=INITIAL · Profile 판본 고정 · 전송 대기",
            ),
            (
                3,
                "변경",
                "OUTBOX#JOB#{id}",
                "큐로 보낸 뒤 DISPATCHED로 표시 (실패하면 Sweeper가 재전송)",
            ),
            (
                4,
                "읽기",
                "RULE#… · POLICY_PROFILE#…#VERSION#…",
                "고정된 판본에서 그 Profile의 Rule만",
            ),
            (8, "생성", "ASSESSMENT#{id}#PLAN", "평가할 Resource × Rule × 관점 목록 (불변)"),
            (8, "생성", "ASSESSMENT#{id}#RESULT#…", "IAC · AWS_ACTUAL · DRIFT 판정과 근거 (불변)"),
            (8, "생성", "ASSESSMENT#{id}#FINDING#…", "위반 항목 · 조치 요청의 입력"),
        ),
        "",
    ),
    "scenario-3-remediation.svg": (
        (
            (
                2,
                "생성",
                "REMEDIATION#{id} · JOB# · OUTBOX# · AUDIT#",
                "한 트랜잭션 · 조치 결정·context · 전송 대기",
            ),
            (3, "변경", "OUTBOX#JOB#{id}", "큐로 보낸 뒤 DISPATCHED로 표시"),
            (7, "읽기", "REMEDIATION#{id}", "Worker가 저장된 context(원 Finding)를 읽음"),
            (7, "변경", "REMEDIATION#{id} · result", "patch 결과를 한 번만 기록 (조건부 update)"),
            (
                7,
                "변경",
                "REMEDIATION#{id} · pull_request",
                "PR 번호 · URL · branch · head commit (한 번만)",
            ),
            (7, "생성", "REMEDIATION_PATCH#{sha256}", "patch 본문 (내용 해시가 key라 불변)"),
        ),
        "patch의 S3 저장은 planned예요.",
    ),
    "scenario-4a-deployment-plan.svg": (
        (
            (
                2,
                "생성",
                "DEPLOYMENT#{id} · JOB# · OUTBOX# · AUDIT#",
                "한 트랜잭션 · 이때는 plan 사실이 아직 없음",
            ),
            (3, "변경", "OUTBOX#JOB#{id}", "큐로 보낸 뒤 DISPATCHED로 표시"),
            (
                3,
                "읽기",
                "JOB#{id} · DEPLOYMENT#{id}",
                "revision과 대상 commit 확인 (오래된 task는 무시)",
            ),
            (
                6,
                "변경",
                "DEPLOYMENT#{id}",
                "commit_sha · plan_hash · plan 요약 · state lineage/serial · plan_run",
            ),
        ),
        "plan 사실은 한 번만 채워지고 다른 plan으로 덮어쓰지 못해요 (조건부 update).",
    ),
    "scenario-4b-deployment-apply.svg": (
        (
            (
                2,
                "생성",
                "DEPLOYMENT#{id}#APPROVAL#approval-{id}",
                "승인자 · commit_sha · plan_hash (결정적 key)",
            ),
            (2, "생성", "OUTBOX#JOB#{id} · AUDIT#…", "PLAN_COMPLETED 전송 대기 · 승인 감사 기록"),
            (2, "변경", "JOB#{id}", "revision 증가 (승인으로 재개)"),
            (3, "변경", "OUTBOX#JOB#{id}", "큐로 보낸 뒤 DISPATCHED로 표시"),
            (
                4,
                "읽기",
                "DEPLOYMENT#{id} · …#APPROVAL#…",
                "승인된 commit_sha·plan_hash와 저장된 plan 사실을 대조",
            ),
            (
                5,
                "생성",
                "DEPLOYMENT#{id}#DISPATCH",
                "apply dispatch 확인 (중복 dispatch가 두 번째 기록을 못 만듦)",
            ),
        ),
        "",
    ),
    "scenario-5-verification.svg": (
        (
            (
                3,
                "생성",
                "DEPLOYMENT#{id}#EVENT#{run_id}",
                "PENDING_VERIFICATION · run_id만 기록 · JOB revision 증가",
            ),
            (
                5,
                "읽기",
                "DEPLOYMENT#{id}#EVENT#{run_id}",
                "Worker가 run_id를 읽어 GitHub 실행 기록을 재조회",
            ),
            (
                6,
                "변경",
                "DEPLOYMENT#{id}#EVENT#{run_id}",
                "VERIFIED로 확정 · 검증한 실행 사실(WorkflowRunFacts)",
            ),
            (
                7,
                "생성",
                "ASSESSMENT#{검증id}",
                "POST_DEPLOY_VERIFICATION · source_assessment_id · deployment_id",
            ),
            (
                7,
                "변경",
                "JOB#{id} · DEPLOYMENT#{id}",
                "revision 증가 · verification_assessment_id 기록 (위와 한 트랜잭션)",
            ),
            (
                10,
                "생성",
                "ASSESSMENT#{검증id}#PLAN · #RESULT# · #FINDING#",
                "새 평가 결과 · 원 Assessment는 덮어쓰지 않음",
            ),
            (
                11,
                "읽기",
                "ASSESSMENT#{원본id} · ASSESSMENT#{검증id}",
                "전후 비교는 읽을 때 계산 · 비교 결과는 저장 안 함",
            ),
        ),
        "",
    ),
}
SCENARIOS = tuple(
    replace(sc, db=DB_DATA[sc.file][0], db_note=DB_DATA[sc.file][1]) for sc in SCENARIOS
)


# ---- rendering -------------------------------------------------------------------------------
def base_svg() -> str:
    with TemporaryDirectory() as directory:
        target = Path(directory) / "architecture.svg"
        subprocess.run(
            [sys.executable, str(BASE_SCRIPT), str(target)], check=True, capture_output=True
        )
        return target.read_text(encoding="utf-8")


def veil(focus) -> None:
    holes = "".join(
        f'<rect x="{cx - w / 2}" y="{cy - h / 2}" width="{w}" height="{h}" rx="12" fill="#000"/>'
        for cx, cy, w, h in focus
    )
    add(
        f'<mask id="veil"><rect width="{W}" height="{H}" fill="#FFF"/>{holes}</mask>'
        f'<rect width="{W}" height="{H}" fill="#FFFFFF" fill-opacity="0.62" mask="url(#veil)"/>'
    )
    for cx, cy, w, h in focus:
        box(cx - w / 2, cy - h / 2, w, h, HL, r=12, sw=1.6, dash="4 3")


def panel(sc: Scenario, colors: list[str], out_h: int) -> None:
    add(f'<rect x="0" y="915" width="1040" height="{H - 915}" fill="#FFFFFF"/>')
    add(
        f'<rect x="0" y="{PANEL_Y - 18}" width="{W}" height="{out_h - PANEL_Y + 18}" fill="#FFFFFF"/>'
    )
    box(20, PANEL_Y, W - 40, out_h - PANEL_Y - 16, HL, fill="#FEF2F2", r=14, sw=2)
    text(40, PANEL_Y + 28, sc.title, size=18, weight=800, fill=HL, anchor="start")
    text(
        W - 40,
        PANEL_Y + 28,
        f"선 색: 연한 빨강(1) → 진한 빨강({len(sc.steps)}) 순서 · 흐린 부분 = 관계 없음",
        size=12.5,
        weight=600,
        fill=MUTED,
        anchor="end",
    )
    rows = rows_for(sc)
    for i, (title, note) in enumerate(sc.steps):
        col, row = divmod(i, rows)
        x, y = 44 + col * 620, PANEL_Y + 66 + row * 36
        number(x + 8, y + 3, i + 1, colors[i])
        text(x + 30, y, title, size=13, weight=700, anchor="start")
        text(x + 30, y + 14, note, size=11.5, fill=MUTED, anchor="start")
    if sc.note:
        text(44, out_h - 36, sc.note, size=12, fill=MUTED, anchor="start")


# ---- DynamoDB panel (lower-left, under the STATE box) ----------------------------------------
DB_X, DB_Y, DB_W, DB_H = 20, 925, 1010, 180
DB_KINDS = {"생성": "#15803D", "변경": "#B45309", "읽기": "#475569"}
DB_KEY_X, DB_NOTE_X = 110, 500
DB_ROW0, DB_ROW_H = 52, 19


def est_width(value: str, size: float, bold: bool = False) -> float:
    """Rough rendered width: full-width Hangul ≈ 1 em, Latin ≈ 0.6 em (0.66 bold)."""
    latin = 0.66 if bold else 0.6
    return sum(size * (1.0 if ord(ch) >= 0x1100 else latin) for ch in value)


def db_panel(sc: Scenario, colors: list[str]) -> None:
    if not sc.db:
        return
    box(DB_X, DB_Y, DB_W, DB_H, "#93C5FD", fill="#F8FAFF", r=14, sw=1.6)
    text(
        DB_X + 20,
        DB_Y + 26,
        "DynamoDB에 저장 · 변경되는 데이터",
        size=15,
        weight=800,
        fill="#1D4ED8",
        anchor="start",
    )
    text(
        DB_X + DB_W - 20,
        DB_Y + 26,
        "번호 = 위 단계 · 생성 / 변경 / 읽기 · PK = CUSTOMER#{고객}",
        size=11.5,
        weight=600,
        fill=MUTED,
        anchor="end",
    )
    if len(sc.db) > 7:
        raise SystemExit(f"{sc.file}: at most 7 DynamoDB rows fit the panel")
    for i, (step, kind, key, what) in enumerate(sc.db):
        if kind not in DB_KINDS:
            raise SystemExit(f"{sc.file}: unknown DynamoDB kind {kind!r}")
        if DB_KEY_X + est_width(key, 11.5, bold=True) > DB_NOTE_X - 12:
            raise SystemExit(f"{sc.file}: DynamoDB key too wide: {key}")
        if DB_NOTE_X + est_width(what, 11.5) > DB_X + DB_W - 14:
            raise SystemExit(f"{sc.file}: DynamoDB note too wide: {what}")
        y = DB_Y + DB_ROW0 + i * DB_ROW_H
        add(
            f'<text x="{DB_X + 24}" y="{y}" text-anchor="middle" font-size="13" '
            f'font-weight="800" fill="{darker(colors[step - 1])}">{step}</text>'
        )
        box(DB_X + 42, y - 12, 38, 16, DB_KINDS[kind], fill=DB_KINDS[kind], r=4, sw=0)
        text(DB_X + 61, y, kind, size=11, weight=700, fill="#FFFFFF")
        text(DB_KEY_X, y, key, size=11.5, weight=700, fill="#1E293B", anchor="start")
        text(DB_NOTE_X, y, what, size=11.5, fill=MUTED, anchor="start")
    if sc.db_note:
        text(
            DB_X + 20,
            DB_Y + DB_H - 12,
            sc.db_note,
            size=11.5,
            weight=600,
            fill="#1D4ED8",
            anchor="start",
        )


def rows_for(sc: Scenario) -> int:
    return (len(sc.steps) + 1) // 2


def out_height(sc: Scenario) -> int:
    return PANEL_Y + 66 + rows_for(sc) * 36 + (50 if sc.note else 30)


def render(sc: Scenario) -> str:
    kit.reset()
    colors = step_colors(len(sc.steps))
    veil(sc.focus)
    flow = Flow(colors)
    sc.flow(flow)
    flow.finish()
    out_h = out_height(sc)
    panel(sc, colors, out_h)
    db_panel(sc, colors)
    overlay = re.sub(r"url\(#m(\d+)\)", r"url(#v\1)", "".join(kit.out))
    markers = "".join(
        f'<marker id="v{n}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" '
        f'markerHeight="5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" '
        f'fill="{color}"/></marker>'
        for color, n in ((c, int(m[1:])) for c, m in kit.MARK.items())
    )
    svg = BASE.rstrip()
    if not svg.endswith("</svg>"):
        raise SystemExit("unexpected base architecture svg")
    svg = svg.replace(
        f'height="{H}" viewBox="0 0 {W} {H}"', f'height="{out_h}" viewBox="0 0 {W} {out_h}"', 1
    )
    svg = svg.replace('font-family="', f'font-family="{KO_FONT}', 1)
    return svg[: -len("</svg>")] + f"<defs>{markers}</defs>\n{overlay}\n</svg>\n"


BASE = base_svg()


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
    target.mkdir(parents=True, exist_ok=True)
    for sc in SCENARIOS:
        (target / sc.file).write_text(render(sc), encoding="utf-8")


main()
