"""Reading a result screen (level, XP bar, gold total, every drop) and the town's top bar (level, gems, gold, energy).

Reading happens at the scale the number glyphs and drop pictures were learned at (game.legacy), where a loot slot is 60
pixels. The loot list shows two rows of three slots; longer lists scroll, and each picture of the scrolled list shows
some rows again: the rows are joined where they overlap."""

import re

import numpy as np
from PIL import Image

from bitbot.game import digits, legacy
from bitbot.session import slots

SLOT = slots.SLOT_SIZE
# A slot's bottom border starts this far below its corner
BORDER_BOTTOM = 58
BORDER_LINE = 0.8
# Average change of the loot list's pixels (0-255): above, the list moved; below, it stopped
LOOT_MOVED = 2.0
LOOT_STILL = 0.5
TOWN_ENERGY_THRESHOLD = 160


def _box(layout, name):
    return legacy.box(*layout.box(name))


def _columns(layout) -> list[int]:
    return [legacy.point(x, 0)[0] for x in layout.value("result.loot_columns")]


def _row_tops(layout) -> tuple[int, int]:
    first, second = layout.value("result.loot_rows")
    return legacy.point(0, first)[1], legacy.point(0, second)[1]


def read_result(picture: Image.Image, layout) -> dict:
    view = legacy.view(picture).convert("RGB")
    reading = {"level": None, "exp": None, "gold_total": None, "loot": None, "loot_cut": False}
    level = digits.read(view.crop(_box(layout, "result.level")), "big")
    reading["level"] = int(level) if level and level.isdigit() else None
    exp = digits.read(view.crop(_box(layout, "result.exp")), "small")
    if exp:
        current, needed = (int(part.replace(",", "")) for part in exp.split("/"))
        # A misread digit can make the bar fuller than full
        reading["exp"] = [current, needed] if current < needed else None
    reading["gold_total"] = digits.read(view.crop(_box(layout, "result.gold")), "big")
    rows = loot_rows(view, layout)
    reading["loot"] = [slot for row in rows for slot in row]
    reading["loot_cut"] = len(reading["loot"]) == 6
    return reading


def loot_rows(view: Image.Image, layout) -> list[list[dict]]:
    """The rows of the loot list a picture shows whole, top to bottom, wherever the list is scrolled."""
    view = view.convert("RGB")
    columns = _columns(layout)
    first, second = _row_tops(layout)
    pixels = np.asarray(view, dtype=np.int16)
    rows, y = [], first - 1
    while y <= second + 1:
        if not _is_slot_top(view, pixels, columns[0], y):
            y += 1
            continue
        row = []
        for x in columns:
            box = slots.normalize(view.crop((x, y, x + SLOT, y + SLOT)))
            border = slots.border_color(box)
            if border is None:
                # Slots fill in order: the last row may be short
                break
            row.append(slots.read_slot(box, border))
        rows.append(row)
        y += SLOT
    return rows


def has_more_loot(picture: Image.Image, layout) -> bool:
    """Whether the list may go on below the six slots shown: the sixth is filled."""
    view = legacy.view(picture).convert("RGB")
    columns = _columns(layout)
    _, second = _row_tops(layout)
    box = slots.normalize(view.crop((columns[2], second, columns[2] + SLOT, second + SLOT)))
    return slots.border_color(box) is not None


def loot_change(first: Image.Image, second: Image.Image, layout) -> float:
    box = layout.box("result.loot_viewport")
    a, b = (np.asarray(picture.convert("L").crop(box), dtype=np.int16) for picture in (first, second))
    return float(np.abs(a - b).mean())


def merge_loot(windows: list[list[list[dict]]]) -> tuple[list[dict], bool]:
    """The whole loot list from pictures scrolled further and further: each picture's rows follow the ones before, the
    rows shown again left out (each drop keeps the amount whichever picture read it). False when a picture doesn't follow
    the one before (a row may be missing)."""
    rows, joined = [], True
    for window in windows:
        overlap = next((count for count in range(min(len(rows), len(window)), 0, -1)
                        if all(_same_row(a, b) for a, b in zip(rows[-count:], window[:count]))), 0)
        if rows and window and overlap == 0:
            joined = False
        for kept, again in zip(rows[len(rows) - overlap:], window[:overlap]):
            for index, (slot, other) in enumerate(zip(kept, again)):
                if slot["amount"] is None and other["amount"] is not None:
                    kept[index] = other
        rows.extend(window[overlap:])
    return [slot for row in rows for slot in row], joined


def _same_row(first: list[dict], second: list[dict]) -> bool:
    return len(first) == len(second) and all(
        a["border"] == b["border"] and slots.same_signature(a["signature"], b["signature"])
        and (a["amount"] is None or b["amount"] is None or a["amount_text"] == b["amount_text"])
        for a, b in zip(first, second))


def _is_slot_top(view: Image.Image, pixels: np.ndarray, x: int, y: int) -> bool:
    """A slot's corner: its bottom border 58 lines lower (two lines thick), its top border within 2 lines, and its left
    border all the way down. The top border of the row below looks like a bottom border: the other two tell them apart."""
    if y < 0 or y + BORDER_BOTTOM + 2 >= view.height:
        return False
    box = slots.normalize(view.crop((x, y, x + SLOT, y + SLOT)))
    border = slots.border_color(box)
    if border is None:
        return False
    color = np.array(slots.BORDER_COLORS[border])
    is_color = lambda row, x1, x2: (np.abs(pixels[row, x1:x2] - color).sum(axis=1) < 90)
    line = lambda row: is_color(row, x + 8, x + SLOT - 8).mean() >= BORDER_LINE
    left = (np.abs(pixels[y + 4:y + BORDER_BOTTOM - 4, x + 2] - color).sum(axis=1) < 90).mean() >= 0.9
    return line(y + BORDER_BOTTOM) and line(y + BORDER_BOTTOM + 1) and not line(y + BORDER_BOTTOM - 1) \
        and any(line(row) for row in range(y, y + 3)) and left


# =======================
# THE TOWN'S TOP BAR AND COSTS
# =======================

def read_town(picture: Image.Image, layout) -> dict:
    """Level, gems, gold and energy shown in town, None for those hidden by a window."""
    if not town_bar_clear(picture, layout):
        return {"level": None, "gems": None, "gold": None, "energy": None}
    return read_town_numbers(picture, layout)


def read_town_numbers(picture: Image.Image, layout) -> dict:
    view = legacy.view(picture).convert("RGB")
    reading = {}
    reading["gems"] = digits.read_int(view.crop(_box(layout, "town.gems")), "town", by_luminance=True)
    reading["gold"] = digits.read(view.crop(_box(layout, "town.gold")), "town", by_luminance=True)
    energy = digits.read(view.crop(_box(layout, "town.energy")), "town", by_luminance=True,
                         threshold=TOWN_ENERGY_THRESHOLD)
    match = re.fullmatch(r"(\d+)/(\d+)", energy or "")
    # The energy box shows the time to the next refill now and then
    reading["energy"] = [int(match.group(1)), int(match.group(2))] if match else None
    level = digits.read(view.crop(_box(layout, "town.level")), "town", by_luminance=True)
    reading["level"] = int(level) if level and level.isdigit() else None
    return reading


def town_bar_clear(picture: Image.Image, layout) -> bool:
    """Nothing is in front of the town: see _town_bar_clear."""
    return _town_bar_clear(legacy.view(picture).convert("RGB"), layout)


def _town_bar_clear(view: Image.Image, layout) -> bool:
    """The + buttons of the top bar are bright white when nothing is in front of the town (a window darkens the bar,
    and a darkened number can lose digits)."""
    for x, y in layout.value("town.plus_buttons", []):
        lx, ly = legacy.point(x, y)
        area = np.asarray(view.crop((lx, ly, lx + 12, ly + 12)), dtype=np.int16)
        if (area.min(axis=2) > 200).sum() < 60:
            return False
    return True


def read_cost(picture: Image.Image, layout, name: str) -> int | None:
    """A run's cost written in a window: "cost.quest.HEROIC", "cost.raid.NORMAL", "cost.boss"."""
    if name not in layout.boxes:
        return None
    text = digits.read(legacy.view(picture).convert("RGB").crop(_box(layout, name)), "big")
    return int(text) if text and text.isdigit() and 0 < int(text) <= 999 else None
