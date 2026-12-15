"""Finds the one button of a window that has only one (CLOSE, COLLECT, OK...): the game always draws it on the middle line
of its window, whatever it says. For windows that show up too rarely to have been measured.

The windows' middle line is the game's own in town, and a little further right in a dungeon."""

from __future__ import annotations

import cv2
import numpy as np

# The game's green and light blue buttons (hue from 0 to 179)
BUTTON_HUES = ((33, 44), (92, 102))
MIN_SATURATION, MIN_BRIGHTNESS = 120, 150
# Sizes in the game's native pixels (720 x 537), and how much of its box a button's color fills
NATIVE_WIDTH = 720
WIDTHS, HEIGHTS = (110, 190), (30, 48)
MIN_FILL = 0.45
# Where the button's center may be, from left to right
MIDDLE = (355, 385)


def single_button(picture) -> tuple[float, float] | None:
    """Where to click the window's only button, or None when there isn't one."""
    pixels = cv2.cvtColor(np.asarray(picture.convert("RGB")), cv2.COLOR_RGB2HSV)
    scale = picture.width / NATIVE_WIDTH
    for low, high in BUTTON_HUES:
        mask = cv2.inRange(pixels, (low, MIN_SATURATION, MIN_BRIGHTNESS), (high, 255, 255))
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        for left, top, width, height, area in stats[1:count]:
            x, y = left + width / 2, top + height / 2
            if WIDTHS[0] * scale <= width <= WIDTHS[1] * scale and HEIGHTS[0] * scale <= height <= HEIGHTS[1] * scale \
                    and area >= MIN_FILL * width * height and MIDDLE[0] * scale <= x <= MIDDLE[1] * scale:
                return float(x), float(y)
    return None
