"""Generate docs/design/architecture/architecture.svg (README architecture diagram).

Draws the target (completed) architecture described in docs/DESIGN.md, not only what
infrastructure/cloudformation/platform-foundation.yaml deploys today. Icons are simplified
glyphs in AWS category colours, not the official AWS icon set.

This is the structure view (C4 Container, summarised) for the README: what the system is made
of and who calls whom. Step order and per-step store reads/writes live in the DESIGN.md
"Closed-loop flow" sequence diagram, and stacks/IAM/secrets/audit live in
docs/design/architecture/C4-DEPLOYMENT.md, so this picture keeps one line to the state band.

Layout rule: the canvas stays 1300 px wide so the README shows the text larger. Each workflow
lane keeps its own integration on the same row (straight lines), Bedrock and the Policy Context
Tool hang from one vertical line each, the two human approval gates of a deployment (Govlens
approve before apply dispatch, GitHub Environment reviewers before the apply job) carry a gate
marker, and connections of the target structure that are not deployed yet carry a "planned"
marker.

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


GATE = "#B45309"


def gate(x, y, r=9):
    """Human approval gate: nothing passes this point without a person approving it."""
    add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{GATE}" stroke="#FFFFFF" stroke-width="2"/>')
    add(f'<circle cx="{x}" cy="{y - 2.6}" r="2.6" fill="#FFFFFF"/>')
    add(
        f'<path d="M{x - 4.6},{y + 5} C{x - 4.6},{y + 0.6} {x + 4.6},{y + 0.6} {x + 4.6},{y + 5} Z" '
        'fill="#FFFFFF"/>'
    )


# ---------------------------------------------------------------- shared components
LANES = [
    ("POLICY AUTHORING", "#0E7490", "#ECFEFF", MODELS["policy_authoring"]),
    ("ASSESSMENT", "#1D4ED8", "#EFF6FF", MODELS["assessment"]),
    ("REMEDIATION", "#15803D", "#F0FDF4", MODELS["remediation"]),
    ("DEPLOYMENT", "#C2410C", "#FFF7ED", None),
]
C_STATE = COL["dynamodb"]


def card(cx, cy, kind, title, sub, bw=196, bh=48):
    box(cx - bw / 2, cy - bh / 2, bw, bh, "#9CA3AF", fill="#FFFFFF", r=8, sw=1.4)
    icon(kind, cx - bw / 2 + 24, cy, 32)
    text(cx - bw / 2 + 46, cy - 3, title, size=13, weight=700, anchor="start")
    text(cx - bw / 2 + 46, cy + 13, sub, size=11, fill=MUTED, anchor="start")


def workload(x, y, w, h, cols=2, title=("Customer Workload",)):
    box(x, y, w, h, "#6B7280", fill="#FFFFFF", dash="7 5", r=12, sw=1.6)
    for i, t in enumerate(title):
        text(x + w / 2, y + 24 + i * 17, t, size=13.5, weight=800)
    top = 40 + (len(title) - 1) * 17
    items = (("ec2", "EC2"), ("rds", "RDS"), ("alb", "ALB"), ("s3s", "S3"))
    rows = (len(items) + cols - 1) // cols
    cw, rh = w / cols, (h - top) / rows
    for j, (k, lab) in enumerate(items):
        cx = x + cw * (j % cols) + cw / 2
        cy = y + top + rh * (j // cols) + rh / 2 - 10
        icon(k, cx, cy, 38)
        text(cx, cy + 33, lab, size=12, weight=600)


def model_text(x, y, model, anchor="end"):
    text(
        x,
        y,
        model or "no model",
        size=11.5,
        weight=700,
        fill=C_MODEL if model else MUTED,
        anchor=anchor,
    )


STATE_ITEMS = (
    (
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
        "s3",
        "S3 Artifact bucket",
        ["policy originals · normalized docs", "snapshots · patches · plans"],
    ),
)


def state_item(x, cy, idx):
    kind, title, rows = STATE_ITEMS[idx]
    icon(kind, x, cy, 40)
    text(x + 32, cy - 10, title, size=13.5, weight=700, anchor="start")
    for j, row in enumerate(rows):
        text(x + 32, cy + 7 + j * 16, row, size=12, fill=MUTED, anchor="start")
    if kind == "s3":
        diamond(x + 22, cy + 19, 4)


LEGEND_ITEMS = [
    (dict(color=SYNC), "sync call"),
    (dict(color=C_MODEL), "Bedrock call"),
    (dict(color=C_POLICY), "Policy Context Tool"),
    (dict(color=ASYNC, dash="6 4"), "async message / event"),
    (dict(color=DLQ_RED, dash="3 2", sw=1.4), "DLQ after 3 failures"),
    (dict(color=READ, dash="2 4", sw=2.4), "read-only (customer)"),
    (dict(color=WRITE, sw=3), "write (approved apply)"),
    (None, "closed-loop step"),
    ("gate", "human approval"),
    ("planned", "planned, not deployed"),
    ("dot", "lines join · gap = none"),
]


def legend(x, y, ncols, colw, rowh=28, pad=18, title="LEGEND"):
    nrows = (len(LEGEND_ITEMS) + ncols - 1) // ncols
    w, h = ncols * colw + pad, nrows * rowh + pad + 6
    group(x, y, w, h, MUTED, title, "#FFFFFF")
    for i, (style, desc) in enumerate(LEGEND_ITEMS):
        c, r = divmod(i, nrows)
        x0, yy = x + pad + c * colw, y + pad + 14 + r * rowh
        if style is None:
            step(x0 + 17, yy - 4, 1, r=9)
        elif style == "gate":
            gate(x0 + 17, yy - 4)
        elif style == "planned":
            diamond(x0 + 17, yy - 4)
        elif style == "dot":
            dot(x0 + 17, yy - 4)
        else:
            route([(x0, yy - 4), (x0 + 34, yy - 4)], **style)
        text(x0 + 44, yy, desc, size=12.5, anchor="start")
    return w, h


# ---------------------------------------------------------------- layout
W, H = 1300, 1110
R0 = 140
R1, R2, R3, R4 = 320, 460, 600, 740
R5 = 862
LANE_H = 116
G2_BOTTOM = 905
QX, WX, BUS = 700, 880, 620

# ---- edge & identity (top-left, as today)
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

# ---- API & async workflow (API Lambda on top, lanes below)
group(345, 70, 610, G2_BOTTOM - 70, "#7C3AED", "API & ASYNC WORKFLOW", "#FBFAFF")
box(378, 88, 222, 418, "#A78BFA", fill="#FFFFFF", r=12, sw=1.6, dash="6 4")
text(489, 110, "API Lambda (one function)", size=13, weight=700, fill="#6D28D9")
icon("lambda", 430, R0 + 10, 56)
label(430, R0 + 58, ["Parent Router", "LangGraph", "Q&A · proposal"], size=13.5)
icon("lambda", 430, 400, 56)
label(430, 448, ["Domain API", "scope check", "Job + Outbox"], size=13.5)
route([(262, 400), (400, 400)])
tag(325, 392, "explicit", size=11.5)
route([(300, 400), (300, 166), (400, 166)])
dot(300, 400)
tag(346, 158, "/orchestrate", size=11.5)
route([(400, 134), (266, 134)], color=MUTED, dash="5 4", sw=1.5)
tag(322, 112, "proposal only", size=11)
tag(322, 127, "→ user confirms", size=11)

SWEEP = 652
icon("lambda", 430, SWEEP, 50)
label(380, SWEEP - 52, ["Outbox Sweeper", "re-sends undelivered tasks"], size=13.5, anchor="start")
icon("eventbridge", 430, SWEEP + 128, 40)
label(462, SWEEP + 124, ["EventBridge", "schedule · 1 min"], size=13.5, anchor="start")
route([(430, SWEEP + 106), (430, SWEEP + 27)], color=ASYNC, dash="6 4")

for n, (r, (name, ink, fill, model)) in enumerate(
    zip((R1, R2, R3, R4), LANES, strict=True), start=1
):
    box(652, r - LANE_H / 2, 290, LANE_H, ink, fill=fill, r=10, sw=1.2)
    step(672, r - LANE_H / 2 + 15, n)
    text(690, r - LANE_H / 2 + 19, name, size=12.5, weight=800, fill=ink, anchor="start")
    icon("sqs", QX, r, 52)
    icon("dlq", 748, r + 38, 24)
    text(765, r + 42, "DLQ", size=11.5, weight=700, fill=DLQ_RED, anchor="start")
    route([(QX + 8, r + 26), (QX + 8, r + 38), (734, r + 38)], color=DLQ_RED, dash="3 2", sw=1.4)
    route([(QX + 26, r), (WX - 30, r)], color=ASYNC, dash="6 4")
    icon("lambda", WX, r, 56)
    model_text(934, r - 36, model)
text(QX, R1 - 74, "SQS queue", size=13, weight=700, fill=MUTED)
text(WX, R1 - 74, "Worker Lambda", size=13, weight=700, fill=MUTED)

route([(BUS, R1), (BUS, R4)], color=ASYNC, dash="6 4", end=False)
for r in (R1, R2, R3, R4):
    route([(BUS, r), (QX - 28, r)], color=ASYNC, dash="6 4")
route([(458, 400), (BUS, 400)], color=ASYNC, dash="6 4", end=False)
route([(455, SWEEP), (BUS, SWEEP)], color=ASYNC, dash="6 4", end=False)
for y in (400, SWEEP, R2, R3):
    dot(BUS, y, ASYNC)
tag(545, 392, "WorkflowTask", fill=ASYNC, size=11.5)

icon("lambda", WX, R5, 48)
text(WX, R5 - 32, "Apply Completion", size=13, weight=700)
route([(WX - 26, R5), (QX - 10, R5), (QX - 10, R4 + 27)], color=ASYNC, dash="6 4")
tag(780, R5 - 8, "APPLY_COMPLETED", fill=ASYNC, size=11)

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

# ---- AI & tool (top-right, above the worker spines)
group(975, 70, 305, 172, C_MODEL, "AI & TOOL", "#F0FDFA")
BX, TX = 1030, 1190
icon("bedrock", BX, R0 - 10, 48)
label(BX, R0 + 34, ["Bedrock", "1 profile per role"], size=12.5)
icon("tool", TX, R0 - 10, 48)
label(TX, R0 + 34, ["Policy Context Tool", "Profile Rules only"], size=12.5)
route([(458, R0 - 10), (BX - 26, R0 - 10)], color=C_MODEL)
tag(720, R0 - 18, MODELS["parent"], fill=C_MODEL, size=11, weight=700)
route([(960, R0 - 10), (960, 92), (TX, 92), (TX, R0 - 36)], color=C_POLICY)
dot(960, R0 - 10, C_MODEL)
# workers -> Bedrock spine (straight up), Assessment -> PCT with one jog
route([(BX - 30, R3 - 14), (BX - 30, 244)], color=C_MODEL)
for r in (R1, R2, R3):
    route([(WX + 28, r - 14), (BX - 30, r - 14)], color=C_MODEL, end=False, halo=True)
for r in (R1, R2):
    dot(BX - 30, r - 14, C_MODEL)
route(
    [(WX + 28, R2 - 26), (1020, R2 - 26), (1020, 262), (TX, 262), (TX, 244)],
    color=C_POLICY,
    halo=True,
)

# ---- integration & customer (right column, lanes 2-4)
group(1040, R2 - 66, 240, H - 20 - (R2 - 66), "#0F766E", "INTEGRATION", "#F7FDFC")
IX = 1160
BW = 210
icon("tool", IX, R2 - 6, 48)
label(IX, R2 + 36, ["AWS Resource Tool", "read-only AssumeRole"], size=12.5)
route([(WX + 28, R2 + 8), (IX - 28, R2 + 8)], halo=True)
REPO_Y = (R3 + R4) / 2
for cy, kind, title, sub in (
    (R3, "github", "GitHub App", "branch · commit · PR"),
    (REPO_Y, "repo", "Terraform Repo", "customer IaC"),
    (R4, "actions", "GitHub Actions", "OIDC plan / apply"),
):
    card(IX, cy, kind, title, sub, bw=BW)
route([(IX, R3 + 24), (IX, REPO_Y - 25)])
route([(IX, REPO_Y + 24), (IX, R4 - 25)])
route([(WX + 28, R3 + 10), (IX - BW / 2, R3 + 10)], halo=True)
route([(WX + 28, R4 + 10), (IX - BW / 2, R4 + 10)], start=True, halo=True)
tag(978, R4 + 2, "dispatch", size=11.5)
gate(1030, R4 + 10)
for i, row in enumerate(("apply only", "after Govlens", "approval")):
    tag(962, R4 + 32 + i * 13, row, size=10.5, anchor="start", fill=GATE, weight=700)
# Assessment (IAC perspective) and Remediation (patch base) read the same commit, GET only
IACX = 1025
route(
    [(WX + 28, R2 + 20), (IACX, R2 + 20), (IACX, REPO_Y), (IX - BW / 2, REPO_Y)],
    color=READ,
    dash="2 4",
    sw=2.4,
    halo=True,
)
route([(WX + 28, R3 + 22), (IACX, R3 + 22)], color=READ, dash="2 4", sw=2.4, end=False, halo=True)
dot(IACX, R3 + 22, READ)
tag(960, R2 + 36, "IaC read", fill=READ, size=11, weight=700)

EBX = IX - 40
icon("eventbridge", EBX, R5, 44)
text(EBX - 30, R5 + 30, "EventBridge", size=12.5, weight=700, anchor="middle")
route([(EBX, R4 + 24), (EBX, R5 - 24)], color=ASYNC, dash="6 4")
planned(EBX - 82, (R4 + R5) / 2 + 4)
route([(EBX - 24, R5), (WX + 26, R5)], color=ASYNC, dash="6 4")
tag(985, R5 - 8, "apply completed", fill=ASYNC, size=11.5)

WL_X, WL_Y, WL_W, WL_H = 1052, R5 + 62, 216, 158
workload(WL_X, WL_Y, WL_W, WL_H, cols=2)
route([(IX + 26, R2 - 6), (1268, R2 - 6), (1268, WL_Y - 2)], color=READ, dash="2 4", sw=2.4)
tag(1222, R2 - 14, "read-only", fill=READ, size=11.5, weight=700)
route([(IX + 60, R4 + 24), (IX + 60, WL_Y - 2)], color=WRITE, sw=3)
tag(IX + 64, R5 - 20, "approved", fill=WRITE, size=11.5, weight=700, anchor="start")
tag(IX + 64, R5 - 6, "apply", fill=WRITE, size=11.5, weight=700, anchor="start")
gate(IX + 60, R4 + 58)
tag(IX + 48, R4 + 54, "GitHub Env", size=11, anchor="end", fill=GATE, weight=700)
tag(IX + 48, R4 + 67, "reviewers", size=11, anchor="end", fill=GATE, weight=600)

# ---- state (left column under edge)
group(20, 530, 300, G2_BOTTOM - 530, C_STATE, "STATE · source of truth", "#F5F9FF")
state_item(55, 590, 0)
state_item(55, 730, 1)
text(170, 850, "read / written by the", size=12, fill=C_STATE, weight=600)
text(170, 867, "Lambdas on the right", size=12, fill=C_STATE, weight=600)
route([(322, 712), (343, 712)], color=C_STATE, sw=3, end=False)
dot(322, 712, C_STATE)
dot(343, 712, C_STATE)

# ---- legend (bottom strip)
legend(20, 950, 4, 245, rowh=28)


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
out[0:0] = head
add("</svg>")

DEFAULT = Path(__file__).resolve().parents[1] / "docs/design/architecture/architecture.svg"
target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
target.write_text("\n".join(out) + "\n", encoding="utf-8")
