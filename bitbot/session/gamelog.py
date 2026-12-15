"""Following the game's own log, Player.log, where Bit Heroes writes what each fight earned.

The game logs analytics events: `play_starts` / `play_ends` around each dungeon, raid or fight (its mode, the result,
the gold and gems it earned) and `economy_transactions` (the items of each fight, gold spent persuading familiars). The
file is only read: nothing in the game changes."""

import json
import os
import re
import threading
import time
from collections import Counter

LOG_FOLDER = os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "LocalLow", "Ultrabit", "Bit Heroes")
LOG_FILE = os.path.join(LOG_FOLDER, "Player.log")
# Each start of the game moves the previous log here
PREVIOUS_LOG_FILE = os.path.join(LOG_FOLDER, "Player-prev.log")

_EVENT = re.compile(r"Analytics add event json=(play_starts|play_ends|economy_transactions) map=(\{.*\})\s*$")
# "+1 equipment_offhand_12090_name, +3 average_healing_potion"
_ITEM = re.compile(r"\+(\d+) ([^,\s]+)")


class GameLog:
    """The plays read since `follow()` (one per dungeon, raid or fight), each a dict: mode ("Zone", "Raid", "PvP",
    "Brawl", "Gauntlet"...), started_at, ended_at, result, gold, gems, items {log name: quantity}, persuasion_gold and
    persuasion_gems."""

    POLL_EVERY = 1.0

    def __init__(self, log=None, path: str = LOG_FILE, previous_path: str = PREVIOUS_LOG_FILE):
        self.activity = log
        self.path, self.previous_path = path, previous_path
        self._lock = threading.Lock()
        self._read_lock = threading.Lock()
        self._plays: list[dict] = []
        self._offset = 0
        self._file = None
        self._partial = ""
        self._running = False
        self._thread = None
        self.found = False

    def follow(self, plays: list[dict] | None = None):
        """Reads what the game writes from now on. `plays`: the ones read before an automatic restart."""
        with self._lock:
            self._plays = [dict(play) for play in plays or []]
        self._file = self._identity(self.path)
        self.found = self._file is not None
        self._offset = os.path.getsize(self.path) if self.found else 0
        self._partial = ""
        self._running = True
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="game log", daemon=True)
            self._thread.start()

    def stop(self):
        self.read_now()
        self._running = False

    def plays(self) -> list[dict]:
        with self._lock:
            return [dict(play, items=dict(play["items"])) for play in self._plays]

    def read_now(self):
        with self._read_lock:
            try:
                identity = self._identity(self.path)
                if identity is None:
                    return
                if self._file is not None and identity != self._file:
                    # The game restarted: finish the old log, moved to Player-prev.log, before the new one
                    if self._identity(self.previous_path) == self._file:
                        self._read(self.previous_path)
                    self._offset, self._partial = 0, ""
                    self._close_open_play()
                self._file, self.found = identity, True
                self._read(self.path)
            except OSError as error:
                if self.activity is not None:
                    self.activity.detail(f"Unable to read the game's log: {error}")

    # =======================
    # PRIVATE METHODS
    # =======================

    def _loop(self):
        while self._running:
            self.read_now()
            time.sleep(self.POLL_EVERY)

    @staticmethod
    def _identity(path: str):
        # Each start of the game writes a new file: its file id tells it from the previous one
        try:
            info = os.stat(path)
            return info.st_dev, info.st_ino
        except OSError:
            return None

    def _read(self, path: str):
        with open(path, "rb") as f:
            f.seek(self._offset)
            data = f.read()
        if not data:
            return
        self._offset += len(data)
        lines = (self._partial + data.decode("utf-8", errors="replace")).split("\n")
        # The last line may still be being written
        self._partial = lines.pop()
        for line in lines:
            match = _EVENT.search(line)
            if match is None:
                continue
            try:
                self._handle(match.group(1), json.loads(match.group(2)))
            except ValueError:
                continue

    def _close_open_play(self):
        with self._lock:
            if self._plays and self._plays[-1]["ended_at"] is None:
                self._plays[-1].update(ended_at=time.time(), result="Unfinished")

    def _handle(self, kind: str, event: dict):
        if kind == "play_starts":
            self._close_open_play()
        with self._lock:
            open_play = self._plays[-1] if self._plays and self._plays[-1]["ended_at"] is None else None
            if kind == "play_starts":
                self._plays.append({"mode": event.get("mode"), "started_at": time.time(), "ended_at": None, "result": None,
                                    "gold": 0, "gems": 0, "items": {}, "persuasion_gold": 0, "persuasion_gems": 0})
            elif kind == "play_ends":
                if open_play is not None and open_play["mode"] == event.get("mode"):
                    open_play.update(ended_at=time.time(), result=event.get("end_type"),
                                     gold=int(event.get("soft_currency_change") or 0),
                                     gems=int(event.get("hard_currency_change") or 0))
            else:
                self._economy(event, open_play)

    def _economy(self, event: dict, open_play: dict | None):
        kind = event.get("type", "")
        gold = int(event.get("soft_currency_change") or 0)
        gems = int(event.get("hard_currency_change") or 0)
        items = Counter({name: int(count) for count, name in _ITEM.findall(event.get("resources_summary") or "")})
        if kind == "Battle Capture" and open_play is not None:
            # Gold or gems spent persuading a familiar
            open_play["persuasion_gold"] += max(0, -gold)
            open_play["persuasion_gems"] += max(0, -gems)
        elif kind == "Battle Complete" and open_play is not None:
            open_play["items"] = dict(Counter(open_play["items"]) + items)
        elif kind.startswith("Dungeon Loot") and self._plays and self._plays[-1]["ended_at"] is not None:
            # The last chest of a dungeon or raid is logged right after its end
            last = self._plays[-1]
            last["items"] = dict(Counter(last["items"]) + items)
