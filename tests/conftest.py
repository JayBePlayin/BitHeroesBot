"""Shared test set-up: the project folder is importable, and nothing a test writes reaches the player's own data."""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(autouse=True)
def private_data_folder(tmp_path, monkeypatch):
    """Points the bot's data folder (normally %APPDATA%\\BitHeroes-Bot) at a temporary folder."""
    from bitbot import paths
    monkeypatch.setattr(paths, "data_dir", lambda: str(tmp_path))
    return tmp_path
