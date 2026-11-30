"""Generate the two C4-DEPLOYMENT diagrams in docs/design/architecture/.

deployment-path.svg     who can change what: GitHub Environments -> OIDC -> IAM Roles -> stacks
runtime-security.svg    auth, secrets, customer access, audit and observability at runtime

Same icon set and line rules as the README structure diagram (scripts/diagram_kit.py): straight
orthogonal lines only, human approval gates and planned connections marked. Names follow
scripts/sandbox-bootstrap.sh and platform-foundation.yaml. tests/unit/test_architecture_diagram.py
fails when a committed SVG drifts from this output.

    python scripts/generate_deployment_diagrams.py [output-dir]
"""

import sys
from pathlib import Path

from diagram_kit import (
    ASYNC,
    COL,
    INK,
    MUTED,
    PLANNED,
    READ,
    WRITE,
    box,
    diamond,
    dot,
    gate,
    group,
    icon,
    legend,
    lines,
    planned,
    reset,
    route,
    save,
    step,
    tag,
    text,
    workload,
)

REPO = Path(__file__).resolve().parents[1]
C_IAM = COL["cognito"]
C_GITHUB = COL["github"]
C_AWS = "#232F3E"


def card(cx, cy, kind, title, subs, bw=270, bh=64):
    """Icon card with a title and one or more sub rows."""
    box(cx - bw / 2, cy - bh / 2, bw, bh, "#9CA3AF", fill="#FFFFFF", r=8, sw=1.4)
    icon(kind, cx - bw / 2 + 26, cy, 34)
    top = cy - (len(subs) * 14) / 2 - 1
    text(cx - bw / 2 + 52, top, title, size=13, weight=700, anchor="start")
    for i, s in enumerate(subs):
        text(cx - bw / 2 + 52, top + 15 + i * 14, s, size=11, fill=MUTED, anchor="start")


def stack_box(x, y, w, h, n, title, stacks):
    """Dashed CloudFormation boundary: setup step badge, step name, and its stack names."""
    box(x, y, w, h, COL["mgmt"], fill="#FFFFFF", dash="6 4", r=10, sw=1.4)
    step(x + 20, y + 21, n)
    text(x + 38, y + 26, title, size=13.5, weight=800, fill=COL["mgmt"], anchor="start")
    text(x + 38, y + 42, stacks, size=11, fill=MUTED, anchor="start")


# ================================================================ 1. deployment path
def deployment_path(target: Path) -> None:
    reset()
    W, H = 1100, 910
    TOP, BOTTOM = 60, 770

    # ---- GitHub: two repositories, each with its protected Environments
    group(20, TOP, 300, BOTTOM - TOP, C_GITHUB, "GITHUB", "#F8F9FA")
    PX, P_REPO, P_RUN = 170, 130, 240
    W_REPO, W_RUN = 470, 580
    card(PX, P_REPO, "repo", "GOVLENS-SERVICE", ["platform code · workflows"])
    card(
        PX,
        P_RUN,
        "actions",
        "Deploy Platform Foundation",
        ["Env platform-artifact", "Env platform-deploy"],
        bh=72,
    )
    route([(PX, P_REPO + 32), (PX, P_RUN - 36)])
    tag(PX + 8, P_REPO + 58, "workflow_dispatch", size=11, anchor="start")
    APP_Y = 360
    card(
        PX,
        APP_Y,
        "github",
        "Govlens GitHub App",
        ["contents · PR · actions write", "no workflows permission"],
        bh=72,
    )
    route([(PX, APP_Y + 36), (PX, W_REPO - 32)])
    tag(PX + 8, APP_Y + 58, "installed on", size=11, anchor="start")
    card(PX, W_REPO, "repo", "GOVLENS-CUSTOMER", ["customer Terraform"])
    card(
        PX,
        W_RUN,
        "actions",
        "terraform-plan / apply",
        ["Env workload-plan", "Env workload-apply"],
        bh=72,
    )
    route([(PX, W_REPO + 32), (PX, W_RUN - 36)])
    tag(PX + 8, W_REPO + 58, "PR · dispatch", size=11, anchor="start")

    # ---- OIDC provider band: every token crosses it, the Role trust checks aud + sub
    box(345, TOP, 100, BOTTOM - TOP, C_IAM, fill="#FEF2F2", r=12, sw=1.6)
    icon("oidc", 395, TOP + 46, 44)
    lines(395, TOP + 92, [("GitHub OIDC", 700, INK), "provider", "account-wide"], size=12)
    lines(395, BOTTOM - 62, [("Role trust", 700, C_IAM), "aud + sub", "= repo + Env"], size=11.5)

    # ---- AWS account
    group(470, TOP, 610, BOTTOM - TOP, C_AWS, "AWS ACCOUNT · sandbox", "#FAFAFA")

    # stack *-bootstrap: deploy Role -> CloudFormation execution Role, Lambda code bucket
    stack_box(490, 92, 390, 240, 1, "bootstrap", "stack *-bootstrap")
    DR, CR, ROW = 565, 790, P_RUN
    icon("iam", DR, ROW, 48)
    lines(DR, ROW + 44, [("GitHub deploy Role", 700, INK), "trust: Env platform-*"], size=12)
    icon("s3", DR, 166, 42)
    lines(DR + 32, 162, [("Lambda code bucket", 700, INK), "immutable package"], anchor="start")
    route([(DR, ROW - 26), (DR, 189)])
    tag(DR - 8, 204, "upload", size=11, anchor="end")
    icon("iam", CR, ROW, 48)
    lines(CR, ROW + 44, [("CloudFormation", 700, INK), "execution Role"], size=12)
    route([(DR + 26, ROW), (CR - 26, ROW)])
    tag((DR + CR) / 2, ROW - 8, "deploy · pass role", size=11)

    FX = 990
    icon("cloudformation", FX, ROW, 52)
    step(FX - 38, ROW - 30, 2)
    lines(
        FX,
        ROW + 46,
        [("foundation", 800, COL["mgmt"]), "stack *-foundation", "platform · figure 2"],
    )
    route([(CR + 26, ROW), (FX - 28, ROW)])
    tag((CR + FX) / 2 + 4, ROW - 8, "create · update", size=11)

    # stacks *-workload-*: plan / apply Roles and the Terraform state backend
    stack_box(
        490, 366, 400, 390, 3, "onboarding", "stacks *-workload-onboarding · *-workload-policy"
    )
    RX, PLAN, APPLY = 590, 470, 562
    icon("iam", RX, PLAN, 48)
    lines(RX, PLAN + 42, [("terraform-plan Role", 700, INK), "trust: Env workload-plan"])
    icon("iam", RX, APPLY, 48)
    lines(RX, APPLY + 42, [("terraform-apply Role", 700, INK), "trust: Env workload-apply"])
    SB = 700
    box(SB, 432, 175, 146, COL["dynamodb"], fill="#F5F9FF", r=10, sw=1.4)
    text(SB + 87, 452, "Terraform state", size=12.5, weight=700, fill=COL["dynamodb"])
    icon("s3", SB + 45, 496, 40)
    icon("dynamodb", SB + 130, 496, 40)
    text(SB + 45, 536, "state bucket", size=11, fill=MUTED)
    text(SB + 130, 536, "lock table", size=11, fill=MUTED)
    route([(RX + 26, PLAN), (SB, PLAN)])
    route([(RX + 26, APPLY - 8), (SB, APPLY - 8)])

    # customer-read Role: the platform Worker reads through it; its External ID comes from the
    # platform's own Secret as a stack parameter (ADR-0028 §3)
    READ_Y = 672
    icon("iam", RX, READ_Y, 48)
    lines(RX, READ_Y + 42, [("customer-read Role", 700, INK), "trust: Worker + External ID"])
    icon("secrets", SB + 87, READ_Y, 40)
    lines(SB + 87, READ_Y + 40, [("External ID", 700, INK), "from platform Secret"])
    route([(SB + 66, READ_Y), (RX + 26, READ_Y)], color=MUTED, dash="5 4", sw=1.5)
    tag((RX + SB + 66) / 2 + 12, READ_Y - 8, "parameter", size=11)

    WL_X, WL_Y = 920, 432
    workload(WL_X, WL_Y, 145, 200, cols=2, title=("Customer", "Workload"))
    step(WL_X + 4, WL_Y + 4, 4)
    route(
        [(RX, PLAN - 26), (RX, 424), (WL_X + 72, 424), (WL_X + 72, WL_Y - 2)],
        color=READ,
        dash="2 4",
        sw=2.4,
    )
    tag(790, 430, "plan: Describe / Get only", fill=READ, size=11, weight=700)
    route([(RX + 26, APPLY + 16), (WL_X - 2, APPLY + 16)], color=WRITE, sw=3)
    tag(785, APPLY + 38, "approved apply · the only write", fill=WRITE, size=11, weight=700)

    # ---- GitHub -> OIDC -> Roles, each run only after its Environment reviewers approve
    route([(PX + 135, ROW), (DR - 26, ROW)])
    gate(333, ROW)
    route([(PX + 135, W_RUN - 18), (456, W_RUN - 18), (456, PLAN), (RX - 26, PLAN)])
    route([(PX + 135, W_RUN + 18), (464, W_RUN + 18), (464, APPLY), (RX - 26, APPLY)])
    gate(333, W_RUN - 18)
    gate(333, W_RUN + 18)

    legend(
        20,
        BOTTOM + 40,
        [
            (dict(color=INK), "OIDC token → AssumeRole · call"),
            (dict(color=READ, dash="2 4", sw=2.4), "read-only (customer)"),
            (dict(color=WRITE, sw=3), "write (approved apply)"),
            ("gate", "Environment required reviewers"),
            (None, "order: 1–3 bootstrap script, 4 apply"),
        ],
        3,
        350,
    )
    save(W, H, target)


# ================================================================ 2. runtime security
def runtime_security(target: Path) -> None:
    reset()
    W, H = 1100, 830

    # ---- edge & auth
    group(20, 60, 310, 360, "#2563EB", "EDGE & AUTH", "#F5F9FF")
    SX, AX, R1, R2 = 90, 250, 150, 310
    icon("react", SX, R1)
    text(SX, 102, "React SPA", size=12.5, weight=700)
    icon("apigw", AX, R1, 56)
    text(AX, 102, "API Gateway", size=12.5, weight=700)
    text(AX, 198, "JWT authorizer", size=12, fill=MUTED)
    icon("cognito", SX, R2, 56)
    lines(SX, R2 + 46, [("Cognito", 700, INK), "User Pool"], size=12.5)
    icon("lambda", AX, R2, 56)
    lines(AX, R2 + 46, [("Pre-Token Lambda", 700, INK), "stored customer_id", "→ access token"])
    route([(SX + 36, R1), (AX - 30, R1)])
    tag((SX + AX) / 2 + 3, R1 - 8, "JWT", size=11)
    route([(SX, R1 + 30), (SX, R2 - 30)])
    tag(SX - 8, (R1 + R2) / 2 + 4, "sign-in", size=11, anchor="end")
    route([(SX + 30, R2), (AX - 30, R2)])
    tag((SX + AX) / 2, R2 - 8, "token issue", size=11)

    # ---- platform runtime
    LX = 490
    group(400, 60, 200, 150, "#7C3AED", "PLATFORM", "#FBFAFF")
    lines(LX, 88, [("Platform Lambdas", 700, INK), "3 runtime IAM Roles (table)"], size=12)
    icon("lambda", LX, R1 + 6, 56)
    route([(AX + 30, R1), (LX - 30, R1)])

    # trunk from the Lambdas to every runtime dependency
    BUS, NX = 630, 775
    S1, S2, CR, ST = R1, 248, 410, 630
    route([(LX + 28, R1), (BUS, R1)], end=False)
    route([(BUS, R1), (BUS, ST)], end=False)
    for y in (S2, CR, ST):
        dot(BUS, y)

    group(700, 95, 380, 205, COL["cognito"], "SECRETS MANAGER", "#FFF7F7")
    icon("secrets", NX, S1, 44)
    lines(
        NX + 34,
        S1 - 6,
        [("GitHub App credential", 700, INK), "app id · installation · key"],
        anchor="start",
    )
    icon("secrets", NX, S2, 44)
    lines(
        NX + 34,
        S2 - 6,
        [("read Role External ID", 700, INK), "platform-made, one per repository"],
        anchor="start",
    )
    route([(BUS, S1), (NX - 24, S1)])
    tag(BUS + 6, S1 - 8, "mint token", size=10.5, anchor="start")
    route([(BUS, S2), (NX - 24, S2)])
    tag(BUS + 6, S2 - 8, "Assessment", size=10.5, anchor="start")

    group(700, 340, 380, 190, "#0F766E", "CUSTOMER AWS", "#F7FDFC")
    icon("iam", NX, CR, 46)
    lines(
        NX, CR + 42, [("customer-read Role", 700, INK), "Describe / Get only", "trust: External ID"]
    )
    route([(BUS, CR), (NX - 25, CR)])
    tag(BUS + 6, CR - 8, "AssumeRole", size=10.5, anchor="start")
    WL_X = 925
    workload(WL_X, 352, 145, 168, cols=2, title=("Customer", "Workload"))
    route([(NX + 25, CR), (WL_X - 2, CR)], color=READ, dash="2 4", sw=2.4)
    tag((NX + WL_X) / 2 + 12, CR - 8, "read-only", fill=READ, size=11, weight=700)

    # ---- audit & logs
    group(400, 570, 680, 160, "#DB2777", "AUDIT · LOGS", "#FDF7FB")
    CWX = 500
    icon("cloudwatch", CWX, ST, 44)
    lines(CWX, ST + 40, [("CloudWatch", 700, INK), "Lambda logs · 1 DLQ alarm"], size=11.5)
    diamond(CWX - 78, ST + 70, 4)
    text(CWX - 70, ST + 74, "metrics · traces · alarms", size=11.5, fill=PLANNED, anchor="start")
    route([(BUS, ST), (CWX + 24, ST)])
    tag((BUS + CWX) / 2 + 12, ST - 8, "logs", size=10.5)
    TX, AUD = 900, 1020
    icon("s3", NX, ST, 44)
    lines(NX, ST + 40, [("S3 Artifact", 700, INK), "bucket"], size=11.5)
    icon("cloudtrail", TX, ST, 44)
    lines(TX, ST + 40, [("CloudTrail", 700, INK), "object data events"], size=11.5)
    icon("s3", AUD, ST, 44)
    lines(AUD, ST + 40, [("Audit log", 700, INK), "bucket · validation"], size=11.5)
    route([(BUS, ST), (NX - 24, ST)])
    tag(BUS + 6, ST - 8, "read · write", size=10.5, anchor="start")
    route([(NX + 24, ST), (TX - 24, ST)], color=MUTED, dash="5 4", sw=1.5)
    route([(TX + 24, ST), (AUD - 24, ST)])

    # ---- customer GitHub: the Worker reaches it only with an App token narrowed to one
    # repository and one use (ADR-0028); the apply completion event comes back (planned)
    group(20, 480, 340, 250, C_GITHUB, "CUSTOMER GITHUB", "#F8F9FA")
    GX, AX2, GY, TOKEN_Y = 100, 270, 610, 540
    icon("repo", GX, GY, 48)
    lines(GX, GY + 44, [("Terraform repo", 700, INK), "IaC read · fix PR"], size=12)
    icon("actions", AX2, GY, 48)
    lines(AX2, GY + 44, [("GitHub Actions", 700, INK), "plan · apply runs"], size=12)
    route([(LX, R1 + 34), (LX, TOKEN_Y), (GX, TOKEN_Y), (GX, GY - 26)])
    route([(AX2, TOKEN_Y), (AX2, GY - 26)])
    dot(AX2, TOKEN_Y)
    lines(LX + 8, 320, [("GitHub App token", 700, INK), "1 repository · 1 use"], anchor="start")
    tag(GX + 8, TOKEN_Y + 20, "contents · PR", size=10.5, anchor="start")
    tag(AX2 + 8, TOKEN_Y + 20, "actions", size=10.5, anchor="start")
    route(
        [(AX2 + 26, GY), (380, GY), (380, R1 + 16), (LX - 28, R1 + 16)],
        color=ASYNC,
        dash="6 4",
        halo=True,
    )
    lines(372, 436, [("APPLY_COMPLETED", 700, ASYNC), "via EventBridge"], size=11, anchor="end")
    planned(388, 432)

    legend(
        20,
        H - 62,
        [
            (dict(color=INK), "call · access"),
            (dict(color=READ, dash="2 4", sw=2.4), "read-only (customer)"),
            (dict(color=MUTED, dash="5 4", sw=1.5), "recorded by"),
            (dict(color=ASYNC, dash="6 4"), "async event"),
            ("planned", "planned, not deployed"),
        ],
        5,
        212,
    )
    save(W, H, target)


DEFAULT_DIR = REPO / "docs/design/architecture"
out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
deployment_path(out_dir / "deployment-path.svg")
runtime_security(out_dir / "runtime-security.svg")
