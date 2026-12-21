"""Wrap a PNG in the ICO format: the favicon.ico browsers ask for by default.

An .ico file is a small directory header followed by images, and every
current browser accepts a PNG as one of those images. So no image library is
needed: a 22-byte header, then the PNG's bytes unchanged.

    uv run python scripts/make_favicon_ico.py <in.png> <out.ico>

`make favicon` renders the PNG from app/static/img/favicon.svg and calls this.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path


def png_to_ico(png: bytes) -> bytes:
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    width, height = struct.unpack(">II", png[16:24])
    if width > 256 or height > 256:
        raise ValueError(f"an ICO image can be at most 256×256, got {width}×{height}")
    header = struct.pack("<HHH", 0, 1, 1)  # reserved, type 1 = icon, one image
    entry = struct.pack(
        "<BBBBHHII",
        width % 256,  # 0 means 256
        height % 256,
        0,  # no colour palette
        0,  # reserved
        1,  # colour planes
        32,  # bits per pixel
        len(png),  # the image's size in bytes
        6 + 16,  # where the image starts: after the header and this entry
    )
    return header + entry + png


def main() -> int:
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    target.write_bytes(png_to_ico(source.read_bytes()))
    print(f"✓ {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
