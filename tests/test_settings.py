import json
import os

from bitbot.settings import DEFAULTS, Settings, convert_old_settings

# Settings files of the earlier bot, one per tab (made-up values)
OLD_FILES = {
    "general_settings.json": {"game_path": "D:/Games/Bit Heroes/Bit Heroes.exe", "is_always_on_top": True,
                              "hotkey_key": 120, "hotkey_modifiers": 0, "hotkey_label": "F9"},
    "advanced_settings.json": {"enable_debug_logging": True, "enable_export_logging": False, "recheck_minutes": 15},
    "auto_quest_settings.json": {"is_enabled": True, "zone": 3, "dungeon": 4, "difficulty": "HARD",
                                 "difficulty_drop": True, "is_persuasion_enabled": True, "auto_decline_familiar": True,
                                 "familiar_names": ["Gobby", "Blemb"]},
    "auto_raid_settings.json": {"is_enabled": False, "raid": 3, "difficulty": "HEROIC", "difficulty_drop": False},
    "auto_pvp_settings.json": {"is_enabled": True, "cost": 5, "opponent": 9},
    "auto_boss_settings.json": {"is_enabled": True, "boss": 2, "tier": 6, "difficulty": "HEROIC", "wait_seconds": 30,
                                "difficulty_drop": True},
    "auto_invasion_settings.json": {"is_enabled": True, "cost": 3, "wave": -1},
    "auto_trials_settings.json": {"is_enabled": True, "cost": 2, "tier": 4, "pick": "LOWEST"},
    "auto_gauntlet_settings.json": {"is_enabled": False, "cost": 1, "tier": 0, "pick": "HIGHEST"},
    "auto_fish_settings.json": {"is_enabled": True, "is_common": True, "is_rare": False, "is_epic": True,
                                "is_legendary": False},
}


def write_old_files(folder):
    for name, values in OLD_FILES.items():
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            json.dump(values, f)


def test_defaults_when_nothing_is_saved(tmp_path):
    settings = Settings(str(tmp_path))
    assert settings.snapshot() == DEFAULTS
    assert not settings.converted_from_old


def test_old_settings_are_converted_and_left_untouched(tmp_path):
    write_old_files(tmp_path)
    before = {name: (tmp_path / name).read_bytes() for name in OLD_FILES}
    settings = Settings(str(tmp_path))
    assert settings.converted_from_old
    assert settings.get("general", "game_path") == "D:/Games/Bit Heroes/Bit Heroes.exe"
    assert settings.get("general", "always_on_top") is True
    assert settings.get("general", "hotkey") == {"key": 120, "modifiers": 0, "label": "F9"}
    assert settings.get("advanced") == {"debug_log": True, "save_log": False, "retry_minutes": 15}
    quest = settings.get("quest")
    assert (quest["enabled"], quest["zone"], quest["dungeon"], quest["difficulty"]) == (True, 3, 4, "HARD")
    assert quest["drop_on_defeat"] and quest["persuade"] and quest["decline"]
    assert quest["familiars"] == ["Gobby", "Blemb"]
    assert settings.get("raid", "raid") == 3 and not settings.get("raid", "enabled")
    assert settings.get("pvp") == {"enabled": True, "cost": 5, "opponent": 4}
    boss = settings.get("boss")
    assert (boss["boss"], boss["tier"], boss["difficulty"], boss["wait_seconds"], boss["drop_on_defeat"]) == \
        (2, 6, "HEROIC", 30, True)
    assert settings.get("invasion") == {"enabled": True, "cost": 3, "wave": -1}
    assert (settings.get("trials", "tier"), settings.get("trials", "pick"), settings.get("trials", "cost")) == (4, "LOWEST", 2)
    assert settings.get("fishing", "worms") == {"common": True, "rare": False, "epic": True, "legendary": False}
    # Converted once, saved in the new file; the old files stay as they were for an earlier copy of the bot
    assert (tmp_path / "settings.json").exists()
    assert {name: (tmp_path / name).read_bytes() for name in OLD_FILES} == before
    assert Settings(str(tmp_path)).snapshot() == settings.snapshot()


def test_changes_are_saved(tmp_path):
    settings = Settings(str(tmp_path))
    settings.set("boss", "tier", 7)
    assert Settings(str(tmp_path)).get("boss", "tier") == 7


def test_a_damaged_or_foreign_file_falls_back_to_defaults(tmp_path):
    (tmp_path / "settings.json").write_text('{"format": 2, "boss": {"tier": "seven", "wait_seconds": 12}}',
                                            encoding="utf-8")
    settings = Settings(str(tmp_path))
    assert settings.get("boss", "tier") == 0
    assert settings.get("boss", "wait_seconds") == 12
    (tmp_path / "settings.json").write_text("not json", encoding="utf-8")
    assert Settings(str(tmp_path)).get("boss") == DEFAULTS["boss"]


def test_convert_finds_nothing_in_an_empty_folder(tmp_path):
    assert convert_old_settings(str(tmp_path)) is None
