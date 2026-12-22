"""Fail if a design value is written outside the stylesheet's tokens section.

The rule (docs/design.md §2): every colour, font size and radius lives once,
as a named token in the tokens section at the top of app/static/css/site.css
(the light palette in `:root`, the dark one under `prefers-color-scheme`),
and the rest of the stylesheet uses the names. Templates carry no inline
styles. The tokens section ends at a comment starting "---- End of tokens":
an explicit line, because it now spans more than one `:root` block.
Words in CLAUDE.md don't stop a slip; this does. `make check` (and so CI)
runs it.

What it catches:
  - in site.css, after the tokens section: a colour value (#hex, rgb(),
    hsl(), oklch() and similar), and a literal number in font-size, font
    or any *-radius (only var(--…), 0 and keywords such as inherit pass);
  - in app/templates/: a style="…" attribute or a <style> element.

Spacing isn't checked: small one-off nudges (a 2px padding, a -1px offset)
are legitimate, and a check that flags everything gets ignored.

    uv run python scripts/check_styles.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLESHEET = ROOT / "app" / "static" / "css" / "site.css"
TEMPLATES = ROOT / "app" / "templates"

COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
COLOUR = re.compile(
    r"#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(",
    re.IGNORECASE,
)
# Properties whose value must come from a token: font sizes and radii.
SIZED = re.compile(
    r"(?<![\w-])(font-size|font|border(?:-[a-z]+)*-radius)\s*:\s*([^;}]+)",
    re.IGNORECASE,
)
TOKEN_REF = re.compile(r"var\(\s*--[\w-]+\s*\)")
# What may be left of a value once its var(--…) references are removed:
# calc(), operators, keywords, and plain numbers that scale a token
# (`calc(var(--x) * 1.5)`). A number with a unit (15px, 1rem, 50%) is a
# hard-coded size and doesn't pass.
ALLOWED_REST = re.compile(
    r"^(?:\s|calc|\(|\)|[*+/-]|\d+(?:\.\d+)?(?![\w%.])|inherit|initial|unset|revert)*$",
    re.IGNORECASE,
)
INLINE_STYLE = re.compile(r"\sstyle\s*=|<style\b", re.IGNORECASE)
# The marker comment must *start* with "---- End of tokens", so a comment
# that merely mentions it (the stylesheet's own header does) doesn't count.
END_OF_TOKENS = re.compile(r"/\*\s*-+\s*End of tokens\b.*?\*/", re.DOTALL)


def _blank_comments(css: str) -> str:
    """Remove comments but keep their newlines, so line numbers stay right."""
    return COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), css)


def tokens_end(css: str) -> int:
    """Index just past the "End of tokens" comment that closes the tokens section.

    Found in the raw text: it's a comment, and comments are blanked before
    the rules are checked. Blanking keeps every character's position, so the
    index is valid in the blanked text too.
    """
    marker = END_OF_TOKENS.search(css)
    if marker is None:
        raise ValueError('no "End of tokens" comment closing the tokens section')
    return marker.end()


def check_stylesheet(css: str, name: str) -> list[str]:
    end = tokens_end(css)
    css = _blank_comments(css)
    errors: list[str] = []
    for number, line in enumerate(css[end:].splitlines(), css[:end].count("\n") + 1):
        for match in COLOUR.finditer(line):
            errors.append(
                f"{name}:{number}: colour value {match.group()!r} outside the tokens "
                "section; add a token and use var(--…)"
            )
        for match in SIZED.finditer(line):
            prop, value = match.group(1), match.group(2).strip()
            if not ALLOWED_REST.match(TOKEN_REF.sub("", value)):
                errors.append(
                    f"{name}:{number}: {prop}: {value} is a literal value; "
                    "use a token (var(--…))"
                )
    return errors


def check_template(html: str, name: str) -> list[str]:
    return [
        f"{name}:{number}: inline style; put it in a class in site.css"
        for number, line in enumerate(html.splitlines(), 1)
        if INLINE_STYLE.search(line)
    ]


def main() -> int:
    errors = check_stylesheet(
        STYLESHEET.read_text(encoding="utf-8"), str(STYLESHEET.relative_to(ROOT))
    )
    for path in sorted(TEMPLATES.rglob("*.html")):
        errors += check_template(
            path.read_text(encoding="utf-8"), str(path.relative_to(ROOT))
        )
    if errors:
        print("\n".join(errors), file=sys.stderr)
        print(
            f"\n✗ {len(errors)} design value(s) outside the tokens (docs/design.md §2)",
            file=sys.stderr,
        )
        return 1
    print("✓ styles use tokens only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
