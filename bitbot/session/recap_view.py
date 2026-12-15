"""What the recap shows, shared by the recap window and the recap file: the drops with their picture and details, the
icons of stats and resources, and the self-contained HTML file saved for each session.

The HTML file embeds every picture it shows (and its title font), so an old recap still displays correctly even if the
Icons folder changes or is deleted later."""

import base64
import html
import io
import os
from datetime import datetime

from PIL import Image

from bitbot import APP_NAME, VERSION, paths
from bitbot.session import slots
from bitbot.session.recap import UNKNOWN, UNKNOWN_ITEM, drop_count_text, results_text, total_text

AUTO_ART = {"quest": "quest", "raid": "raid", "pvp": "pvp", "boss": "world_boss", "invasion": "invasion",
            "trials": "trials", "gauntlet": "gauntlet", "fishing": "fishing"}
RESOURCE_ART = {
    "Energy": "energy", "Raid shards": "raid_shards", "World boss xeals": "world_boss_xeals", "PvP tickets": "pvp_tickets",
    "Invasion badges": "invasion_badges", "Trials tokens": "trials_tokens", "Gauntlet tokens": "gauntlet_tokens",
    "Gold (familiar persuasion)": "gold", "Gems (familiar persuasion)": "gems", "Common worms": "worm_common",
    "Rare worms": "worm_rare", "Epic worms": "worm_epic", "Legendary worms": "worm_legendary",
    "Fish caught": "fish", "Trash": "trash",
}


def art_path(name: str) -> str:
    return paths.resource("art", f"{name}.png")


def resource_art(name: str) -> str:
    return art_path(RESOURCE_ART.get(name, "placeholder"))


def item_tiles(totals: dict, icons) -> list[dict]:
    """Every drop, to show as a picture with its amount: {name, count, border, item, slot_icon, art}. Drops have no name:
    the picture tells what they are. A name is only given to what has no picture of its own (a fishing catch, or a drop
    that couldn't be captured)."""
    tiles = []
    for group in totals["drops"]:
        item = icons.item_for_slot(group) if icons else None
        tiles.append({"name": None, "count": drop_count_text(group), "border": group["border"], "item": item,
                      "slot_icon": group.get("icon"), "art": None})
    for name, count in totals["other_items"]:
        tiles.append({"name": name, "count": f"x{count:,}", "border": None, "item": None, "slot_icon": None,
                      "art": RESOURCE_ART.get(name)})
    return tiles


def tile_details(tile: dict) -> list[str]:
    details = [tile["name"]] if tile["name"] else []
    if tile["name"] == UNKNOWN_ITEM:
        details.append("The game's log counted it, but its picture couldn't be captured.")
    if tile["border"]:
        details.append(f"Rarity: {tile['border']} border")
    return details + [f"Quantity: {tile['count']}"]


def tile_picture(tile: dict, icons) -> Image.Image:
    """The bot's icon of the item, else the drop's own picture from its result screen, else the placeholder."""
    path = icons.icon_path(tile["item"]) if icons and tile["item"] else None
    if path:
        try:
            with Image.open(path) as picture:
                return picture.convert("RGBA")
        except OSError:
            pass
    if tile["slot_icon"]:
        picture = slots.clean_picture({"icon": tile["slot_icon"], "border": tile["border"]})
        if picture is not None:
            return picture.convert("RGBA")
    if tile["art"]:
        return Image.open(art_path(tile["art"])).convert("RGBA")
    return Image.open(art_path("placeholder")).convert("RGBA")


# =======================
# THE RECAP FILE
# =======================

def save_html(recap: dict, icons, folder: str | None = None) -> str:
    """Writes the recap as a self-contained HTML file and returns its path."""
    folder = folder or paths.recaps_dir()
    started = datetime.fromtimestamp(recap["started_at"])
    path = os.path.join(folder, f"Recap_{started.strftime('%Y-%m-%d_%H-%M-%S')}.html")
    paths.write_atomic(path, to_html(recap, icons).encode("utf-8"))
    return path


def _data_url(picture: Image.Image, size: int = 48) -> str:
    picture = picture.convert("RGBA")
    picture.thumbnail((size, size), Image.LANCZOS)
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _art_url(name: str, size: int = 48) -> str:
    try:
        with Image.open(art_path(name)) as picture:
            return _data_url(picture, size)
    except OSError:
        return ""


def _font_face() -> str:
    try:
        with open(paths.resource("fonts", "Silkscreen-Regular.ttf"), "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        return f"@font-face {{ font-family: 'Silkscreen'; src: url(data:font/ttf;base64,{data}) format('truetype'); }}"
    except OSError:
        return ""


def _when(timestamp) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%H:%M") if timestamp else UNKNOWN


def session_span(recap: dict) -> str:
    seconds = int((recap["ended_at"] or recap["started_at"]) - recap["started_at"])
    return f"{_when(recap['started_at'])} to {_when(recap['ended_at'])} ({seconds // 3600} h {seconds % 3600 // 60:02d} min)"


def to_html(recap: dict, icons) -> str:
    e = html.escape
    parts = []

    def entry(picture_url: str, name: str, value: str, level: int = 1):
        parts.append(f'<div class="entry level{level}"><img src="{picture_url}" alt=""><span class="name">{e(name)}</span>'
                     f'<span class="value">{e(value)}</span></div>')

    def stats(totals: dict, level: int, levels: str | None = None):
        entry(_art_url("xp"), "XP gained", total_text(totals, "xp"), level=level)
        if levels is not None:
            entry(_art_url("level"), "Levels", levels, level=level)
        entry(_art_url("gold"), "Gold gained", total_text(totals, "gold"), level=level)
        entry(_art_url("gems"), "Gems gained", total_text(totals, "gems"), level=level)

    def items(totals: dict, level: int):
        tiles = item_tiles(totals, icons)
        note = "" if totals["items_complete"] else " (the list may be incomplete)"
        parts.append(f'<div class="label level{level}">Items gained{e(note)}</div>')
        if not tiles:
            parts.append(f'<div class="entry level{level + 1}"><span class="name">none</span></div>')
            return
        parts.append(f'<div class="items level{level + 1}">')
        for tile in tiles:
            name = f'<span class="small">{e(tile["name"])}</span>' if tile["name"] else ""
            parts.append(f'<div class="item" title="{e(chr(10).join(tile_details(tile)))}">'
                         f'<img src="{_data_url(tile_picture(tile, icons))}" alt="">{name}<span>{e(tile["count"])}</span></div>')
        parts.append("</div>")

    def resources(spent, level: int):
        parts.append(f'<div class="label level{level}">Resources used</div>')
        if not spent:
            parts.append(f'<div class="entry level{level + 1}"><span class="name">none</span></div>')
        for name, amount in spent:
            entry(_art_url(RESOURCE_ART.get(name, "placeholder")), name, amount.text(), level=level + 1)

    day = datetime.fromtimestamp(recap["started_at"]).strftime("%Y-%m-%d")
    parts.append(f'<header><img class="logo" src="{_art_url("logo", 96)}" alt=""><div><h1>Session recap</h1>'
                 f'<p>{e(day)} &nbsp; {e(session_span(recap))} &nbsp; Runs completed: {recap["runs_done"]} &nbsp; '
                 f'Auto-restarts: {len(recap["restarts"])}</p></div></header>')
    if recap.get("stuck_message"):
        parts.append(f'<div class="warning">{e(recap["stuck_message"])}</div>')
    totals = recap["totals"]
    start, end = recap["start_level"], recap["end_level"]
    levels = UNKNOWN if start is None or end is None else f"{start} -> {end} ({end - start:+})"
    parts.append("<h2>Totals</h2>")
    stats(totals, 1, levels)
    items(totals, 1)
    resources(totals["resources"], 1)
    parts.append("<h2>By Auto</h2>")
    for auto in recap["per_auto"]:
        runs = f"{auto['runs_done']} run{'s' if auto['runs_done'] != 1 else ''} completed{results_text(auto)}"
        if auto["unfinished"]:
            runs += f", {auto['unfinished']} not finished"
        parts.append(f'<h3><img src="{_art_url(AUTO_ART[auto["auto"]], 40)}" alt="">{e(auto["name"])}'
                     f'<span class="runs">{e(runs)}</span></h3>')
        stats(auto, 2)
        items(auto, 2)
        resources(auto["resources"], 2)
    check = recap["cross_check"]
    source = f" ({check['off_source']})" if check.get("off_source") else ""
    parts.append(f'<h2>Cross-check</h2><p class="small">The character at ON ({_when(check["on_time"])}) and at OFF '
                 f'({_when(check["off_time"])}{e(source)}), against the tracked totals</p><table><tr><th></th><th>ON</th>'
                 f'<th>OFF</th><th>Change</th><th>Tracked</th><th></th></tr>')
    for row in check["rows"]:
        parts.append("<tr>" + "".join(f"<td>{e(str(row[key]))}</td>" for key in ("name", "on", "off", "change", "tracked", "verdict"))
                     + "</tr>")
    parts.append("</table>")
    parts.append(f"<h2>Auto-restarts: {len(recap['restarts'])}</h2>")
    for number, restart in enumerate(recap["restarts"], 1):
        parts.append(f'<p class="small">{number}. {_when(restart["time"])}: stuck on {e(restart["auto"])}, {e(restart["place"])}, '
                     f'last step: {e(restart["step"])}</p>')
    if recap["notes"]:
        parts.append("<h2>Notes</h2>" + "".join(f'<p class="small">- {e(note)}</p>' for note in recap["notes"]))
    parts.append(f'<footer>{e(APP_NAME)} {e(VERSION)}. Hover an item for its details.</footer>')
    style = _font_face() + """
body { background: #10141f; color: #e8e4d8; font-family: Segoe UI, Arial, sans-serif; margin: 0 auto; max-width: 860px;
       padding: 24px; }
h1, h2, h3, .label { font-family: 'Silkscreen', 'Segoe UI', sans-serif; color: #f2c94c; letter-spacing: 1px; }
h1 { margin: 0; font-size: 30px; } h2 { border-bottom: 2px solid #3a4562; padding-bottom: 4px; margin-top: 28px; }
h3 { display: flex; align-items: center; gap: 10px; margin: 18px 0 6px; } h3 img { width: 36px; height: 36px; }
header { display: flex; align-items: center; gap: 16px; } header p { margin: 6px 0 0; color: #b9c1d9; }
.logo { width: 72px; height: 72px; image-rendering: pixelated; }
.runs { font-family: Segoe UI, Arial, sans-serif; font-size: 14px; color: #b9c1d9; letter-spacing: 0; }
.entry { display: flex; align-items: center; gap: 10px; padding: 3px 0; }
.entry img { width: 28px; height: 28px; image-rendering: pixelated; }
.entry .name { min-width: 300px; } .entry .value { margin-left: auto; color: #fff; }
.items { display: flex; flex-wrap: wrap; gap: 12px; padding: 4px 0; }
.item { display: flex; flex-direction: column; align-items: center; min-width: 56px; }
.item img { width: 48px; height: 48px; image-rendering: pixelated; }
.label { margin: 10px 0 2px; font-size: 14px; }
.level1 { margin-left: 8px; } .level2 { margin-left: 32px; } .level3 { margin-left: 56px; }
.warning { border: 2px solid #ff8c00; color: #ffb347; padding: 10px; margin-top: 14px; border-radius: 6px; }
table { border-collapse: collapse; margin-top: 6px; } td, th { padding: 4px 12px; text-align: left; }
th { color: #9aa6c4; font-weight: normal; } .small { color: #b9c1d9; font-size: 14px; margin: 4px 0; }
footer { margin-top: 32px; color: #6f7894; font-size: 12px; }"""
    title = f"Session recap {day} {_when(recap['started_at'])}"
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><title>{e(title)}</title>'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><style>{style}</style></head><body>'
            + "\n".join(parts) + "</body></html>\n")
