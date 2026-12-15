"""Where things are on the game's screens, measured on the player's own game (resources/data/layout.json).

Positions are in base coordinates (bitbot.winsys.capture.BASE_SIZE): the game's drawing area at its default size. They
scale with the game when it's drawn bigger and follow the window wherever it is.

The file holds:
- points: spots to click, e.g. "town.quest": [x, y];
- boxes: areas to read, e.g. "result.gold": [left, top, right, bottom];
- probes: how to recognize a screen, e.g. "town": [[x, y, [r, g, b]], ...]: every pixel of a probe has to be close to
  its color (within its tolerance, default 14, looking a few pixels around for a game drawn half a pixel off);
- marks: small pictures cut from the game (resources/data/marks) that show a screen or a button, e.g.
  "town": {"file": "town.png", "at": [x, y], "slack": 8, "score": 0.9}: found when the picture is within `slack`
  pixels of where it was cut;
- values: anything else measured (distances, sizes)."""

import json
import os

import cv2
import numpy as np
from PIL import Image

from bitbot import paths

DEFAULT_TOLERANCE = 14
DEFAULT_RADIUS = 2
DEFAULT_SLACK = 8
DEFAULT_SCORE = 0.9
# Largest mean difference of the color channels (0-255) between a mark and the spot it matches
DEFAULT_COLOR = 32


class Layout:

    def __init__(self, data: dict | None = None):
        if data is None:
            try:
                with open(paths.resource("data", "layout.json"), encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
        self.points = {name: tuple(value) for name, value in data.get("points", {}).items()}
        self.boxes = {name: tuple(value) for name, value in data.get("boxes", {}).items()}
        self.probes = data.get("probes", {})
        self.marks = data.get("marks", {})
        self.values = data.get("values", {})
        self._mark_pictures: dict[str, np.ndarray] = {}

    def point(self, name: str) -> tuple[float, float]:
        return self.points[name]

    def box(self, name: str) -> tuple[int, int, int, int]:
        return self.boxes[name]

    def value(self, name: str, default=None):
        return self.values.get(name, default)

    def matches(self, picture, name: str, tolerance: int | None = None, radius: int | None = None,
                need: float = 1.0) -> bool:
        """Whether the picture (base size, RGB) shows the probe's colors. need: share of the probe's pixels that must
        match (1.0 = all of them)."""
        probe = self.probes.get(name)
        if not probe:
            return False
        pixels = picture.load()
        width, height = picture.size
        hits = 0
        for entry in probe:
            x, y, color = entry[0], entry[1], entry[2]
            limit = entry[3] if len(entry) > 3 else (tolerance if tolerance is not None else DEFAULT_TOLERANCE)
            around = DEFAULT_RADIUS if radius is None else radius
            found = False
            for dy in range(-around, around + 1):
                for dx in range(-around, around + 1):
                    px, py = int(x) + dx, int(y) + dy
                    if 0 <= px < width and 0 <= py < height:
                        actual = pixels[px, py]
                        if all(abs(actual[i] - color[i]) <= limit for i in range(3)):
                            found = True
                            break
                if found:
                    break
            hits += found
        return hits >= need * len(probe)

    # =======================
    # MARKS
    # =======================

    def mark_picture(self, name: str) -> np.ndarray | None:
        if name not in self._mark_pictures:
            mark = self.marks.get(name)
            try:
                picture = Image.open(paths.resource("data", "marks", mark["file"])).convert("RGB")
                self._mark_pictures[name] = np.asarray(picture)
            except (OSError, KeyError, TypeError):
                self._mark_pictures[name] = None
        return self._mark_pictures[name]

    def find(self, picture, name: str, anywhere: bool = False) -> tuple[float, tuple[float, float]] | None:
        """(score 0-1, center in base coordinates) of the mark where it matches best: near where it was cut, or anywhere
        in the picture. None when the mark is unknown."""
        mark = self.marks.get(name)
        template = self.mark_picture(name)
        if mark is None or template is None:
            return None
        height, width = template.shape[:2]
        if anywhere:
            left, top = 0, 0
            area = np.asarray(picture.convert("RGB"))
        else:
            slack = mark.get("slack", DEFAULT_SLACK)
            x, y = mark["at"]
            left, top = max(0, int(x) - slack), max(0, int(y) - slack)
            area = np.asarray(picture.convert("RGB").crop((left, top, int(x) + width + slack, int(y) + height + slack)))
        if area.shape[0] < height or area.shape[1] < width:
            return 0.0, (0.0, 0.0)
        scores = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
        _, best, _, (bx, by) = cv2.minMaxLoc(scores)
        if not np.isfinite(best):
            best = 0.0
        # The match ignores overall brightness and color, so a look-alike in other colors (a dark button instead of
        # a blue one) would pass: the colors have to be close too
        patch = area[by:by + height, bx:bx + width].astype(np.int16)
        if np.abs(patch - template.astype(np.int16)).mean() > mark.get("color", DEFAULT_COLOR):
            best = 0.0
        return float(best), (left + bx + width / 2, top + by + height / 2)

    def shows(self, picture, name: str) -> bool:
        """The mark shows where it was cut. A name without a mark of its own stands for its family: "result.victory"
        shows when any of "result.victory.cleared", "result.victory.raid"... does (one screen, several looks)."""
        if name not in self.marks:
            return any(self.shows(picture, member) for member in self.marks if member.startswith(name + "."))
        found = self.find(picture, name)
        return found is not None and found[0] >= self.marks[name].get("score", DEFAULT_SCORE)

    def locate(self, picture, name: str) -> tuple[float, float] | None:
        """Center of the mark anywhere in the picture, None when it isn't there."""
        found = self.find(picture, name, anywhere=True)
        if found is None or found[0] < self.marks[name].get("score", DEFAULT_SCORE):
            return None
        return found[1]
