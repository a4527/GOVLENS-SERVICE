"""Generate the policy authoring and evaluation diagram in DESIGN.md."""

import sys
from pathlib import Path

from diagram_kit import (
    ASYNC,
    C_MODEL,
    C_POLICY,
    READ,
    add,
    box,
    gate,
    icon,
    lines,
    reset,
    route,
    save,
    step,
    text,
)

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "docs/design/architecture/policy-rule-flow.svg"
AUTHORING = C_POLICY
APPROVAL = "#7350A5"
ASSESSMENT = "#1D4ED8"
CARD_WIDTH = 310
LEFT, CENTER, RIGHT = 46, 405, 764


def stage(y, height, number, title, color, fill):
    box(24, y, 1072, height, color, fill=fill, r=16, sw=1.7)
    step(48, y + 27, number)
    text(69, y + 34, title, size=20, weight=800, fill=color, anchor="start")


def component(x, y, height, kind, title, rows):
    box(x, y, CARD_WIDTH, height, "#CBD5E1", fill="#FFFFFF", r=9, sw=1.2)
    if kind == "react":
        add(f'<g transform="translate({x + 26},{y + 25}) scale(0.38)">')
        icon(kind, 0, 0)
        add("</g>")
    else:
        icon(kind, x + 26, y + 25, 26)
    text(x + 47, y + 31, title, size=17, weight=700, anchor="start")
    lines(x + 14, y + 57, rows, size=15, gap=21, anchor="start")


def detail(x, y, width, title, rows, color):
    height = 48 + 22 * len(rows)
    box(x, y, width, height, "#CBD5E1", fill="#FFFFFF", r=9, sw=1.2)
    text(x + 14, y + 25, title, size=16, weight=800, fill=color, anchor="start")
    lines(x + 14, y + 48, rows, size=15, gap=22, anchor="start")


def handoff(y1, y2, label, color):
    route([(560, y1), (560, y2)], color=color, sw=2)
    text(574, (y1 + y2) / 2 + 5, label, size=14, weight=700, fill=color, anchor="start")


def document_stage():
    stage(90, 271, 1, "문서 검증과 파싱", AUTHORING, "#F0F9FC")
    component(
        LEFT,
        138,
        112,
        "react",
        "관리자 콘솔",
        ("업로드 세션과 처리 요청", "서명 URL로 원본을 S3에 직접 업로드"),
    )
    component(
        CENTER,
        138,
        112,
        "lambda",
        "Domain API · 형식별 파서",
        ("형식·크기·체크섬 검증, 원본 판본 고정", "제목·문단·블록·표/시트 행을 단위로 분리"),
    )
    component(
        RIGHT,
        138,
        112,
        "s3",
        "S3 · 고객별 Artifact",
        ("원본과 정규화본을 별도 저장", "정규화 단위 = 텍스트 + 위치 + 해시"),
    )
    route([(356, 194), (405, 194)], color=AUTHORING)
    route([(715, 194), (764, 194)], color=AUTHORING, start=True)
    detail(
        LEFT,
        264,
        1028,
        "가상 XLSX 행 → 정규화 단위",
        (
            "Security 시트 27행  “모든 S3 버킷에서 공개 접근 차단을 활성화해야 한다.”",
            "locator = sheet/security/row/27   ·   행의 정규화 텍스트로 content_sha256 계산",
        ),
        AUTHORING,
    )


def authoring_stage():
    stage(409, 428, 2, "요구사항 추출과 Control 매핑", AUTHORING, "#F0F9FC")
    component(
        LEFT,
        457,
        114,
        "sqs",
        "정책 추출 SQS",
        ("Domain API가 추출 요청을 기록", "고객·문서·판본을 담은 작업 전달"),
    )
    component(
        CENTER,
        457,
        195,
        "lambda",
        "Policy Authoring Worker",
        (
            "S3 정규화본을 읽어 청크로 나눔",
            "텍스트·locator·Catalog를 Bedrock에 전달",
            "누락·중복된 locator가 있는지 확인",
            "build_candidate가 매핑과 필수 근거 검증",
            "DynamoDB에 후보·미지원·거부 기록",
        ),
    )
    component(
        RIGHT,
        457,
        96,
        "bedrock",
        "Amazon Bedrock",
        ("요구사항·위치·매핑 이유와 평가안 제안", "자동 평가 · 사람 검토 · 미지원으로 분류"),
    )
    component(
        RIGHT,
        562,
        90,
        "tool",
        "Governance Control Catalog",
        ("코드가 지원 대상·평가 방식·근거 정의", "기본 필수 근거와 심각도 제공"),
    )
    route([(356, 502), (405, 502)], color=ASYNC, dash="6 4")
    route([(715, 502), (764, 502)], color=C_MODEL, start=True)
    route([(764, 608), (715, 608)], color=AUTHORING)
    detail(
        LEFT,
        667,
        500,
        "Bedrock 제안 · 같은 XLSX 행에서 추출",
        (
            "요구사항  모든 S3 버킷의 공개 접근 차단   ·   27행 인용",
            "mapped_control_key = S3_BLOCK_PUBLIC_ACCESS",
            "평가 유형 AWS   ·   리소스 AWS::S3::Bucket",
            "필수 근거 S3.PUBLIC_ACCESS_BLOCK",
            "평가 기준  공개 접근 차단 설정이 모두 켜져야 함",
        ),
        AUTHORING,
    )
    detail(
        568,
        667,
        506,
        "Worker 검증 · Catalog 기준으로 Rule 후보 구성",
        (
            "Control에 등록된 리소스·평가 유형·근거인지 확인",
            "Catalog 기본 필수 근거를 합치고 기본 심각도를 적용",
            "문서 ID·판본·locator·해시로 SourceReference 생성",
            "MANUAL은 사람 검토로 연결 · UNSUPPORTED는 기록",
            "Catalog 검증을 통과하지 못한 매핑은 거부 결과로 기록",
        ),
        AUTHORING,
    )


def approval_stage():
    stage(885, 274, 3, "사람 승인과 Policy Profile 게시", APPROVAL, "#F7F3FC")
    component(
        LEFT,
        933,
        113,
        "react",
        "관리자 콘솔",
        ("후보·원문 위치·평가 기준을 검토", "선택한 후보를 승인하고 Profile 게시"),
    )
    component(
        CENTER,
        933,
        113,
        "lambda",
        "Domain API · 승인 및 게시",
        ("승인된 문서 판본과 후보를 확인", "Profile에 Rule ID와 version을 고정"),
    )
    component(
        RIGHT,
        933,
        113,
        "dynamodb",
        "DynamoDB · Policy Catalog",
        ("승인된 Source·Rule 판본 저장", "게시된 Profile 판본에 Rule 참조 목록 저장"),
    )
    route([(356, 986), (405, 986)], color=APPROVAL)
    gate(380, 986)
    route([(715, 986), (764, 986)], color=APPROVAL)
    detail(
        LEFT,
        1060,
        1028,
        "게시된 고객 Rule · SourceReference로 문서까지 추적",
        (
            "Rule에는 Control 키·AWS 평가 유형·필수 근거·평가 기준이 있고, Profile은 그 Rule 판본을 참조",
            "운영자 ISMS-P 기준선도 게시 시 함께 포함할 수 있음  ·  기준선 locator 예  control/2.11.2",
        ),
        APPROVAL,
    )


def assessment_stage():
    stage(1207, 440, 4, "Assessment에서 Rule 실행과 Evidence 기록", ASSESSMENT, "#EFF6FF")
    component(
        LEFT,
        1255,
        138,
        "lambda",
        "Domain API → 평가 SQS",
        (
            "요청의 고객·Repository 범위 확인",
            "Assessment 생성 시 Profile 판본 고정",
            "고정된 판본으로 비동기 평가 요청",
        ),
    )
    component(
        CENTER,
        1255,
        138,
        "lambda",
        "Assessment Worker",
        (
            "Policy Context가 고정 Profile·Rule을 읽음",
            "단계·리소스 유형으로 적용 Rule 선택",
            "평가 유형(AWS·IaC·HYBRID)별 근거 수집",
            "필수 근거 확인 후 판정",
        ),
    )
    component(
        RIGHT,
        1255,
        138,
        "s3",
        "평가 대상 · 읽기 전용",
        (
            "Customer AWS → AWS Resource Tool",
            "GitHub → IaC 구성 (IaC 평가 시)",
            "DynamoDB → 고정 Profile과 Rule 판본",
        ),
    )
    route([(356, 1304), (405, 1304)], color=ASYNC, dash="6 4")
    route([(764, 1304), (715, 1304)], color=READ)
    detail(
        LEFT,
        1408,
        1028,
        "AWS 실제 판정 · Rule의 필수 근거를 버킷 관측값과 대조",
        (
            "S3.PUBLIC_ACCESS_BLOCK → BlockPublicAcls · IgnorePublicAcls · BlockPublicPolicy · RestrictPublicBuckets",
            "모두 true → PASS   ·   값이 모두 있고 하나라도 false → FAIL   ·   필수 값 누락 → INSUFFICIENT_EVIDENCE",
            "예  실제 버킷에서 BlockPublicPolicy만 false이고 나머지 세 값이 true이면 FAIL",
            "이 Rule은 코드로 판정  ·  해석이 필요한 Rule은 Bedrock에 평가 기준과 관측 근거를 전달",
        ),
        ASSESSMENT,
    )
    text(
        46,
        1570,
        "DynamoDB · 판정과 Evidence 저장",
        size=16,
        weight=800,
        fill=ASSESSMENT,
        anchor="start",
    )
    lines(
        46,
        1595,
        (
            "정책 위치  demo-policy@v1#sheet/security/row/27   ·   문서 ID와 판본, 원문 행을 식별",
            "관측 대상  aws:s3:bucket/demo-bucket#read-resource   ·   설정을 조회한 버킷 식별",
        ),
        size=15,
        gap=22,
        anchor="start",
    )


def generate(target: Path) -> None:
    reset()
    add("<title>고객 정책 문서가 Assessment에 쓰이는 과정</title>")
    add(
        "<desc>가상의 S3 요구사항이 파서에서 정규화되고, Bedrock과 Catalog를 거쳐 "
        "승인된 Rule이 된 다음 AWS 실제 설정을 평가하는 흐름</desc>"
    )
    add('<g font-family="Malgun Gothic, Noto Sans CJK KR, Apple SD Gothic Neo, Inter, sans-serif">')
    text(24, 40, "정책 문서에서 평가 Rule과 Evidence까지", size=28, weight=800, anchor="start")
    text(
        24,
        67,
        "가상의 S3 공개 접근 차단 요구사항 한 줄을 예로 든 고객 정책 처리 경로",
        size=16,
        anchor="start",
    )
    document_stage()
    handoff(361, 409, "정규화가 완료된 문서의 추출 요청", AUTHORING)
    authoring_stage()
    handoff(837, 885, "저장된 후보를 검토", APPROVAL)
    approval_stage()
    handoff(1159, 1207, "게시된 Profile을 선택해 평가 요청", ASSESSMENT)
    assessment_stage()
    add("</g>")
    save(1120, 1671, target)


if __name__ == "__main__":
    generate(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH)
