"""Noticing a stuck autopilot.

The autopilot reports each thing it achieves (a screen reached, a run started or finished) to a `Progress`. The watchdog
calls the bot stuck when nothing was achieved for 5 minutes, with two exceptions:
- a fight or dungeon may last longer: it only counts as stuck once the game's picture stopped moving for 5 minutes;
- an intentional wait (resources refilling, players joining a lobby, the player deciding about a familiar) never does.
What to do about it (restart, give up) is the autopilot's call."""

import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime

from PIL import ImageChops

from bitbot import paths

STUCK_SECONDS = 5 * 60
CHECK_EVERY = 5
SCREEN_CHECK_EVERY = 10
# Average change of a small grey picture of the game (0-255) above which the game moved
SCREEN_MOVED = 2.0


class Progress:
    """Written by the autopilot's thread, read by the watchdog's."""

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.place = "Starting"
            self.step = "Starting the autopilot"
            self.step_time = time.time()
            self.waiting_for: str | None = None
            self.fight: str | None = None
            self.fight_start = 0.0

    def entered(self, place: str):
        with self._lock:
            self.place, self.step, self.step_time = place, f"Entered {place}", time.time()

    def done(self, step: str):
        with self._lock:
            self.step, self.step_time = step, time.time()

    @contextmanager
    def waiting(self, reason: str):
        with self._lock:
            previous, self.waiting_for = self.waiting_for, reason
        try:
            yield
        finally:
            with self._lock:
                # Time spent waiting on purpose is not time without progress
                self.waiting_for, self.step_time = previous, time.time()

    @contextmanager
    def fighting(self, description: str):
        with self._lock:
            self.fight, self.fight_start = description, time.time()
        try:
            yield
        finally:
            with self._lock:
                self.fight, self.step_time = None, time.time()

    def snapshot(self) -> dict:
        with self._lock:
            return {"place": self.place, "step": self.step, "step_time": self.step_time, "waiting_for": self.waiting_for,
                    "fight": self.fight, "fight_start": self.fight_start}


class Watchdog:

    def __init__(self, progress: Progress, picture, describe_auto, on_stuck, log, stuck_seconds: float = STUCK_SECONDS):
        """picture(): a picture of the game or None; describe_auto(): name of the Auto running; on_stuck(spot) is called
        from the watchdog's thread with where the bot is stuck."""
        self.progress = progress
        self.picture = picture
        self.describe_auto = describe_auto
        self.on_stuck = on_stuck
        self.log = log
        self.stuck_seconds = stuck_seconds
        self._running = False
        self._thread = None
        self._reference = None
        self._moved_at = 0.0
        self._checked_at = 0.0

    def start(self):
        self._reference, self._moved_at, self._checked_at = None, time.time(), 0.0
        self._running = True
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="watchdog", daemon=True)
            self._thread.start()

    def stop(self):
        self._running = False

    def is_stuck(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        state = self.progress.snapshot()
        if state["waiting_for"] is not None:
            self._reference = None
            return False
        last = state["step_time"]
        if state["fight"] is not None:
            self._watch_screen(now)
            last = max(last, state["fight_start"], self._moved_at)
        else:
            self._reference = None
        return now - last >= self.stuck_seconds

    def describe(self) -> dict:
        state = self.progress.snapshot()
        auto = self.describe_auto() or "no Auto yet"
        place = state["fight"] or state["place"]
        return {"auto": auto, "place": place, "step": state["step"],
                "screenshot": self._save_picture(), "time": time.time()}

    # =======================
    # PRIVATE METHODS
    # =======================

    def _loop(self):
        while True:
            time.sleep(CHECK_EVERY)
            if not self._running:
                return
            try:
                if self.is_stuck():
                    self._running = False
                    self.on_stuck(self.describe())
                    return
            except Exception as error:
                self.log.detail(f"Stuck check failed: {error!r}")

    def _watch_screen(self, now: float):
        if self._reference is not None and now - self._checked_at < SCREEN_CHECK_EVERY:
            return
        self._checked_at = now
        try:
            picture = self.picture()
        except Exception:
            picture = None
        if picture is None:
            return
        sample = picture.convert("L").resize((64, 48))
        if self._reference is None:
            self._reference, self._moved_at = sample, now
            return
        difference = ImageChops.difference(sample, self._reference)
        if sum(difference.histogram()[i] * i for i in range(256)) / (64 * 48) > SCREEN_MOVED:
            self._reference, self._moved_at = sample, now

    def _save_picture(self) -> str | None:
        """A picture of the game when it got stuck, in the private logs folder (it shows the player's game)."""
        try:
            picture = self.picture()
            if picture is None:
                return None
            path = os.path.join(paths.logs_dir(), f"stuck_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.png")
            picture.save(path)
            return path
        except Exception:
            return None
