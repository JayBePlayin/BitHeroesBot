"""A bot downloaded as a single exe: where its files go, and finding the game on another PC."""

import json
import os

import pytest

from bitbot import paths
from bitbot.session.icons import IconStore
from bitbot.winsys import process


@pytest.fixture
def lone_exe(tmp_path, monkeypatch):
    """The exe alone in a folder, with the item pictures packed inside it."""
    packed, beside = tmp_path / "packed" / "resources", tmp_path / "Downloads"
    (packed / "starter_icons").mkdir(parents=True)
    beside.mkdir()
    (packed / "starter_icons" / "green_item_1.png").write_bytes(b"picture")
    (packed / "starter_icons" / "index.json").write_text(json.dumps(
        {"version": 1, "items": [{"file": "green_item_1.png", "border": "green", "reference": None, "quality": 3}]}))
    monkeypatch.setattr(paths, "is_packaged", lambda: True)
    monkeypatch.setattr(paths, "resources_dir", lambda: str(packed))
    monkeypatch.setattr(paths, "app_dir", lambda: str(beside))
    return beside


def test_a_lone_exe_leaves_nothing_around_it(lone_exe):
    store = IconStore()
    assert [item["file"] for item in store.items] == ["green_item_1.png"]
    assert store.icon_path(store.items[0]).startswith(paths.data_dir())
    assert os.listdir(lone_exe) == []


def test_pictures_already_captured_are_kept(lone_exe):
    IconStore()
    index = os.path.join(paths.icons_dir(), "items", "index.json")
    with open(index, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "items": [{"file": "blue_item_7.png", "border": "blue"}]}, f)
    assert [item["file"] for item in IconStore().items] == ["blue_item_7.png"]


def test_the_icons_folder_next_to_the_bot_is_used_when_it_is_the_bots(lone_exe):
    # Someone else's folder named Icons is left alone
    (lone_exe / "Icons").mkdir()
    assert paths.icons_dir().startswith(paths.data_dir())
    (lone_exe / "Icons" / "items").mkdir()
    (lone_exe / "Icons" / "items" / "index.json").write_text("{}")
    assert paths.icons_dir() == str(lone_exe / "Icons")


def test_the_game_is_found_in_any_steam_library(tmp_path, monkeypatch):
    steam, games = tmp_path / "Steam", tmp_path / "Games"
    (steam / "steamapps").mkdir(parents=True)
    escaped = str(games).replace("\\", "\\\\")
    (steam / "steamapps" / "libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n"1"\n{{\n"path"\t\t"{escaped}"\n}}\n}}')
    monkeypatch.setattr(process, "_steam_folders", lambda: [str(steam)])
    assert process.find_game_path() is None
    exe = games / "steamapps" / "common" / "Bit Heroes" / "Bit Heroes.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    assert process.find_game_path() == str(exe)
    monkeypatch.setattr(process, "_steam_folders", lambda: [])
    assert process.find_game_path() is None
