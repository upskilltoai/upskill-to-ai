"""The style drift check: design values only in the tokens section, no inline styles.

Each rule is shown failing on a planted value as well as passing on clean
input: a check that has never been seen to fail hasn't been shown to work.
"""

import pytest

from scripts.check_styles import check_stylesheet, check_template, main

TOKENS = """\
:root {
  --accent: #4f46e5;
  --muted: rgb(71 85 105);
  --text-h1: 2.5rem;
  --radius-md: 10px;
}
"""


def errors_in(rules: str) -> list[str]:
    return check_stylesheet(TOKENS + rules, "site.css")


def test_values_inside_the_tokens_section_are_allowed():
    assert errors_in("") == []


def test_token_references_and_keywords_pass():
    clean = """\
.a { color: var(--accent); font-size: var(--text-h1); border-radius: var(--radius-md); }
.b { font: inherit; border-radius: 0; border-top-left-radius: var(--radius-md); }
.c { font-size: calc(var(--text-h1) * 1); background: transparent; }
"""
    assert errors_in(clean) == []


@pytest.mark.parametrize(
    "rule",
    [
        ".x { color: #333; }",
        ".x { background: #4F46E5; }",
        ".x { color: rgb(0 0 0); }",
        ".x { border-color: rgba(0, 0, 0, 0.1); }",
        ".x { color: hsl(240 50% 50%); }",
        ".x { color: oklch(60% 0.2 270); }",
    ],
)
def test_a_colour_outside_the_tokens_fails(rule):
    errors = errors_in(rule)
    assert len(errors) == 1
    assert "colour value" in errors[0]


@pytest.mark.parametrize(
    "rule",
    [
        ".x { font-size: 15px; }",
        ".x { font-size: 1.2rem; }",
        ".x { font: 600 14px/1.5 sans-serif; }",
        ".x { border-radius: 6px; }",
        ".x { border-bottom-right-radius: 4px; }",
        ".x { font-size: calc(var(--text-h1) + 2px); }",
    ],
)
def test_a_literal_font_size_or_radius_fails(rule):
    errors = errors_in(rule)
    assert len(errors) == 1
    assert "literal value" in errors[0]


def test_errors_point_at_the_right_line():
    errors = errors_in("\n.x { color: var(--accent); }\n.y { color: #333; }\n")
    # TOKENS is 6 lines; then a blank line, .x, and .y on line 9.
    assert errors[0].startswith("site.css:9:")


def test_a_colour_mentioned_in_a_comment_is_ignored():
    assert (
        errors_in("/* the old accent was #4f46e5 */\n.x { color: var(--accent); }")
        == []
    )


def test_a_stylesheet_without_a_tokens_section_is_refused():
    with pytest.raises(ValueError):
        check_stylesheet(".x { color: var(--accent); }", "site.css")


def test_inline_styles_in_templates_fail():
    assert check_template('<p style="color: red">hi</p>', "t.html")
    assert check_template("<style>p { color: red }</style>", "t.html")
    assert check_template('<p class="lead">hi</p>', "t.html") == []


def test_the_real_stylesheet_and_templates_pass():
    assert main() == 0
