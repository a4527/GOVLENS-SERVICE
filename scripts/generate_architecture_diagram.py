"""Generate docs/design/architecture/architecture.svg (README architecture diagram).

Draws the target (completed) architecture described in docs/DESIGN.md, not only what
infrastructure/cloudformation/platform-foundation.yaml deploys today. Icons are simplified
glyphs in AWS category colours, not the official AWS icon set.

This is the structure view (C4 Container, summarised) for the README: what the system is made
of and who calls whom. Step order and per-step store reads/writes live in the DESIGN.md
"Closed-loop flow" sequence diagram, and stacks/IAM/secrets/audit live in
docs/design/architecture/C4-DEPLOYMENT.md, so this picture keeps one line to the state band.

Layout rule: each workflow lane keeps its own integration on the same row (straight lines),
Bedrock and the Policy Context Tool hang from one vertical line each, and connections of the
target structure that are not deployed yet carry a "planned" marker.

Role model names are read from the approved Model Profiles (fixtures/m1/*_model_profile.json
and the Policy Authoring IAM allow-list in platform-foundation.yaml), not typed here.
tests/unit/test_architecture_diagram.py fails when the committed SVG drifts from this output.

    python scripts/generate_architecture_diagram.py [output.svg]
"""

import json
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[1]

# Display names for approved Bedrock model IDs. An unknown ID stops generation so the
# picture never shows a model nobody named.
MODEL_NAMES = {
    "amazon.nova-lite-v1:0": "Nova Lite",
    "us.anthropic.claude-sonnet-4-5-20250929-v1:0": "Claude Sonnet 4.5",
}


def approved_models() -> dict[str, str]:
    """Return the display name of each role's currently approved model."""
    ids = {}
    for role in ("parent", "assessment", "remediation"):
        profile = REPO / "fixtures" / "m1" / f"{role}_model_profile.json"
        ids[role] = json.loads(profile.read_text(encoding="utf-8"))["model_id"]
    template = (REPO / "infrastructure/cloudformation/platform-foundation.yaml").read_text(
        encoding="utf-8"
    )
    match = re.search(
        r"PolicyName: PolicyAuthoringApprovedModel\b.*?foundation-model/([\w.:-]+)\"",
        template,
        re.S,
    )
    if match is None:
        raise SystemExit("Policy Authoring model allow-list not found in platform-foundation.yaml")
    ids["policy_authoring"] = match.group(1)
    unknown = sorted({m for m in ids.values() if m not in MODEL_NAMES})
    if unknown:
        raise SystemExit(f"add a display name to MODEL_NAMES for: {', '.join(unknown)}")
    return {role: MODEL_NAMES[m] for role, m in ids.items()}


MODELS = approved_models()

FONT = "Inter, 'Segoe UI', 'Helvetica Neue', Helvetica, Arial, sans-serif"
INK = "#1F2937"
MUTED = "#4B5563"
out: list[str] = []


def add(s: str) -> None:
    out.append(s)


def text(x, y, s, size=12, weight=400, fill=INK, anchor="middle", italic=False):
    style = ' font-style="italic"' if italic else ""
    add(
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
        f'text-anchor="{anchor}"{style}>{escape(s)}</text>'
    )


def lines(x, y, rows, size=12, gap=15, anchor="middle"):
    for i, row in enumerate(rows):
        if isinstance(row, tuple):
            s, weight, fill = row
        else:
            s, weight, fill = row, 400, MUTED
        text(x, y + i * gap, s, size=size, weight=weight, fill=fill, anchor=anchor)


def box(x, y, w, h, stroke, fill="none", dash=None, r=14, sw=2):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    add(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="{sw}"{d}/>'
    )


def path(d, stroke=INK, sw=1.6, dash=None, marker="arrow", fill="none"):
    da = f' stroke-dasharray="{dash}"' if dash else ""
    mk = f' marker-end="url(#{marker})"' if marker else ""
    add(f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{da}{mk}/>')


# ---------------------------------------------------------------- icons
COL = {
    "lambda": "#ED7100",
    "sqs": "#E7157B",
    "cognito": "#DD344C",
    "apigw": "#8C4FFF",
    "bedrock": "#01A88D",
    "dynamodb": "#2E73B8",
    "s3": "#7AA116",
    "mgmt": "#E7157B",
    "github": "#24292F",
}


def tile(cx, cy, s, color):
    add(
        f'<rect x="{cx - s / 2}" y="{cy - s / 2}" width="{s}" height="{s}" rx="{s * 0.16}" '
        f'fill="{color}"/>'
    )


def g_open(cx, cy, s):
    # glyph coordinates are drawn in a 0..100 box centred on the tile
    k = s / 100
    add(
        f'<g transform="translate({cx - 50 * k},{cy - 50 * k}) scale({k})" fill="none" '
        f'stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">'
    )


def g_close():
    add("</g>")


def icon(kind, cx, cy, s=64):
    if kind == "user":
        add(
            f'<g fill="none" stroke="{INK}" stroke-width="2.2">'
            f'<circle cx="{cx}" cy="{cy - 14}" r="13"/>'
            f'<path d="M{cx - 26},{cy + 26} C{cx - 26},{cy + 2} {cx + 26},{cy + 2} {cx + 26},{cy + 26}"/>'
            "</g>"
        )
        return
    if kind == "react":
        add('<g fill="none" stroke="#6D4AFF" stroke-width="3">')
        for a in (0, 60, 120):
            add(f'<ellipse cx="{cx}" cy="{cy}" rx="32" ry="12" transform="rotate({a} {cx} {cy})"/>')
        add(f'<circle cx="{cx}" cy="{cy}" r="6" fill="#6D4AFF"/></g>')
        return
    color = {
        "lambda": COL["lambda"],
        "sqs": COL["sqs"],
        "dlq": COL["sqs"],
        "cognito": COL["cognito"],
        "apigw": COL["apigw"],
        "bedrock": COL["bedrock"],
        "dynamodb": COL["dynamodb"],
        "s3": COL["s3"],
        "cloudtrail": COL["mgmt"],
        "eventbridge": COL["mgmt"],
        "tool": COL["mgmt"],
        "github": COL["github"],
        "repo": COL["github"],
        "actions": COL["github"],
        "ec2": COL["lambda"],
        "rds": COL["dynamodb"],
        "alb": COL["apigw"],
        "s3s": COL["s3"],
        "cloudwatch": COL["mgmt"],
        "secrets": COL["cognito"],
    }[kind]
    tile(cx, cy, s, color)
    g_open(cx, cy, s)
    if kind == "lambda":
        add('<path d="M30,80 L50,42 M38,22 L48,22 L72,80 L82,80" stroke-width="7"/>')
    elif kind in ("sqs", "dlq"):
        add('<rect x="24" y="32" width="52" height="36" rx="4"/><path d="M24,34 L50,54 L76,34"/>')
        if kind == "dlq":
            add('<path d="M64,62 L80,78 M80,62 L64,78" stroke="#fff"/>')
    elif kind == "cognito":
        add(
            '<circle cx="50" cy="36" r="12"/><path d="M26,76 C26,54 74,54 74,76"/>'
            '<path d="M60,70 L68,78 L82,62" stroke-width="6"/>'
        )
    elif kind == "apigw":
        add('<path d="M40,30 L22,50 L40,70 M60,30 L78,50 L60,70 M55,24 L45,76"/>')
    elif kind == "bedrock":
        add(
            '<circle cx="50" cy="50" r="9"/><circle cx="24" cy="28" r="6"/>'
            '<circle cx="76" cy="28" r="6"/><circle cx="24" cy="72" r="6"/>'
            '<circle cx="76" cy="72" r="6"/>'
            '<path d="M29,32 L43,44 M71,32 L57,44 M29,68 L43,56 M71,68 L57,56"/>'
        )
    elif kind in ("dynamodb", "rds"):
        add(
            '<ellipse cx="50" cy="28" rx="24" ry="8"/>'
            '<path d="M26,28 L26,72 C26,82 74,82 74,72 L74,28"/>'
            '<path d="M26,43 C26,53 74,53 74,43 M26,58 C26,68 74,68 74,58"/>'
        )
        if kind == "dynamodb":
            add('<path d="M58,40 L50,54 L60,54 L52,68" stroke-width="4"/>')
    elif kind in ("s3", "s3s"):
        add(
            '<ellipse cx="50" cy="30" rx="26" ry="8"/>'
            '<path d="M24,30 L32,74 C34,82 66,82 68,74 L76,30"/>'
        )
    elif kind == "cloudtrail":
        add(
            '<path d="M22,30 L60,30 M22,50 L52,50 M22,70 L44,70"/>'
            '<circle cx="66" cy="62" r="12"/><path d="M75,71 L84,80"/>'
        )
    elif kind == "eventbridge":
        add(
            '<circle cx="50" cy="50" r="10"/>'
            '<circle cx="50" cy="18" r="6"/><circle cx="80" cy="64" r="6"/>'
            '<circle cx="20" cy="64" r="6"/>'
            '<path d="M50,24 L50,40 M75,61 L59,54 M25,61 L41,54"/>'
        )
    elif kind == "tool":
        add(
            '<path d="M44,22 L68,34 L68,60 L44,72 L20,60 L20,34 Z M20,34 L44,46 L68,34 M44,46 L44,72"/>'
            '<circle cx="70" cy="68" r="10"/><path d="M77,75 L85,83"/>'
        )
    elif kind == "github":
        # GitHub App: puzzle-ish plug
        add(
            '<rect x="26" y="40" width="48" height="36" rx="5"/>'
            '<path d="M38,40 L38,24 M62,40 L62,24 M50,76 L50,86"/>'
        )
    elif kind == "repo":
        add(
            '<path d="M28,20 L68,20 C72,20 74,22 74,26 L74,80 L34,80 C30,80 28,78 28,74 Z"/>'
            '<path d="M28,70 C28,66 30,64 34,64 L74,64 M40,34 L62,34 M40,46 L56,46"/>'
        )
    elif kind == "actions":
        add(
            '<circle cx="26" cy="28" r="8"/><circle cx="26" cy="72" r="8"/>'
            '<circle cx="70" cy="50" r="8"/>'
            '<path d="M26,36 L26,64 M34,28 C54,28 54,50 62,50 M34,72 C54,72 54,50 62,50"/>'
        )
    elif kind == "ec2":
        add(
            '<rect x="30" y="30" width="40" height="40" rx="3"/>'
            '<path d="M40,30 L40,18 M50,30 L50,18 M60,30 L60,18 M40,70 L40,82 M50,70 L50,82 '
            "M60,70 L60,82 M30,40 L18,40 M30,50 L18,50 M30,60 L18,60 M70,40 L82,40 "
            'M70,50 L82,50 M70,60 L82,60"/>'
        )
    elif kind == "cloudwatch":
        add(
            '<path d="M22,24 L22,78 L80,78"/>'
            '<path d="M30,64 L44,46 L56,56 L74,32" stroke-width="6"/>'
        )
    elif kind == "secrets":
        add(
            '<rect x="28" y="46" width="44" height="34" rx="4"/>'
            '<path d="M36,46 L36,36 C36,18 64,18 64,36 L64,46"/>'
            '<path d="M50,58 L50,68"/>'
        )
    elif kind == "alb":
        add(
            '<circle cx="50" cy="50" r="28"/><circle cx="50" cy="34" r="5"/>'
            '<circle cx="34" cy="62" r="5"/><circle cx="66" cy="62" r="5"/>'
            '<path d="M50,39 L50,50 L34,57 M50,50 L66,57"/>'
        )
    g_close()


def node(kind, cx, cy, label_rows, s=64, gap=15, size=12):
    icon(kind, cx, cy, s)
    lines(cx, cy + s / 2 + 18, label_rows, size=size, gap=gap)


# ---------------------------------------------------------------- line styles
SYNC = INK
ASYNC = "#7C3AED"  # message / event
DLQ_RED = "#DC2626"
READ = "#16A34A"  # read-only access to the customer workload
WRITE = "#EA580C"  # approved apply: the only write path
C_MODEL = COL["bedrock"]
C_POLICY = "#0E7490"
MARK: dict[str, str] = {}


def marker_id(color: str) -> str:
    return MARK.setdefault(color, f"m{len(MARK)}")


def route(pts, color=SYNC, sw=1.8, dash=None, end=True, start=False, halo=False):
    """Orthogonal polyline. `halo` paints a white gap where it crosses earlier lines."""
    d = "M" + " L".join(f"{x},{y}" for x, y in pts)
    if halo:
        add(f'<path d="{d}" fill="none" stroke="#FFFFFF" stroke-width="{sw + 6}"/>')
    da = f' stroke-dasharray="{dash}"' if dash else ""
    m = ""
    if end:
        m += f' marker-end="url(#{marker_id(color)})"'
    if start:
        m += f' marker-start="url(#{marker_id(color)})"'
    add(
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
        f'stroke-linejoin="round"{da}{m}/>'
    )


def dot(x, y, color=SYNC):
    add(f'<circle cx="{x}" cy="{y}" r="4" fill="{color}"/>')


def tag(x, y, s, size=12, fill=MUTED, anchor="middle", weight=500):
    """Line label on a white backing so it stays legible over lines."""
    w = len(s) * size * 0.56 + 8
    x0 = {"middle": x - w / 2, "start": x - 4, "end": x - w + 4}[anchor]
    add(f'<rect x="{x0}" y="{y - size}" width="{w}" height="{size + 5}" fill="#FFFFFF"/>')
    text(x, y, s, size=size, weight=weight, fill=fill, anchor=anchor)


def label(cx, y, rows, size=14, anchor="middle"):
    for i, r in enumerate(rows):
        text(
            cx,
            y + i * (size + 3),
            r,
            size=size if i == 0 else size - 1.5,
            weight=700 if i == 0 else 400,
            fill=INK if i == 0 else MUTED,
            anchor=anchor,
        )


def group(x, y, w, h, color, title, fill):
    box(x, y, w, h, color, fill=fill, r=16, sw=2)
    text(x + 16, y - 12, title, size=19, weight=800, fill=color, anchor="start")


def policy_icon(cx, cy, s):
    tile(cx, cy, s, C_POLICY)
    g_open(cx, cy, s)
    add(
        '<path d="M30,20 L62,20 L74,32 L74,80 L30,80 Z M62,20 L62,32 L74,32 M40,48 L64,48 M40,62 L64,62"/>'
    )
    g_close()


# ---------------------------------------------------------------- planned marker
PLANNED = "#6B7280"


def diamond(x, y, r=5):
    """Hollow diamond: target-structure connection that is not deployed yet."""
    add(
        f'<path d="M{x},{y - r} L{x + r},{y} L{x},{y + r} L{x - r},{y} Z" fill="#FFFFFF" '
        f'stroke="{PLANNED}" stroke-width="1.6"/>'
    )


def planned(x, y):
    """'planned' pill placed beside a line that is part of the target but not deployed."""
    add(
        f'<rect x="{x}" y="{y - 12}" width="70" height="17" rx="8.5" fill="#F3F4F6" '
        f'stroke="{PLANNED}" stroke-width="1" stroke-dasharray="3 2"/>'
    )
    diamond(x + 11, y - 3.5, 4)
    text(x + 20, y + 1, "planned", size=11, weight=600, fill=PLANNED, anchor="start")


STEP = "#111827"


def step(x, y, n, r=11):
    """Closed-loop step badge (1-5) placed where that step happens."""
    add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{STEP}"/>')
    text(x, y + 4.5, str(n), size=r * 1.15, weight=800, fill="#FFFFFF")


# ---------------------------------------------------------------- layout
W, H = 1660, 930
body_start = len(out)
R0 = 140  # Parent Router / AI row
R1, R2, R3, R4 = 320, 460, 600, 740  # workflow lanes
R5 = 862  # apply completion row
LANE_H = 116
G2_BOTTOM = 905  # bottom of groups ② and ⑤
QX, WX, BUS = 700, 880, 630

# ================================================================ ① edge & identity
group(20, 70, 300, 410, "#2563EB", "EDGE & IDENTITY", "#F5F9FF")
icon("user", 75, 150)
label(75, 200, ["User"])
icon("react", 230, 152)
label(200, 96, ["React SPA", "CloudFront + S3"])
icon("cognito", 75, 400, 56)
label(75, 446, ["Cognito"])
icon("apigw", 230, 400, 56)
label(230, 446, ["API Gateway", "JWT authorizer"])
route([(108, 150), (195, 150)])
route([(215, 184), (215, 262), (75, 262), (75, 368)])
tag(132, 255, "sign-in → JWT", size=11.5)
route([(245, 184), (245, 368)])
tag(254, 300, "JWT", anchor="start", size=11.5)
route([(200, 400), (106, 400)], color=MUTED, dash="5 4", sw=1.5)
tag(153, 392, "verify", size=11.5)

# ================================================================ ② API & async workflow
group(345, 70, 610, G2_BOTTOM - 70, "#7C3AED", "API & ASYNC WORKFLOW", "#FBFAFF")

# API Lambda: one function, two roles
box(378, 88, 222, 418, "#A78BFA", fill="#FFFFFF", r=12, sw=1.6, dash="6 4")
text(489, 110, "API Lambda (one function)", size=13, weight=700, fill="#6D28D9")
icon("lambda", 430, R0 + 10, 56)
label(430, R0 + 58, ["Parent Router", "LangGraph", "Q&A · proposal"], size=13.5)
icon("lambda", 430, 400, 56)
label(430, 448, ["Domain API", "scope check", "Job + Outbox"], size=13.5)

# API Gateway -> Domain API (explicit) / Parent Router (/orchestrate)
route([(262, 400), (400, 400)])
tag(325, 392, "explicit", size=11.5)
route([(300, 400), (300, 166), (400, 166)])
dot(300, 400)
tag(346, 158, "/orchestrate", size=11.5)
# Parent Router -> SPA: a proposal only; the user confirms and the SPA sends an explicit request
route([(400, 134), (266, 134)], color=MUTED, dash="5 4", sw=1.5)
tag(322, 112, "proposal only", size=11)
tag(322, 127, "→ user confirms", size=11)

# Outbox Sweeper (scheduled re-send of undelivered tasks), between lanes 3 and 4
SWEEP = 652
icon("lambda", 430, SWEEP, 50)
label(380, SWEEP - 52, ["Outbox Sweeper", "re-sends undelivered tasks"], size=13.5, anchor="start")
icon("eventbridge", 430, SWEEP + 128, 40)
label(462, SWEEP + 124, ["EventBridge", "schedule · 1 min"], size=13.5, anchor="start")
route([(430, SWEEP + 106), (430, SWEEP + 27)], color=ASYNC, dash="6 4")

# lanes. The model name is each role's currently approved Model Profile (see MODELS).
LANES = [
    (R1, "POLICY AUTHORING", "#0E7490", "#ECFEFF", MODELS["policy_authoring"]),
    (R2, "ASSESSMENT", "#1D4ED8", "#EFF6FF", MODELS["assessment"]),
    (R3, "REMEDIATION", "#15803D", "#F0FDF4", MODELS["remediation"]),
    (R4, "DEPLOYMENT", "#C2410C", "#FFF7ED", None),
]
for n, (r, name, ink, fill, model) in enumerate(LANES, start=1):
    box(652, r - LANE_H / 2, 290, LANE_H, ink, fill=fill, r=10, sw=1.2)
    step(672, r - LANE_H / 2 + 15, n)
    text(690, r - LANE_H / 2 + 19, name, size=12.5, weight=800, fill=ink, anchor="start")
    icon("sqs", QX, r, 52)
    icon("dlq", 748, r + 38, 24)
    text(765, r + 42, "DLQ", size=11.5, weight=700, fill=DLQ_RED, anchor="start")
    route([(QX + 8, r + 26), (QX + 8, r + 38), (734, r + 38)], color=DLQ_RED, dash="3 2", sw=1.4)
    route([(QX + 26, r), (WX - 30, r)], color=ASYNC, dash="6 4")
    icon("lambda", WX, r, 56)
    text(
        934,
        r - 36,
        model or "no model",
        size=11.5,
        weight=700,
        fill=C_MODEL if model else MUTED,
        anchor="end",
    )

text(QX, R1 - 74, "SQS queue", size=13, weight=700, fill=MUTED)
text(WX, R1 - 74, "Worker Lambda", size=13, weight=700, fill=MUTED)

# Domain API + Outbox Sweeper -> every workflow queue (WorkflowTask)
route([(BUS, R1), (BUS, R4)], color=ASYNC, dash="6 4", end=False)
for r in (R1, R2, R3, R4):
    route([(BUS, r), (QX - 28, r)], color=ASYNC, dash="6 4")
route([(458, 400), (BUS, 400)], color=ASYNC, dash="6 4", end=False)
route([(455, SWEEP), (BUS, SWEEP)], color=ASYNC, dash="6 4", end=False)
for y in (400, SWEEP, R2, R3):
    dot(BUS, y, ASYNC)
tag(545, 392, "WorkflowTask", fill=ASYNC, size=11.5)

# Apply Completion: EventBridge rule -> Deployment SQS (APPLY_COMPLETED)
icon("lambda", WX, R5, 48)
text(WX, R5 - 32, "Apply Completion", size=13, weight=700)
route([(WX - 26, R5), (QX - 10, R5), (QX - 10, R4 + 27)], color=ASYNC, dash="6 4")
tag(780, R5 - 8, "APPLY_COMPLETED", fill=ASYNC, size=11)

# Deployment Worker -> Assessment SQS: Post-Deploy re-assessment closes the loop
GAP34, GAP23 = (R3 + R4) / 2, (R2 + R3) / 2
route(
    [
        (WX - 20, R4 - 28),
        (WX - 20, GAP34),
        (805, GAP34),
        (805, GAP23),
        (QX - 10, GAP23),
        (QX - 10, R2 + 27),
    ],
    color=ASYNC,
    dash="6 4",
    halo=True,
)
step(822, R3 + 42, 5, r=9)
tag(836, R3 + 40, "re-assess", fill=ASYNC, size=11.5, anchor="start", weight=700)
tag(836, R3 + 53, "post-deploy", fill=ASYNC, size=11, anchor="start")

# ================================================================ ③ AI & tool (top)
group(975, 70, 237, 170, C_MODEL, "AI & TOOL", "#F0FDFA")
TX, BX = 1054, 1162  # Policy Context Tool / Bedrock x (also their spine x)
icon("tool", TX, R0 - 10, 48)
label(TX, R0 + 34, ["Policy Context Tool", "Profile Rules only"], size=12.5)
icon("bedrock", BX, R0 - 10, 48)
label(BX, R0 + 34, ["Bedrock", "1 profile per role"], size=12.5)
# Parent Router -> Policy Context Tool, and -> Bedrock over the top
route([(458, R0 - 10), (TX - 26, R0 - 10)], color=C_POLICY)
route([(990, R0 - 10), (990, 92), (BX, 92), (BX, R0 - 36)], color=C_MODEL)
dot(990, R0 - 10, C_POLICY)
tag(1096, 97, MODELS["parent"], fill=C_MODEL, size=11, weight=700)

# Workers -> Bedrock (Authoring, Assessment, Remediation; Deployment uses no model)
route([(BX, R3 - 14), (BX, 242)], color=C_MODEL)
for r in (R1, R2, R3):
    route([(WX + 28, r - 14), (BX, r - 14)], color=C_MODEL, end=False, halo=True)
for r in (R1, R2):
    dot(BX, r - 14, C_MODEL)
# Assessment -> Policy Context Tool (approved Rules of the pinned Profile version)
route([(WX + 28, R2 - 24), (TX, R2 - 24), (TX, 242)], color=C_POLICY, halo=True)

# ================================================================ ⑤ deployment integration & customer
group(1222, 400, 418, G2_BOTTOM - 400, "#0F766E", "INTEGRATION & CUSTOMER", "#F7FDFC")
IX = 1330
BW, BH = 196, 48
icon("tool", IX, R2 - 6, 48)
label(IX, R2 + 36, ["AWS Resource Tool", "read-only AssumeRole"], size=12.5)
route([(WX + 28, R2 + 8), (IX - 28, R2 + 8)], halo=True)

REPO_Y = (R3 + R4) / 2
for cy, kind, title, sub in (
    (R3, "github", "GitHub App", "branch · commit · PR"),
    (REPO_Y, "repo", "Terraform Repo", "customer IaC"),
    (R4, "actions", "GitHub Actions", "OIDC plan / apply"),
):
    box(IX - BW / 2, cy - BH / 2, BW, BH, "#9CA3AF", fill="#FFFFFF", r=8, sw=1.4)
    icon(kind, IX - BW / 2 + 24, cy, 32)
    text(IX - BW / 2 + 46, cy - 3, title, size=13, weight=700, anchor="start")
    text(IX - BW / 2 + 46, cy + 13, sub, size=11, fill=MUTED, anchor="start")
route([(IX, R3 + 24), (IX, REPO_Y - 25)])
route([(IX, REPO_Y + 24), (IX, R4 - 25)])
route([(WX + 28, R3 + 10), (IX - BW / 2, R3 + 10)], halo=True)
route([(WX + 28, R4 + 10), (IX - BW / 2, R4 + 10)], start=True, halo=True)
tag(1040, R4 + 2, "dispatch · re-read run", size=11.5)
# Assessment reads the customer IaC (GET only) for the IAC perspective
route(
    [(WX + 28, R2 + 20), (1208, R2 + 20), (1208, REPO_Y), (IX - BW / 2, REPO_Y)],
    color=READ,
    dash="2 4",
    sw=2.4,
    halo=True,
)
tag(1166, R2 + 36, "IaC read", fill=READ, size=11, weight=700)

# Actions -> EventBridge -> Apply Completion. The rule and Lambda are deployed; the apply
# workflow does not publish the completion event yet (ci/terraform/terraform-apply.yml).
icon("eventbridge", IX, R5, 44)
text(IX + 30, R5 + 4, "EventBridge", size=13, weight=700, anchor="start")
route([(IX, R4 + 24), (IX, R5 - 24)], color=ASYNC, dash="6 4")
planned(IX + 10, (R4 + R5) / 2 + 6)
route([(IX - 24, R5), (WX + 26, R5)], color=ASYNC, dash="6 4")
tag(1080, R5 - 8, "apply completed", fill=ASYNC, size=11.5)

# Customer workload: read-only via the Tool, written only by approved apply
WL_X, WL_Y, WL_W, WL_H = 1465, R3 - 92, 160, 184
WL_C = WL_X + WL_W / 2
box(WL_X, WL_Y, WL_W, WL_H, "#6B7280", fill="#FFFFFF", dash="7 5", r=12, sw=1.6)
text(WL_C, WL_Y + 24, "Customer Workload", size=13.5, weight=800)
for j, (k, lab) in enumerate((("ec2", "EC2"), ("rds", "RDS"), ("alb", "ALB"), ("s3s", "S3"))):
    x = WL_X + 42 + (j % 2) * 76
    y = WL_Y + 66 + (j // 2) * 72
    icon(k, x, y, 38)
    text(x, y + 33, lab, size=12, weight=600)
route([(IX + 26, R2 - 6), (WL_C, R2 - 6), (WL_C, WL_Y - 2)], color=READ, dash="2 4", sw=2.4)
tag(1440, R2 - 14, "read-only", fill=READ, size=12, weight=700)
route([(IX + BW / 2, R4), (WL_C, R4), (WL_C, WL_Y + WL_H + 2)], color=WRITE, sw=3)
tag(1482, R4 - 8, "approved apply", fill=WRITE, size=12, weight=700)

# ================================================================ state (left column under edge)
# One connection from the workflow group: every Lambda keeps its own items here. Which step
# reads/writes what is the DESIGN.md "Closed-loop flow" diagram.
C_STATE = COL["dynamodb"]
group(20, 520, 300, G2_BOTTOM - 520, C_STATE, "STATE", "#F5F9FF")
text(108, 508, "· source of truth", size=13, weight=600, fill=C_STATE, anchor="start")
for cy, kind, title, rows in (
    (
        578,
        "dynamodb",
        "DynamoDB",
        [
            "Job · revision · checkpoint · Outbox",
            "Catalog (Rules) · Profiles",
            "Findings · Remediation",
            "Deployments · approvals",
        ],
    ),
    (
        728,
        "s3",
        "S3 Artifact bucket",
        ["policy originals · normalized docs", "snapshots · patches · plans"],
    ),
):
    icon(kind, 58, cy, 40)
    text(90, cy - 10, title, size=13.5, weight=700, anchor="start")
    for j, row in enumerate(rows):
        text(90, cy + 7 + j * 16, row, size=12, fill=MUTED, anchor="start")
diamond(80, 747, 4)
text(170, 862, "read / written by the", size=12, fill=C_STATE, weight=600)
text(170, 879, "Lambdas on the right", size=12, fill=C_STATE, weight=600)
route([(322, 712), (343, 712)], color=C_STATE, sw=3, end=False)
dot(322, 712, C_STATE)
dot(343, 712, C_STATE)

# ================================================================ legend (top right)
group(1232, 82, 408, 176, MUTED, "LEGEND", "#FFFFFF")
cols = (
    (
        1250,
        [
            (dict(color=SYNC), "sync call"),
            (dict(color=C_MODEL), "Bedrock call"),
            (dict(color=C_POLICY), "Policy Context Tool"),
            (dict(color=ASYNC, dash="6 4"), "async message / event"),
            (dict(color=DLQ_RED, dash="3 2", sw=1.4), "DLQ after 3 failures"),
        ],
    ),
    (
        1446,
        [
            (dict(color=READ, dash="2 4", sw=2.4), "read-only (customer)"),
            (dict(color=WRITE, sw=3), "write (approved apply)"),
            (None, "closed-loop step"),
            ("planned", "planned, not deployed"),
            ("dot", "lines join · gap = none"),
        ],
    ),
)
for x0, rows in cols:
    for i, (style, desc) in enumerate(rows):
        y = 116 + i * 30
        if style is None:
            step(x0 + 17, y - 4, 1, r=9)
        elif style == "planned":
            diamond(x0 + 17, y - 4)
        elif style == "dot":
            dot(x0 + 17, y - 4)
        else:
            route([(x0, y - 4), (x0 + 34, y - 4)], **style)
        text(x0 + 44, y, desc, size=12.5, anchor="start")

# ---------------------------------------------------------------- header + markers
head = [
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
    f'font-family="{FONT}">',
    "<defs>",
]
for color, mid in MARK.items():
    head.append(
        f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
        f'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" '
        f'fill="{color}"/></marker>'
    )
head += ["</defs>", f'<rect width="{W}" height="{H}" fill="#FFFFFF"/>']
out[body_start:body_start] = head
add("</svg>")

DEFAULT = Path(__file__).resolve().parents[1] / "docs/design/architecture/architecture.svg"
target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
target.write_text("\n".join(out) + "\n", encoding="utf-8")
