"""Starting and stopping the game, and restarting the bot itself."""

import os
import re
import subprocess
import sys
import time
import winreg

import psutil

from bitbot.winsys.gamewin import find_game_window

GAME_PROCESS = "bit heroes.exe"
GAME_IN_STEAM = os.path.join("steamapps", "common", "Bit Heroes", "Bit Heroes.exe")
RELAUNCH_WAIT_ARGUMENT = "--wait-pid"


def find_game_path() -> str | None:
    """Bit Heroes.exe in one of Steam's library folders, None when Steam doesn't have the game."""
    for steam in _steam_folders():
        libraries = [steam]
        try:
            with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
                libraries += [path.replace("\\\\", "\\") for path in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            pass
        for library in libraries:
            path = os.path.normpath(os.path.join(library, GAME_IN_STEAM))
            if os.path.isfile(path):
                return path
    return None


def _steam_folders() -> list[str]:
    folders = []
    for root, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(root, key) as opened:
                folders.append(str(winreg.QueryValueEx(opened, name)[0]))
        except OSError:
            continue
    return folders


def game_processes() -> list[psutil.Process]:
    found = []
    for process in psutil.process_iter(["name"]):
        try:
            if (process.info["name"] or "").lower() == GAME_PROCESS:
                found.append(process)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found


def is_game_running() -> bool:
    return bool(game_processes())


def kill_game():
    for process in game_processes():
        try:
            process.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    deadline = time.time() + 10
    while game_processes() and time.time() < deadline:
        time.sleep(0.2)


def start_game(game_path: str, timeout: float = 60) -> int | None:
    """Starts the game (unless it already runs) and waits for its window. Returns the window, None after the timeout."""
    if not is_game_running():
        subprocess.Popen([game_path], cwd=os.path.dirname(game_path) or None, close_fds=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        hwnd = find_game_window()
        if hwnd:
            return hwnd
        time.sleep(0.25)
    return None


def relaunch_bot(arguments: list[str]):
    """Starts a new copy of the bot, the way this one was started. The new copy waits for this one to be gone."""
    if getattr(sys, "frozen", False):
        command = [sys.executable]
    else:
        command = [sys.executable, "-m", "bitbot"]
    environment = dict(os.environ)
    # A packaged bot started by itself would otherwise reuse this copy's unpacked files, removed when it closes
    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(command + arguments + [RELAUNCH_WAIT_ARGUMENT, str(os.getpid())], env=environment,
                     cwd=os.getcwd(), close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def wait_for_previous_copy(arguments: list[str], timeout: float = 30):
    """Started by relaunch_bot: waits until the copy that started this one has closed (its hotkey, its game window)."""
    if RELAUNCH_WAIT_ARGUMENT not in arguments:
        return
    try:
        pid = int(arguments[arguments.index(RELAUNCH_WAIT_ARGUMENT) + 1])
    except (IndexError, ValueError):
        return
    deadline = time.time() + timeout
    while time.time() < deadline and psutil.pid_exists(pid):
        time.sleep(0.2)
