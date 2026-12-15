"""Reading the game's numbers (gold total, level, XP bar, loot amounts, the town's counters).

The game's pixel font confuses general OCR (8 and 6, 7 and 1), so each glyph is compared with glyphs of that font read
by eye from real screens, kept in resources/data/number_glyphs.json. A glyph is cut out with its shades of gray (the
smallest numbers are 8 pixels high: an 8 and a 3 differ by a few gray pixels), brought to a small grid and matched to the
closest sample. A glyph close to two different digits isn't read: a number comes back exact or as None, never as a
guess."""

import json
import re

import cv2
import numpy as np
from PIL import Image

from bitbot import paths

GLYPHS_FILE = "number_glyphs.json"
# Glyphs are compared on a grid this size (columns, rows), from the dark of the background up to their own brightest pixel
GRID = (8, 10)
BACKGROUND = 30
# A glyph only counts as read this close to a sample (0: identical)...
MAX_DISTANCE = 0.06
# ...and when the closest other digit is clearly further away
MAX_SHARE_OF_SECOND = 0.75
# Glyphs at least this share of the tallest one are digits or letters; smaller ones are , and .
FULL_HEIGHT = 0.6
# Widest gap between two digits next to each other, in heights of the line
WIDEST_GAP = 0.45
# A right aligned amount ends this close to the right of its box
RIGHT_MARGIN = 7
# Its digits are no wider than this share of their height, and start on the same row, give or take these pixels
WIDEST_DIGIT = 1.3
SAME_ROW = 2

# The game squeezes a long XP line to make it fit, which dims its thin parts: tried again at these lower levels
DIMMER_THRESHOLDS = {"small": (125, 110)}

# What each font writes: "686,549", "1.64M", "84,687/158,270", "1.5K"
FORMATS = {
    "big": r"\d{1,3}(,\d{3})*|\d\.\d\d[KM]|\d\d\.\d[KM]|\d{1,3}[KM]",
    "small": r"\d{1,3}(,\d{3})*/\d{1,3}(,\d{3})*",
    "loot": r"\d{1,3}|\d{1,2}\.\d[KM]|\d{1,3}[KM]",
    "town": r"\d{1,3}(,\d{3})*|\d\.\d\d[KM]|\d\d\.\d[KM]|\d{1,3}[KM]|\d{1,4}/\d{1,4}",
}

_glyphs = None
_samples = None


def glyph_data() -> dict:
    global _glyphs
    if _glyphs is None:
        try:
            with open(paths.resource("data", GLYPHS_FILE), encoding="utf-8") as f:
                _glyphs = json.load(f)
        except (OSError, ValueError):
            _glyphs = {"thresholds": {}, "samples": {}}
    return _glyphs


def has_font(font: str) -> bool:
    return bool(glyph_data()["samples"]) and font in glyph_data()["thresholds"]


def ink(image: Image.Image, by_luminance: bool = False) -> np.ndarray:
    """How bright the text is at each pixel: white text has all three channels bright; colored text (town bar) is bright
    in luminance."""
    if by_luminance:
        return np.asarray(image.convert("L"))
    return np.asarray(image.convert("RGB")).min(axis=2)


def lit_mask(image: Image.Image, threshold: int, by_luminance: bool = False) -> np.ndarray:
    return ink(image, by_luminance) > threshold


def cut_glyphs(mask: np.ndarray) -> list[tuple[str, np.ndarray | None, tuple[int, int, int, int]]]:
    """("full", bitmap, box) for digits and letters and ("small", None, box) for punctuation, left to right.
    box = (left, top, right, bottom), inclusive."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    parts = []
    for label in range(1, count):
        left, top, width, height, area = (int(value) for value in stats[label])
        if area < 2:
            continue
        parts.append((left, top, left + width - 1, top + height - 1, labels[top:top + height, left:left + width] == label))
    if not parts:
        return []
    tallest = max(bottom - top + 1 for _, top, _, bottom, _ in parts)
    glyphs = []
    for left, top, right, bottom, bitmap in sorted(parts, key=lambda part: part[0]):
        if bottom - top + 1 >= tallest * FULL_HEIGHT:
            glyphs.append(("full", bitmap, (left, top, right, bottom)))
        else:
            glyphs.append(("small", None, (left, top, right, bottom)))
    return glyphs


def segment(image: Image.Image, threshold: int, right_aligned: bool = False, line_height: int | None = None,
            periods_only: bool = False, by_luminance: bool = False) -> list:
    """The glyphs of a number: ("full", bitmap, box) and ("," or ".", None, box) for its separators. With a line height,
    glyphs of another height are left out; a right aligned number (a loot amount) must end at the right of the box and is
    the group of glyphs closest to it (bright parts of an item's picture next to it aren't digits)."""
    glyphs = cut_glyphs(lit_mask(image, threshold, by_luminance))
    full = [glyph for glyph in glyphs if glyph[0] == "full"]
    if line_height is not None:
        full = [glyph for glyph in full if abs(glyph[2][3] - glyph[2][1] + 1 - line_height) <= line_height * 0.25
                and glyph[2][2] - glyph[2][0] + 1 <= line_height * WIDEST_DIGIT]
        if right_aligned and full and max(box[2] for _, _, box in full) < image.width - RIGHT_MARGIN:
            return []
    if not full:
        return []
    height = max(box[3] - box[1] + 1 for _, _, box in full)
    if right_aligned:
        small = [box for kind, _, box in glyphs if kind == "small"]
        full.sort(key=lambda glyph: glyph[2][2])
        kept = [full[-1]]
        for glyph in reversed(full[:-1]):
            gap_left, gap_right = glyph[2][2], kept[0][2][0]
            has_period = any(gap_left < box[0] and box[2] < gap_right and box[1] >= kept[0][2][1] + height * 0.5
                             for box in small)
            if gap_right - gap_left > height * (1.0 if has_period else 0.5) or abs(glyph[2][1] - kept[0][2][1]) > SAME_ROW:
                break
            kept.insert(0, glyph)
        full = kept
    left, right = full[0][2][0], full[-1][2][2]
    baseline = max(box[3] for _, _, box in full)
    top = min(box[1] for _, _, box in full)
    separators = []
    for kind, _, box in glyphs:
        # A separator sits between two glyphs, low in the line: a comma reaches below the baseline, a period doesn't
        if kind != "small" or box[0] <= left or box[2] >= right or box[1] < top + height * 0.5:
            continue
        if box[1] > baseline or any(box[0] <= glyph[2][2] and box[2] >= glyph[2][0] for glyph in full):
            # Starting under the digits, it's part of what is drawn below them
            continue
        mark = "," if box[3] > baseline + 1 and not periods_only else "."
        if separators and box[0] - separators[-1][2][2] <= 2:
            continue
        separators.append((mark, None, box))
    return sorted(full + separators, key=lambda glyph: glyph[2][0])


def _grid(glyph: np.ndarray) -> np.ndarray:
    shades = (glyph.astype(np.float32) - BACKGROUND) / max(1, int(glyph.max()) - BACKGROUND)
    return cv2.resize(np.clip(shades, 0, 1), GRID, interpolation=cv2.INTER_AREA)


def _learned() -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """The samples of each character: their grids, and their shapes (width / height)."""
    global _samples
    if _samples is None:
        _samples = {}
        for char, samples in glyph_data()["samples"].items():
            glyphs = [np.frombuffer(bytes.fromhex(sample["pixels"]), np.uint8).reshape(-1, sample["width"])
                      for sample in samples]
            _samples[char] = (np.stack([_grid(glyph) for glyph in glyphs]),
                              np.array([glyph.shape[1] / glyph.shape[0] for glyph in glyphs]))
    return _samples


def classify(glyph: np.ndarray) -> str | None:
    """The character drawn in a glyph cut from ink(), None when it looks like none or like two of them."""
    grid, shape = _grid(glyph), glyph.shape[1] / glyph.shape[0]
    distances = sorted((float((((grids - grid) ** 2).mean(axis=(1, 2)) + 0.5 * (shapes - shape) ** 2).min()), char)
                       for char, (grids, shapes) in _learned().items())
    if len(distances) < 2 or distances[0][0] > MAX_DISTANCE \
            or distances[0][0] > distances[1][0] * MAX_SHARE_OF_SECOND:
        return None
    return distances[0][1]


def cut(shades: np.ndarray, box: tuple[int, int, int, int]) -> np.ndarray:
    left, top, right, bottom = box
    return shades[top:bottom + 1, left:right + 1]


def read(image: Image.Image, font: str, right_aligned: bool = False, line_height: int | None = None,
         threshold: int | None = None, by_luminance: bool = False) -> str | None:
    """The number written in the image, None when a glyph isn't recognized or the text isn't a number of that font."""
    if not has_font(font):
        return None
    if threshold is not None:
        return _read_at(image, font, right_aligned, line_height, threshold, by_luminance)
    for level in (glyph_data()["thresholds"].get(font, 200), *DIMMER_THRESHOLDS.get(font, ())):
        text = _read_at(image, font, right_aligned, line_height, level, by_luminance)
        if text is not None:
            return text
    return None


def _read_at(image: Image.Image, font: str, right_aligned: bool, line_height: int | None, threshold: int,
             by_luminance: bool) -> str | None:
    glyphs = segment(image, threshold, right_aligned, line_height, periods_only=font == "loot", by_luminance=by_luminance)
    if not glyphs:
        return None
    shades = ink(image, by_luminance)
    height = max(box[3] - box[1] + 1 for kind, _, box in glyphs if kind == "full")
    text, last_right = "", None
    for kind, _, box in glyphs:
        if kind != "full":
            text += kind
            continue
        char = classify(cut(shades, box))
        if char is None:
            return None
        # A wide gap between two digits: the period between them wasn't seen ("1.33M" would become 133M)
        if text and text[-1].isdigit() and char != "/" and box[0] - last_right > height * WIDEST_GAP:
            return None
        text, last_right = text + char, box[2]
    return text if re.fullmatch(FORMATS[font], text) else None


def read_int(image: Image.Image, font: str, **options) -> int | None:
    text = read(image, font, **options)
    if text is None or not re.fullmatch(r"\d{1,3}(,\d{3})*", text):
        return None
    return int(text.replace(",", ""))


def parse_amount(text: str | None) -> tuple[int, bool] | None:
    """(value, exact) of an amount: "904" is exact; the game cuts longer ones short, "1.5K" is anything from 1,500 to
    1,599 and is given as the middle, 1,550."""
    if text is None:
        return None
    if re.fullmatch(r"\d{1,3}(,\d{3})*", text):
        return int(text.replace(",", "")), True
    bounds = amount_range(text)
    return None if bounds is None else ((bounds[0] + bounds[1] + 1) // 2, False)


def amount_range(text: str | None) -> tuple[int, int] | None:
    """Lowest and highest value a shortened amount stands for: "1.71M" is 1,710,000 to 1,719,999. The game leaves a
    zero decimal out: "1K" is 1.0K, 1,000 to 1,099."""
    match = re.fullmatch(r"(\d{1,3})(\.(\d{1,2}))?([KM])", text or "")
    if match is None:
        return None
    decimals = len(match.group(3) or "")
    if decimals == 0 and len(match.group(1)) < 3:
        decimals = 1
    scale = 1000 if match.group(4) == "K" else 1_000_000
    unit = scale // (10 ** decimals)
    lowest = int(match.group(1)) * scale + int(match.group(3) or 0) * unit
    return lowest, lowest + unit - 1
