"""The light/dark switch: what the server sends (behaviour is checked in a browser)."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)
CSS = Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "site.css"


def test_the_script_loads_in_the_head_from_this_site():
    html = client.get("/").text
    head = html.split("</head>", 1)[0]
    # In <head>, so a stored choice applies before the first paint; versioned
    # like the stylesheet; same origin, so the Content-Security-Policy allows it.
    assert re.search(r'<script src="/static/js/theme\.js\?v=[^"]+"></script>', head)


def test_the_switch_is_hidden_until_its_script_reveals_it():
    html = client.get("/").text
    button = re.search(r"<button[^>]*data-theme-switch[^>]*>.*?</button>", html, re.S)
    assert button, "no theme switch in the header"
    assert " hidden" in button.group().split(">", 1)[0]
    # Its name for screen readers: "Theme: Auto" until the script says otherwise.
    assert "Theme: " in button.group() and "Auto" in button.group()


def test_the_script_is_served_as_javascript():
    response = client.get("/static/js/theme.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


def test_each_colour_lives_in_one_place_and_data_theme_pins_it():
    css = CSS.read_text(encoding="utf-8")
    tokens = css.split("---- End of tokens", 1)[0]
    # Both values in one token, no second palette to keep in step.
    assert "--bg: light-dark(" in tokens
    assert "prefers-color-scheme" not in tokens
    assert ':root[data-theme="dark"]' in tokens and "color-scheme: dark" in tokens
    assert ':root[data-theme="light"]' in tokens and "color-scheme: light" in tokens
