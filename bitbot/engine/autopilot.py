"""The autopilot: ON runs the enabled Autos one after the other until OFF.

What it takes care of besides the Autos:
- starting the game when it isn't running and docking it in the bot's window;
- getting the game to the town (login reward, a dialog left open, a lost connection);
- restarting the game when it stops answering, at most 3 times in 30 minutes;
- the stuck watchdog: after 5 minutes without progress the bot restarts itself and the game and carries the session on
  (--resume); after 3 restarts in a row with no run finished in between, it gives up and turns OFF;
- the session recap, saved and shown at OFF.

When the autopilot is OFF nothing touches the game: the player can play it by hand."""

import threading
import time
import traceback

from bitbot.autos.base import AutopilotGivesUp, Context, GameNeedsRestart, RunNotGoing, StopRequested
from bitbot.autos.boss import BossAuto
from bitbot.autos.events import GauntletAuto, InvasionAuto, TrialsAuto
from bitbot.autos.fishing import FishingAuto
from bitbot.autos.pvp import PvpAuto
from bitbot.autos.quest import QuestAuto
from bitbot.autos.raid import RaidAuto
from bitbot.engine.difficulty import DifficultyDrops
from bitbot.engine.schedule import AUTO_TITLES, AutoSchedule
from bitbot.engine.watchdog import Progress, Watchdog
from bitbot.game.client import GameClient
from bitbot.session.recap_view import save_html
from bitbot.session.tracker import SessionTracker
from bitbot.winsys import process

AUTOS = {"quest": QuestAuto, "raid": RaidAuto, "pvp": PvpAuto, "boss": BossAuto, "invasion": InvasionAuto,
         "trials": TrialsAuto, "gauntlet": GauntletAuto, "fishing": FishingAuto}
GAME_RESTARTS = 3
GAME_RESTART_WINDOW = 30 * 60
GAME_START_TRIES = 3
GAME_START_TIMEOUT = 60
# Longest the game may show its logo and loading screens after it starts
GAME_LOAD_TIMEOUT = 3 * 60
STUCK_RESTARTS_IN_A_ROW = 3
# Runs in a row that turned out not to be going on, before the Auto is left alone for a while
RUN_TRIES = 3
STOP_TIMEOUT = 30
RESUME_ARGUMENT = "--resume"
SHOW_RECAP_ARGUMENT = "--show-recap"


class Counters:
    """Runs since the bot was opened, shown on top of the window."""

    KEYS = ("quest", "raid", "pvp", "boss", "invasion", "trials", "gauntlet", "familiars", "fish")

    def __init__(self, on_change):
        self._lock = threading.Lock()
        self._counts = {key: 0 for key in self.KEYS}
        self._on_change = on_change

    def add(self, key: str, amount: int = 1):
        with self._lock:
            self._counts[key] = self._counts.get(key, 0) + amount
            counts = dict(self._counts)
        self._on_change(counts)

    def export(self) -> dict:
        with self._lock:
            return dict(self._counts)

    def restore(self, counts: dict):
        with self._lock:
            for key in self.KEYS:
                self._counts[key] = int(counts.get(key, 0))
            counts = dict(self._counts)
        self._on_change(counts)


class Autopilot:

    def __init__(self, window, settings, log, tiers, familiars, icons, client: GameClient | None = None):
        self.window = window
        self.settings = settings
        self.log = log
        self.tiers = tiers
        self.familiars = familiars
        self.icons = icons
        self.client = client or GameClient(log)
        self.progress = Progress()
        self.schedule = AutoSchedule(lambda auto: bool(settings.get(auto, "enabled")),
                                     lambda: int(settings.get("advanced", "retry_minutes")), log)
        self.drops = DifficultyDrops(lambda auto: bool(settings.get(auto).get("drop_on_defeat", False)),
                                     self.schedule.stop, log)
        self.tracker = SessionTracker(self.client, settings, icons, log)
        self.counters = Counters(lambda counts: window.call_soon(window.set_counters, counts))
        self.watchdog = Watchdog(self.progress, self._picture_or_none, self._auto_title, self._stuck, log)
        self.running = False
        self.current_auto: str | None = None
        self._stop = threading.Event()
        self.client.should_stop = self._stop.is_set
        self._thread: threading.Thread | None = None
        self._game_restarts: list[float] = []
        self._leaving = False

    # =======================
    # ON / OFF (window thread)
    # =======================

    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self, resume: bool = False) -> bool:
        if self.running or self._leaving:
            return False
        problems = self.window.validate()
        if problems:
            for problem in problems:
                self.log.write(f"Can't start: {problem}")
            return False
        self._stop.clear()
        self.running = True
        self.window.set_running(True)
        self._thread = threading.Thread(target=self._run, args=(resume,), name="autopilot", daemon=True)
        self._thread.start()
        return True

    def stop(self):
        if self.running and not self._stop.is_set():
            self.log.write("Stopping the autopilot...")
            self._stop.set()

    def keep_game_fitted(self):
        self.client.window.keep_fitted()

    def show_saved_recap(self):
        """Started with --show-recap: the previous copy gave up, its session is shown as a recap."""
        session = self.tracker.load()
        if session is None:
            return
        self.tracker.session = session
        if session.get("ended_at") is None:
            session["ended_at"] = time.time()
        self._finish_recap(open_window=True)

    # =======================
    # THE AUTOPILOT'S THREAD
    # =======================

    def _run(self, resume: bool):
        stuck_message = None
        try:
            self._begin(resume)
            while not self._stop.is_set():
                try:
                    self._open_game()
                    self._loop()
                    break
                except GameNeedsRestart as reason:
                    # The stuck watchdog closes the game itself: nothing to restart here then
                    if self._stop.is_set():
                        break
                    self._restart_game(str(reason))
        except StopRequested:
            pass
        except AutopilotGivesUp as reason:
            stuck_message = str(reason)
            self.log.write(f"The autopilot gave up: {reason}")
        except Exception as error:
            stuck_message = f"Unexpected error: {error!r}"
            self.log.write(f"The autopilot stopped on an unexpected error: {error!r}")
            self.log.detail(traceback.format_exc())
        finally:
            self.watchdog.stop()
            self.current_auto = None
            if not self._leaving:
                self._end(stuck_message)

    def _begin(self, resume: bool):
        self.progress.reset()
        if resume and self.tracker.resume():
            state = self.tracker.resume_state()
            self.schedule.restore(state.get("schedule", {}))
            self.drops.restore(state.get("drops", {}))
            self.counters.restore(state.get("counters", {}))
            self.log.write(f"Autopilot ON again after the automatic restart #{self.tracker.restart_count()}")
        else:
            self.schedule.reset()
            self.drops.reset()
            self.tracker.start()
            enabled = [AUTO_TITLES[auto] for auto in AUTOS if self.settings.get(auto, "enabled")]
            self.log.write(f"Autopilot ON: {', '.join(enabled)}")
        self.watchdog.start()

    def _end(self, stuck_message: str | None):
        try:
            self.tracker.snapshot_at_off()
            self.tracker.end(stuck_message)
            self._finish_recap(open_window=True)
        except Exception as error:
            self.log.write(f"Unable to make the session recap: {error!r}")
            self.log.detail(traceback.format_exc())
        self.tracker.discard_saved()
        self.running = False
        self.window.call_soon(self.window.set_running, False)
        self.log.write("Autopilot OFF")

    def _finish_recap(self, open_window: bool):
        recap = self.tracker.recap()
        if recap is None or (recap["runs_done"] == 0 and not recap["restarts"] and not recap.get("stuck_message")):
            self.log.write("No run finished: no recap for this session")
            return
        html_path = None
        try:
            html_path = save_html(recap, self.icons)
            self.log.write(f"Recap saved: {html_path}")
        except OSError as error:
            self.log.write(f"Unable to save the recap file: {error}")
        self.window.call_soon(self.window.show_recap, recap, html_path, open_window)

    def _context(self) -> Context:
        return Context(self.client, self.settings, self.schedule, self.drops, self.tiers, self.tracker, self.progress,
                       self.log, self.familiars, self.counters, self._stop.is_set)

    def _loop(self):
        context = self._context()
        town_read, not_going = False, 0
        while True:
            context.check_stop()
            auto = self.schedule.next_auto()
            if auto is None:
                if self.schedule.all_stopped():
                    self.log.write("Every enabled Auto is stopped: nothing left to run")
                    return
                self._wait_for_refill(context)
                continue
            self.client.get_to_town(context)
            if not town_read:
                self.tracker.town_shown()
                town_read = True
            self.current_auto = auto
            self.progress.entered(AUTO_TITLES[auto])
            self.log.write(f"Auto {AUTO_TITLES[auto]}")
            try:
                AUTOS[auto](context).run()
                not_going = 0
            except RunNotGoing as reason:
                self.log.write(f"{AUTO_TITLES[auto]}: {reason}, starting over from the town")
                not_going += 1
                if not_going >= RUN_TRIES:
                    self.schedule.skip(auto, f"{reason}, {RUN_TRIES} times in a row")
                    not_going = 0
            self.progress.done(f"Auto {AUTO_TITLES[auto]} done")
            self.current_auto = None
            if self.client.in_town():
                self.tracker.town_shown()
            self._save_resume_state()

    def _wait_for_refill(self, context: Context):
        seconds = self.schedule.seconds_to_next()
        minutes = max(1, round(seconds / 60))
        self.log.write(f"Every enabled Auto is out for now: next try in about {minutes} min")
        with self.progress.waiting("resources refilling"):
            end = time.time() + seconds
            while time.time() < end and self.schedule.next_auto() is None:
                context.sleep(1)
                # The player may have closed the game meanwhile
                if not self.client.game_open():
                    raise GameNeedsRestart("the game was closed")

    # =======================
    # THE GAME
    # =======================

    def _open_game(self):
        path = self.settings.get("general", "game_path")
        for attempt in range(1, GAME_START_TRIES + 1):
            if self._stop.is_set():
                raise StopRequested()
            starting = not process.is_game_running()
            if starting:
                self.log.write("Starting the game" + (f" (try {attempt})" if attempt > 1 else ""))
            hwnd = process.start_game(path, GAME_START_TIMEOUT)
            if hwnd:
                self._dock(hwnd)
                self.progress.done("Game window docked")
                # A game just started shows its logo and loading screens first
                if starting:
                    with self.progress.waiting("the game loading"):
                        if not self.client.wait_until_loaded(GAME_LOAD_TIMEOUT):
                            raise GameNeedsRestart(f"the game didn't finish loading in {GAME_LOAD_TIMEOUT // 60} minutes")
                    self.log.write("The game is ready")
                return
        raise AutopilotGivesUp(f"the game didn't open after {GAME_START_TRIES} tries")

    def _dock(self, hwnd: int):
        done = threading.Event()

        def attach():
            try:
                self.client.window.attach(hwnd, self.window.game_host())
            finally:
                done.set()
        # Docking changes the bot's window: done by the window's thread
        self.window.call_soon(attach)
        done.wait(10)
        time.sleep(1)

    def _restart_game(self, reason: str):
        now = time.time()
        self._game_restarts = [moment for moment in self._game_restarts if now - moment < GAME_RESTART_WINDOW]
        if len(self._game_restarts) >= GAME_RESTARTS:
            raise AutopilotGivesUp(f"the game had to be restarted {GAME_RESTARTS} times in "
                                   f"{GAME_RESTART_WINDOW // 60} minutes ({reason})")
        self._game_restarts.append(now)
        self.log.write(f"Restarting the game: {reason}")
        self.tracker.set_resume_state(self._resume_state())
        process.kill_game()
        self.client.window.hwnd = None
        self.progress.done("Game restarted")

    # =======================
    # STUCK (watchdog thread)
    # =======================

    def _stuck(self, spot: dict):
        if not self.running or self._stop.is_set():
            return
        self.log.write(f"Stuck for {self._stuck_time()}: {spot['auto']}, {spot['place']} ({spot['step']})")
        if self.tracker.restarts_in_a_row() >= STUCK_RESTARTS_IN_A_ROW:
            self._give_up(f"Stuck again after {STUCK_RESTARTS_IN_A_ROW} restarts in a row: "
                          f"{spot['auto']}, {spot['place']}")
            return
        self.tracker.record_restart(spot)
        self.log.write("Restarting the bot and the game, the session goes on")
        self._leaving = True
        self.tracker.set_resume_state(self._resume_state())
        self._stop.set()
        process.kill_game()
        process.relaunch_bot([RESUME_ARGUMENT])
        self.window.call_soon(self.window.destroy)

    def _stuck_time(self) -> str:
        seconds = round(self.watchdog.stuck_seconds)
        return f"{seconds // 60} minutes" if seconds >= 120 else f"{seconds} seconds"

    def _give_up(self, message: str):
        self.log.write(message)
        self.tracker.note_stuck(message)
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(STOP_TIMEOUT)
        if thread is not None and thread.is_alive():
            # The autopilot's thread won't end: a fresh copy of the bot shows the recap instead
            self._leaving = True
            self.tracker.set_resume_state(self._resume_state())
            process.relaunch_bot([SHOW_RECAP_ARGUMENT])
            self.window.call_soon(self.window.destroy)

    # =======================
    # PRIVATE METHODS
    # =======================

    def _resume_state(self) -> dict:
        return {"schedule": self.schedule.export(), "drops": self.drops.export(), "counters": self.counters.export()}

    def _save_resume_state(self):
        self.tracker.set_resume_state(self._resume_state())

    def _picture_or_none(self):
        try:
            return self.client.picture_if_visible()
        except Exception:
            return None

    def _auto_title(self) -> str | None:
        return AUTO_TITLES.get(self.current_auto) if self.current_auto else None
