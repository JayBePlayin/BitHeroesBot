"""What every Auto works with, and the errors that end a run or the autopilot."""

import time


class StopRequested(Exception):
    """The autopilot was turned off: everything in progress ends right away."""


class GameNeedsRestart(Exception):
    """The game stopped answering (disconnected, frozen, closed): the autopilot restarts it and carries on."""


class RunNotGoing(Exception):
    """The game shows its town or menus while a run should be going on: the Auto starts over from the town."""


class AutopilotGivesUp(Exception):
    """Something the autopilot can't get past by itself: it turns off with this message."""


class Context:
    """Shared by the Autos of one autopilot: the game, the settings, the schedule, the difficulty drops, the session
    being recorded, progress for the stuck watchdog, and the activity log. `stopped()` tells when OFF was pressed."""

    def __init__(self, client, settings, schedule, drops, tiers, tracker, progress, log, familiars, counters, stopped):
        self.client = client
        self.settings = settings
        self.schedule = schedule
        self.drops = drops
        self.tiers = tiers
        self.tracker = tracker
        self.progress = progress
        self.log = log
        self.familiars = familiars
        self.counters = counters
        self._stopped = stopped

    def check_stop(self):
        if self._stopped():
            raise StopRequested()

    def sleep(self, seconds: float):
        """Waits, but ends right away when the autopilot is turned off."""
        end = time.time() + seconds
        while True:
            self.check_stop()
            left = end - time.time()
            if left <= 0:
                return
            time.sleep(min(0.1, left))

    def wait_until(self, condition, timeout: float, every: float = 0.5) -> bool:
        """Checks the condition until it's true (True) or the timeout passes (False)."""
        end = time.time() + timeout
        while True:
            self.check_stop()
            if condition():
                return True
            if time.time() >= end:
                return False
            self.sleep(every)


class Auto:
    """One Auto. `run()` plays it once from the town (a dungeon Auto plays its dungeon until energy runs out) and
    returns to the town or leaves the game where the next Auto can start from the town."""

    NAME = ""

    def __init__(self, context: Context):
        self.ctx = context
        self.client = context.client
        self.log = context.log

    @property
    def config(self) -> dict:
        return self.ctx.settings.get(self.NAME)

    def run(self):
        raise NotImplementedError
