"""Build the single-file portfolio page docs/assets/govlens.html from govlens.src.html.

The source page references diagrams (`../design/architecture/*.svg`) and screenshots
(`captures/*.png|jpg|webp`) by relative path, so it can be opened and edited directly. This
script inlines every such `src="..."` as a data URI so the built page is one file that works
anywhere. Only already-masked screenshots belong in docs/assets/captures/ — raw captures stay
in the git-ignored captures-local/.

    python3 scripts/build_portfolio.py           # write docs/assets/govlens.html
    python3 scripts/build_portfolio.py --check   # exit 1 if the built page is stale
"""

from __future__ import annotations

import argparse
import base64
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
SOURCE = ASSETS / "govlens.src.html"
OUTPUT = ASSETS / "govlens.html"

_MEDIA_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_SRC = re.compile(r'src="((?:\.\./design/architecture|captures)/[^"]+)"')


def build(source: str, base: Path) -> str:
    def inline(match: re.Match[str]) -> str:
        path = (base / match.group(1)).resolve()
        media_type = _MEDIA_TYPES.get(path.suffix.lower())
        if media_type is None:
            raise SystemExit(f"unsupported media type: {match.group(1)}")
        if not path.is_file():
            raise SystemExit(f"missing file: {match.group(1)}")
        data = base64.b64encode(path.read_bytes()).decode("ascii")
        return f'src="data:{media_type};base64,{data}"'

    return _SRC.sub(inline, source)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    built = build(SOURCE.read_text(encoding="utf-8"), ASSETS)
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.is_file() else ""
        if current != built:
            print(f"{OUTPUT.relative_to(ROOT)} is stale; run scripts/build_portfolio.py")
            return 1
        return 0
    OUTPUT.write_text(built, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)} ({len(built.encode('utf-8')):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
