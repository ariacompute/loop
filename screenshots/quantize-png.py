#!/usr/bin/env python3
"""Normalise screenshots so Chromium raster noise cannot change bytes.

Chromium varies a few channel values on isolated glyph/border pixels between
launches. Quantising to a coarse palette with shifted boundaries and then
applying a 3x3 median filter removes those specks while preserving text and
layout. Pillow is a dev dependency so this stays fast and deterministic.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageFilter

STEP = 16
BIAS = 12  # shift quantisation boundaries away from common glyph-edge values
LOOKUP = [min(255, ((value + BIAS) // STEP) * STEP) for value in range(256)]


def quantise(path: Path) -> None:
    with Image.open(path) as source:
        image = source.copy() if source.mode in {"RGB", "RGBA"} else source.convert("RGBA")
    channels = image.split()
    if image.mode == "RGBA":
        red, green, blue, alpha = channels
        image = Image.merge(
            "RGBA", (red.point(LOOKUP), green.point(LOOKUP), blue.point(LOOKUP), alpha)
        )
    else:
        red, green, blue = channels
        image = Image.merge("RGB", (red.point(LOOKUP), green.point(LOOKUP), blue.point(LOOKUP)))
    image = image.filter(ImageFilter.MedianFilter(3))
    image.save(path, format="PNG", compress_level=6)


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("usage: quantize-png.py <png-or-directory> [...]")
    for argument in sys.argv[1:]:
        target = Path(argument)
        paths = sorted(target.glob("*.png")) if target.is_dir() else [target]
        for path in paths:
            quantise(path)


if __name__ == "__main__":
    main()
