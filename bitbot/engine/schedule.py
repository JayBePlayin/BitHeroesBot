"""Which Auto runs next.

Autos are tried in a fixed order of priority. An Auto that ran out of what it spends (energy, shards, tickets, xeals,
badges, tokens, worms), or can't run right now (its event isn't on), waits the "Retry empty Autos every" delay before it
is tried again. An Auto stopped for good (lost on its easiest difficulty) waits until the autopilot is started again."""

import math
import threading
import time

# Priority order, highest first
AUTO_ORDER = ("quest", "raid", "pvp", "boss", "invasion", "trials", "gauntlet", "fishing")
AUTO_TITLES = {"quest": "Quest", "raid": "Raid", "pvp": "PvP", "boss": "World Boss", "invasion": "Invasion",
               "trials": "Trials", "gauntlet": "Gauntlet", "fishing": "Fishing"}
RAN_OUT = {
    "quest": "Out of energy", "raid": "Out of raid shards", "pvp": "Out of PvP tickets",
    "boss": "Out of world boss xeals", "invasion": "Out of invasion badges", "trials": "Out of trials tokens",
    "gauntlet": "Out of gauntlet tokens", "fishing": "No allowed worm left",
}


class AutoSchedule:

    def __init__(self, is_enabled, retry_minutes, log):
        """is_enabled(auto) and retry_minutes() read the settings each time."""
        self.is_enabled = is_enabled
        self.retry_minutes = retry_minutes
        self.log = log
        self._lock = threading.Lock()
        self._waiting_until = {auto: 0.0 for auto in AUTO_ORDER}

    def reset(self):
        with self._lock:
            for auto in AUTO_ORDER:
                self._waiting_until[auto] = 0.0

    def next_auto(self) -> str | None:
        """The first enabled Auto that may run now, None when every enabled one is waiting."""
        now = time.time()
        with self._lock:
            return next((auto for auto in AUTO_ORDER if self.is_enabled(auto) and self._waiting_until[auto] <= now), None)

    def all_stopped(self) -> bool:
        with self._lock:
            enabled = [auto for auto in AUTO_ORDER if self.is_enabled(auto)]
            return bool(enabled) and all(self._waiting_until[auto] == math.inf for auto in enabled)

    def seconds_to_next(self) -> float:
        now = time.time()
        with self._lock:
            waits = [self._waiting_until[auto] - now for auto in AUTO_ORDER if self.is_enabled(auto)]
        finite = [wait for wait in waits if wait != math.inf]
        return max(0.0, min(finite)) if finite else 0.0

    def ran_out(self, auto: str):
        minutes = self.retry_minutes()
        self._wait(auto, minutes * 60)
        self.log.write(f"{AUTO_TITLES[auto]}: {RAN_OUT[auto].lower()}. Trying again in {minutes} min")

    def skip(self, auto: str, reason: str):
        """The Auto can't run right now (its event is off, a window won't open): tried again after the retry delay."""
        minutes = self.retry_minutes()
        self._wait(auto, minutes * 60)
        self.log.write(f"{AUTO_TITLES[auto]} skipped: {reason}. Trying again in {minutes} min")

    def stop(self, auto: str, reason: str):
        self._wait(auto, math.inf)
        self.log.write(f"{AUTO_TITLES[auto]} stopped until the autopilot is started again: {reason}")

    def export(self) -> dict:
        """Seconds each Auto still waits (None: stopped), kept across an automatic restart."""
        now = time.time()
        with self._lock:
            return {auto: (None if until == math.inf else until - now)
                    for auto, until in self._waiting_until.items() if until > now}

    def restore(self, waits: dict):
        now = time.time()
        with self._lock:
            for auto in AUTO_ORDER:
                seconds = waits.get(auto, 0.0)
                self._waiting_until[auto] = math.inf if seconds is None else now + max(0.0, seconds)

    def _wait(self, auto: str, seconds: float):
        with self._lock:
            self._waiting_until[auto] = time.time() + seconds
