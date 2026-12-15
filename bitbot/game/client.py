"""Everything the Autos do in the game, as short operations: open a window, pick a difficulty, read a list, answer a
dialog.

Each operation clicks where the game's layout (game.layout, measured on the player's game) says, then checks the screen
it should lead to. Nothing here decides what to play: that is the Autos' job. Operations that wait check `should_stop`
so OFF ends them quickly. A game that stopped answering raises GameNeedsRestart."""

import time

import numpy as np
from PIL import Image

from bitbot.autos.base import AutopilotGivesUp, GameNeedsRestart, StopRequested
from bitbot.game import buttons, digits, lists, ocr, results
from bitbot.game.layout import Layout
from bitbot.winsys import inputs
from bitbot.winsys.capture import GameCapture
from bitbot.winsys.gamewin import GameWindow

AFTER_CLICK = 0.6
SCREEN_TIMEOUT = 10
DISCONNECT_CHECKS = 3
TOWN_TRIES = 12
# Seconds between checks while a window covers the game, and without input before it is brought to the front again
COVERED_CHECK_EVERY = 2
COVERED_FOCUS_IDLE = 30
# Longest wait for a run left going to end, and how many checks in a row AUTO must look off to be pressed
RUN_LEFT_TIMEOUT = 15 * 60
RUN_AUTO_OFF_CHECKS = 4
RESULT_TITLE_TRIES = 5
# Most arrow clicks from one zone of the quest map to another
ZONE_STEPS = 24
# Longest a "has obtained" banner hides what's under it
BANNER_SECONDS = 8
LIST_SCROLL_LIMIT = 30
# Part of a list row's height left out above and below its text
ROW_INSET = 0.06
# The list shows this share of one more row under the five full ones of its first page
LIST_LAST_ROW_SHARE = 0.3
# Largest difference (each of red, green, blue) from a bait's border color
WORM_COLOR_TOLERANCE = 30
# Largest difference (each of red, green, blue) from the empty part of the cast power bar
POWER_EMPTY_TOLERANCE = 30
LOOT_SCROLL_LIMIT = 12
# Words of the game's messages about running out of something (energy, shards, tickets, xeals, badges, tokens)
# Anything about missing or buying a resource: always answered No, the bot never spends gems
OUT_WORDS = ("NOT ENOUGH", "REFILL", "OUT OF", "DON'T HAVE", "DONT HAVE", "PURCHASE", "BUY", "GEMS")
NOT_FULL_WORDS = ("NOT FULL", "EMPTY SLOT", "TEAM IS NOT", "ARE YOU SURE")
DISCONNECT_WORDS = ("DISCONNECT", "CONNECTION", "RECONNECT", "SERVER")
# The game couldn't sign in (Steam closed or signed out): restarting it wouldn't help
LOGIN_WORDS = ("UNABLE TO LOGIN", "UNABLE TO LOG IN")
LOGIN_HELP = "the game can't log in. Start Steam and sign in, then press START again"
# "BRIBE GOBBY FOR 400 GEMS?", "PERSUADE GOBBY FOR 2,000 GOLD?"
BRIBE_WORDS = ("BRIBE",)
PERSUADE_WORDS = ("PERSUADE",)
DECLINE_WORDS = ("DECLINE",)
# Leaving a world boss lobby (its xeals aren't spent yet). Only answered Yes there
QUIT_BATTLE_WORDS = ("QUIT THIS BATTLE",)
# The game's own question before it closes (Esc in the town): always answered No
EXIT_WORDS = ("EXIT BIT", "EXIT EIT", "EXIT THE GAME", "QUIT")


class GameClient:

    def __init__(self, log, layout: Layout | None = None):
        self.log = log
        self.window = GameWindow()
        self.capture = GameCapture(self.window)
        self.layout = layout or Layout()
        self.should_stop = lambda: False
        self._looked_disconnected = 0

    # =======================
    # BASICS
    # =======================

    def game_open(self) -> bool:
        return self.window.is_open()

    def picture(self):
        if not self.window.is_open():
            raise GameNeedsRestart("the game window closed")
        self.window.keep_fitted()
        self._make_visible()
        return self.capture.picture()

    def picture_if_visible(self):
        """A picture of the game, or None when it's closed or something covers it: for checks that mustn't wait."""
        if not self.window.is_open() or not self.window.uncovered():
            return None
        return self.capture.picture()

    def _make_visible(self):
        """Pictures are read from the screen: a window in front of the game would be read instead (and could even be
        kept as a drop picture). The game is brought to the front; while something still covers it, the bot waits."""
        if self.window.uncovered():
            return
        self.window.focus()
        if self.window.uncovered():
            return
        self.log.write("Something is in front of the game: waiting until the game can be seen")
        last_try = time.time()
        while True:
            self._pause(COVERED_CHECK_EVERY)
            # Brought to the front again only while nobody uses the PC: keys tapped under the player's hands would
            # disturb what they are doing
            if inputs.idle_seconds() >= COVERED_FOCUS_IDLE and time.time() - last_try >= COVERED_FOCUS_IDLE:
                self.window.focus()
                last_try = time.time()
            if self.window.uncovered():
                self.log.write("The game can be seen again")
                return

    def loaded(self, picture=None) -> bool:
        """Past the game's logo and loading screens: a screen the bot knows shows."""
        picture = picture if picture is not None else self.picture()
        return (self.in_town(picture) or self.shows("town", picture) or self.shows("login_reward", picture)
                or self.result_screen_shown(picture) or self.run_in_progress(picture) or self.shows("dialog", picture)
                or self.story_dialog_shown(picture) or self._window_open(picture))

    def wait_until_loaded(self, timeout: float) -> bool:
        """After the game starts: waits for its logo and loading screens to pass. False after the timeout."""
        end = time.time() + timeout
        while time.time() < end:
            if self.loaded():
                return True
            self.park_cursor()
            self._pause(2)
        return False

    def park_cursor(self):
        """The cursor is moved off the game when it rests over it (its tooltips hide what the bot reads)."""
        if self.window.is_open():
            inputs.park_cursor(self.window.hwnd)

    def click(self, where, after: float = AFTER_CLICK, rest: float = inputs.CURSOR_REST):
        """Clicks a named point of the layout, or (x, y) in base coordinates. rest: how long the cursor rests on the
        spot before the press (the game highlights a button under the cursor first; a timed press with the cursor
        already there needs none)."""
        self._check_stop()
        x, y = self.layout.point(where) if isinstance(where, str) else where
        if self._would_equip(x, y):
            self.log.write("Not clicked: an item would have been equipped")
            return
        self.window.focus()
        screen_x, screen_y = self.capture.to_screen(x, y)
        if not inputs.click(self.window.hwnd, screen_x, screen_y, rest=rest):
            raise GameNeedsRestart("the game window closed")
        self._pause(after)

    def _would_equip(self, x: float, y: float) -> bool:
        """The game equips a dropped item that is clicked, so a click meant for another screen must never reach the
        items of a result screen or an ITEMS window. A dialog in front of them takes the click itself."""
        left, top, right, bottom = self.layout.box("items.area")
        if not (left <= x <= right and top <= y <= bottom):
            return False
        picture = self.picture()
        return (self.result_screen_shown(picture) or self.items_window_shown(picture)) and not self.shows("dialog", picture)

    def wheel(self, where, notches: int, after: float = 0.4):
        x, y = self.layout.point(where) if isinstance(where, str) else where
        self.window.focus()
        inputs.wheel(self.window.hwnd, *self.capture.to_screen(x, y), notches)
        self._pause(after)

    def escape(self, after: float = AFTER_CLICK):
        self._check_stop()
        if self.window.focus():
            inputs.press_escape()
        self._pause(after)

    def shows(self, mark: str, picture=None) -> bool:
        return self.layout.shows(picture if picture is not None else self.picture(), mark)

    def wait_for(self, marks, timeout: float = SCREEN_TIMEOUT, every: float = 0.3) -> str | None:
        """The first of the marks that shows within the timeout, None if none does."""
        marks = [marks] if isinstance(marks, str) else list(marks)
        end = time.time() + timeout
        while True:
            picture = self.picture()
            for mark in marks:
                if self.layout.shows(picture, mark):
                    return mark
            if time.time() >= end:
                return None
            self._pause(every)

    def wait_gone(self, mark: str, timeout: float = SCREEN_TIMEOUT) -> bool:
        end = time.time() + timeout
        while self.shows(mark):
            if time.time() >= end:
                return False
            self._pause(0.3)
        return True

    def read_box(self, box: str, picture=None, threshold: int = lists.TEXT_BRIGHTNESS) -> str:
        picture = picture if picture is not None else self.picture()
        return lists.read_row(picture.crop(self.layout.box(box)), threshold)

    def click_mark(self, mark: str, after: float = AFTER_CLICK) -> bool:
        """Clicks a button found by its picture anywhere on the screen (e.g. a window's close button)."""
        where = self.layout.locate(self.picture(), mark)
        if where is None:
            return False
        self.click(where, after)
        return True

    # =======================
    # TOWN, DIALOGS, CONNECTION
    # =======================

    def in_town(self, picture=None) -> bool:
        """The town, with nothing in front of it: a window or hint in front darkens the top bar."""
        picture = picture if picture is not None else self.picture()
        return self.layout.shows(picture, "town") and results.town_bar_clear(picture, self.layout)

    def get_to_town(self, context=None):
        """From wherever the game is: claims the daily login reward, closes the windows and dialogs left open, leaves a
        result screen. GameNeedsRestart when the town doesn't show after all that."""
        waited_for_banner = False
        for _ in range(TOWN_TRIES):
            self.park_cursor()
            picture = self.picture()
            self.check_connection(picture)
            if self.in_town(picture):
                return
            # The town with its top bar hidden: most likely a "has obtained" banner passing. Esc would ask to close the game
            if not waited_for_banner and self.shows("town", picture) and not self._window_open(picture) \
                    and not self.shows("dialog", picture):
                waited_for_banner = True
                end = time.time() + BANNER_SECONDS
                while time.time() < end and not self.in_town():
                    self._pause(0.5)
                continue
            if self.shows("login_reward", picture):
                self.log.write("Claiming the daily login reward")
                self.click("login_reward.claim", after=2)
            elif self.result_screen_shown(picture):
                self.leave_result_to_town()
            elif self.run_in_progress(picture):
                self.finish_run_in_progress()
            elif self.shows("dialog", picture):
                self.close_dialog(picture)
            elif self.shows("boss.lobby", picture):
                self.leave_lobby()
            elif self.shows("pvp.opponents", picture):
                # Closing this list ("Flee") would lose the tickets already spent
                self.log.write("A PvP opponent list is open, its tickets spent: fighting the first opponent")
                self.pick_pvp_opponent(1)
                self.accept_team()
            elif self.items_window_shown(picture):
                self.collect_items()
            elif self.story_dialog_shown(picture):
                self.next_story_line()
            elif not self.click_mark("close"):
                self.escape(after=1)
        if not self.in_town():
            raise GameNeedsRestart("the town didn't show")

    def run_in_progress(self, picture=None) -> bool:
        """A dungeon, raid or fight is going on: the game's AUTO button shows (on or off)."""
        picture = picture if picture is not None else self.picture()
        return self.shows("battle.auto_on", picture) or self.shows("battle.auto_off", picture)

    def menus_shown(self) -> bool:
        """The town or the quest map shows, and no run is going on."""
        picture = self.picture()
        return not self.run_in_progress(picture) and (self.in_town(picture) or self.shows("quest.map_open", picture))

    def finish_run_in_progress(self):
        """A run left going (started by the player, or before a restart) is played to its end with the game's AUTO, not
        left: leaving it would lose what it has found so far. Familiars asking to join are left to close by
        themselves."""
        self.log.write("A run is still going: letting it finish with the game's AUTO")
        end = time.time() + RUN_LEFT_TIMEOUT
        looked_off = 0
        while time.time() < end:
            picture = self.picture()
            if self.result_screen_shown(picture):
                return
            if self.story_dialog_shown(picture):
                self.next_story_line()
            elif self.items_window_shown(picture):
                self.collect_items()
            # Between two rooms AUTO looks off for a moment: only pressed when it looks off several times in a row
            looked_off = looked_off + 1 if self.shows("battle.auto_off", picture) and \
                not self.shows("battle.auto_on", picture) else 0
            if looked_off >= RUN_AUTO_OFF_CHECKS:
                self.turn_battle_auto_on()
                looked_off = 0
            self.check_connection(picture)
            self._pause(1)

    def go_to_town(self):
        self.get_to_town()

    def _window_open(self, picture) -> bool:
        return self.layout.locate(picture, "close") is not None

    def dialog_text(self, picture=None) -> str:
        picture = picture if picture is not None else self.picture()
        text = lists.text_picture(picture.crop(self.layout.box("dialog.text")), 120)
        return ocr.read_text(text, "--psm 6") if text is not None else ""

    def close_dialog(self, picture=None):
        """A dialog left open: No to a question, RECONNECT after a lost connection, OK otherwise."""
        kind = self.dialog_kind(picture)
        if kind == "login":
            raise AutopilotGivesUp(LOGIN_HELP)
        if self.shows("dialog.no_button", picture):
            self.click("dialog.no")
        else:
            self.click("dialog.ok", after=5 if kind == "disconnected" else AFTER_CLICK)

    def answer_dialog(self, yes: bool):
        # Never Yes to closing the game or to spending gems, whoever asked for the dialog
        if yes and self.dialog_kind() in ("exit", "out", "bribe"):
            yes = False
        self.click("dialog.yes" if yes else "dialog.no")

    def dialog_kind(self, picture=None) -> str | None:
        """What the dialog asks or says: "quit_battle" (leave the boss lobby?), "exit" (close the game?), "login" (the game
        couldn't sign in), "disconnected", "bribe" (a familiar for gems?), "persuade" (a familiar for gold?), "decline" (a
        familiar?), "out" (not enough of a resource: buy more?), "not_full" (team not full), "other", or None when no
        dialog shows."""
        picture = picture if picture is not None else self.picture()
        if not self.shows("dialog", picture):
            return None
        text = " ".join(self.dialog_text(picture).split())
        # "out" comes before "not_full", the only kind answered Yes: a purchase is never taken for it
        for kind, words in (("quit_battle", QUIT_BATTLE_WORDS), ("exit", EXIT_WORDS), ("login", LOGIN_WORDS),
                            ("disconnected", DISCONNECT_WORDS), ("bribe", BRIBE_WORDS), ("persuade", PERSUADE_WORDS),
                            ("decline", DECLINE_WORDS), ("out", OUT_WORDS), ("not_full", NOT_FULL_WORDS)):
            if any(lists.mentions(text, each) for each in words):
                return kind
        return "other"

    def check_connection(self, picture=None):
        """A lost connection is only believed after several checks in a row (a dialog can be read wrong once)."""
        picture = picture if picture is not None else self.picture()
        kind = self.dialog_kind(picture)
        if kind == "login":
            raise AutopilotGivesUp(LOGIN_HELP)
        lost = kind == "disconnected"
        self._looked_disconnected = self._looked_disconnected + 1 if lost else 0
        if self._looked_disconnected >= DISCONNECT_CHECKS:
            self._looked_disconnected = 0
            raise GameNeedsRestart("the connection to the game's server was lost")
        if kind == "disconnected" and self._looked_disconnected == DISCONNECT_CHECKS - 1:
            # RECONNECT is tried once before the game is restarted
            self.log.write("The game lost its connection: pressing RECONNECT")
            self.click("dialog.ok", after=5)

    # =======================
    # FIGHTS
    # =======================

    def battle_auto_looks_off(self) -> bool:
        picture = self.picture()
        return self.shows("battle.auto_off", picture) and not self.shows("battle.auto_on", picture)

    def turn_battle_auto_on(self):
        self.click("battle.auto", after=0.5)
        # Pressed once: wait for it to show ON rather than pressing again (a second press would turn it off)
        self.wait_for("battle.auto_on", timeout=3)

    def story_dialog_shown(self, picture=None) -> bool:
        return self.shows("story", picture)

    def next_story_line(self):
        self.click("story.next", after=0.4)

    def items_window_shown(self, picture=None) -> bool:
        """The ITEMS window of a chest or a level-up, with its COLLECT button."""
        picture = picture if picture is not None else self.picture()
        return self.layout.locate(picture, "reward") is not None

    def collect_items(self):
        self.click_mark("reward", after=1.5)

    def result_screen_shown(self, picture=None) -> bool:
        """The run is over: its result screen has a TOWN button. After each fight of a dungeon, a raid or Trials the
        game shows the same VICTORY! title with CONTINUE instead, and goes on by itself while its AUTO is on."""
        picture = picture if picture is not None else self.picture()
        return self.layout.locate(picture, "result.town_button") is not None

    def result_is_victory(self) -> bool | None:
        """True, False, or None when the title can't be told after a few tries (its ribbon may still be unrolling)."""
        for attempt in range(RESULT_TITLE_TRIES):
            if attempt:
                self._pause(0.5)
            won = self.result_title(self.picture())
            if won is not None:
                return won
        return None

    def result_title(self, picture) -> bool | None:
        """What one picture of the result screen says: True (won), False (lost), or None."""
        if self.shows("result.victory", picture):
            return True
        return False if self.shows("result.defeat", picture) else None

    def leave_result_to_town(self):
        # TOWN is in the middle when it's the only button (a defeat, PvP), on the right next to RERUN
        if self.result_screen_shown():
            self.click_mark("result.town_button", after=2)
        self.get_to_town()

    def leave_result_or_lobby_to_town(self):
        if self.shows("boss.lobby"):
            self.leave_lobby_to_town()
        else:
            self.leave_result_to_town()

    def accept_team(self) -> str:
        """Accepts the team window. "started" once the run began, "out" when the game says a resource is missing,
        "failed" otherwise. A team that isn't full is filled with the game's AUTO team button, once."""
        if self.wait_for("team", timeout=SCREEN_TIMEOUT) is None:
            return "out" if self.dialog_kind() == "out" else "failed"
        filled = False
        for _ in range(3):
            self.click("team.accept", after=1.5)
            kind = self.dialog_kind()
            if kind == "out":
                self.answer_dialog(False)
                self.click_mark("close")
                return "out"
            if kind == "not_full" and not filled:
                self.answer_dialog(False)
                self.click("team.auto", after=1)
                filled = True
                continue
            if kind is not None:
                self.answer_dialog(kind == "not_full")
            if not self.shows("team"):
                return "started"
        return "failed"

    # =======================
    # PERSUASION
    # =======================

    def familiar_asks_to_join(self) -> bool:
        return self.familiar_question() is not None

    def familiar_question(self):
        """The picture of a familiar asking to join, or None. Its name has to be read from that very picture: the game's
        own auto-persuade setting may answer the question in less than a second."""
        picture = self.picture()
        return picture if self.shows("familiar", picture) else None

    def familiar_name(self, picture) -> str | None:
        """The familiar's name: the colored words that start the question's first line (the rest is white)."""
        line = np.asarray(picture.convert("RGB").crop(self.layout.box("familiar.name")), dtype=np.int16)
        colored = (line.max(axis=2) > 150) & (line.max(axis=2) - line.min(axis=2) > 60)
        text = lists.read_row(Image.fromarray(np.where(colored, 255, 0).astype(np.uint8)))
        cleaned = " ".join(word.capitalize() for word in text.replace("|", "I").split() if word.isalpha() or "'" in word)
        return cleaned or None

    def familiar_waits_for_an_answer(self) -> bool:
        """The question shows, and the game's AUTO isn't answering it (its own "Persuade ... for ... gold?" on top)."""
        picture = self.picture()
        # Looked for anywhere: it may still be dropping into place
        return self.shows("familiar", picture) and self.layout.locate(picture, "dialog.confirm") is None

    # Both only click while the question shows: a click on the dungeon behind it moves the hero and turns AUTO off

    def persuade_familiar(self):
        if not self.familiar_waits_for_an_answer():
            return
        self.click("familiar.persuade", after=1)
        # "Persuade Gobby for 2,000 gold?"
        picture = self.picture()
        if self.shows("dialog", picture):
            self.answer_dialog(self.dialog_kind(picture) == "persuade")

    def persuasion_succeeded(self) -> bool:
        """The window that tells a familiar joined took the place of the question: it only has a button to close it."""
        picture = self.picture()
        return not self.shows("familiar", picture) and not self.result_screen_shown(picture) \
            and buttons.single_button(picture) is not None

    def close_persuasion_result(self):
        where = buttons.single_button(self.picture())
        if where is not None:
            self.click(where, after=1)

    def decline_familiar(self):
        if not self.familiar_waits_for_an_answer():
            return
        self.click("familiar.decline", after=1)
        picture = self.picture()
        if self.shows("dialog", picture):
            # Yes to declining, never to a purchase the game's own AUTO asked for at the same moment
            self.answer_dialog(self.dialog_kind(picture) in ("decline", "other"))

    # =======================
    # QUEST
    # =======================

    def open_quest_map(self) -> bool:
        if self.quest_map_open():
            return True
        self.click("town.quest", after=1.5)
        return self.wait_for("quest.map_open") is not None

    def quest_map_open(self) -> bool:
        # Its bottom button: the "has obtained" banners that often run across the top can't hide it
        return self.shows("quest.map_open")

    def shown_zone(self, picture=None) -> int | None:
        """The zone the quest map shows, from its title."""
        from bitbot.game.content import ZONES
        text = self.read_box("quest.zone_title", picture)
        if not text:
            return None
        scores = [lists.same_name(text, name) for name, _ in ZONES]
        best = max(range(len(ZONES)), key=lambda index: scores[index])
        return best + 1 if scores[best] >= 0.7 else None

    def advanced_map_shown(self, picture=None) -> bool:
        """The quest map shows its Advanced Dungeons side (the Zones button is dark instead of blue)."""
        picture = picture if picture is not None else self.picture()
        return not self.layout.shows(picture, "quest.map") and self.layout.shows(picture, "quest.map_advanced")

    def show_normal_dungeons(self) -> bool:
        """Switches the quest map from its Advanced Dungeons side back to the normal dungeons. False if it stays."""
        for _ in range(2):
            if not self.advanced_map_shown():
                return True
            self.click("quest.advanced_toggle", after=2)
        return not self.advanced_map_shown()

    def show_zone(self, zone: int) -> bool:
        """Pages the open quest map to the zone with its arrows, reading the title after each step. False when the map
        can't get there (the zone isn't unlocked, or the title can't be read)."""
        for _ in range(ZONE_STEPS):
            shown = self._read_zone()
            if shown is None:
                return False
            if shown == zone:
                return True
            self.click("quest.next_zone" if zone > shown else "quest.previous_zone", after=1.2)
            if self._read_zone() == shown:
                # The arrow didn't move: no further zone that way
                return False
        return False

    def _read_zone(self) -> int | None:
        """The zone shown, waiting out a "has obtained" banner over the title (they last a few seconds)."""
        end = time.time() + BANNER_SECONDS
        while True:
            shown = self.shown_zone()
            if shown is not None or time.time() >= end:
                return shown
            self._pause(0.5)

    def dungeon_spot(self, zone: int, dungeon: int, picture=None) -> tuple[float, float] | None:
        """Where to click a dungeon of the zone the map shows: its icon, found by the row of stars under it (every
        unlocked dungeon has one). None when the dungeon isn't on the map: not unlocked yet."""
        name = f"quest.stars.{zone}.{dungeon}"
        if name not in self.layout.points:
            return None
        picture = picture if picture is not None else self.picture()
        expected = self.layout.point(name)
        reach = self.layout.value("quest.star_search", 55)
        rows = [row for row in star_rows(picture) if abs(row[0] - expected[0]) <= reach and abs(row[1] - expected[1]) <= reach]
        if not rows:
            return None
        x, y = min(rows, key=lambda row: (row[0] - expected[0]) ** 2 + (row[1] - expected[1]) ** 2)
        return x, y - self.layout.value("quest.icon_above_stars", 36)

    def open_dungeon(self, zone: int, dungeon: int) -> bool:
        """Clicks the dungeon on the map showing its zone; True once its window (difficulties, or the zone's last
        dungeon's single Run) opened."""
        spot = self.dungeon_spot(zone, dungeon)
        if spot is None:
            return False
        self.click(spot, after=1.2)
        return self.wait_for(("difficulty", "last_dungeon"), timeout=6) is not None

    def run_last_dungeon(self):
        self.click("last_dungeon.run", after=1.2)

    def pick_dungeon_difficulty(self, level: str) -> bool:
        if self.wait_for("difficulty", timeout=6) is None:
            return False
        self.click(f"difficulty.{level.lower()}", after=1.2)
        return True

    def rerun_dungeon(self) -> str:
        """"started", "out" (no energy left), or "failed" when the dungeon has to be opened from the town again."""
        if not self.result_screen_shown():
            # It can close before the bot leaves it. On the quest map, "Advanced Dungeons" is where Rerun was
            self.log.write("The result screen closed before Rerun was clicked")
            return "failed"
        self.click("result.rerun", after=2)
        kind = self.dialog_kind()
        if kind == "out":
            self.answer_dialog(False)
            return "out"
        if self.shows("team"):
            return self.accept_team()
        return "started" if not self.result_screen_shown() else "failed"

    # =======================
    # RAID AND WORLD BOSS CAROUSELS
    # =======================

    def open_raid_window(self) -> bool:
        self.click("town.raid", after=1.5)
        return self.wait_for("carousel") is not None

    def carousel_page(self) -> tuple[int, int] | None:
        lit, dim = self.layout.value("carousel.dot_lit"), self.layout.value("carousel.dot_dim")
        return lists.page_dots(self.picture(), self.layout.box("carousel.dots"), tuple(lit), tuple(dim))

    def go_to_carousel_page(self, page: int) -> bool:
        """Pages the open carousel (raids, world bosses) to the page; False when it has fewer pages."""
        for _ in range(40):
            where = self.carousel_page()
            if where is None:
                self._pause(0.5)
                where = self.carousel_page()
                if where is None:
                    return False
            current, count = where
            if page > count:
                return False
            if current == page:
                return True
            self.click("carousel.next" if page > current else "carousel.previous", after=0.6)
        return False

    def summon_from_carousel(self) -> bool:
        self.click("carousel.summon", after=1.5)
        for _ in range(10):
            if self.shows("difficulty"):
                return True
            if self.story_dialog_shown():
                self.next_story_line()
            else:
                self._pause(0.5)
        return False

    def pick_raid_difficulty(self, level: str) -> bool:
        return self.pick_dungeon_difficulty(level)

    def open_boss_list(self) -> bool:
        self.click("town.boss", after=1.5)
        if self.wait_for("boss.list") is None:
            return False
        self.click("boss.list.summon", after=1.5)
        return self.wait_for("carousel") is not None

    def open_boss_setup(self) -> bool:
        self.click("carousel.summon", after=1.5)
        return self.wait_for("boss.setup") is not None

    def pick_boss_tier(self, tier: int) -> tuple[bool, list[int]]:
        """Opens the tier list and picks the tier. (picked, tiers the list showed)."""
        self.click("boss.setup.tier", after=1.2)
        if self.wait_for("list", timeout=5) is None:
            return False, []
        seen: list[int] = []

        def is_tier(row):
            found = row.last_number
            if found is not None and found not in seen:
                seen.append(found)
            return found == tier
        return self.pick_in_list(is_tier), seen

    def pick_boss_difficulty(self, level: str) -> bool:
        """Picks the difficulty in the setup's difficulty list (Normal, Hard, Heroic, top to bottom)."""
        self.click("boss.setup.difficulty", after=1.2)
        if self.wait_for("list", timeout=5) is None:
            return False
        rows = self.list_rows()
        named = [row for row in rows if lists.same_name(row.text, level) >= 0.6]
        # Unreadable: the rows' order is fixed
        index = ("NORMAL", "HARD", "HEROIC").index(level)
        row = named[0] if named else rows[index] if index < len(rows) else None
        if row is not None:
            self.click(row.where, after=1)
        self.close_list()
        return row is not None

    def summon_boss(self) -> str:
        self.click("boss.setup.summon", after=2)
        kind = self.dialog_kind()
        if kind == "out":
            self.answer_dialog(False)
            return "out"
        return "lobby" if self.wait_for("boss.lobby", timeout=SCREEN_TIMEOUT) else "failed"

    def lobby_open_seats(self) -> int:
        picture = self.picture()
        return sum(1 for index in range(1, 5) if self.layout.shows(picture, f"boss.lobby.open{index}"))

    def press_boss_start(self) -> str:
        self.click("boss.lobby.start", after=1.5)
        kind = self.dialog_kind()
        if kind == "not_full":
            self.answer_dialog(True)
            self._pause(1.5)
            kind = self.dialog_kind()
        if kind == "out":
            self.answer_dialog(False)
            return "out"
        if kind is not None:
            self.answer_dialog(False)
            return "retry"
        return "started" if self.wait_gone("boss.lobby", timeout=8) else "retry"

    def leave_lobby(self):
        self.click("boss.lobby.leave", after=1.2)
        if self.dialog_kind() == "quit_battle":
            self.click("dialog.yes", after=1.5)

    def leave_lobby_to_town(self):
        if self.shows("boss.lobby"):
            self.leave_lobby()
        self.get_to_town()

    def regroup(self, timeout: float) -> str:
        if not self.click_mark("result.regroup", after=1.5):
            return "failed"
        kind = self.dialog_kind()
        if kind == "out":
            self.answer_dialog(False)
            return "out"
        return "lobby" if self.wait_for("boss.lobby", timeout=timeout) else "failed"

    # =======================
    # EVENT WINDOWS (PvP, Invasion, Trials, Gauntlet)
    # =======================

    def open_event_window(self, auto: str) -> bool:
        button = {"pvp": "town.pvp", "invasion": "town.invasion", "trials": "town.trials", "gauntlet": "town.trials"}[auto]
        self.click(button, after=1.5)
        for _ in range(6):
            if self.shows("event"):
                return True
            # Some events open with a story or a news dialog first
            if self.story_dialog_shown():
                self.next_story_line()
            elif self.shows("dialog"):
                self.answer_dialog(False)
            self._pause(0.6)
        return self.shows("event")

    def event_title(self) -> str | None:
        text = self.read_box("event.title")
        for name in ("TRIALS", "GAUNTLET", "INVASION", "EXPEDITION", "PVP"):
            if lists.same_name(text, name) >= 0.75 or name in text:
                return name
        return None

    def pick_event_cost(self, cost: int):
        self.click("event.cost", after=1)
        if self.wait_for("list", timeout=4) is None:
            return
        self.pick_in_list(lambda row: row.last_number == cost)

    def press_event_play(self, expect: str) -> str:
        """Play. expect: "team" (the team window opens) or "opponents" (PvP's list). "next" once there, "out"."""
        self.click("event.play", after=1.5)
        kind = self.dialog_kind()
        if kind == "out":
            self.answer_dialog(False)
            return "out"
        mark = "team" if expect == "team" else "pvp.opponents"
        return "next" if self.wait_for(mark, timeout=6) else "failed"

    def pick_pvp_opponent(self, opponent: int):
        self.click(f"pvp.opponent{opponent}", after=1.5)

    def pick_invasion_wave(self, wave: int | None) -> tuple[bool, int | None]:
        """wave None: the highest one offered. (picked, highest wave seen)."""
        self.click("event.difficulty", after=1.2)
        if self.wait_for("list", timeout=5) is None:
            return False, None
        waves = [value for value in self.read_whole_list(lambda row: row.last_number) if value is not None]
        if not waves:
            self.close_list()
            return False, None
        target = max(waves) if wave is None else wave
        return self.pick_in_list(lambda row: row.last_number == target), max(waves)

    def pick_trials_difficulty(self, tier: int, highest: bool) -> tuple[int | None, list[int]]:
        """Opens the difficulty list: first the ranges with their tier ("110 - 139" over "TIER 6"; a tier can have more
        than one range), then the numbers of the range picked. Picks the hardest or the easiest number of the tier: its
        highest or lowest range first. (number picked or None, tiers the list showed)."""
        self.click("event.difficulty", after=1.2)
        if self.wait_for("list", timeout=5) is None:
            return None, []
        seen: list[int] = []
        ranges = []
        for lines in self.read_whole_list(lambda row: row.lines):
            # Only a row read in full: its range, then its tier
            if len(lines) < 2 or len(lines[0]) < 2:
                continue
            numbers, found = lines[0], lines[-1][-1]
            if found not in seen:
                seen.append(found)
            if found == tier:
                ranges.append((numbers[0], numbers[1]))
        if not ranges:
            self.close_list()
            return None, seen
        wanted = max(ranges) if highest else min(ranges)
        if not self.find_in_list(lambda row: row.lines and tuple(row.lines[0][:2]) == wanted):
            self.close_list()
            return None, seen
        if self.wait_for("list", timeout=4) is None:
            return None, seen
        # The list goes from the range's highest number down to its lowest
        target = max(wanted) if highest else min(wanted)
        is_target = lambda row: row.last_number == target
        picked = self.pick_in_list(is_target) if highest else self.pick_at_list_end(is_target)
        return (target if picked else None), seen

    # =======================
    # LISTS
    # =======================

    def list_rows(self, picture=None) -> list["ListRow"]:
        """The rows the open list shows, top to bottom (empty ones left out)."""
        picture = picture if picture is not None else self.picture()
        left, top, right, bottom = self.layout.box("list.rows")
        height = self.layout.value("list.row_height")
        # The rows' frames are as bright as their text: read inside them
        inset = round(height * ROW_INSET)
        rows = []
        # A list scrolled to its end stops between two rows: the rows then start lower
        view_bottom = bottom + height * LIST_LAST_ROW_SHARE
        y = top + lists.rows_offset(picture.crop((left, top, right, round(view_bottom))), height)
        while y + height <= view_bottom + 1:
            row = ListRow(picture.crop((left, y + inset, right, y + height - inset)), ((left + right) / 2, y + height / 2))
            if not row.empty:
                rows.append(row)
            y += height
        return rows

    def find_in_list(self, wanted) -> bool:
        """Scrolls the open list from its top until a row matches wanted(row), and clicks it."""
        self.scroll_list_to_top()
        previous = None
        for _ in range(LIST_SCROLL_LIMIT):
            rows = self.list_rows()
            for row in rows:
                if wanted(row):
                    self.click(row.where, after=1)
                    return True
            keys = [row.key for row in rows]
            if keys == previous:
                return False
            previous = keys
            self.wheel("list.center", -1)
        return False

    def pick_in_list(self, wanted) -> bool:
        """Picks the row and leaves the list closed. The game ignores a click on the value already set and keeps its
        list open, over the buttons pressed next."""
        picked = self.find_in_list(wanted)
        self.close_list()
        return picked

    def pick_at_list_end(self, wanted) -> bool:
        """pick_in_list for a row known to be among the last ones: goes straight to the end of the list."""
        self.scroll_list(-3)
        row = next((row for row in reversed(self.list_rows()) if wanted(row)), None)
        if row is None:
            return self.pick_in_list(wanted)
        self.click(row.where, after=1)
        self.close_list()
        return True

    def read_whole_list(self, value_of) -> list:
        """value_of(row) for every row of the open list, top to bottom."""
        self.scroll_list_to_top()
        seen, values, previous = set(), [], None
        for _ in range(LIST_SCROLL_LIMIT):
            rows = self.list_rows()
            keys = [row.key for row in rows]
            if keys == previous:
                break
            for row in rows:
                if row.key not in seen:
                    seen.add(row.key)
                    values.append(value_of(row))
            previous = keys
            self.wheel("list.center", -1)
        return values

    def scroll_list_to_top(self):
        self.scroll_list(3)

    def scroll_list(self, notches: int):
        """Turns the wheel over the list until it doesn't move anymore."""
        previous = None
        for _ in range(LIST_SCROLL_LIMIT):
            keys = [row.key for row in self.list_rows()]
            if keys == previous:
                return
            previous = keys
            self.wheel("list.center", notches)

    def close_list(self):
        if self.shows("list"):
            self.click("list.close")

    # =======================
    # RESULT SCREEN LOOT
    # =======================

    def scroll_loot_list(self, first) -> tuple[list, bool]:
        """Scrolls the loot list of the result screen to its end, a picture at each step: (pictures after the first, True
        when the end was reached)."""
        pictures, previous = [], first
        for _ in range(LOOT_SCROLL_LIMIT):
            if not self.result_screen_shown():
                return pictures, False
            # One click of the scroll bar's down arrow moves the list exactly one row; at its end, nothing
            self.click("result.loot_down", after=0.2)
            picture = self._still_loot(previous)
            if results.loot_change(previous, picture, self.layout) < results.LOOT_STILL:
                return pictures, True
            pictures.append(picture)
            previous = picture
        return pictures, False

    def _still_loot(self, previous):
        """A picture once the scrolled list stopped moving."""
        picture = self.picture()
        for _ in range(10):
            self._pause(0.12)
            again = self.picture()
            if results.loot_change(picture, again, self.layout) < results.LOOT_STILL:
                return again
            picture = again
        return picture

    # =======================
    # FISHING
    # =======================

    def open_fishing(self) -> bool:
        self.click("town.fishing", after=2)
        if self.wait_for(("fishing", "fishing.menu"), timeout=SCREEN_TIMEOUT) == "fishing.menu":
            self.click("fishing.menu.play", after=3)
        return self.wait_for("fishing", timeout=SCREEN_TIMEOUT) is not None

    def current_worm(self, picture=None) -> str | None:
        """The bait set for the next cast ("common", "rare", "epic", "legendary"), told by its slot's border color."""
        picture = picture if picture is not None else self.picture()
        return self._worm_of(picture.convert("RGB").getpixel(tuple(map(round, self.layout.point("fishing.worm_border")))))

    def worm_count(self, picture=None) -> int | None:
        """How many of the set bait are left."""
        picture = picture if picture is not None else self.picture()
        return digits.read_int(picture.convert("RGB").crop(self.layout.box("fishing.worm_count")), "loot",
                               right_aligned=True, threshold=200)

    def _worm_of(self, color) -> str | None:
        for worm, border in self.layout.value("fishing.worm_colors").items():
            if all(abs(color[i] - border[i]) <= WORM_COLOR_TOLERANCE for i in range(3)):
                return worm
        return None

    def worm_slots(self, picture) -> list[tuple[str, int | None, tuple[float, float]]]:
        """(bait, how many left, where to click) of each bait in the open bait window. The window shows only the baits
        the player has, in no fixed place: each is told by its border color."""
        grid = self.layout.value("fishing.worm_slots")
        picture = picture.convert("RGB")
        found = []
        for row in range(grid["rows"]):
            for column in range(grid["columns"]):
                left, top = round(grid["left"] + column * grid["step"]), round(grid["top"] + row * grid["step"])
                # The border is a few pixels wide: look for it a little left and right of where it should be
                worm = None
                for shift in (0, -1, 1, -2, 2, -3, 3):
                    worm = self._worm_of(picture.getpixel((left + shift, top + grid["size"] // 2)))
                    if worm is not None:
                        break
                if worm is None:
                    continue
                count = digits.read_int(picture.crop((left + 3, top + 2, left + grid["size"] - 2, top + 22)), "loot",
                                        right_aligned=True, threshold=200)
                found.append((worm, count, (left + grid["size"] / 2, top + grid["size"] / 2)))
        return found

    def choose_worm(self, allowed: list[str]) -> str | None:
        """Opens the bait window and picks the first allowed bait (cheapest first) with some left. None when none is
        left: the window is closed again and nothing is picked."""
        self.click("fishing.worm_box", after=1.2)
        if self.wait_for("fishing.worms", timeout=5) is None:
            return None
        slots = self.worm_slots(self.picture())
        for worm in ("common", "rare", "epic", "legendary"):
            if worm not in allowed:
                continue
            for found, count, where in slots:
                if found == worm and count:
                    self.click(where, after=1.2)
                    if self.shows("fishing.worms"):
                        self.click_mark("close")
                    return worm
        self.click_mark("close")
        return None

    def press_fishing_start(self):
        self.click("fishing.start", after=0.05)

    def cast_power(self, picture=None) -> float:
        """How full the cast power bar is, 0-1. It fills from the left in a color that changes with the power (red,
        yellow, green, and others near the top); its empty part is always the same blue."""
        box = self.layout.box("fishing.power_bar")
        picture = picture if picture is not None else self.capture.region(box)
        if picture.size != (box[2] - box[0], box[3] - box[1]):
            picture = picture.crop(box)
        row = np.asarray(picture.convert("RGB"), dtype=np.int16).mean(axis=0)
        blue = np.array(self.layout.value("fishing.power_empty"))
        empty = np.abs(row - blue).max(axis=1) <= POWER_EMPTY_TOLERANCE
        filled = int(np.argmax(empty)) if empty.any() else len(empty)
        return filled / len(empty)

    def record_cast_power(self, seconds: float) -> list[tuple[float, float]]:
        frames, end = [], time.perf_counter() + seconds
        while time.perf_counter() < end:
            moment = time.perf_counter()
            frames.append((moment, self.cast_power()))
        return frames

    def wait_cast_power_rising(self, level: float) -> float | None:
        """The moment the bar passes `level` on its way up, None if it doesn't within 3 seconds."""
        end, previous = time.perf_counter() + 3, None
        while time.perf_counter() < end:
            power = self.cast_power()
            if previous is not None and previous < level <= power:
                return time.perf_counter()
            previous = power
        return None

    def press_cast(self):
        """Pressed at a planned moment: the cursor is already on the button (START is in the same place), so there's no
        rest, and the release (when the game takes a click) follows the press at once."""
        self._check_stop()
        screen_x, screen_y = self.capture.to_screen(*self.layout.point("fishing.cast"))
        if not inputs.click(self.window.hwnd, screen_x, screen_y, hold=0, rest=0):
            raise GameNeedsRestart("the game window closed")

    def fishing_phase(self, picture=None) -> str | None:
        """"idle" (START), "casting" (the power bar swings), "catching" (the fish is on), "result" (the window telling
        how it ended: a fish caught, or not), None while the line is out."""
        picture = picture if picture is not None else self.picture()
        for phase in ("result", "catching", "casting", "idle"):
            if self.layout.shows(picture, f"fishing.{phase}"):
                return phase
        return None

    def catch_rate(self, picture=None) -> int | None:
        """The catch rate shown while the fish is on (0-100%: the zone the fish swims in)."""
        picture = picture if picture is not None else self.capture.region(self.layout.box("fishing.rate"))
        lines = lists.row_numbers(picture, 150, "any")
        return lines[0][-1] if lines else None

    def catch_seconds_left(self, picture=None) -> int | None:
        picture = picture if picture is not None else self.capture.region(self.layout.box("fishing.timer"))
        lines = lists.row_numbers(picture, 200, "white")
        return lines[0][-1] if lines else None

    def press_catch(self):
        self.click("fishing.catch", after=0.3)

    def fish_caught(self, picture=None) -> bool:
        return self.shows("fishing.result.success", picture)

    def close_catch(self):
        """Closes the window that tells how the cast ended, back to START."""
        for _ in range(5):
            phase = self.fishing_phase()
            if phase == "idle":
                return
            if phase == "result":
                # A caught fish is collected with TRADE; a fish that got away (or trash) is closed with CLOSE
                picture = self.picture()
                caught = self.layout.shows(picture, "fishing.result.success")
                self.click("fishing.trade" if caught else "fishing.result_ok", after=2)
            elif not self.click_mark("close"):
                self._pause(1)

    def leave_fishing(self):
        """The fishing spot's own X (top right) leads back to the town."""
        if self.shows("fishing"):
            self.click("fishing.exit", after=2)
        else:
            self.click_mark("close")
        self.get_to_town()

    # =======================
    # PRIVATE METHODS
    # =======================

    def _check_stop(self):
        if self.should_stop():
            raise StopRequested()

    def _pause(self, seconds: float):
        end = time.time() + seconds
        while True:
            self._check_stop()
            left = end - time.time()
            if left <= 0:
                return
            time.sleep(min(0.1, left))


# =======================
# LIST ROWS
# =======================

class ListRow:
    """A row of one of the game's lists: its numbers (read with the learned digit glyphs, one list per line of text),
    its text (read by Tesseract, only when asked: it's slow) and where to click it."""

    def __init__(self, picture, where: tuple[float, float]):
        self.picture = picture
        self.where = where
        self.lines = lists.row_numbers(picture)
        self._text = None

    @property
    def text(self) -> str:
        if self._text is None:
            self._text = lists.read_row(self.picture)
        return self._text

    @property
    def last_number(self) -> int | None:
        """The last number of the row: a tier ("TIER 6"), a cost, a wave, a difficulty."""
        return self.lines[-1][-1] if self.lines else None

    @property
    def empty(self) -> bool:
        return not self.lines and lists.text_picture(self.picture) is None

    @property
    def key(self):
        """What tells rows apart when the list scrolls."""
        return tuple(tuple(line) for line in self.lines) or self.text


# =======================
# QUEST MAP STARS
# =======================

# Gold of a dungeon's stars; grey ones (not won yet) are found by their dark outline the same way
STAR_GOLD = ((225, 255), (160, 225), (0, 90))
STAR_MIN_AREA = 120


def star_rows(picture) -> list[tuple[float, float]]:
    """Centers of the rows of stars under the dungeons of the quest map shown (1 to 3 stars each)."""
    import cv2
    import numpy as np
    pixels = np.asarray(picture.convert("RGB"), dtype=np.int16)
    (r1, r2), (g1, g2), (b1, b2) = STAR_GOLD
    mask = ((pixels[..., 0] >= r1) & (pixels[..., 0] <= r2) & (pixels[..., 1] >= g1) & (pixels[..., 1] <= g2)
            & (pixels[..., 2] >= b1) & (pixels[..., 2] <= b2)).astype(np.uint8)
    height, width = mask.shape
    # Only inside the map's frame
    mask[:round(height * 0.19)] = 0
    mask[round(height * 0.89):] = 0
    mask[:, :round(width * 0.1)] = 0
    mask[:, round(width * 0.93):] = 0
    size = max(3, round(width / 60))
    mask = cv2.dilate(mask, np.ones((size, size), np.uint8))
    count, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    return [(float(centers[i][0]), float(centers[i][1])) for i in range(1, count) if stats[i][4] >= STAR_MIN_AREA]
