"""Coordinates and image comparison, without touching the screen.

Qwen3-VL answers in a grid from 0 to 1000 across the picture it was given,
whatever the size of the picture. That makes resizing harmless.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw

GRID = 1000
# LM Studio limits this model to about 2100 image tokens of 32 x 32 pixels, and
# its engine recommends at least 1024 of them for finding things accurately.
_MOST_PIXELS = 2050 * 32 * 32
_FEWEST_PIXELS = 1100 * 32 * 32


@dataclass(frozen=True)
class Area:
    """A rectangle on the desktop in real pixels. left and top can be negative."""

    left: int
    top: int
    width: int
    height: int

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        """Convert a model position to a desktop pixel inside this area."""
        return (
            self.left + min(self.width - 1, int(x / GRID * self.width)),
            self.top + min(self.height - 1, int(y / GRID * self.height)),
        )


def to_absolute(x: int, y: int, desktop: Area) -> tuple[int, int]:
    """Convert a desktop pixel to the 0-65535 range used for mouse input."""
    return (
        ((x - desktop.left) * 65536 + 32768) // desktop.width,
        ((y - desktop.top) * 65536 + 32768) // desktop.height,
    )


def fit_for_model(image: Image.Image) -> Image.Image:
    pixels = image.width * image.height
    factor = 1.0
    if pixels > _MOST_PIXELS:
        factor = (_MOST_PIXELS / pixels) ** 0.5
    elif pixels < _FEWEST_PIXELS:
        factor = (_FEWEST_PIXELS / pixels) ** 0.5
    if factor == 1.0:
        return image
    size = (max(1, round(image.width * factor)), max(1, round(image.height * factor)))
    return image.resize(size, Image.Resampling.LANCZOS)


def changed_pixels(before: Image.Image, after: Image.Image) -> int:
    """How many pixels differ clearly. A new size counts as fully changed."""
    if before.size != after.size:
        return after.width * after.height
    difference = ImageChops.difference(before, after).split()
    strongest = ImageChops.lighter(ImageChops.lighter(*difference[:2]), difference[2])
    return sum(strongest.histogram()[25:])


def around(image: Image.Image, x: int, y: int, reach: int = 60) -> Image.Image:
    return image.crop(
        (max(0, x - reach), max(0, y - reach),
         min(image.width, x + reach), min(image.height, y + reach))
    )


def black_out(
    image: Image.Image, boxes: Sequence[tuple[float, float, float, float]], scale: float
) -> None:
    """Cover private fields. Boxes are in page units, scale converts to pixels."""
    draw = ImageDraw.Draw(image)
    for left, top, right, bottom in boxes:
        draw.rectangle(
            (left * scale - 2, top * scale - 2, right * scale + 2, bottom * scale + 2), fill="black"
        )
