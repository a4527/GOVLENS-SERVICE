"""Generate docs/design/architecture/architecture.svg (README architecture diagram).

Draws the target (completed) architecture described in docs/DESIGN.md, not only what
infrastructure/cloudformation/platform-foundation.yaml deploys today. Icons are simplified
glyphs in AWS category colours, not the official AWS icon set; drawing helpers and icons live in
scripts/diagram_kit.py, shared with scripts/generate_deployment_diagrams.py.

This is the structure view (C4 Container, summarised) for the README: what the system is made
of and who calls whom. Step order and per-step store reads/writes live in the DESIGN.md
"Closed-loop flow" sequence diagram, and stacks/IAM/secrets/audit live in
the deployment-path and runtime-security diagrams, so this picture keeps one line to the state band.

Layout rule: the canvas stays 1300 px wide so the README shows the text larger. Each workflow
lane keeps its own integration on the same row (straight lines), Bedrock and the Policy Context
Tool hang from one vertical line each, the two human approval gates of a deployment (Govlens
approve before apply dispatch, GitHub Environment reviewers before the apply job) carry a gate
marker, and connections of the target structure that are not deployed yet carry a "planned"
marker.

Role model names are read from the approved Model Profiles (fixtures/model-profiles/*_model_profile.json
and the Policy Authoring IAM allow-list in platform-foundation.yaml), not typed here.
tests/unit/test_architecture_diagram.py fails when the committed SVG drifts from this output.

    python scripts/generate_architecture_diagram.py [output.svg]
"""

import json
import re
import sys
from pathlib import Path

from diagram_kit import (
    ASYNC,
    C_MODEL,
    C_POLICY,
    COL,
    DLQ_RED,
    GATE,
    MUTED,
    READ,
    SYNC,
    WRITE,
    box,
    card,
    diamond,
    dot,
    gate,
    group,
    icon,
    label,
    planned,
    route,
    save,
    step,
    tag,
    text,
    workload,
)
from diagram_kit import legend as draw_legend

REPO = Path(__file__).resolve().parents[1]

# Display names for approved Bedrock model IDs. An unknown ID stops generation so the
# picture never shows a model nobody named.
MODEL_NAMES = {
    "amazon.nova-lite-v1:0": "Nova Lite",
    "us.anthropic.claude-sonnet-4-5-20250929-v1:0": "Claude Sonnet 4.5",
    "us.anthropic.claude-haiku-5-5": "Claude Haiku 5.5",
    "us.anthropic.claude-sonnet-5-5": "Claude Sonnet 5.5",
}


def approved_models() -> dict[str, str]:
    """Return the display name of each role's currently approved model."""
    ids = {}
    for role in ("parent", "assessment", "remediation"):
        profile = REPO / "fixtures" / "model-profiles" / f"{role}_model_profile.json"
        ids[role] = json.loads(profile.read_text(encoding="utf-8"))["model_id"]
    template = (REPO / "infrastructure/cloudformation/platform-foundation.yaml").read_text(
        encoding="utf-8"
    )
    match = re.search(
        r"PolicyName: PolicyAuthoringApprovedModel\b.*?inference-profile/([\w.:-]+)\"",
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


# ---------------------------------------------------------------- shared components
LANES = [
    ("POLICY AUTHORING", "#0E7490", "#ECFEFF", MODELS["policy_authoring"]),
    ("ASSESSMENT", "#1D4ED8", "#EFF6FF", MODELS["assessment"]),
    ("REMEDIATION", "#15803D", "#F0FDF4", MODELS["remediation"]),
    ("DEPLOYMENT", "#C2410C", "#FFF7ED", None),
]
C_STATE = COL["dynamodb"]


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


def legend(x, y, ncols, colw, rowh=28):
    return draw_legend(x, y, LEGEND_ITEMS, ncols, colw, rowh=rowh)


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
label(430, R0 + 58, ["Parent Router", "plain Python", "Q&A · proposal"], size=13.5)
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
    (R3, "github", "GitHub App", "read · PR · Actions"),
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


DEFAULT = REPO / "docs/design/architecture/architecture.svg"
save(W, H, Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT)
