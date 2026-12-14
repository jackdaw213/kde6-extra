"""Fit a physical layout into a window. Pure: no Qt.

Layout units are 1/100 key. The result is in screen pixels: each key has its top-left corner,
size, angle in degrees (clockwise on screen) and the rotation origin relative to its own
top-left corner. The QML view uses a Rotation transform with that origin.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .model import PhysicalKey

UNIT = 100.0  # layout units in one key (1u). The board scale is in pixels per layout unit.
MARGIN = 16.0  # pixels between the board and the edge of its area


@dataclass(frozen=True)
class KeyBox:
    index: int
    x: float
    y: float
    width: float
    height: float
    angle: float
    origin_x: float
    origin_y: float


@dataclass(frozen=True)
class Board:
    width: float
    height: float
    scale: float  # pixels per layout unit
    keys: tuple[KeyBox, ...]


def rotated_corners(key: PhysicalKey) -> tuple[tuple[float, float], ...]:
    """The four corners of a key in layout units, after its rotation around (rx, ry)."""
    angle = math.radians(key.r / 100.0)
    cos, sin = math.cos(angle), math.sin(angle)
    corners = (
        (key.x, key.y),
        (key.x + key.width, key.y),
        (key.x + key.width, key.y + key.height),
        (key.x, key.y + key.height),
    )
    result = []
    for x, y in corners:
        dx, dy = x - key.rx, y - key.ry
        # Screen coordinates (y down): this is a clockwise turn for positive angles.
        result.append((key.rx + dx * cos - dy * sin, key.ry + dx * sin + dy * cos))
    return tuple(result)


def bounds(keys: Sequence[PhysicalKey]) -> tuple[float, float, float, float]:
    """(min x, min y, max x, max y) over all rotated corners."""
    points = [point for key in keys for point in rotated_corners(key)]
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


def fit(keys: Sequence[PhysicalKey], width: float, height: float, margin: float = MARGIN) -> Board:
    """Scale and center the layout so that it fits inside width x height."""
    if not keys:
        return Board(width, height, 1.0, ())
    min_x, min_y, max_x, max_y = bounds(keys)
    span_x = max(max_x - min_x, 1.0)
    span_y = max(max_y - min_y, 1.0)
    avail_w = max(width - 2 * margin, 1.0)
    avail_h = max(height - 2 * margin, 1.0)
    scale = min(avail_w / span_x, avail_h / span_y)
    offset_x = margin + (avail_w - span_x * scale) / 2
    offset_y = margin + (avail_h - span_y * scale) / 2
    boxes = []
    for index, key in enumerate(keys):
        x = (key.x - min_x) * scale + offset_x
        y = (key.y - min_y) * scale + offset_y
        boxes.append(
            KeyBox(
                index=index,
                x=x,
                y=y,
                width=key.width * scale,
                height=key.height * scale,
                angle=key.r / 100.0,
                origin_x=(key.rx - key.x) * scale,
                origin_y=(key.ry - key.y) * scale,
            )
        )
    return Board(width, height, scale, tuple(boxes))
