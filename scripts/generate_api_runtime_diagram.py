"""Generate the API Runtime lifecycle diagram linked from DESIGN Observability.

Lambda `govlens-<환경>-api` 하나가 어떻게 만들어지고(배포), 요청이 어떻게 도착하고(API Gateway),
안에서 무엇을 하고, 어떤 로그를 언제·어떻게 남기는지를 한 장에 둔다. 다른 Lambda를 읽을 때의 틀이다.
샌드박스 실측 숫자(로그 줄 수)는 2026-12-04 Logs Insights 결과다.
"""

import sys
from html import escape
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "docs/design/architecture/api-runtime-lifecycle.svg"

W = 1600
FONT = "Malgun Gothic, Noto Sans CJK KR, Apple SD Gothic Neo, Inter, sans-serif"
INK, SUB, MUTED, LINE = "#1F2937", "#4B5563", "#9CA3AF", "#D1D5DB"
C = {  # stroke, fill
    "deploy": ("#334155", "#F1F5F9"),
    "path": ("#2563EB", "#EFF6FF"),
    "lambda": ("#16A34A", "#F0FDF4"),
    "aws": ("#0891B2", "#ECFEFF"),
    "log": ("#EA580C", "#FFF7ED"),
    "trace": ("#7C3AED", "#F5F3FF"),
    "none": ("#9CA3AF", "#FFFFFF"),
    "stop": ("#DC2626", "#FEF2F2"),
}
X0, X1 = 196, 1576
out = []


def t(x, y, s, size=12.5, weight=400, fill=INK, anchor="start", mono=False, halo=False):
    fam = ' font-family="Consolas, Menlo, monospace"' if mono else ""
    h = ' paint-order="stroke" stroke="#FFFFFF" stroke-width="5" stroke-linejoin="round"' if halo else ""
    s = s.replace("  ", "  ")
    if s.startswith(" "):
        s = " " + s[1:]
    out.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"{fam}{h}>{escape(s)}</text>')


def card(x, y, w, kind, title, lines=(), badge=None, gap=18, dashed=False, title_size=14):
    stroke, fill = C[kind]
    h = 38 + gap * len(lines) + (8 if lines else -4)
    d = ' stroke-dasharray="5 4"' if dashed or kind == "none" else ""
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{d}/>')
    tx = x + 14
    if badge:
        out.append(f'<circle cx="{x + 22}" cy="{y + 20}" r="11" fill="{stroke}"/>')
        t(x + 22, y + 24.5, badge, 12, 700, "#FFFFFF", "middle")
        tx = x + 40
    t(tx, y + 25, title, title_size, 700)
    for i, line in enumerate(lines):
        mono = line.startswith("`")
        strong = line.startswith("!")
        body = line.strip("`").lstrip("!")
        t(x + 14, y + 46 + i * gap, body, 11.5 if mono else 12.2, 700 if strong else 400, INK if strong else SUB, mono=mono)
    return (x, y, x + w, y + h)


def arrow(pts, color=INK, dashed=False):
    d = "M" + " L".join(f"{a},{b}" for a, b in pts)
    m = {INK: "k", C["log"][0]: "o", C["trace"][0]: "p", C["stop"][0]: "r", C["aws"][0]: "c"}[color]
    dd = ' stroke-dasharray="6 5"' if dashed else ""
    out.append(f'<path d="{d}" stroke="{color}" stroke-width="2" fill="none"{dd} marker-end="url(#{m})"/>')


def section(y0, y1, n, title, when):
    out.append(f'<rect x="16" y="{y0}" width="{W - 32}" height="{y1 - y0}" rx="14" fill="#F9FAFB" stroke="{LINE}"/>')
    out.append(f'<circle cx="54" cy="{y0 + 38}" r="20" fill="#111827"/>')
    t(54, y0 + 45, n, 19, 800, "#FFFFFF", "middle")
    for i, part in enumerate(title.split("\n")):
        t(30, y0 + 86 + i * 21, part, 16.5, 800)
    for i, part in enumerate(when.split("\n")):
        t(30, y0 + 86 + 21 * (title.count("\n") + 1) + 4 + i * 17, part, 12, 400, SUB)


def hchain(boxes, y_mid):
    for a, b in zip(boxes, boxes[1:]):
        arrow([(a[2], y_mid), (b[0], y_mid)])


# ---------------- header
t(28, 44, "API Runtime 한 장 정리: 만들기 → 연결 → 사용 → 로그", 25, 800)
t(28, 70, "Lambda 'govlens-<환경>-api' 하나가 화면의 API 33개를 모두 처리한다.  근거: platform-foundation.yaml · apps/backend/api/runtime.py · handler.py · packages/common/structured_logging.py · tracing.py · metrics.py", 13, 400, SUB)
lx = 28
for kind, name in (("deploy", "배포"), ("path", "요청 경로"), ("lambda", "Lambda 안"), ("aws", "AWS 호출"), ("log", "로그"), ("trace", "X-Ray·지표"), ("stop", "막힘"), ("none", "없음·꺼짐")):
    s, f = C[kind]
    d = ' stroke-dasharray="4 3"' if kind == "none" else ""
    out.append(f'<rect x="{lx}" y="84" width="16" height="16" rx="4" fill="{f}" stroke="{s}" stroke-width="1.6"{d}/>')
    t(lx + 23, 97, name, 12.5, 600)
    lx += 112

# ---------------- 1. create
S1 = 116
pipe_w, pipe_gap = 256, 25
pipe = []
items = [
    ("main에 머지", ["deploy-on-main이", "Foundation 배포 워크플로를 부른다"]),
    ("승인 2단계", ["환경 platform-artifact → platform-deploy", "리뷰어가 승인해야 다음 단계로"]),
    ("Lambda ZIP 만들기", ["`scripts/package-lambda.sh`", "Govlens 코드 전체가 한 묶음"]),
    ("코드 버킷에 올리기", ["버전 관리 S3 · 같은 키는 덮어쓰지 않음", "→ 키와 버전 번호가 정해진다"]),
    ("CloudFormation 배포", ["foundation 스택에 키·버전을 넘긴다", "→ 아래 리소스를 만들거나 갱신"]),
]
for i, (title, lines) in enumerate(items):
    pipe.append(card(X0 + i * (pipe_w + pipe_gap), S1 + 16, pipe_w, "deploy", title, lines, str(i + 1)))
hchain(pipe, S1 + 54)

gy = S1 + 136
fn = card(X0, gy, 430, "lambda", "ApiRuntimeFunction (Lambda 본체)", [
    "!이름 govlens-<환경>-api · Python 3.12",
    "`handler: apps.backend.api.runtime.lambda_handler",
    "코드: 위 4의 ZIP (S3 키·버전 고정)",
    "!메모리 128MB (설정 안 함 → 기본값)",
    "!시간 제한 30초 · X-Ray Active",
    "!LoggingConfig → ApiRuntimeLogGroup (형식 Text)",
    "환경 변수 9개:",
    "`  METADATA_TABLE_NAME, *_QUEUE_URL ×4,",
    "`  ASSESSMENT_SCOPE_JSON, POLICY_SOURCE_BUCKET_NAME,",
    "`  USER_POOL_ID, DEPLOYMENT_RUNTIME_JSON",
])
role = card(X0 + 444, gy, 400, "lambda", "ApiRuntimeRole (Lambda가 쓰는 권한)", [
    "· DynamoDB 메타 테이블: 읽기·쓰기·트랜잭션",
    "· SQS 큐 4개(평가·조치·배포·정책): 보내기",
    "· S3 Artifact 버킷 customers/*: 읽기·쓰기",
    "  (정책 원본만 삭제 가능)",
    "· Cognito 사용자 관리 6개 동작",
    "· Bedrock Claude Haiku 호출 (대화)",
    "· CloudWatch Logs 쓰기 · X-Ray 쓰기",
    "· (배포 설정 있을 때) GitHub 토큰 Secret 읽기",
])
lg = card(X0 + 444, role[3] + 12, 400, "log", "ApiRuntimeLogGroup", [
    "!보관 30일 · 이름은 스택이 자동으로 붙임",
    "`govlens-<환경>-foundation-ApiRuntimeLogGroup-…",
])
gw = card(X0 + 858, gy, 300, "path", "API Gateway 쪽 (6개)", [
    "!HttpApi: 인터넷에 열린 주소",
    "!CognitoJwt: 로그인 토큰 검사기",
    "!HttpApiIntegration",
    "  → ApiRuntimeFunction ARN",
    "  AWS_PROXY · payload 2.0",
    "!Route 33개: 모두 위 Integration으로",
    "!$default 스테이지 (자동 배포)",
    "!AllowHttpApiInvoke",
    "  = Lambda 쪽 '이 API가 불러도 됨'",
], gap=18)
shared = card(X0 + 1172, gy, 208, "none", "같이 쓰는 리소스", [
    "(같은 스택, 다른 용도)",
    "· 메타 테이블",
    "· 작업 큐 4개",
    "· Artifact 버킷",
    "· UserPool",
    "  + Pre-Token Lambda",
    "· GitHub App Secret",
])
bus = gy - 14
out.append(f'<path d="M{pipe[4][0] + 128},{pipe[4][3]} L{pipe[4][0] + 128},{bus} M{fn[0] + 215},{bus} L{shared[0] + 104},{bus}" stroke="{INK}" stroke-width="2" fill="none"/>')
for target in (fn, role, gw, shared):
    arrow([((target[0] + target[2]) / 2, bus), ((target[0] + target[2]) / 2, gy)])
t(X0 + 440, gy - 20, "스택이 만드는 것", 12, 700, SUB, "end")
S1_end = max(fn[3], lg[3], gw[3]) + 16
section_rect_1 = len(out)

# ---------------- 2. connect
S2 = S1_end + 14
cw, cg = 180, 20
chain_items = [
    ("path", "브라우저 콘솔", ["사용자가 화면에서", "버튼을 누른다"]),
    ("path", "Cognito 로그인", ["Pre-Token Lambda가", "custom:customer_id를", "access token에 복사"]),
    ("path", "HTTP API 주소", ["`https://<id>.execute-", "`api.us-east-1.amazon", "`aws.com (VPC 아님)"]),
    ("path", "JWT 검사", ["서명·발급자·audience", "확인 (CognitoJwt)"]),
    ("path", "Route 찾기", ["'POST /assessments'", "같은 메서드+경로 틀", "33개 중 하나"]),
    ("path", "Integration", ["AWS_PROXY: 요청을", "그대로 이벤트로 바꿔", "Lambda에 넘김"]),
    ("path", "호출 허락 확인", ["AllowHttpApiInvoke", "→ Lambda 실행"]),
]
chain = [card(X0 + i * (cw + cg), S2 + 16, cw, k, ti, ln, chr(97 + i)) for i, (k, ti, ln) in enumerate(chain_items)]
hchain(chain, S2 + 52)
stop1 = card(chain[3][0] - 60, chain[3][3] + 34, 300, "stop", "토큰이 없거나 틀리면 → 401", [
    "Lambda는 실행되지 않는다",
    "→ 이 로그 그룹엔 아무것도 남지 않는다",
    "(API Gateway 액세스 로그도 꺼져 있음)",
])
stop2 = card(chain[4][0] + 60, chain[4][3] + 34, 260, "stop", "없는 경로 → 404", [
    "Gateway가 바로 응답",
    "역시 Lambda 로그 없음",
])
arrow([(chain[3][0] + 90, chain[3][3]), (chain[3][0] + 90, stop1[1])], C["stop"][0], True)
arrow([(chain[4][0] + 120, chain[4][3]), (chain[4][0] + 120, stop2[1])], C["stop"][0], True)
S2_end = max(stop1[3], stop2[3]) + 16

# ---------------- 3. use
S3 = S2_end + 14
u1 = card(X0, S3 + 16, 270, "lambda", "실행 환경 고르기", [
    "!쉬는 환경이 있으면 재사용 (웜)",
    "!없으면 새로 만든다 (콜드)",
    "  코드 ZIP 내려받기 → Python 시작",
    "  → 모듈 import (보통 수 초)",
    "한동안 요청이 없으면 환경은 정리됨",
    "동시에 오면 환경이 여러 개 뜸",
], "1")
u2 = card(u1[2] + 22, S3 + 16, 280, "lambda", "lambda_handler 시작", [
    "!configure_logging()",
    "  로거 출력 형식을 JSON 한 줄로",
    "  boto3 등 라이브러리는 WARNING 이상만",
    "  X-Ray 하위 구간 기록 켜기",
    "!log_context(request_id)",
    "  API Gateway 요청 ID를 이후 모든 줄에",
], "2")
u3 = card(u2[2] + 22, S3 + 16, 300, "lambda", "JobHttpHandler.handle(event)", [
    "· 메서드·경로·본문 읽기",
    "· 토큰 claim → Principal",
    "  (고객 ID · 역할)",
    "· 역할 권한 확인 (403)",
    "· 경로별 서비스 호출 (아래)",
    "· 4xx: 오류 줄 없음 (요약 줄만)",
    "!· 5xx: 원인을 ERROR로 기록",
], "3")
u4 = card(u3[2] + 22, S3 + 16, 250, "log", "요약 한 줄 남기기", [
    "!_log_request()",
    "응답 직후, 요청마다 1번",
    "route 틀 · 상태 코드 · 걸린 시간",
    "작업을 만든 응답이면 job_id도",
], "4")
u5 = card(u4[2] + 22, S3 + 16, X1 - u4[2] - 22, "path", "응답 반환", [
    "statusCode + JSON",
    "→ API Gateway",
    "→ 브라우저",
    "!환경은 다음 요청을",
    "!위해 잠시 남는다",
], "5")
hchain([u1, u2, u3, u4, u5], S3 + 52)
sy = max(u1[3], u2[3], u3[3], u4[3]) + 34
svc = [
    ("DynamoDB 메타 테이블", ["조회 · Job·Outbox 기록", "(트랜잭션)"]),
    ("SQS 큐 4개", ["작업 메시지 보내기", "+ job_id · X-Ray 헤더"]),
    ("S3 Artifact 버킷", ["정책 문서 업로드·조회", "customers/<고객>/…"]),
    ("Cognito UserPool", ["관리자 사용자 관리", "(GET·POST·DELETE)"]),
    ("Bedrock Claude Haiku", ["POST /orchestrate", "대화 의도 분류"]),
    ("Secrets Manager", ["배포 commit 확인용", "GitHub 토큰 (선택)"]),
]
sw, sg = 214, 19
svcs = [card(X0 + i * (sw + sg), sy, sw, "aws", ti, ln) for i, (ti, ln) in enumerate(svc)]
bus_y = sy - 16
arrow([(u3[0] + 150, u3[3]), (u3[0] + 150, bus_y)], C["aws"][0])
out.append(f'<path d="M{svcs[0][0] + 107},{bus_y} L{svcs[-1][0] + 107},{bus_y}" stroke="{C["aws"][0]}" stroke-width="2"/>')
for s in svcs:
    arrow([(s[0] + 107, bus_y), (s[0] + 107, s[1])], C["aws"][0])
note = card(X0, svcs[0][3] + 12, X1 - X0, "none", "SQS 다음은 Worker Lambda의 일 (이 그림 밖)", [
    "보내기가 실패해도 Outbox에 남아 outbox-sweeper Lambda(1분마다)가 다시 보낸다.  메시지에 실린 job_id·X-Ray 헤더로 Worker의 로그·추적과 이어진다.",
])
S3_end = note[3] + 16

# ---------------- 4. logs
S4 = S3_end + 14
tx0, tw = X0, 960
out.append(f'<rect x="{tx0}" y="{S4 + 16}" width="{tw}" height="34" rx="8" fill="#111827"/>')
cols = [(tx0 + 12, "언제"), (tx0 + 150, "누가 쓰나"), (tx0 + 270, "실제 모양 (ID는 가림)")]
for x, name in cols:
    t(x, S4 + 38, name, 13, 700, "#FFFFFF")
rows = [
    ("새 환경일 때만", "Lambda", ["INIT_START Runtime Version: python:3.12…"], "deploy"),
    ("요청마다", "Lambda", ["START RequestId: <id> Version: $LATEST"], "deploy"),
    ("/orchestrate일 때", "코드 (EMF)", ['{"BedrockInvocations":1,"BedrockLatency":2464.2,"BedrockInputTokens":…,', ' "Role":"PARENT","_aws":{"CloudWatchMetrics":[…Namespace Govlens…]}}'], "trace"),
    ("5xx일 때만", "코드 ERROR", ['{"level":"ERROR","logger":"governance.api","message":"unhandled API failure:', ' <예외 종류>: <메시지>","error_type":…,"stack":"파일:줄 함수 <- …"}'], "stop"),
    ("사용자 관리 일부", "코드 WARNING", ['{"level":"WARNING","logger":"governance.users",', ' "message":"could not discard half-created user: <오류 코드>"}'], "deploy"),
    ("요청마다 (응답 직후)", "코드 INFO", ['{"ts":"…","level":"INFO","logger":"governance.api","message":"api request', ' route=POST /assessments status=202 duration_ms=4567","request_id":"…",', ' "job_id":"job-…","trace_id":"1-…"}'], "log"),
    ("요청마다", "Lambda", ["END RequestId: <id>"], "deploy"),
    ("요청마다", "Lambda", ["REPORT RequestId: <id>  Duration: 4586 ms  Billed Duration: 4587 ms", "Memory Size: 128 MB  Max Memory Used: 112 MB  [Init Duration: 691 ms ← 콜드만]", "XRAY TraceId: 1-…  Sampled: true"], "deploy"),
    ("코드 밖 실패 (드묾)", "Lambda", ["Task timed out after 30.00 seconds  (30초 초과 · 메모리 부족 등)"], "stop"),
]
ry = S4 + 56
for when, who, lines, kind in rows:
    h = 14 + 17 * len(lines)
    stroke, fill = C[kind]
    out.append(f'<rect x="{tx0}" y="{ry}" width="{tw}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.2"/>')
    t(tx0 + 12, ry + 20, when, 12.2, 700)
    t(tx0 + 150, ry + 20, who, 12.2, 600, stroke)
    for i, line in enumerate(lines):
        t(tx0 + 270, ry + 20 + i * 17, line, 11.2, 400, INK, mono=True)
    ry += h + 6
table_end = ry
t(tx0, table_end + 14, "샌드박스 2026-12-04 기준 최근 30일 실측: 요약 INFO 441줄 · ERROR 4줄 · EMF 2줄 · 스트림 21개 (21개 중 16개에 여러 API가 섞여 있음)", 12, 600, SUB)

px = tx0 + tw + 24
pw = X1 - px
steps = [
    ("log", "① 코드가 로그를 부른다", ["logging.getLogger(\"governance.api\")", ".info(…) / .exception(…)", "EMF는 metrics.py가 stdout에 직접 씀"]),
    ("log", "② JSON 한 줄로 바뀐다", ["Lambda가 미리 붙여 둔 루트 handler +", "JsonLogFormatter (고정 필드만)", "+ 지금 컨텍스트의 request_id·job_id", "+ X-Ray trace_id"]),
    ("log", "③ Lambda가 모은다", ["코드 줄 + Lambda 줄(START·END·", "REPORT 등)을 실행 환경별로"]),
    ("log", "④ 로그 그룹 → 스트림", ["LoggingConfig이 가리키는 그룹", "스트림 = 실행 환경 하나", "`2026/12/03/govlens-sandbox-api", "`  [$LATEST]<환경 ID>", "30일 뒤 자동 삭제"]),
    ("trace", "⑤ EMF 줄은 지표로도", ["'_aws'가 있는 줄은 CloudWatch가", "Govlens 지표(BedrockLatency 등)로 변환"]),
]
yy = S4 + 16
prev = None
for kind, title, lines in steps:
    b = card(px, yy, pw, kind, title, lines, gap=17)
    if prev:
        arrow([(px + pw / 2, prev[3]), (px + pw / 2, b[1])], C["log"][0])
    prev = b
    yy = b[3] + 14
fy = max(table_end + 30, yy)
fields = card(X0, fy, 680, "log", "요약 줄의 필드", [
    "!ts · level · logger · message   항상",
    "  message = route 틀(경로 안 ID 값은 없음) · status · duration_ms",
    "!request_id   API Gateway 요청 ID (없으면 Lambda 요청 ID)",
    "!job_id   평가·조치·배포처럼 작업을 만든 응답에만 → Worker 로그와 연결",
    "!trace_id   X-Ray에서 같은 요청 찾기",
    "!error_type · stack   예외일 때만 (파일:줄 함수, 소스 코드 줄은 없음)",
], gap=18)
nolog = card(X0 + 700, fy, X1 - X0 - 700, "none", "일부러 남기지 않는 것", [
    "· 요청·응답 본문, 쿼리 문자열, 로그인 토큰",
    "· 경로 안의 실제 ID (route는 틀만)",
    "· logger에 extra=로 넘긴 임의 필드 (formatter가 버림)",
    "· 정책 원문·Prompt·IaC (message는 1000자에서 자름, stack은 2000자)",
    "· boto3·botocore·urllib3 DEBUG/INFO (본문이 섞일 수 있어 WARNING부터)",
], gap=18)
S4_end = max(fields[3], nolog[3]) + 16

# ---------------- 5. links
S5 = S4_end + 14
k1 = card(X0, S5 + 16, 440, "trace", "X-Ray 추적", [
    "!함수 구간: Lambda가 자동 (Active)",
    "!하위 구간: tracing.py가 직접",
    "  AWS 호출 → 서비스·동작·리전·상태만",
    "  HTTP 호출 → 메서드·호스트·상태만",
    "  UDP로 X-Ray daemon에 보냄 (표본일 때만)",
    "SQS 메시지에 AWSTraceHeader → Worker 추적과 링크",
], gap=18)
k2 = card(k1[2] + 20, S5 + 16, 440, "deploy", "자동으로 생기는 Lambda 기본 지표", [
    "!AWS/Lambda 네임스페이스 (설정 없음, 무료)",
    "Invocations · Errors · Duration · Throttles",
    "ConcurrentExecutions 등",
    "Errors는 'Lambda 실행 실패'만 센다",
    "  → 코드가 500을 응답한 것은 Errors가 아니다",
], gap=18)
k3 = card(k2[2] + 20, S5 + 16, X1 - k2[2] - 20, "none", "없음·꺼짐 (지금 상태)", [
    "· API Gateway 액세스 로그 (막힌 요청 기록)",
    "· 이 로그 그룹의 메트릭 필터 · 구독 필터",
    "· API Lambda 알람 (알람 16개는 Worker·큐)",
    "· 메모리 설정 (기본 128MB, 최대 사용 112MB)",
], gap=18)
S5_end = max(k1[3], k2[3], k3[3]) + 16
H = S5_end + 24

# section bands go under everything: build them and prepend
bands = []
out_main = out
out = bands
section(S1, S1_end, "1", "만들어지는\n과정", "배포할 때\n한 번")
section(S2, S2_end, "2", "연결\n(요청 경로)", "요청마다\nLambda 앞")
section(S3, S3_end, "3", "사용\n(Lambda 안)", "요청마다")
section(S4, S4_end, "4", "로그", "언제·누가\n무엇을·어떻게")
section(S5, S5_end, "5", "이어지는 것\n없는 것", "관측 전체")
out = out_main
body = "\n".join(bands + out)
svg = (
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">\n<defs>\n'
    + "".join(
        f'<marker id="{k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>\n'
        for k, c in (("k", INK), ("o", C["log"][0]), ("p", C["trace"][0]), ("r", C["stop"][0]), ("c", C["aws"][0])))
    + f'</defs>\n<rect width="{W}" height="{H}" fill="#FFFFFF"/>\n{body}\n</svg>\n'
)
Path(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PATH).write_text(svg, encoding="utf-8")
