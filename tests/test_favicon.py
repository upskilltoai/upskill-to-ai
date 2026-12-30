"""The favicon: an SVG for most browsers, /favicon.ico for the rest."""

import re
import struct
import xml.dom.minidom
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from scripts.make_favicon_ico import png_to_ico

client = TestClient(app)


def test_favicon_ico_is_answered_at_the_address_browsers_ask_for():
    response = client.get("/favicon.ico")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/x-icon"
    reserved, kind, count = struct.unpack("<HHH", response.content[:6])
    assert (reserved, kind, count) == (0, 1, 1)  # a valid icon file, one image
    assert response.content[22:30] == b"\x89PNG\r\n\x1a\n"  # holding a PNG


def test_pages_link_both_icons_and_the_svg_is_served():
    html = client.get("/").text
    assert '<link rel="icon" href="/favicon.ico" sizes="any" />' in html
    assert 'type="image/svg+xml"' in html
    svg = client.get("/static/img/favicon.svg")
    assert svg.status_code == 200


def test_the_svg_is_valid_xml():
    # An XML comment containing "--" once made the file invalid, so browsers
    # would have rejected it. Parsing it catches that class of mistake.
    # Our own committed file, not outside input, so the untrusted-XML rule
    # doesn't apply.
    xml.dom.minidom.parse("app/static/img/favicon.svg")  # noqa: S318


def test_the_icon_uses_the_sites_accent_colour():
    # An SVG icon can't read the stylesheet's tokens, so its colour is a copy;
    # it once kept the old accent after a redesign. If this fails, change the
    # SVG's fill, then run `make favicon`.
    css = Path("app/static/css/site.css").read_text()
    accent = re.search(r"--accent: light-dark\((#[0-9a-f]{6}),", css)
    assert accent, "no --accent token in site.css"
    assert f'fill="{accent[1]}"' in Path("app/static/img/favicon.svg").read_text()


def test_png_to_ico_wraps_the_png_unchanged():
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", 64, 64)
    ico = png_to_ico(png + b"rest")
    assert ico[6] == 64 and ico[7] == 64  # width and height in the entry
    assert ico[22:] == png + b"rest"


def test_png_to_ico_refuses_what_an_ico_cannot_hold():
    import pytest

    with pytest.raises(ValueError):
        png_to_ico(b"not a png at all, just bytes")
    too_big = (
        b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", 512, 512)
    )
    with pytest.raises(ValueError):
        png_to_ico(too_big)
