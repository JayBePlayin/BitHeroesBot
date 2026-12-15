"""Loot slots of a result screen: what a slot holds, and telling two items apart by their picture.

Every slot is first brought to SLOT_SIZE x SLOT_SIZE pixels, whatever size the game is drawn at, so pictures taken at any
window size compare with each other and with the icons saved by earlier versions of the bot.

A slot is a picture framed by a border whose color is the item's rarity. XP, gold and gems also come as slots. An
amount is written in the top right corner unless there is only one; gear shows a pulsing red or green arrow in the top
left corner (better or worse than what the player wears), which is painted out before pictures are compared."""

import base64
import io

import cv2
import numpy as np
from PIL import Image

from bitbot.game import digits

SLOT_SIZE = 60
BORDER_COLORS = {
    "white": (254, 254, 254), "green": (120, 252, 138), "blue": (117, 138, 254), "yellow": (242, 220, 113),
    "purple": (190, 90, 230), "orange": (250, 150, 60), "red": (240, 70, 70),
}
EMPTY_SLOT = (55, 65, 79)
# Where the amount is written, and the height of its digits
AMOUNT_BOX = (4, 6, 58, 24)
AMOUNT_HEIGHT = 12
# Share of each side of the border that must have its color for nothing to be in front of the slot
CLEAN_BORDER = 0.8
# How far in from the slot's edge each side of the border can be (slots aren't all the same width)
BORDER_SEARCH = 6
# Inside the border: where an amount can be painted out
PICTURE_AREA = (3, 3, 55, 55)
# The gear's arrow: its corner, the columns of its shaft, and its colors (red points down, green up)
ARROW_AREA = (4, 3, 23, 26)
ARROW_SHAFT = range(10, 16)
_ARROW_TESTS = (lambda p: p[0] > 120 and p[1] < p[0] * 0.55 and p[2] < p[0] * 0.55,
                lambda p: p[1] > 120 and p[0] < p[1] * 0.7 and p[2] < p[1] * 0.7)
# Comparing pictures: smoothed, aligned on the border's corner, LOOK_SHIFT pixels of play, the arrow's corner and the
# amount left out. The worst LOOK_BLOCK-sized block of difference (0-255) catches a small part that differs (a gem of
# another color). Same item: at most 63 apart on real screens; different items of one border: 93 or more
LOOK_SIZE = 56
LOOK_INNER = (6, 6, 50, 50)
LOOK_SHIFT = 2
LOOK_BLOCK = 6
LOOK_SAME = 78
LOOK_MEAN_GAP = 25
# A coarse picture, to group drops quickly
SIGNATURE_SIZE = 10
SAME_SIGNATURE = 18


# =======================
# READING A SLOT
# =======================

def normalize(crop: Image.Image) -> Image.Image:
    crop = crop.convert("RGB")
    return crop if crop.size == (SLOT_SIZE, SLOT_SIZE) else crop.resize((SLOT_SIZE, SLOT_SIZE), Image.BOX)


def border_color(slot: Image.Image) -> str | None:
    """The rarity color of the slot's border, None for an empty slot (or none at all)."""
    points = [slot.getpixel((1, y)) for y in range(15, 45, 3)] + [slot.getpixel((x, 58)) for x in range(15, 45, 5)]
    average = tuple(sum(point[i] for point in points) / len(points) for i in range(3))
    distance = lambda color: sum(abs(a - b) for a, b in zip(average, color))
    if distance(EMPTY_SLOT) < 60 or max(average) < 110:
        return None
    return min(BORDER_COLORS, key=lambda name: distance(BORDER_COLORS[name]))


def read_slot(slot: Image.Image, border: str) -> dict:
    """kind ("xp", "gold", "gems" or "item"), the amount as written and its value, the border, a coarse signature and the
    slot's picture (PNG, base64)."""
    pixels = np.asarray(slot, dtype=np.int16)
    inside = pixels[6:54, 6:54]
    red, green, blue = inside[..., 0], inside[..., 1], inside[..., 2]
    gold_pixels = int(((red > 200) & (green > 120) & (green < 210) & (blue < 90)).sum())
    gem_pixels = int(((blue > 180) & (red < 130) & (green > 110)).sum())
    # The big XP letters under the amount
    letter_pixels = int((pixels[22:42, 12:48].min(axis=2) > 200).sum())
    if border == "white" and letter_pixels > 350:
        kind = "xp"
    elif border == "white" and gold_pixels > 300:
        kind = "gold"
    elif border == "white" and gem_pixels > 300 and gold_pixels == 0 and letter_pixels < 120:
        kind = "gems"
    else:
        kind = "item"
    corner = slot.crop(AMOUNT_BOX)
    if kind in ("item", "gems") and not digits.segment(corner, 200, right_aligned=True, line_height=AMOUNT_HEIGHT,
                                                       periods_only=True):
        text, amount, exact = None, 1, True
    else:
        text = digits.read(corner, "loot", right_aligned=True, line_height=AMOUNT_HEIGHT)
        parsed = digits.parse_amount(text)
        amount, exact = parsed if parsed is not None else (None, False)
    return {"kind": kind, "amount_text": text, "amount": amount, "is_exact": exact, "border": border,
            "signature": signature(slot), "icon": encode(slot)}


def signature(slot: Image.Image) -> list[int]:
    small = slot.crop((5, 5, 55, 55)).resize((SIGNATURE_SIZE, SIGNATURE_SIZE), Image.BOX)
    values = []
    for y in range(SIGNATURE_SIZE):
        for x in range(SIGNATURE_SIZE):
            # The top right corner holds the amount
            if y < 4 and x >= 4:
                continue
            values.extend(small.getpixel((x, y))[:3])
    return values


def same_signature(first: list[int], second: list[int]) -> bool:
    if not first or len(first) != len(second):
        return False
    return sum(abs(a - b) for a, b in zip(first, second)) / len(first) <= SAME_SIGNATURE


def encode(picture: Image.Image) -> str:
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def decode(data: str | None) -> Image.Image | None:
    if not data:
        return None
    return normalize(Image.open(io.BytesIO(base64.b64decode(data))))


# =======================
# PICTURES
# =======================

def border_lines(picture: Image.Image, border: str) -> tuple[int, int, int, int] | None:
    """Outer column or row of each side of the border (left, top, right, bottom); None when a side isn't its color all
    along, i.e. something is in front of the slot."""
    color = BORDER_COLORS.get(border)
    if color is None:
        return None
    pixels = np.asarray(picture, dtype=np.int16)
    matches = np.abs(pixels - np.array(color)).sum(axis=2) < 90
    size = picture.width
    column_ok = matches[8:size - 8, :].mean(axis=0) >= CLEAN_BORDER
    row_ok = matches[:, 8:size - 8].mean(axis=1) >= CLEAN_BORDER
    left = next((x for x in range(BORDER_SEARCH) if column_ok[x]), None)
    right = next((x for x in range(size - 1, size - 1 - BORDER_SEARCH, -1) if column_ok[x]), None)
    top = next((y for y in range(BORDER_SEARCH) if row_ok[y]), None)
    bottom = next((y for y in range(size - 1, size - 1 - BORDER_SEARCH, -1) if row_ok[y]), None)
    if None in (left, top, right, bottom):
        return None
    return left, top, right, bottom


def _arrow_test(picture: Image.Image):
    """The color test of the gear's arrow, None when the slot has no arrow."""
    x1, y1, x2, y2 = ARROW_AREA
    for is_arrow in _ARROW_TESTS:
        shaft = [y for y in range(y1, y2) if all(is_arrow(picture.getpixel((x, y))) for x in ARROW_SHAFT)
                 and not is_arrow(picture.getpixel((ARROW_SHAFT.start - 2, y)))
                 and not is_arrow(picture.getpixel((ARROW_SHAFT.stop + 1, y)))]
        head = [y for y in range(y1, y2) if sum(is_arrow(picture.getpixel((x, y))) for x in range(x1, x2)) >= 10]
        if len(shaft) >= 5 and head:
            return is_arrow
    return None


def without_arrow(picture: Image.Image) -> Image.Image:
    is_arrow = _arrow_test(picture)
    if is_arrow is None:
        return picture
    x1, y1, x2, y2 = ARROW_AREA
    mask = np.zeros((picture.height, picture.width), np.uint8)
    for y in range(y1, y2):
        for x in range(x1, x2):
            if is_arrow(picture.getpixel((x, y))):
                mask[y, x] = 255
    # Its shading too, never outside its corner
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8))
    corner = np.zeros_like(mask)
    corner[y1:y2, x1:x2] = 1
    return Image.fromarray(cv2.inpaint(np.array(picture), mask * corner, 3, cv2.INPAINT_TELEA))


def _amount_pixels(picture: Image.Image) -> np.ndarray:
    lit = np.zeros((picture.height, picture.width), np.uint8)
    x1, y1 = AMOUNT_BOX[:2]
    for kind, bitmap, (left, top, right, bottom) in digits.segment(picture.crop(AMOUNT_BOX), 200, right_aligned=True,
                                                                     line_height=AMOUNT_HEIGHT, periods_only=True):
        if bitmap is None:
            lit[y1 + top:y1 + bottom + 1, x1 + left:x1 + right + 1] = 1
        else:
            lit[y1 + top:y1 + bottom + 1, x1 + left:x1 + right + 1] |= bitmap.astype(np.uint8)
    return lit


def without_amount(picture: Image.Image) -> Image.Image:
    """The amount in the top right corner painted out with what's around it."""
    x1, y1 = AMOUNT_BOX[:2]
    glyphs = digits.segment(picture.crop(AMOUNT_BOX), 200, right_aligned=True, line_height=AMOUNT_HEIGHT,
                            periods_only=True)
    if not glyphs:
        return picture
    left = max(PICTURE_AREA[0], x1 + min(box[0] for _, _, box in glyphs) - 2)
    right = min(PICTURE_AREA[2], x1 + max(box[2] for _, _, box in glyphs) + 3)
    top = max(PICTURE_AREA[1], y1 + min(box[1] for _, _, box in glyphs) - 2)
    bottom = min(PICTURE_AREA[3], y1 + max(box[3] for _, _, box in glyphs) + 3)
    mask = np.zeros((picture.height, picture.width), np.uint8)
    mask[top:bottom, left:right] = 255
    return Image.fromarray(cv2.inpaint(np.array(picture), mask, 3, cv2.INPAINT_TELEA))


def clean_picture(slot: dict) -> Image.Image | None:
    """A slot's picture as an icon: no arrow, no amount, cut along its border."""
    picture = decode(slot.get("icon"))
    if picture is None:
        return None
    lines = border_lines(picture, slot["border"])
    picture = without_amount(without_arrow(picture))
    return picture.crop((lines[0], lines[1], lines[2] + 1, lines[3] + 1)) if lines else picture


def look(slot: dict) -> tuple | None:
    """A slot's picture made ready to compare (same_look)."""
    picture = decode(slot.get("icon"))
    if picture is None:
        return None
    lines = border_lines(picture, slot["border"])
    left, top = lines[:2] if lines else (1, 1)
    keep = np.ones((picture.height, picture.width), bool)
    x1, y1, x2, y2 = ARROW_AREA
    keep[y1:y2, x1:x2] = False
    keep &= cv2.dilate(_amount_pixels(picture), np.ones((5, 5), np.uint8)) == 0
    array = cv2.GaussianBlur(np.asarray(picture, dtype=np.float32), (3, 3), 0)
    array = np.pad(array, ((0, LOOK_SIZE), (0, LOOK_SIZE), (0, 0)))[top:top + LOOK_SIZE, left:left + LOOK_SIZE]
    keep = np.pad(keep, ((0, LOOK_SIZE), (0, LOOK_SIZE)))[top:top + LOOK_SIZE, left:left + LOOK_SIZE]
    ix1, iy1, ix2, iy2 = LOOK_INNER
    inner = keep[iy1:iy2, ix1:ix2]
    mean = array[iy1:iy2, ix1:ix2][inner].mean(axis=0) if inner.any() else np.zeros(3)
    return array, keep, mean


def same_look(first: tuple | None, second: tuple | None) -> bool:
    if first is None or second is None:
        return False
    (a, keep_a, mean_a), (b, keep_b, mean_b) = first, second
    if np.abs(mean_a - mean_b).max() > LOOK_MEAN_GAP:
        return False
    x1, y1, x2, y2 = LOOK_INNER
    shifts = sorted(((dx, dy) for dx in range(-LOOK_SHIFT, LOOK_SHIFT + 1) for dy in range(-LOOK_SHIFT, LOOK_SHIFT + 1)),
                    key=lambda shift: abs(shift[0]) + abs(shift[1]))
    for dx, dy in shifts:
        keep = keep_a[y1:y2, x1:x2] & keep_b[y1 + dy:y2 + dy, x1 + dx:x2 + dx]
        difference = np.abs(a[y1:y2, x1:x2] - b[y1 + dy:y2 + dy, x1 + dx:x2 + dx]).max(axis=2) * keep
        counts = cv2.blur(keep.astype(np.float32), (LOOK_BLOCK, LOOK_BLOCK))
        blocks = cv2.blur(difference, (LOOK_BLOCK, LOOK_BLOCK)) / np.maximum(counts, 1e-6)
        if np.where(counts > 0.7, blocks, 0).max() <= LOOK_SAME:
            return True
    return False
