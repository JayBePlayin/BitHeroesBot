"""Where the bot finds its bundled resources and keeps its data.

Three places matter:
- the bundled resources (art, fonts, OCR engine, data tables): inside the exe once packaged, next to the source otherwise;
- the application folder (where BitHeroesBot.exe sits): nothing is ever created there. An `Icons` folder already there
  is used (item pictures only), so the folder can be shared as is;
- the private data folder `%APPDATA%\\BitHeroes-Bot`: settings, sessions, recaps, logs, and the item pictures of a bot
  that was downloaded as a single exe.
"""

import os
import sys

# Same folder name as earlier versions of the bot, so existing settings are found and converted on first launch
DATA_FOLDER_NAME = "BitHeroes-Bot"


def is_packaged() -> bool:
    return bool(getattr(sys, "frozen", False))


def resources_dir() -> str:
    """Folder holding `art`, `fonts`, `ocr` and `data`."""
    if is_packaged():
        return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "resources")
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "resources")


def resource(*parts: str) -> str:
    return os.path.join(resources_dir(), *parts)


def app_dir() -> str:
    """Folder of BitHeroesBot.exe, or of the project when run from source."""
    if is_packaged():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_dir() -> str:
    path = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), DATA_FOLDER_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def data_file(*parts: str) -> str:
    path = os.path.join(data_dir(), *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def logs_dir() -> str:
    path = os.path.join(data_dir(), "logs")
    os.makedirs(path, exist_ok=True)
    return path


def recaps_dir() -> str:
    path = os.path.join(data_dir(), "recaps")
    os.makedirs(path, exist_ok=True)
    return path


def icons_dir() -> str:
    """Pictures of the drops captured from the game: the bot's own folder next to the exe when there is one, else in the
    data folder (an exe saved alone, e.g. in Downloads, leaves nothing around it)."""
    beside = os.path.join(app_dir(), "Icons")
    if not is_packaged() or os.path.isfile(os.path.join(beside, "items", "index.json")):
        return beside
    return os.path.join(data_dir(), "Icons")


def starter_icons_dir() -> str | None:
    """The item pictures packed in the exe, for a first start without any. None when run from source."""
    return resource("starter_icons") if is_packaged() else None


def library_sources_dir() -> str:
    """Source code of the bundled libraries whose license asks for it."""
    return resource("third_party_sources") if is_packaged() else os.path.join(app_dir(), "third_party_sources")


def tesseract_exe() -> str:
    """An `ocr` folder placed next to the exe replaces the bundled OCR engine (its libraries stay replaceable)."""
    override = os.path.join(app_dir(), "ocr", "tesseract.exe")
    return override if os.path.isfile(override) else resource("ocr", "tesseract.exe")


def write_atomic(path: str, data: bytes):
    """Writes a file so that a crash never leaves it half written."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "wb") as f:
        f.write(data)
    os.replace(temporary, path)
