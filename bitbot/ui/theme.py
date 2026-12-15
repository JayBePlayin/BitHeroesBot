"""Colors, fonts and pictures of the panel.

A dark navy and gold game look. Titles are written in the bundled pixel font Silkscreen (SIL Open Font License), loaded
for this program only; the rest in Windows' own Segoe UI, whose digits can't be mistaken. Pictures come from resources/art and are cached per size."""

import ctypes
import os

import customtkinter as ctk
from PIL import Image

from bitbot import paths

# Colors
BACKGROUND = "#0d1120"
PANEL = "#161d2e"
PANEL_LIGHT = "#1f2940"
PANEL_BORDER = "#3a4562"
FIELD = "#0f1424"
TEXT = "#ece6d6"
MUTED = "#9aa6c4"
GOLD = "#f2c94c"
GOLD_DARK = "#b8902a"
GOLD_HOVER = "#ffd966"
GREEN = "#4cd28a"
RED = "#e05555"
ORANGE = "#ff9f40"
LOCKED = "#6c7590"
# Scroll bars: a bright handle on a dark track, wide enough to grab
SCROLL_HANDLE = GOLD
SCROLL_HANDLE_HOVER = GOLD_HOVER
SCROLL_TRACK = "#252d42"
SCROLL_WIDTH = 18
RARITY_COLORS = {"common": "#5ee07a", "rare": "#69c8ff", "epic": "#c77dff", "legendary": "#ffa94d"}

TITLE_FAMILY = "Silkscreen"
BODY_FAMILY = "Segoe UI"
_FONT_FILES = ("Silkscreen-Regular.ttf", "Silkscreen-Bold.ttf")

_images: dict = {}


def load_fonts():
    """Makes the bundled fonts usable by this program only (nothing is installed in Windows)."""
    for name in _FONT_FILES:
        path = paths.resource("fonts", name)
        if os.path.exists(path):
            ctypes.windll.gdi32.AddFontResourceExW(path, 0x10, 0)  # FR_PRIVATE


def font(size: int, title: bool = False, bold: bool = False) -> ctk.CTkFont:
    return ctk.CTkFont(family=TITLE_FAMILY if title else BODY_FAMILY, size=size, weight="bold" if bold else "normal")


def art(name: str) -> Image.Image:
    key = ("pil", name)
    if key not in _images:
        try:
            _images[key] = Image.open(paths.resource("art", f"{name}.png")).convert("RGBA")
        except OSError:
            _images[key] = Image.open(paths.resource("art", "placeholder.png")).convert("RGBA")
    return _images[key]


def icon(name: str, size: int) -> ctk.CTkImage:
    key = (name, size)
    if key not in _images:
        _images[key] = ctk.CTkImage(light_image=art(name), dark_image=art(name), size=(size, size))
    return _images[key]


def picture_icon(picture: Image.Image, size: int) -> ctk.CTkImage:
    """A CTkImage of any picture (a drop's icon), not cached."""
    return ctk.CTkImage(light_image=picture, dark_image=picture, size=(size, size))


def apply():
    # CTk would redraw the window, garbled, when it's moved to a screen with another scaling: it keeps its size instead
    ctk.ScalingTracker.update_loop_running = True
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    load_fonts()
