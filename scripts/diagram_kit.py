"""Shared SVG drawing kit for the architecture diagrams in docs/design/architecture/.

Simplified glyphs in AWS category colours (not the official AWS icon set), orthogonal
connector lines, and the markers every diagram shares: human approval gate, planned
connection, closed-loop step. Drawing functions append to one buffer; `save` writes it
and `reset` starts the next diagram.
"""

from pathlib import Path
from xml.sax.saxutils import escape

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
        "iam": COL["cognito"],
        "oidc": COL["cognito"],
        "cloudformation": COL["mgmt"],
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
    elif kind == "iam":
        # IAM Role: ID badge
        add(
            '<rect x="24" y="24" width="52" height="56" rx="6"/>'
            '<path d="M42,24 L42,16 L58,16 L58,24"/>'
            '<circle cx="50" cy="45" r="9"/><path d="M34,70 C34,58 66,58 66,70"/>'
        )
    elif kind == "oidc":
        # OIDC identity provider: key
        add('<circle cx="34" cy="50" r="13"/><path d="M47,50 L82,50 M72,50 L72,62 M62,50 L62,58"/>')
    elif kind == "cloudformation":
        # stack of layers
        add(
            '<path d="M50,20 L80,35 L50,50 L20,35 Z"/>'
            '<path d="M20,50 L50,65 L80,50 M20,65 L50,80 L80,65"/>'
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


def legend(x, y, items, ncols, colw, rowh=28, pad=18, title="LEGEND"):
    """Legend box. Each item is (route style dict | None=step | "gate" | "planned" | "dot", text)."""
    nrows = (len(items) + ncols - 1) // ncols
    w, h = ncols * colw + pad, nrows * rowh + pad + 6
    group(x, y, w, h, MUTED, title, "#FFFFFF")
    for i, (style, desc) in enumerate(items):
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


# ---------------------------------------------------------------- output
def reset() -> None:
    out.clear()
    MARK.clear()


def save(w, h, target: Path) -> None:
    """Prepend the SVG header and arrow markers, then write the buffer to `target`."""
    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'font-family="{FONT}">',
        "<defs>",
    ]
    for color, mid in MARK.items():
        head.append(
            f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" '
            f'fill="{color}"/></marker>'
        )
    head += ["</defs>", f'<rect width="{w}" height="{h}" fill="#FFFFFF"/>']
    target.write_text("\n".join(head + out + ["</svg>"]) + "\n", encoding="utf-8")
