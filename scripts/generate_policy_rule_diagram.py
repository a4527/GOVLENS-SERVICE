"""Generate the policy document and rule traceability diagram in DESIGN.md."""

import sys
from pathlib import Path

from diagram_kit import INK, MUTED, add, box, lines, reset, route, save, text

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "docs/design/architecture/policy-rule-flow.svg"
CUSTOMER = "#0E7490"
BASELINE = "#7350A5"
SHARED = "#334155"


def card(x, y, width, height, title, rows, color, fill="#FFFFFF"):
    box(x, y, width, height, "#CBD5E1", fill=fill, r=10, sw=1.3)
    text(x + 16, y + 27, title, size=18, weight=700, fill=color, anchor="start")
    lines(x + 16, y + 51, rows, size=15, gap=21, anchor="start")


def generate(target: Path) -> None:
    reset()
    add('<g font-family="Malgun Gothic, Noto Sans CJK KR, Apple SD Gothic Neo, Inter, sans-serif">')
    text(24, 39, "정책 문서에서 평가 Rule과 Evidence까지", size=28, weight=800, anchor="start")

    left, right, width = 24, 508, 448
    left_center, right_center = left + width / 2, right + width / 2
    text(left, 78, "고객 사내 정책", size=19, weight=800, fill=CUSTOMER, anchor="start")
    text(right, 78, "ISMS-P 운영자 기준선", size=19, weight=800, fill=BASELINE, anchor="start")

    card(
        left,
        92,
        width,
        92,
        "원본 업로드·검증",
        (
            "Markdown · TXT(UTF-8) · CSV · XLSX · DOCX",
            "형식·크기·체크섬 검증 후 S3 원본 판본을 고정",
        ),
        CUSTOMER,
        "#F0F9FC",
    )
    card(
        right,
        92,
        width,
        92,
        "공식 XLSX 원본",
        ("운영자가 2023-10-31 판본을 로컬에 보관", "저장소에는 항목 메타데이터·Rule·해시를 등록"),
        BASELINE,
        "#F7F3FC",
    )

    card(
        left,
        205,
        width,
        140,
        "형식별 파싱 → 문서 단위 정규화",
        (
            "Markdown · DOCX 문단   heading/access-control/item/5",
            "TXT   block/3     ·     CSV   row/12",
            "XLSX   sheet/security/row/27     ·     DOCX 표   table/2/row/8",
            "각 단위에 locator·원본 위치·정규화 텍스트 해시를 기록",
        ),
        CUSTOMER,
    )
    card(
        right,
        205,
        width,
        140,
        "항목 번호로 파싱 → 기준선 생성",
        (
            "엑셀에서 항목 번호·항목명·상세 내용을 읽음",
            "항목 2.11.2 → locator  control/2.11.2",
            "해당 항목의 발췌문으로 content_sha256 계산",
            "build_isms_p_baseline.py",
        ),
        BASELINE,
    )

    card(
        left,
        366,
        width,
        116,
        "AI 후보 추출 → Catalog 검증 → 사람 승인",
        (
            "AI는 정규화 단위를 인용해 요구사항과 통제를 제안",
            "코드는 적용 리소스·평가 유형·수집 가능 근거를 검증",
            "검토자가 선택한 후보를 승인해 Rule로 게시",
        ),
        CUSTOMER,
        "#F0F9FC",
    )
    card(
        right,
        366,
        width,
        116,
        "사람이 정의한 매핑 → 운영자 게시",
        (
            "모든 항목에 사람 검토 Rule을 등록",
            "자동화 가능한 부분은 Catalog 통제와 항목을 연결",
            "예  Inspector 활성화 → 2.11.2 취약점 점검 및 조치",
        ),
        BASELINE,
        "#F7F3FC",
    )

    for center, color in ((left_center, CUSTOMER), (right_center, BASELINE)):
        route([(center, 184), (center, 205)], color=color)
        route([(center, 345), (center, 366)], color=color)
        route([(center, 482), (center, 503)], color=color)

    card(
        24,
        503,
        932,
        116,
        "게시된 Policy Profile → Assessment",
        (
            "Rule의 source_references에 문서 ID·판본·locator·content_sha256이 함께 들어감",
            "Profile은 승인된 Rule과 그 판본을 지정하고, Assessment는 시작 시 Profile 판본을 고정",
            "평가기는 선택된 Rule과 필요한 AWS·IaC 근거로 판정하고 결과에 참조를 기록",
        ),
        SHARED,
        "#F8FAFC",
    )
    route([(490, 619), (490, 640)], color=SHARED)
    box(24, 640, 932, 157, "#CBD5E1", fill="#F8FAFC", r=10, sw=1.3)
    text(40, 668, "Evidence에 표시되는 정책 참조", size=18, weight=700, anchor="start")
    text(40, 695, "{source_id}@{source_version}#{locator}", size=16, fill=MUTED, anchor="start")
    text(
        40,
        724,
        "isms-p-2023@2023-10-31#control/2.11.2",
        size=20,
        weight=700,
        fill=BASELINE,
        anchor="start",
    )
    text(
        40,
        751,
        "문서와 판본을 찾은 뒤, 원문에서 2.11.2 항목을 확인",
        size=15,
        fill=INK,
        anchor="start",
    )
    text(
        40,
        775,
        "AWS ARN·계정 ID는 같은 결과에서 관측한 리소스나 계정을 가리킴",
        size=15,
        fill=MUTED,
        anchor="start",
    )
    add("</g>")
    save(980, 821, target)


if __name__ == "__main__":
    generate(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH)
