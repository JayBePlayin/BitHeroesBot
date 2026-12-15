"""The `Icons` folder: a picture of every item the bot has seen drop.

An item is known by its picture alone, with the color of its border (its rarity). Each one keeps the first slot picture
it was seen in, to recognize it later (slots.look / same_look), and its icon: that picture without amount or arrow, cut
along its border. The folder holds item pictures only, so it can be shared.

The index keeps the place and format of earlier versions (`items/index.json`), so icons saved before carry over."""

import io
import json
import os
import shutil
import threading

from bitbot import paths
from bitbot.session import slots

ITEMS = "items"
INDEX = "index.json"
TOUCHED_UP = 2   # a slot with an amount, painted out
CLEAN = 3        # a slot with nothing written over it


class IconStore:
    """Each item is a dict: file, border, reference (the slot picture it's recognized by) and quality (of its icon)."""

    def __init__(self, folder: str | None = None, log=None):
        self.folder = folder or paths.icons_dir()
        self.log = log
        self._lock = threading.RLock()
        self.items: list[dict] = []
        self._extra: dict = {}
        self._looks: dict[int, tuple] = {}
        self.prepare()

    def prepare(self):
        """Creates the folder when it's missing (it may have been deleted while the bot was open), with the pictures
        packed in the exe, and loads the index."""
        with self._lock:
            try:
                os.makedirs(os.path.join(self.folder, ITEMS), exist_ok=True)
                starter = paths.starter_icons_dir()
                if starter and os.path.isdir(starter) and not os.path.exists(os.path.join(self.folder, ITEMS, INDEX)):
                    shutil.copytree(starter, os.path.join(self.folder, ITEMS), dirs_exist_ok=True)
            except OSError as error:
                self._say(f"Unable to create the Icons folder: {error}")
            try:
                with open(os.path.join(self.folder, ITEMS, INDEX), encoding="utf-8") as f:
                    index = json.load(f)
            except (OSError, ValueError):
                index = {}
            self.items = [{"file": item["file"], "border": item.get("border"), "reference": item.get("reference"),
                           "quality": item.get("quality", 0)}
                          for item in index.get("items", []) if isinstance(item, dict) and item.get("file")]
            # Whatever else earlier versions kept in the index stays as it was
            self._extra = {key: value for key, value in index.items() if key not in ("items", "version")}
            self._looks = {}

    def item_for_slot(self, slot: dict) -> dict | None:
        look = slots.look(slot)
        with self._lock:
            item = self._find(look, slot["border"])
            return dict(item) if item is not None else None

    def icon_path(self, item: dict | None) -> str | None:
        if not item:
            return None
        path = os.path.join(self.folder, ITEMS, item["file"])
        return path if os.path.exists(path) else None

    def learn_from_result(self, loot: list[dict]):
        """The drops of a result screen: new items get an icon, a cleaner picture replaces a touched-up one."""
        for slot in loot or []:
            if slot.get("kind") != "item":
                continue
            picture = slots.decode(slot.get("icon"))
            lines = slots.border_lines(picture, slot["border"]) if picture is not None else None
            if lines is None:
                # Something was in front of the slot (a message): its picture isn't kept
                continue
            picture = slots.without_arrow(picture)
            clean = slot["amount"] == 1 and slot["amount_text"] is None
            if not clean:
                picture = slots.without_amount(picture)
            left, top, right, bottom = lines
            self._learn_item(slot, picture.crop((left, top, right + 1, bottom + 1)), CLEAN if clean else TOUCHED_UP)

    # =======================
    # PRIVATE METHODS
    # =======================

    def _say(self, text: str, detail: bool = False):
        if self.log is not None:
            self.log.write(text, detail=detail)

    def _find(self, look: tuple | None, border: str) -> dict | None:
        if look is None:
            return None
        for item in self.items:
            if item["border"] != border or not item["reference"]:
                continue
            if id(item) not in self._looks:
                self._looks[id(item)] = slots.look({"icon": item["reference"], "border": border})
            if slots.same_look(self._looks[id(item)], look):
                return item
        return None

    def _learn_item(self, slot: dict, picture, quality: int):
        look = slots.look(slot)
        with self._lock:
            item = self._find(look, slot["border"])
            if item is None:
                taken = {each["file"] for each in self.items}
                number = 1
                while f"{slot['border']}_item_{number}.png" in taken:
                    number += 1
                item = {"file": f"{slot['border']}_item_{number}.png", "border": slot["border"], "reference": slot["icon"],
                        "quality": 0}
                self.items.append(item)
                self._say(f"New drop picture saved: {item['file']}", detail=True)
            if quality > item["quality"] or self.icon_path(item) is None:
                buffer = io.BytesIO()
                picture.save(buffer, format="PNG")
                try:
                    paths.write_atomic(os.path.join(self.folder, ITEMS, item["file"]), buffer.getvalue())
                    item["quality"] = quality
                except OSError as error:
                    self._say(f"Unable to save the icon {item['file']}: {error}", detail=True)
                self._save()

    def _save(self):
        data = dict(self._extra, version=1, items=self.items)
        try:
            paths.write_atomic(os.path.join(self.folder, ITEMS, INDEX), json.dumps(data, indent=1).encode("utf-8"))
        except OSError as error:
            self._say(f"Unable to save the icons' index: {error}", detail=True)
