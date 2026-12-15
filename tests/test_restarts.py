"""A stuck bot restarts itself and the game, and gives up after 3 restarts in a row that didn't help."""

import threading

import pytest

from bitbot.engine import autopilot as autopilot_module
from bitbot.engine.autopilot import RESUME_ARGUMENT, Autopilot
from bitbot.engine.watchdog import Progress, Watchdog
from bitbot.session.tracker import SessionTracker


class Log:
    def __init__(self):
        self.lines = []

    def write(self, text):
        self.lines.append(text)

    detail = write


class Icons:
    def prepare(self):
        pass


class NoGameLog:
    """Stands in for the game's log file: the tests never read the player's."""
    found = False

    def follow(self, plays):
        pass

    def plays(self):
        return []


class Window:
    def call_soon(self, function, *args):
        pass

    def destroy(self):
        pass


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    """An autopilot that is ON, without a window, a game or a thread."""
    log = Log()
    tracker = SessionTracker(None, None, Icons(), log, folder=str(tmp_path))
    tracker.game_log = NoGameLog()
    tracker.start()
    made = object.__new__(Autopilot)
    made.log, made.tracker, made.window = log, tracker, Window()
    made.watchdog = Watchdog(Progress(), lambda: None, lambda: "Quest", lambda spot: None, log)
    made.running, made._leaving, made._thread, made._stop = True, False, None, threading.Event()
    made._resume_state = lambda: {}
    made.relaunches = []
    monkeypatch.setattr(autopilot_module.process, "kill_game", lambda: None)
    monkeypatch.setattr(autopilot_module.process, "relaunch_bot", made.relaunches.append)

    def get_stuck(place="Quest"):
        # Each restart is a new copy of the bot
        made._leaving = False
        made._stop.clear()
        made._stuck({"auto": "Quest", "place": place, "step": "Entered Quest", "screenshot": None, "time": 0.0})
    made.get_stuck = get_stuck
    return made


def test_it_gives_up_after_three_restarts_in_a_row_wherever_it_gets_stuck(pilot):
    for place in ("Quest", "Raid", "Quest"):
        pilot.get_stuck(place)
    assert pilot.relaunches == [[RESUME_ARGUMENT]] * 3
    pilot.get_stuck("Raid")
    assert len(pilot.relaunches) == 3
    assert pilot.tracker.restart_count() == 3
    assert "Stuck again after 3 restarts in a row" in pilot.tracker.session["stuck_message"]


def test_a_finished_run_starts_the_count_over(pilot):
    for _ in range(3):
        pilot.get_stuck()
    pilot.tracker.session["runs"].append({"finished_at": 1.0})
    pilot.get_stuck()
    assert len(pilot.relaunches) == 4


def test_waiting_on_purpose_is_never_stuck():
    progress = Progress()
    watchdog = Watchdog(progress, lambda: None, lambda: None, lambda spot: None, Log(), stuck_seconds=300)
    start = progress.step_time
    assert not watchdog.is_stuck(start + 299)
    assert watchdog.is_stuck(start + 300)
    with progress.waiting("resources refilling"):
        assert not watchdog.is_stuck(start + 3000)
