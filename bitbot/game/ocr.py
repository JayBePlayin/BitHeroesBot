"""Tesseract, the text reader shipped in resources/ocr. It runs as its own program for each picture read."""

import pytesseract
from PIL import Image

from bitbot import paths

_ready = False


def read_text(picture: Image.Image, config: str = "--psm 7") -> str:
    """The text of a picture (dark text on a light background reads best), upper case. Empty when nothing is read or
    Tesseract can't run."""
    global _ready
    if not _ready:
        pytesseract.pytesseract.tesseract_cmd = paths.tesseract_exe()
        _ready = True
    try:
        return pytesseract.image_to_string(picture, config=config).strip().upper()
    except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError, OSError):
        return ""
