"""Generate the customer first-setup flow diagram referenced from RUNBOOK §0 and §6.8.

새 계정 A에 플랫폼을 설치하고, 리소스가 이미 있는 계정 B를 연결하는 순서를 한 장에 둔다.
2단계(계정 B 연결)는 Terraform 권한 정책·onboarding 스택·기존 state 이동을 자세히 그린다.
"""

import sys
from html import escape
from pathlib import Path

DEFAULT_PATH = (
    Path(__file__).resolve().parents[1] / "docs/design/architecture/customer-setup-flow.svg"
)
WIDTH = 1440
FONT = "Malgun Gothic, Noto Sans CJK KR, Apple SD Gothic Neo, Inter, sans-serif"
INK, SUB, MUTED, LINE = "#1F2937", "#4B5563", "#9CA3AF", "#D1D5DB"
LINK = "#EA580C"
OWNERS = {
    "platform": ("#2563EB", "#EFF6FF", "플랫폼 관리자"),
    "workload": ("#16A34A", "#F0FDF4", "워크로드 담당자"),
    "both": ("#7C3AED", "#F5F3FF", "둘 다"),
    "note": ("#6B7280", "#FFFFFF", ""),
}
COLUMNS = {"gh": (190, 590), "a": (610, 1010), "b": (1030, 1420)}
LINE_GAP = 19

_out: list[str] = []


def text(x, y, value, size=13, weight=400, fill=INK, anchor="start", halo=False):
    stroke = (
        ' paint-order="stroke" stroke="#FFFFFF" stroke-width="5" stroke-linejoin="round"'
        if halo
        else ""
    )
    _out.append(
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}"{stroke}>{escape(value)}</text>'
    )


def box_height(lines):
    return 40 + LINE_GAP * len(lines) + (6 if lines else -4)


def box(column, y, owner, title, lines=(), badge=None, span_to=None):
    """Draw one step card; return its (x0, y0, x1, y1)."""
    x0 = COLUMNS[column][0] + 14
    x1 = COLUMNS[span_to or column][1] - 14
    height = box_height(lines)
    stroke, fill, _ = OWNERS[owner]
    dash = ' stroke-dasharray="5 4"' if owner == "note" else ""
    _out.append(
        f'<rect x="{x0}" y="{y}" width="{x1 - x0}" height="{height}" rx="9" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="1.6"{dash}/>'
    )
    title_x = x0 + 14
    if badge:
        _out.append(f'<circle cx="{x0 + 22}" cy="{y + 21}" r="11" fill="{stroke}"/>')
        text(x0 + 22, y + 25.5, badge, 12, 700, "#FFFFFF", "middle")
        title_x = x0 + 40
    text(title_x, y + 26, title, 14.5, 700)
    for index, line in enumerate(lines):
        strong = line.startswith("!")
        body = line.lstrip("!")
        indent = len(body) - len(body.lstrip(" "))
        body = "\u00a0" * indent + body.lstrip(" ")  # SVG collapses plain leading spaces
        text(
            x0 + 16,
            y + 48 + index * LINE_GAP,
            body,
            12.5,
            700 if strong else 400,
            INK if strong else SUB,
        )
    return x0, y, x1, y + height


def arrow(points, color=INK, dashed=False):
    path = "M" + " L".join(f"{x},{y}" for x, y in points)
    dash = ' stroke-dasharray="6 5"' if dashed else ""
    marker = "ink" if color == INK else "link"
    _out.append(
        f'<path d="{path}" stroke="{color}" stroke-width="2" fill="none"{dash} '
        f'marker-end="url(#{marker})"/>'
    )


def label(x, y, value, color=LINK, anchor="start"):
    for index, part in enumerate(value.split("\n")):
        text(x, y + index * 16, part, 12.5, 700, color, anchor, halo=True)


def row(y0, y1, number, title, who):
    _out.append(
        f'<rect x="20" y="{y0}" width="{WIDTH - 40}" height="{y1 - y0}" rx="12" '
        f'fill="#F9FAFB" stroke="{LINE}"/>'
    )
    _out.append(f'<circle cx="62" cy="{y0 + 40}" r="20" fill="#111827"/>')
    text(62, y0 + 47, number, 19, 800, "#FFFFFF", "middle")
    text(30, y0 + 86, title, 16, 800)
    text(30, y0 + 106, who, 12.5, 400, SUB)


def header():
    text(30, 44, "Govlens 고객사 첫 세팅 흐름", 24, 800)
    text(
        30,
        70,
        "새 계정 A에 Govlens를 설치하고, 리소스가 이미 있는 계정 B를 연결한다. 위에서 아래 순서로 진행한다.",
        14,
        400,
        SUB,
    )
    x = 30
    for key in ("platform", "workload", "both"):
        stroke, fill, name = OWNERS[key]
        _out.append(
            f'<rect x="{x}" y="86" width="18" height="18" rx="4" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="1.6"/>'
        )
        text(x + 26, 100, name, 13, 600)
        x += 150
    _out.append(
        f'<path d="M{x},95 L{x + 40},95" stroke="{LINK}" stroke-width="2" stroke-dasharray="6 5"/>'
    )
    text(x + 50, 100, "계정 사이에 오가는 값·신호", 13, 600)
    heads = {
        "gh": ("GitHub · 회사 조직", "저장소 2개: Govlens 코드 · 고객 Terraform"),
        "a": ("AWS 계정 A · Govlens", "새로 만드는 계정"),
        "b": ("AWS 계정 B · 고객 리소스", "이미 운영 중인 계정 (EC2·RDS·S3·ALB 등)"),
    }
    for column, (title, sub) in heads.items():
        x0, x1 = COLUMNS[column]
        _out.append(
            f'<rect x="{x0}" y="122" width="{x1 - x0}" height="56" rx="10" fill="#111827"/>'
        )
        text((x0 + x1) / 2, 146, title, 16, 800, "#FFFFFF", "middle")
        text((x0 + x1) / 2, 167, sub, 12, 400, "#D1D5DB", "middle")


def generate(target: Path) -> None:
    _out.clear()
    header()

    # Row 1 — install the platform in account A.
    r1 = (192, 432)
    row(*r1, "1", "Govlens 설치", "플랫폼 관리자")
    gh_copy = box(
        "gh", 206, "platform", "Govlens 코드 복사", ["회사 GitHub에 플랫폼 저장소로 둔다"], "a"
    )
    gh_app = box(
        "gh",
        290,
        "platform",
        "GitHub App 만들기",
        [
            "나중에 고객 저장소에 수정 PR을 올릴 때 쓴다",
            "(코드·PR·실행 권한만, 워크플로 수정 불가)",
        ],
        "d",
    )
    a_boot = box(
        "a",
        206,
        "platform",
        "배포용 기본 권한 (bootstrap)",
        ["GitHub가 승인된 배포만 할 수 있게 한다"],
        "b",
    )
    a_found = box(
        "a",
        290,
        "platform",
        "Govlens 설치 (foundation)",
        [
            "화면 · API · 평가/조치 일꾼 · AI 모델 연결",
            "→ 'Worker' 역할이 생긴다",
            "   (나중에 계정 B를 읽을 주체)",
        ],
        "c",
    )
    text(1225, 316, "아직 아무것도 하지 않는다", 13, 600, MUTED, "middle")
    arrow([(gh_copy[2], 241), (a_boot[0], 241)])
    label(600, 232, "배포 승인", INK, "middle")
    arrow([(810, a_boot[3]), (810, a_found[1])])

    # Row 2 — connect account B (the detailed part).
    r2_top = 444
    b_policy = box(
        "b",
        r2_top + 14,
        "workload",
        "Terraform 권한 정책 쓰기 (고객이 직접)",
        [
            "Terraform이 계정 B에서 할 수 있는 일의 목록",
            "!· plan 정책: 보기만 (Describe · Get · List)",
            "!· apply 정책: 만들기 · 고치기 · 지우기",
            "· 우리 코드가 다루는 서비스만 넣는다",
            "  예) 코드에 EC2 · RDS만 있으면 EC2 · RDS만",
            "· 모든 권한(AdministratorAccess)은 금지",
        ],
        "a",
    )
    b_stack = box(
        "b",
        b_policy[3] + 30,
        "workload",
        "연결 스택 배포 (Govlens 템플릿, 값만 넣음)",
        [
            "모든 고객이 같은 템플릿 · 한 번 실행하면 생기는 것",
            "!· plan 역할 ← plan 정책",
            "    workload-plan 환경의 GitHub Actions만",
            "!· apply 역할 ← plan + apply 정책",
            "    workload-apply 환경에서 승인된 뒤에만",
            "!· read 역할: 계정 A의 Worker만, 보기만",
            "!· 상태 버킷(장부 금고) · 잠금 테이블",
            "    잠금 = 두 명이 동시에 장부를 고치지 못하게",
        ],
        "b",
    )
    b_state = box(
        "b",
        b_stack[3] + 30,
        "workload",
        "기존 장부(state) 옮기기",
        [
            "이미 Terraform을 쓰던 고객만 (새로 시작하면 건너뜀)",
            "새 금고가 비어 있으면 plan이 '전부 새로 만들기'로 나온다",
            "!① 배포 멈춤",
            "!② terraform init -migrate-state 로 새 금고에 복사",
            "!③ terraform plan = 'No changes' 확인",
            "!④ 예전 장부는 지우지 않고 보관",
            "콘솔에서 손으로 만든 리소스는",
            "  코드에 블록을 쓰고 terraform import로 장부에 등록",
        ],
        "c",
    )
    r2 = (r2_top, b_state[3] + 14)
    # Draw the row band under the cards by inserting it first.
    band_start = len(_out)
    row(*r2, "2", "계정 B 연결", "워크로드 담당자")
    band = _out[band_start:]
    del _out[band_start:]
    first_card = next(i for i, item in enumerate(_out) if "Terraform 권한 정책 쓰기" in item) - 3
    _out[first_card:first_card] = band

    arrow([(1225, b_policy[3]), (1225, b_stack[1])])
    label(1235, b_policy[3] + 20, "정책 주소를 넘긴다", INK)
    arrow([(1225, b_stack[3]), (1225, b_state[1])])
    label(1235, b_stack[3] + 20, "새 금고 주소로", INK)

    gh_repo = box(
        "gh",
        r2_top + 14,
        "workload",
        "고객 Terraform 저장소 정리",
        [
            "· plan · apply 워크플로 파일 넣기",
            "· 승인자 지정 (실행자 ≠ 승인자)",
            "· GitHub App 설치",
            "· 기존 배포 경로 끄기 (장부를 한 곳만 쓰게)",
            "· 장부 옮긴 뒤 plan = '변경 없음' 확인",
        ],
        "d",
    )
    box(
        "gh",
        gh_repo[3] + 30,
        "note",
        "먼저 알아 둘 것: Terraform의 준비물 3가지",
        [
            "!· 설계도 = 코드 ('이렇게 있어야 한다')",
            "!· 장부 = state ('실제로 무엇을 만들었나')",
            "!· 출입증 = 권한 ('AWS에서 무엇을 해도 되나')",
            "plan은 설계도 · 장부 · 실제 AWS를 비교해",
            "무엇을 바꿀지 계산한다. Govlens 구조에서는",
            "사람이 아니라 GitHub Actions가 실행한다.",
        ],
    )
    arrow([(gh_app[0] + 186, gh_app[3]), (gh_app[0] + 186, gh_repo[1])])
    label(gh_app[0] + 196, r2_top + 2, "설치", INK)

    stack_mid = (b_stack[1] + b_stack[3]) // 2
    arrow([(960, a_found[3]), (960, stack_mid - 40), (b_stack[0], stack_mid - 40)], LINK, True)
    label(
        948,
        stack_mid - 76,
        "Worker 역할 주소를 넘겨,\nWorker만 read 역할을 쓰게 묶는다",
        anchor="end",
    )

    # Row 3 — register targets in account A.
    r3_top = r2[1] + 12
    a_target = box(
        "a",
        r3_top + 14,
        "platform",
        "평가 대상 넣고 다시 배포",
        [
            "· 계정 B 번호 · read 역할 주소",
            "· 고객 저장소 이름 · 평가할 리소스 목록",
            "· 지원 종류: S3 · EC2 · RDS · ALB",
            "  (계정 보안 설정은 자동 포함)",
        ],
        "a",
    )
    b_signal = box(
        "b",
        r3_top + 14,
        "platform",
        "배포 완료 신호 길 열기",
        [
            "계정 B의 apply가 끝나면 계정 A로",
            "'배포 끝' 신호를 보낸다",
            "→ A의 이벤트 버스가 B의 apply 역할만 허용",
        ],
        "b",
    )
    r3 = (r3_top, a_target[3] + 14)
    band_start = len(_out)
    row(*r3, "3", "평가 대상 등록", "플랫폼 관리자")
    band = _out[band_start:]
    del _out[band_start:]
    first_card = next(i for i, item in enumerate(_out) if "평가 대상 넣고 다시 배포" in item) - 3
    _out[first_card:first_card] = band
    text(390, r3_top + 68, "저장소 쪽은 할 일 없음", 13, 600, MUTED, "middle")
    arrow([(b_stack[0], stack_mid + 40), (900, stack_mid + 40), (900, a_target[1])], LINK, True)
    label(888, stack_mid + 76, "read 역할 주소를 돌려준다\n(보호된 경로로)", anchor="end")
    signal_y = (b_signal[1] + b_signal[3]) // 2
    arrow([(b_signal[0], signal_y), (a_target[2], signal_y)], LINK, True)
    label(1020, signal_y - 12, "완료 신호", anchor="middle")

    # Row 4 — first loop.
    r4_top = r3[1] + 12
    loop = box(
        "gh",
        r4_top + 14,
        "both",
        "한 바퀴 돌려 보기 (sandbox 계정에서 먼저)",
        ["정책 문서 올리기 → 평가 → 조치 PR → 승인 → 배포 → 다시 평가"],
        "a",
        span_to="b",
    )
    r4 = (r4_top, max(loop[3] + 14, r4_top + 118))
    band_start = len(_out)
    row(*r4, "4", "시험 운전", "둘 다")
    band = _out[band_start:]
    del _out[band_start:]
    first_card = next(i for i, item in enumerate(_out) if "한 바퀴 돌려 보기" in item) - 3
    _out[first_card:first_card] = band

    for x in (600, 1020):
        _out.insert(
            first_card,
            f'<line x1="{x}" y1="192" x2="{x}" y2="{r4[1]}" stroke="{LINE}" stroke-dasharray="4 5"/>',
        )

    # Footer — who changes what when resource types change.
    fy = r4[1] + 16
    _out.append(
        f'<rect x="20" y="{fy}" width="{WIDTH - 40}" height="88" rx="12" fill="#FFFBEB" stroke="#F59E0B"/>'
    )
    text(36, fy + 28, "고객 리소스 종류가 바뀌면?", 15, 800)
    text(
        36,
        fy + 52,
        "· 지원 종류 안에서 늘거나 줄 때: 고객이 2-a Terraform 정책과 3-a 평가 대상 목록만 고친다.",
        13,
    )
    text(
        36,
        fy + 73,
        "· 새 종류(예: DynamoDB)일 때: Govlens가 새 버전을 낸다(읽는 코드 · read 역할 권한 · 규칙). "
        "고객은 2-b 연결 스택만 새 템플릿으로 갱신한다. 입력하면 파일이 자동으로 바뀌는 방식은 아니다.",
        13,
    )

    height = fy + 88 + 20
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
        f'viewBox="0 0 {WIDTH} {height}" font-family="{FONT}">\n<defs>\n'
        '<marker id="ink" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        'orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#1F2937"/></marker>\n'
        '<marker id="link" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{LINK}"/></marker>\n</defs>\n'
        f'<rect width="{WIDTH}" height="{height}" fill="#FFFFFF"/>\n'
        + "\n".join(_out)
        + "\n</svg>\n"
    )
    target.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    generate(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH)
