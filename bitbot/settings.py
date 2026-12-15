"""The bot's settings: one JSON file in the private data folder, saved on every change.

The first time this version runs, the settings files of the earlier bot (one file per tab, in the same folder) are read
and converted, so every choice carries over. They are left as they are: an earlier copy of the bot still finds them."""

import copy
import json
import os
import threading

from bitbot import paths

SETTINGS_FILE = "settings.json"
FORMAT = 2

DIFFICULTIES = ("NORMAL", "HARD", "HEROIC")
PICKS = ("HIGHEST", "LOWEST")
WORMS = ("common", "rare", "epic", "legendary")
# Invasion starting wave: 0 keeps the wave set in the game, -1 starts from the highest one unlocked
WAVE_GAME_DEFAULT = 0
WAVE_HIGHEST = -1

DEFAULTS = {
    "format": FORMAT,
    "general": {"game_path": "", "always_on_top": False,
                # Windows virtual key code and Ctrl/Alt/Shift flags; F8 by default, key 0 means no hotkey
                "hotkey": {"key": 0x77, "modifiers": 0, "label": "F8"}},
    "advanced": {"debug_log": False, "save_log": False, "retry_minutes": 5},
    # Zones, dungeons, raids and bosses are numbered from 1 in the order the game lists them; 0 means not chosen yet.
    # Tiers: 0 keeps the tier set in the game
    "quest": {"enabled": False, "zone": 0, "dungeon": 0, "difficulty": "HEROIC", "drop_on_defeat": False,
              "persuade": False, "decline": False, "familiars": []},
    "raid": {"enabled": False, "raid": 0, "difficulty": "HEROIC", "drop_on_defeat": False,
             "persuade": False, "decline": False, "familiars": []},
    "pvp": {"enabled": False, "cost": 1, "opponent": 1},
    "boss": {"enabled": False, "boss": 1, "tier": 0, "difficulty": "NORMAL", "wait_seconds": 60, "drop_on_defeat": False},
    "invasion": {"enabled": False, "cost": 1, "wave": WAVE_GAME_DEFAULT},
    "trials": {"enabled": False, "cost": 1, "tier": 0, "pick": "HIGHEST", "drop_on_defeat": False},
    "gauntlet": {"enabled": False, "cost": 1, "tier": 0, "pick": "HIGHEST", "drop_on_defeat": False},
    "fishing": {"enabled": False, "worms": {"common": False, "rare": False, "epic": False, "legendary": False}},
}

# Files of the earlier bot, by section
_OLD_FILES = {
    "general": "general_settings.json", "advanced": "advanced_settings.json", "quest": "auto_quest_settings.json",
    "raid": "auto_raid_settings.json", "pvp": "auto_pvp_settings.json", "boss": "auto_boss_settings.json",
    "invasion": "auto_invasion_settings.json", "trials": "auto_trials_settings.json",
    "gauntlet": "auto_gauntlet_settings.json", "fishing": "auto_fish_settings.json",
}


def _merge(defaults: dict, saved: dict) -> dict:
    """The defaults, with every saved value of the right type: a file from another version never breaks the bot."""
    result = copy.deepcopy(defaults)
    for key, default in defaults.items():
        if key not in saved:
            continue
        value = saved[key]
        if isinstance(default, dict) and isinstance(value, dict):
            result[key] = _merge(default, value)
        elif isinstance(default, bool):
            result[key] = bool(value)
        elif isinstance(default, int) and isinstance(value, (int, float)) and not isinstance(value, bool):
            result[key] = int(value)
        elif isinstance(default, type(value)) or (default == [] and isinstance(value, list)):
            result[key] = copy.deepcopy(value)
    return result


def convert_old_settings(folder: str) -> dict | None:
    """The earlier bot's per-tab files, as settings of this version. None when there are none."""
    old = {}
    for section, name in _OLD_FILES.items():
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                old[section] = json.load(f)
        except (OSError, ValueError):
            continue
    if not old:
        return None
    settings = copy.deepcopy(DEFAULTS)
    general = old.get("general", {})
    if isinstance(general.get("game_path"), str) and general["game_path"].lower().endswith(".exe"):
        settings["general"]["game_path"] = general["game_path"]
    settings["general"]["always_on_top"] = bool(general.get("is_always_on_top", False))
    if "hotkey_key" in general:
        settings["general"]["hotkey"] = {"key": int(general.get("hotkey_key", 0)),
                                         "modifiers": int(general.get("hotkey_modifiers", 0)),
                                         "label": str(general.get("hotkey_label", "None"))}
    advanced = old.get("advanced", {})
    settings["advanced"] = {"debug_log": bool(advanced.get("enable_debug_logging", False)),
                            "save_log": bool(advanced.get("enable_export_logging", False)),
                            "retry_minutes": int(advanced.get("recheck_minutes", 5))}

    def common(section: str, old_section: dict):
        if "is_enabled" in old_section:
            settings[section]["enabled"] = bool(old_section["is_enabled"])
        if "difficulty_drop" in old_section and "drop_on_defeat" in settings[section]:
            settings[section]["drop_on_defeat"] = bool(old_section["difficulty_drop"])
        if old_section.get("difficulty") in DIFFICULTIES and "difficulty" in settings[section]:
            settings[section]["difficulty"] = old_section["difficulty"]
        if "cost" in old_section and "cost" in settings[section]:
            settings[section]["cost"] = min(5, max(1, int(old_section["cost"])))

    for section, old_section in old.items():
        if section in ("general", "advanced", "fishing"):
            continue
        common(section, old_section)
    quest = old.get("quest", {})
    raid = old.get("raid", {})
    for section, values in (("quest", quest), ("raid", raid)):
        settings[section]["persuade"] = bool(values.get("is_persuasion_enabled", False))
        settings[section]["decline"] = bool(values.get("auto_decline_familiar", False))
        settings[section]["familiars"] = [str(name) for name in values.get("familiar_names", [])]
    settings["quest"]["zone"] = int(quest.get("zone", 0))
    settings["quest"]["dungeon"] = int(quest.get("dungeon", 0))
    settings["raid"]["raid"] = int(raid.get("raid", 0))
    boss = old.get("boss", {})
    settings["boss"].update({"boss": int(boss.get("boss", 1)), "tier": int(boss.get("tier", 0)),
                             "wait_seconds": int(boss.get("wait_seconds", 60))})
    pvp = old.get("pvp", {})
    settings["pvp"]["opponent"] = min(4, max(1, int(pvp.get("opponent", 1))))
    settings["invasion"]["wave"] = int(old.get("invasion", {}).get("wave", WAVE_GAME_DEFAULT))
    for section in ("trials", "gauntlet"):
        values = old.get(section, {})
        settings[section]["tier"] = int(values.get("tier", 0))
        if values.get("pick") in PICKS:
            settings[section]["pick"] = values["pick"]
    fish = old.get("fishing", {})
    settings["fishing"]["enabled"] = bool(fish.get("is_enabled", False))
    settings["fishing"]["worms"] = {worm: bool(fish.get(f"is_{worm}", False)) for worm in WORMS}
    return settings


class Settings:
    """Thread-safe access to the settings: the panel writes them, the autopilot reads them before each run."""

    def __init__(self, folder: str | None = None):
        self.folder = folder or paths.data_dir()
        self.path = os.path.join(self.folder, SETTINGS_FILE)
        self._lock = threading.RLock()
        self.converted_from_old = False
        self._values = self._load()

    def get(self, section: str, key: str | None = None):
        with self._lock:
            value = self._values[section] if key is None else self._values[section][key]
            return copy.deepcopy(value)

    def set(self, section: str, key: str, value):
        with self._lock:
            self._values[section][key] = copy.deepcopy(value)
            self._save()

    def snapshot(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._values)

    # =======================
    # PRIVATE METHODS
    # =======================

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                return _merge(DEFAULTS, json.load(f))
        except (OSError, ValueError):
            pass
        converted = convert_old_settings(self.folder)
        if converted is None:
            return copy.deepcopy(DEFAULTS)
        self._values = _merge(DEFAULTS, converted)
        self._save()
        self.converted_from_old = True
        return self._values

    def _save(self):
        try:
            paths.write_atomic(self.path, json.dumps(self._values, indent=2).encode("utf-8"))
        except OSError:
            # A full disk or a locked file: the settings stay in memory and are saved with the next change
            pass
