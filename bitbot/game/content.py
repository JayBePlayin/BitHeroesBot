"""Facts about the game's content the menus need: quest zones and their dungeons, raids and world bosses, in the order
the game lists (and unlocks) them, with the game's own English names."""

import json
import os
import threading

from bitbot import paths
from bitbot.game import lists

# How alike a name read on the screen and one of the list have to be (0 to 1) to be the same familiar
SAME_FAMILIAR = 0.8
# Letters a name needs to be recognized with one of them misread
SHORTEST_MISREAD = 3

# (zone name, number of dungeons); the last dungeon of a zone offers every familiar of the zone, on one difficulty
ZONES = [
    ("Bit Valley", 4), ("Wintermarsh", 4), ("Lakehaven", 4), ("Ashvale", 4), ("Aramore", 4), ("Morgoroth", 4),
    ("Cambora", 3), ("Galaran", 3), ("Eshlyn", 3), ("Uamor", 4), ("Melvin's Genesis", 4), ("Zord Attacks!", 4),
    ("Ancient Odyssey", 4), ("Southpeak", 4), ("Fenrir's Omen", 4), ("Steamfunk City", 4),
    ("Olympian Secret Party", 4), ("Sruxon Attack!", 4), ("Galactic Trials", 4), ("Big Claw", 4),
]
RAIDS = [
    "Astaroth's Awakening", "Hyper Dimension", "Woodbeard's Booty", "A Haile'of a Mistake", "Zol's Labyrinth",
    "Mallowdale", "Gorbon's Rockin' Ruckus", "Charred Expanse", "Minions of Taranis", "Storm", "Tikal-Diki",
    "Metal Mountain", "The Wolf's Deception", "Brawly Gras Palace", "Uzum's Olympian Rave", "Under the Titan's Eye",
    "Roastgard", "Hen's Hideaway",
]
BOSSES = [
    "Orlag Clan", "Netherworld", "Melvin Factory", "3XT3RM1N4T10N", "Brimstone Syndicate", "Titans Attack!",
    "The Ignited Abyss", "Nordic Dream", "The Notorious Beef", "Project: Goodall", "Gallus Apotheosis",
]


def is_last_dungeon(zone: int, dungeon: int) -> bool:
    return 1 <= zone <= len(ZONES) and dungeon == ZONES[zone - 1][1]


class Familiars:
    """The familiars of each dungeon and raid: the table rebuilt from the fan wiki (resources/data/familiars.json, its
    own license inside) plus every familiar the bot has met that isn't in it (kept in the private data folder)."""

    LEARNED_FILE = "learned_familiars.json"

    def __init__(self, folder: str | None = None):
        self._lock = threading.Lock()
        try:
            with open(paths.resource("data", "familiars.json"), encoding="utf-8") as f:
                self.table = json.load(f)["familiars"]
        except (OSError, ValueError, KeyError):
            self.table = {}
        self.learned_path = os.path.join(folder or paths.data_dir(), self.LEARNED_FILE)
        try:
            with open(self.learned_path, encoding="utf-8") as f:
                self.learned = json.load(f)
        except (OSError, ValueError):
            self.learned = {}
        self._listeners = []

    def add_listener(self, listener):
        self._listeners.append(listener)

    def all(self) -> dict:
        with self._lock:
            merged = {name: dict(entry) for name, entry in self.table.items()}
            for name, entry in self.learned.items():
                known = merged.setdefault(name, {"rarity": entry.get("rarity", "common"), "dungeons": [], "raids": []})
                known["dungeons"] = known.get("dungeons", []) + [d for d in entry.get("dungeons", []) if d not in known.get("dungeons", [])]
                known["raids"] = sorted(set(known.get("raids", [])) | set(entry.get("raids", [])))
            return merged

    def in_dungeon(self, zone: int, dungeon: int) -> list[tuple[str, str]]:
        """(name, rarity) of the familiars met in a dungeon; the last dungeon of a zone has all of the zone's."""
        dungeons = range(1, ZONES[zone - 1][1] + 1) if is_last_dungeon(zone, dungeon) else (dungeon,)
        found = [(name, entry["rarity"]) for name, entry in self.all().items()
                 if entry.get("anywhere") or any(z == zone and d in dungeons for z, d in entry.get("dungeons", []))]
        return sorted(found, key=lambda item: (_RARITY_ORDER.get(item[1], 9), item[0].lower()))

    def in_raid(self, raid: int) -> list[tuple[str, str]]:
        found = [(name, entry["rarity"]) for name, entry in self.all().items() if raid in entry.get("raids", [])]
        return sorted(found, key=lambda item: (_RARITY_ORDER.get(item[1], 9), item[0].lower()))

    def known_name(self, name: str) -> str:
        """The name as the list writes it: the one read on the screen has no capitals ("Mcgobblestein") and may have a
        misread letter. A name like no other is returned as read: a familiar the list doesn't have."""
        with self._lock:
            names = [*self.table, *self.learned]
        best = max(names, key=lambda known: lists.same_name(known, name), default=None)
        if best is None or lists.same_name(best, name) >= SAME_FAMILIAR:
            return best or name
        # One misread letter is a large part of a short name ("Eob" for Bob): fine when only one familiar fits
        close = [known for known in names if len(known) == len(name) >= SHORTEST_MISREAD
                 and sum(a != b for a, b in zip(known.lower(), name.lower())) == 1]
        return close[0] if len(close) == 1 else name

    def remember(self, name: str, where: tuple):
        """A familiar met (its name read on the persuasion screen): added if the table doesn't list it there.
        where = ("dungeon", zone, dungeon) or ("raid", raid)."""
        name = name.strip()
        if not name:
            return
        with self._lock:
            entry = self.table.get(name) or self.learned.get(name) or {}
            listed = (where[0] == "dungeon" and [where[1], where[2]] in entry.get("dungeons", [])) or \
                     (where[0] == "raid" and where[1] in entry.get("raids", []))
            if listed:
                return
            learned = self.learned.setdefault(name, {"rarity": entry.get("rarity", "common"), "dungeons": [], "raids": []})
            if where[0] == "dungeon":
                learned["dungeons"].append([where[1], where[2]])
            else:
                learned["raids"].append(where[1])
            try:
                paths.write_atomic(self.learned_path, json.dumps(self.learned, indent=1).encode("utf-8"))
            except OSError:
                pass
        for listener in list(self._listeners):
            try:
                listener()
            except Exception:
                pass


_RARITY_ORDER = {"legendary": 0, "epic": 1, "rare": 2, "common": 3}
