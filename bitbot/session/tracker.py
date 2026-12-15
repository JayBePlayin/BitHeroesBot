"""Recording a session from ON to OFF, for its recap.

The tracker takes pictures where the autopilot already is (the town, a result screen, a cost window) and reads them in a
background thread, so the Autos never wait for it. It follows the game's own log at the same time. Everything is saved to
a file at each change, so an automatic restart of the bot carries the session on.

On a result screen it only uses the mouse for a loot list longer than six drops: it's scrolled to its end, a picture at
each step."""

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from bitbot import paths
from bitbot.game import legacy, results
from bitbot.session.gamelog import GameLog
from bitbot.session.recap import Recap

SESSION_FILE = "session.json"
COST_NAMES = {"pvp": "PvP tickets", "invasion": "Invasion badges", "trials": "Trials tokens", "gauntlet": "Gauntlet tokens"}
READ_COSTS = {"quest": "Energy", "raid": "Raid shards", "boss": "World boss xeals"}
PENDING_TIMEOUT = 20


class SessionTracker:

    def __init__(self, client, settings, icons, log, folder: str | None = None):
        self.client = client
        self.settings = settings
        self.icons = icons
        self.log = log
        self.path = os.path.join(folder or paths.data_dir(), SESSION_FILE)
        self.game_log = GameLog(log)
        self.session: dict | None = None
        self._lock = threading.RLock()
        self._reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="recap reader")
        self._pending = []
        self._costs: dict[str, int | None] = {}

    # =======================
    # SESSION
    # =======================

    @property
    def active(self) -> bool:
        return self.session is not None and self.session.get("ended_at") is None

    def start(self):
        self.icons.prepare()
        with self._lock:
            self.session = {"version": 2, "started_at": time.time(), "ended_at": None, "runs": [], "plays": [],
                            "restarts": [], "town_at_on": None, "town_at_on_time": None, "last_town": None,
                            "last_town_time": None, "town_at_off": None, "result_at_off": None, "off_read_time": None,
                            "stuck_message": None, "resume": None, "log_found": False}
            self._costs = {}
            self.game_log.follow([])
            self.session["log_found"] = self.game_log.found
            self._save()

    def resume(self) -> bool:
        """After an automatic restart: the session saved before goes on. False when there is none."""
        saved = self.load()
        if saved is None or saved.get("ended_at") is not None:
            return False
        with self._lock:
            self.session = saved
            for run in saved["runs"]:
                if run["finished_at"] is None and run.get("interrupted") is None:
                    run["interrupted"] = "restart"
            self.game_log.follow(saved.get("plays", []))
            saved["log_found"] = saved.get("log_found") or self.game_log.found
            self._save()
        return True

    def end(self, stuck_message: str | None = None):
        if not self.active:
            return
        self._wait_for_reads()
        self.game_log.stop()
        with self._lock:
            for run in self.session["runs"]:
                if run["finished_at"] is None and run.get("interrupted") is None:
                    run["interrupted"] = "stop"
            self.session["plays"] = self.game_log.plays()
            self.session["ended_at"] = time.time()
            if stuck_message:
                self.session["stuck_message"] = stuck_message
            self._save()

    def snapshot_at_off(self):
        """Reads where the game is at OFF: the town's top bar, or the last run's result screen."""
        if not self.active:
            return
        try:
            if not self.client.game_open():
                return
            picture = self.client.picture()
            in_town = self.client.in_town(picture)
            on_result = not in_town and self.client.result_screen_shown(picture)
            won = self.client.result_title(picture) if on_result else None
        except Exception as error:
            self.log.detail(f"Unable to read the game at OFF: {error!r}")
            return
        with self._lock:
            self.session["off_read_time"] = time.time()
            if in_town:
                self.session["town_at_off"] = results.read_town(picture, self.client.layout)
            elif on_result:
                reading = results.read_result(picture, self.client.layout)
                self.session["result_at_off"] = reading
                runs = self.session["runs"]
                # OFF pressed right after a run finished, before its result screen was read: this is that screen
                if runs and runs[-1]["finished_at"] is not None and runs[-1]["screen"] is None:
                    runs[-1]["screen"] = reading
                    if runs[-1]["won"] is None:
                        runs[-1]["won"] = won
            self._save()

    def recap(self) -> dict | None:
        session = self.get()
        if session is None:
            return None
        return Recap(session).build()

    def has_finished_runs(self) -> bool:
        with self._lock:
            return bool(self.session) and any(run["finished_at"] is not None for run in self.session["runs"])

    def runs_finished(self) -> int:
        with self._lock:
            return 0 if not self.session else sum(1 for run in self.session["runs"] if run["finished_at"] is not None)

    def get(self) -> dict | None:
        with self._lock:
            if self.session is None:
                return None
            session = json.loads(json.dumps(self.session))
        if session["ended_at"] is None:
            session["plays"] = self.game_log.plays()
        return session

    def set_resume_state(self, state: dict):
        with self._lock:
            if self.session is not None:
                self.session["resume"] = state
                self.session["plays"] = self.game_log.plays()
                self._save()

    def note_stuck(self, message: str):
        """Why the autopilot gave up, shown in the recap."""
        with self._lock:
            if self.session is not None:
                self.session["stuck_message"] = message
                self._save()

    def resume_state(self) -> dict:
        with self._lock:
            return dict((self.session or {}).get("resume") or {})

    # =======================
    # RUNS
    # =======================

    def run_started(self, auto: str, cost: dict | None = None):
        """What a run costs is spent whether it finishes or not."""
        if not self.active:
            return
        if cost is None:
            cost = self._cost_of(auto)
        with self._lock:
            for run in self.session["runs"]:
                if run["finished_at"] is None and run.get("interrupted") is None:
                    run["interrupted"] = "abandoned"
            self.session["runs"].append({"auto": auto, "started_at": time.time(), "finished_at": None, "won": None,
                                         "cost": cost, "screen": None, "extra": {}, "interrupted": None})
            self._save()

    def run_never_began(self, auto: str):
        """The game didn't start the run announced last: it isn't one, and nothing was spent on it."""
        with self._lock:
            run = self._open_run(auto) if self.session is not None else None
            if run is not None:
                self.session["runs"].remove(run)
                self._save()

    def run_finished(self, auto: str, won: bool | None = None, extra: dict | None = None):
        if not self.active:
            return
        with self._lock:
            run = self._open_run(auto)
            if run is None:
                self.run_started(auto)
                run = self._open_run(auto)
            run["finished_at"] = time.time()
            if extra:
                run["extra"] = extra
            if won is not None:
                run["won"] = won
            self._save()

    def result_shown(self, auto: str, won: bool | None):
        """Pictures of the result screen of the run that just finished, read in the background."""
        if not self.active:
            return
        with self._lock:
            runs = self.session["runs"]
            run = runs[-1] if runs and runs[-1]["auto"] == auto and runs[-1]["finished_at"] is not None else None
            if run is None:
                return
            run["won"] = won
        try:
            first = self.client.picture()
        except Exception as error:
            self.log.detail(f"Unable to take a picture of the result screen: {error!r}")
            return
        pictures, whole = [first], True
        if results.has_more_loot(first, self.client.layout):
            try:
                more, whole = self.client.scroll_loot_list(first)
                pictures += more
            except Exception as error:
                self.log.detail(f"Unable to scroll the loot list: {error!r}")
                whole = False
        self._later(lambda: self._read_result(run, pictures, whole))

    def cost_shown(self, auto: str, which: str):
        """The window showing the run's cost is open (the difficulty, or BOSS)."""
        if not self.active:
            return
        try:
            name = f"cost.{auto}.{which}" if auto != "boss" else "cost.boss"
            cost = results.read_cost(self.client.picture(), self.client.layout, name)
        except Exception as error:
            self.log.detail(f"Unable to read the run's cost: {error!r}")
            cost = None
        with self._lock:
            self._costs[auto] = cost

    def town_shown(self):
        if not self.active:
            return
        try:
            picture = self.client.picture()
        except Exception as error:
            self.log.detail(f"Unable to take a picture of the town: {error!r}")
            return
        taken = time.time()
        self._later(lambda: self._read_town(picture, taken))

    # =======================
    # RESTARTS
    # =======================

    def record_restart(self, spot: dict):
        with self._lock:
            if self.session is not None:
                self.session["restarts"].append(dict(spot, runs_finished=self.runs_finished()))
                self._save()

    def restarts_in_a_row(self) -> int:
        """Restarts since the last run finished, wherever the bot got stuck: none of them got it going again."""
        with self._lock:
            if self.session is None:
                return 0
            count, finished = 0, self.runs_finished()
            for restart in reversed(self.session["restarts"]):
                if restart["runs_finished"] != finished:
                    break
                count += 1
            return count

    def restart_count(self) -> int:
        with self._lock:
            return 0 if self.session is None else len(self.session["restarts"])

    # =======================
    # FILE
    # =======================

    def load(self) -> dict | None:
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def discard_saved(self):
        """The file only carries a session across an automatic restart."""
        for path in (self.path, self.path + ".tmp"):
            try:
                os.remove(path)
            except OSError:
                pass

    # =======================
    # PRIVATE METHODS
    # =======================

    def _cost_of(self, auto: str) -> dict:
        if auto in COST_NAMES:
            return {COST_NAMES[auto]: int(self.settings.get(auto, "cost"))}
        if auto in READ_COSTS:
            with self._lock:
                return {READ_COSTS[auto]: self._costs.get(auto)}
        return {}

    def _open_run(self, auto: str) -> dict | None:
        runs = self.session["runs"]
        if runs and runs[-1]["auto"] == auto and runs[-1]["finished_at"] is None and runs[-1].get("interrupted") is None:
            return runs[-1]
        return None

    def _later(self, job):
        def safe():
            try:
                job()
            except Exception as error:
                self.log.detail(f"Unable to read the screen for the recap: {error!r}")
        with self._lock:
            self._pending = [future for future in self._pending if not future.done()]
            self._pending.append(self._reader.submit(safe))

    def _read_result(self, run: dict, pictures: list, whole: bool):
        layout = self.client.layout
        reading = results.read_result(pictures[0], layout)
        if len(pictures) > 1:
            loot, joined = results.merge_loot([results.loot_rows(legacy.view(picture), layout) for picture in pictures])
            reading["loot"] = loot
            reading["loot_cut"] = not (whole and joined)
        else:
            reading["loot_cut"] = reading["loot_cut"] and not whole
        with self._lock:
            run["screen"] = reading
            self._save()
        self.icons.learn_from_result(reading["loot"] or [])

    def _read_town(self, picture, taken: float):
        reading = results.read_town(picture, self.client.layout)
        with self._lock:
            if self.session is None:
                return
            if self.session["town_at_on"] is None:
                self.session["town_at_on"], self.session["town_at_on_time"] = reading, taken
            self.session["last_town"], self.session["last_town_time"] = reading, taken
            self._save()

    def _wait_for_reads(self):
        deadline = time.time() + PENDING_TIMEOUT
        with self._lock:
            pending = list(self._pending)
        for future in pending:
            try:
                future.result(timeout=max(0.0, deadline - time.time()))
            except Exception:
                pass

    def _save(self):
        try:
            paths.write_atomic(self.path, json.dumps(self.session, ensure_ascii=False).encode("utf-8"))
        except OSError as error:
            self.log.detail(f"Unable to save the session: {error}")
