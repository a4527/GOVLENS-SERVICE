"""Generate the alarms · traces · metrics diagram linked from DESIGN Observability.

foundation 스택이 만드는 CloudWatch 알람 16개와 SNS 알림, Lambda X-Ray 추적과 SQS 링크, AWS 기본
지표와 Govlens EMF 지표를 한 장에 둔다. 근거는 platform-foundation.yaml과
packages/common/metrics.py · tracing.py · bedrock.py다. API Lambda 한 개의 로그는
api-runtime-lifecycle.svg가 맡는다.
"""

import sys
from html import escape
from pathlib import Path

DEFAULT_PATH = (
    Path(__file__).resolve().parents[1] / "docs/design/architecture/alarms-traces-metrics.svg"
)

W = 1600
FONT = "Malgun Gothic, Noto Sans CJK KR, Apple SD Gothic Neo, Inter, sans-serif"
INK, SUB, MUTED, LINE = "#1F2937", "#4B5563", "#9CA3AF", "#D1D5DB"
C = {  # stroke, fill
    "metric": ("#0891B2", "#ECFEFF"),
    "alarm": ("#DC2626", "#FEF2F2"),
    "notify": ("#2563EB", "#EFF6FF"),
    "trace": ("#7C3AED", "#F5F3FF"),
    "none": ("#9CA3AF", "#FFFFFF"),
}
X0, X1 = 196, 1576
out = []


def t(x, y, s, size=12.5, weight=400, fill=INK, anchor="start", mono=False):
    fam = ' font-family="Consolas, Menlo, monospace"' if mono else ""
    out.append(
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}"'
        f' text-anchor="{anchor}"{fam}>{escape(s)}</text>'
    )


def box(x, y, w, h, kind, fill=None):
    stroke, f = C[kind]
    d = ' stroke-dasharray="5 4"' if kind == "none" else ""
    out.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill or f}"'
        f' stroke="{stroke}" stroke-width="1.6"{d}/>'
    )


def card(x, y, w, kind, title, lines, badge=None):
    """Flow step: title, then plain lines. A line starting with ` is mono."""
    h = 38 + 18 * len(lines) + 8
    box(x, y, w, h, kind)
    tx = x + 14
    if badge:
        out.append(f'<circle cx="{x + 22}" cy="{y + 20}" r="11" fill="{C[kind][0]}"/>')
        t(x + 22, y + 24.5, badge, 12, 700, "#FFFFFF", "middle")
        tx = x + 40
    t(tx, y + 25, title, 14, 700)
    for i, line in enumerate(lines):
        mono = line.startswith("`")
        t(x + 14, y + 46 + i * 18, line.lstrip("`"), 11.3 if mono else 12.2, 400, SUB, mono=mono)
    return (x, y, x + w, y + h)


def grid(x, y, kind, title, note, cols, rows, lh=18):
    """Table card: title bar, a header row, then rows whose cells may hold several lines.

    cols: [(header, width)]. A cell is a str or a list of str; a str starting with ` is mono.
    """
    stroke, fill = C[kind]
    w = sum(cw for _, cw in cols)
    heights = [max(len(c) if isinstance(c, list) else 1 for c in row) * lh + 12 for row in rows]
    h = 36 + 24 + sum(heights) + 4
    box(x, y, w, h, kind, "#FFFFFF")
    out.append(
        f'<path d="M{x + 1},{y + 34} L{x + 1},{y + 10} Q{x + 1},{y + 1} {x + 10},{y + 1}'
        f" L{x + w - 10},{y + 1} Q{x + w - 1},{y + 1} {x + w - 1},{y + 10}"
        f' L{x + w - 1},{y + 34} Z" fill="{fill}"/>'
    )
    out.append(f'<line x1="{x}" y1="{y + 34}" x2="{x + w}" y2="{y + 34}" stroke="{stroke}"/>')
    t(x + 14, y + 23, title, 14, 700)
    if note:
        t(x + w - 12, y + 23, note, 11.5, 400, SUB, "end")
    cx = x
    for head, cw in cols:
        t(cx + 14, y + 52, head, 11, 700, MUTED)
        cx += cw
    cy = y + 60
    for row, rh in zip(rows, heights, strict=True):
        out.append(f'<line x1="{x + 10}" y1="{cy}" x2="{x + w - 10}" y2="{cy}" stroke="#E5E7EB"/>')
        cx = x
        for ci, (cell, (_, cw)) in enumerate(zip(row, cols, strict=True)):
            for li, line in enumerate(cell if isinstance(cell, list) else [cell]):
                mono = line.startswith("`")
                t(
                    cx + 14,
                    cy + 19 + li * lh,
                    line.lstrip("`"),
                    11 if mono else 12,
                    600 if ci == 0 else 400,
                    INK if ci == 0 else SUB,
                    mono=mono,
                )
            cx += cw
        cy += rh
    return (x, y, x + w, y + h)


def bullets(x, y, w, kind, title, lines):
    """Plain list card: no bold mixed in, one fact per line."""
    h = 38 + 19 * len(lines) + 8
    box(x, y, w, h, kind, "#FFFFFF" if kind == "none" else None)
    t(x + 14, y + 25, title, 14, 700)
    for i, line in enumerate(lines):
        t(x + 14, y + 47 + i * 19, line, 12, 400, SUB)
    return (x, y, x + w, y + h)


def arrow(pts, color=INK, dashed=False):
    d = "M" + " L".join(f"{a},{b}" for a, b in pts)
    m = {INK: "k", C["trace"][0]: "p"}[color]
    dd = ' stroke-dasharray="6 5"' if dashed else ""
    out.append(
        f'<path d="{d}" stroke="{color}" stroke-width="2" fill="none"{dd} marker-end="url(#{m})"/>'
    )


def hchain(boxes, y_mid, color=INK, dashed_at=()):
    for i, (a, b) in enumerate(zip(boxes, boxes[1:], strict=False)):
        arrow([(a[2], y_mid), (b[0], y_mid)], color, i in dashed_at)


def section(y0, y1, n, title, when):
    out.append(
        f'<rect x="16" y="{y0}" width="{W - 32}" height="{y1 - y0}" rx="14"'
        f' fill="#F9FAFB" stroke="{LINE}"/>'
    )
    out.append(f'<circle cx="54" cy="{y0 + 38}" r="20" fill="#111827"/>')
    t(54, y0 + 45, n, 19, 800, "#FFFFFF", "middle")
    for i, part in enumerate(title.split("\n")):
        t(30, y0 + 86 + i * 21, part, 16.5, 800)
    for i, part in enumerate(when.split("\n")):
        t(30, y0 + 86 + 21 * (title.count("\n") + 1) + 4 + i * 17, part, 12, 400, SUB)


def row_of(y, specs, gap=30):
    """Lay flow cards of equal width across X0..X1."""
    w = (X1 - X0 - gap * (len(specs) - 1)) / len(specs)
    return [card(X0 + i * (w + gap), y, w, *spec) for i, spec in enumerate(specs)]


# ---------------- header
t(28, 44, "알람 · 추적 · 지표 한 장 정리", 25, 800)
t(
    28,
    70,
    "모두 foundation 스택과 코드가 만든다.  근거: platform-foundation.yaml · "
    "packages/common/metrics.py · tracing.py · bedrock.py · apps/backend/jobs/sqs.py",
    13,
    400,
    SUB,
)
lx = 28
for kind, name in (
    ("metric", "AWS 기본 지표"),
    ("alarm", "알람"),
    ("notify", "알림"),
    ("trace", "X-Ray · Govlens 지표"),
    ("none", "없음 · 조건부"),
):
    s, f = C[kind]
    d = ' stroke-dasharray="4 3"' if kind == "none" else ""
    out.append(
        f'<rect x="{lx}" y="84" width="16" height="16" rx="4" fill="{f}"'
        f' stroke="{s}" stroke-width="1.6"{d}/>'
    )
    t(lx + 23, 97, name, 12.5, 600)
    lx += 52 + sum(13 if ord(ch) > 0x3000 else 7 for ch in name)

# ---------------- 1. alarms
S1 = 116
flow1 = row_of(
    S1 + 16,
    [
        (
            "metric",
            "AWS 기본 지표",
            [
                "AWS/SQS: 큐 메시지 수 · 대기 시간",
                "AWS/Lambda: Errors · Throttles",
                "AWS가 자동으로 모은다",
            ],
            "1",
        ),
        (
            "alarm",
            "CloudWatch 알람 16개",
            [
                "5분 단위로 지표를 보고 판정",
                "조건을 넘으면 ALARM 상태",
                "데이터 없음(트래픽 없음)은 정상",
            ],
            "2",
        ),
        (
            "notify",
            "SNS 토픽",
            [
                "`govlens-<환경>-operations-alarms",
                "이 계정의 CloudWatch만 보낼 수 있음",
                "TLS 아닌 전송은 거부",
            ],
            "3",
        ),
        (
            "none",
            "이메일 구독",
            [
                "ALARM_NOTIFICATION_EMAIL 값이 있을 때만",
                "메일의 확인 링크를 눌러야 시작",
                "비어 있으면 토픽만 있고 받는 사람 없음",
            ],
            "4",
        ),
    ],
)
hchain(flow1, S1 + 16 + 38, dashed_at=(2,))
gy1 = flow1[0][3] + 18
alarm_table = grid(
    X0,
    gy1,
    "alarm",
    "알람 16개 = 4종류 × 4대상 (평가 · 조치 · 배포 · 정책 작성)",
    "이름: govlens-<환경>-<대상>-…",
    [("종류", 150), ("보는 지표", 250), ("울리는 조건", 230), ("뜻", 220), ("이름 끝", 150)],
    [
        [
            "DLQ에 쌓임",
            ["AWS/SQS · DLQ", "`ApproximateNumberOfMessagesVisible"],
            ["DLQ 메시지 > 0", "5분 최대값, 한 번이면 울림"],
            ["재시도를 다 쓰고", "결과 없이 멈춘 작업이 있다"],
            "`-dlq",
        ],
        [
            "큐 대기 시간",
            ["AWS/SQS · 작업 큐", "`ApproximateAgeOfOldestMessage"],
            ["가장 오래된 메시지 > 30분", "5분씩 2번 연속"],
            ["Worker가 일을", "못 따라가거나 멈췄다"],
            "`-queue-age",
        ],
        [
            "Worker 오류",
            ["AWS/Lambda · Worker", "`Errors"],
            ["5분 합계 > 0"],
            ["Worker Lambda", "실행이 실패했다"],
            "`-worker-errors",
        ],
        [
            "Worker throttle",
            ["AWS/Lambda · Worker", "`Throttles"],
            ["5분 합계 > 0"],
            ["동시 실행 한도에", "막혀 못 돌았다"],
            "`-worker-throttles",
        ],
    ],
)
no_alarm = bullets(
    alarm_table[2] + 20,
    gy1,
    X1 - alarm_table[2] - 20,
    "none",
    "알람이 없는 것 (지금 상태)",
    [
        "· API Lambda (실행 실패도, 500 응답도)",
        "· Pre-Token · Outbox Sweeper ·",
        "  Apply Completion Lambda",
        "· Govlens 지표 (Bedrock 오류 등)",
        "· API Gateway (액세스 로그도 꺼짐)",
    ],
)
S1_end = max(alarm_table[3], no_alarm[3]) + 16

# ---------------- 2. traces
S2 = S1_end + 14
flow2 = row_of(
    S2 + 16,
    [
        (
            "trace",
            "함수 구간 (자동)",
            ["Lambda 8개 모두 X-Ray Active", "표본으로 뽑힌 요청만 기록", "요청 하나 = trace 하나"],
            "1",
        ),
        (
            "trace",
            "하위 구간 (tracing.py)",
            [
                "AWS 호출: 서비스·동작·리전·상태",
                "HTTP 호출: 메서드·호스트·상태",
                "예외: 종류 이름만",
            ],
            "2",
        ),
        (
            "metric",
            "SQS 메시지",
            ["AWSTraceHeader 속성에", "지금 trace ID를 실어 보낸다", "`apps/backend/jobs/sqs.py"],
            "3",
        ),
        (
            "trace",
            "Worker Lambda",
            ["새 trace로 시작한다", "X-Ray가 보낸 쪽 trace와 잇는다", "(trace map의 점선)"],
            "4",
        ),
    ],
)
hchain(flow2, S2 + 16 + 38, C["trace"][0])
gy2 = flow2[0][3] + 18
trace_table = grid(
    X0,
    gy2,
    "trace",
    "어디서 어떻게 남기나",
    None,
    [("항목", 150), ("어디서", 330), ("내용", 520)],
    [
        [
            "함수 구간",
            ["템플릿 TracingConfig: Active"],
            ["Lambda가 시작·끝·걸린 시간을 자동으로 기록"],
        ],
        [
            "하위 구간",
            ["`packages/common/tracing.py"],
            ["boto3(AWS)·urllib(HTTP) 호출을 감싸 직접 기록", "X-Ray SDK는 쓰지 않는다"],
        ],
        [
            "보내는 길",
            ["Lambda 안의 X-Ray daemon"],
            ["UDP로 보낸다 · 표본(Sampled=1)이 아니면 보내지 않음"],
        ],
        [
            "Worker와 잇기",
            ["SQS 메시지 속성 AWSTraceHeader"],
            ["2026-12-02 실측: botocore 헤더만으로는 링크가 안 생겨 직접 싣는다"],
        ],
        ["로그와 잇기", ["요약 로그 줄의 trace_id"], ["로그에서 X-Ray의 같은 요청을 찾는다"]],
    ],
)
no_trace = bullets(
    trace_table[2] + 20,
    gy2,
    X1 - trace_table[2] - 20,
    "none",
    "추적에 남기지 않는 것",
    [
        "· 요청 파라미터",
        "  (테이블 이름 · 버킷 키 · Prompt · IaC)",
        "· 응답 본문",
        "· URL 경로 · 쿼리",
        "  (저장소 이름 · 커밋 · 토큰)",
        "· 예외 메시지 (종류 이름만 남김)",
    ],
)
S2_end = max(trace_table[3], no_trace[3]) + 16

# ---------------- 3. metrics
S3 = S2_end + 14
aws_metrics = grid(
    X0,
    S3 + 16,
    "metric",
    "AWS 기본 지표",
    "설정 없음 · 무료",
    [("네임스페이스", 130), ("주요 지표", 330)],
    [
        ["AWS/Lambda", ["Invocations · Errors · Duration", "Throttles · ConcurrentExecutions"]],
        ["AWS/SQS", ["보이는 메시지 수 · 가장 오래된", "메시지 나이 등"]],
        ["AWS/ApiGateway", ["Count · 4xx · 5xx · Latency", "(401 · 404도 4xx로 센다)"]],
        ["알람", ["16개 모두 이 지표만 쓴다"]],
        ["보는 곳", ["대시보드 govlens-<환경>-operations", "(합계 · 최대로 미리 맞춰 둠)"]],
        ["주의", ["Errors는 'Lambda 실행 실패'만 센다", "코드가 500을 응답한 것은 안 센다"]],
    ],
)
gov_metrics = grid(
    aws_metrics[2] + 20,
    S3 + 16,
    "trace",
    "Govlens 지표 (EMF, 네임스페이스 Govlens)",
    "packages/common/metrics.py",
    [("지표", 330), ("언제 남기나", 330), ("차원", 240)],
    [
        [
            ["`BedrockInvocations · BedrockLatency", "`BedrockInputTokens · BedrockOutputTokens"],
            ["Bedrock 호출이 성공할 때마다", "(Latency는 ms, 토큰은 개수)"],
            ["Role"],
        ],
        [["`BedrockErrors"], ["Bedrock 호출이 실패할 때"], ["Role · ErrorType"]],
        [
            ["`TaskDeliveries · TaskRedeliveries"],
            ["Worker가 SQS 메시지를 받을 때", "(재배달 = 멈췄다가 다시 처리)"],
            ["Worker"],
        ],
        [["`EvaluationResults"], ["평가 결과를 저장한 뒤"], ["Perspective · Status · DecidedBy"]],
        [["`EvaluationExecutionErrors"], ["평가 실행 오류가 있을 때"], ["Perspective"]],
    ],
)
fy = max(aws_metrics[3], gov_metrics[3]) + 34
t(X0, fy - 10, "Govlens 지표가 만들어지는 길", 12, 700, SUB)
emf = row_of(
    fy,
    [
        (
            "trace",
            "코드가 한 줄 쓴다",
            [
                "metrics.py가 stdout에",
                "'_aws'가 든 JSON 한 줄을 쓴다",
                "PutMetricData 호출도 추가 권한도 없음",
            ],
            "1",
        ),
        (
            "trace",
            "로그 그룹에 저장",
            [
                "그 Lambda의 로그 그룹으로 간다",
                "로그 줄로도 그대로 남는다",
                "(보관 기간 = 로그와 같음)",
            ],
            "2",
        ),
        (
            "trace",
            "CloudWatch가 지표로 변환",
            ["'_aws' 줄만 골라", "Govlens 네임스페이스 지표로 만든다", "콘솔 Metrics에서 본다"],
            "3",
        ),
        (
            "none",
            "지표에 넣지 않는 것",
            [
                "고객 ID · 리소스 ID · Rule ID",
                "(차원은 고정 6개 목록만 허용)",
                "고객별로는 로그의 job_id로 찾는다",
            ],
            None,
        ),
    ],
)
hchain(emf[:3], fy + 38, C["trace"][0])
S3_end = max(b[3] for b in emf) + 16
H = S3_end + 24

bands = []
out_main = out
out = bands
section(S1, S1_end, "1", "알람", "문제가 생기면\n메일로")
section(S2, S2_end, "2", "추적\n(X-Ray)", "표본 요청마다")
section(S3, S3_end, "3", "지표", "계속 쌓인다")
out = out_main
body = "\n".join(bands + out)
markers = "".join(
    f'<marker id="{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7"'
    f' orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>\n'
    for k, c in (("k", INK), ("p", C["trace"][0]))
)
svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}"'
    f' viewBox="0 0 {W} {H}" font-family="{FONT}">\n<defs>\n{markers}</defs>\n'
    f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>\n{body}\n</svg>\n'
)
Path(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PATH).write_text(svg, encoding="utf-8")
