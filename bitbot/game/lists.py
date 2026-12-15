"""Reading the game's scrolling lists (zones, tiers, Trials difficulties, Invasion waves) and its carousels' page dots.

A list shows a few rows of text on a dark background. Each row is read with Tesseract, after the text is made black on
white and enlarged; the numbers in it ("TIER 6", "110 - 139", "WAVE 75") are what the bot relies on."""

import re

import numpy as np
from PIL import Image, ImageOps

from bitbot.game import ocr

TEXT_BRIGHTNESS = 150
TEXT_ZOOM = 3
# Fewer columns of bright pixels than this is a speck, not text
MIN_INK_COLUMNS = 3
# Share of a picture's width (or height) a bright line spans to be a frame
FRAME_SHARE = 0.8
# Lines of text shorter than this (pixels) are specks
MIN_LINE_HEIGHT = 6
# How alike a phrase read by Tesseract has to be to the one looked for (mentions)
PHRASE_MATCH = 0.82
# A list row's frame: how bright the line at its top is, and how far below the row's start it is
ROW_EDGE_BRIGHTNESS = 190
ROW_EDGE = 4


def text_picture(picture: Image.Image, threshold: int = TEXT_BRIGHTNESS, zoom: int = TEXT_ZOOM) -> Image.Image | None:
    """Bright text on a dark background, as black text on white, bigger, with a margin. None when there's no text."""
    gray = np.asarray(picture.convert("RGB"), dtype=np.int16).max(axis=2)
    ink = gray >= threshold
    # A row's frame: bright lines across most of the picture, not text
    ink[ink.mean(axis=1) > FRAME_SHARE, :] = False
    ink[:, ink.mean(axis=0) > FRAME_SHARE] = False
    columns, rows = np.flatnonzero(ink.any(axis=0)), np.flatnonzero(ink.any(axis=1))
    if columns.size < MIN_INK_COLUMNS:
        return None
    ink = ink[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]
    small = Image.fromarray(np.where(ink, 0, 255).astype(np.uint8))
    return ImageOps.expand(small.resize((small.width * zoom, small.height * zoom), Image.NEAREST), 12, fill=255)


def read_row(picture: Image.Image, threshold: int = TEXT_BRIGHTNESS) -> str:
    """The text of a row of a list or a window's line (its lines joined by a space); empty when it holds none.
    Tesseract's block mode now and then returns nothing for one short word ("HARD") or one digit: its single-word and
    single-character modes read those."""
    text = text_picture(picture, threshold)
    if text is None:
        return ""
    lines = " ".join(ocr.read_text(text, "--psm 6").split())
    return lines or ocr.read_text(text, "--psm 8") or ocr.read_text(text, "--psm 10")


def numbers(text: str) -> list[int]:
    # Tesseract now and then reads a pixel-font 0 as O and a 1 as I or L
    cleaned = text.upper().replace("O", "0").replace("I", "1").replace("L", "1").replace("S", "5")
    return [int(number) for number in re.findall(r"\d+", cleaned)]


def tier_of(text: str) -> int | None:
    """"TIER 6" is 6."""
    match = re.search(r"T\s*[I1L]\s*E\s*R\s*([0-9OIL]{1,2})", text.upper())
    if not match:
        return None
    found = numbers(match.group(1))
    return found[0] if found else None


def range_of(text: str) -> tuple[int, int] | None:
    """"110 - 139" is (110, 139)."""
    found = numbers(text)
    if len(found) >= 2 and found[0] <= found[1]:
        return found[-2], found[-1]
    return None


def same_name(read: str, name: str) -> float:
    """How alike a name read by Tesseract is to a known name (0-1), ignoring case, spaces and punctuation."""
    from difflib import SequenceMatcher
    simplify = lambda text: re.sub(r"[^A-Z0-9]", "", text.upper())
    return SequenceMatcher(None, simplify(read), simplify(name)).ratio()


def mentions(text: str, phrase: str) -> bool:
    """Whether the text says the phrase. Tesseract misreads a letter of the game's font now and then ("HOT ENOUGH",
    "FURCHASE"): words of 6 letters or more may have one or two wrong."""
    if phrase in text:
        return True
    length = len(phrase.split())
    words = text.split()
    if len(re.sub(r"[^A-Z]", "", phrase)) < 6:
        return False
    return any(same_name(" ".join(words[start:start + length]), phrase) >= PHRASE_MATCH
               for start in range(len(words) - length + 1))


def page_dots(picture: Image.Image, box: tuple[int, int, int, int], lit: tuple[int, int, int], dim: tuple[int, int, int],
              tolerance: int = 40) -> tuple[int, int] | None:
    """(current page, page count) from a carousel's dots in box: one dot in the lit color, the others dim. Pages count
    from 1. None when the dots can't be told apart."""
    area = np.asarray(picture.convert("RGB").crop(box), dtype=np.int16)
    near = lambda color: (np.abs(area - np.array(color)).max(axis=2) <= tolerance)
    lit_columns = _blobs(near(lit).any(axis=0))
    dim_columns = _blobs(near(dim).any(axis=0))
    if len(lit_columns) != 1:
        return None
    dots = sorted(lit_columns + dim_columns)
    return dots.index(lit_columns[0]) + 1, len(dots)


def _blobs(columns: np.ndarray) -> list[int]:
    """Centers of the runs of True in a row of booleans."""
    centers, start = [], None
    for index, value in enumerate(list(columns) + [False]):
        if value and start is None:
            start = index
        elif not value and start is not None:
            centers.append((start + index - 1) // 2)
            start = None
    return centers


def row_numbers(picture: Image.Image, threshold: int = 120, ink: str = "luminance") -> list[list[int]]:
    """The numbers written in a list row, a list for each line of text, read with the game's learned digit glyphs
    (Tesseract often misreads the pixel font's digits). Dashes and spaces end a number ("140 - 232" is [140, 232]);
    a letter may read as a stray digit ("TIER 6" is [1, 6]): the value that matters is a line's last number.
    ink: which pixels are text: "luminance" (bright), "white" (all three channels bright, on a colored background) or
    "any" (any channel bright: pure red text on a dark background)."""
    from bitbot.game import digits
    rgb = picture.convert("RGB")
    shades = np.asarray(rgb).max(axis=2) if ink == "any" else digits.ink(rgb, by_luminance=ink == "luminance")
    mask = shades > threshold
    mask[mask.mean(axis=1) > FRAME_SHARE, :] = False
    mask[:, mask.mean(axis=0) > FRAME_SHARE] = False
    lines = []
    for top, bottom in _runs(mask.any(axis=1)):
        if bottom - top + 1 < MIN_LINE_HEIGHT:
            continue
        glyphs = sorted((glyph for glyph in digits.cut_glyphs(mask[top:bottom + 1]) if glyph[0] == "full"),
                        key=lambda glyph: glyph[2][0])
        height = max((box[3] - box[1] + 1 for _, _, box in glyphs), default=0)
        numbers, number, last_right = [], "", None
        for _, _, box in glyphs:
            digit = digits.classify(digits.cut(shades[top:bottom + 1], box))
            tall = box[3] - box[1] + 1 >= height * 0.75
            gap = box[0] - last_right if last_right is not None else 0
            if number and (gap > height * 0.6 or not (tall and digit and digit.isdigit())):
                numbers.append(int(number))
                number = ""
            if tall and digit and digit.isdigit():
                number += digit
            last_right = box[2]
        if number:
            numbers.append(int(number))
        if numbers:
            lines.append(numbers)
    return lines


def rows_offset(area: Image.Image, row_height: int) -> int:
    """How much lower than the top of the area its first full row starts (0 when the rows start right at the top): told
    by the bright line at the top of each row's frame."""
    level = np.asarray(area.convert("L"), dtype=np.float32).mean(axis=1)
    starts = [first for first, _ in _runs(level > ROW_EDGE_BRIGHTNESS)]
    if not starts:
        return 0
    offsets = [(start - ROW_EDGE) % row_height for start in starts]
    offset = max(set(offsets), key=offsets.count)
    # A pixel or two either way is the edge's smoothing
    return 0 if min(offset, row_height - offset) <= 2 else offset


def _runs(flags) -> list[tuple[int, int]]:
    """(first, last) index of each run of True."""
    runs, start = [], None
    for index, value in enumerate(list(flags) + [False]):
        if value and start is None:
            start = index
        elif not value and start is not None:
            runs.append((start, index - 1))
            start = None
    return runs
