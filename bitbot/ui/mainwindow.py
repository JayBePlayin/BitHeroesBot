"""The bot's window: counters on top; the game docked on the left with the activity log and the power button under it;
the Auto and settings cards on the right.

The window's own thread owns every widget. The autopilot runs in another thread and talks to the window through
`call_soon`, which queues work for the window's thread."""

import queue
import tkinter

import customtkinter as ctk
from PIL import Image

from bitbot import APP_NAME, VERSION, paths
from bitbot.winsys.capture import BASE_SIZE
from bitbot.winsys.dpi import title_bar_height, work_area
from bitbot.ui import theme
from bitbot.ui.autocards import (BossCard, FishingCard, GauntletCard, InvasionCard, PvpCard, QuestCard, RaidCard,
                                 TrialsCard)
from bitbot.ui.settingscards import AdvancedCard, GeneralCard, InfoCard, RecapsCard
from bitbot.ui.widgets import CounterCard, LogView, Tooltip

SIDE_WIDTH = 560     # logical pixels
CARD_HEIGHT = 516    # logical pixels
# The game keeps the size it's read at: a bigger window doesn't make it grow
MAX_GAME_SCALE = 1.0
# On a small screen the panel around the game is drawn smaller, down to this share of Windows' normal (100%) size
SMALLEST_PANEL = 0.7
COUNTERS = [
    ("quest", "quest", "Dungeons completed since the bot was opened"),
    ("raid", "raid", "Raids played"),
    ("pvp", "pvp", "PvP fights"),
    ("boss", "world_boss", "World bosses fought"),
    ("invasion", "invasion", "Invasions played"),
    ("trials", "trials", "Trials played"),
    ("gauntlet", "gauntlet", "Gauntlets played"),
    ("familiars", "familiar", "Familiars that asked to join (persuaded or not)"),
    ("fish", "fish", "Fish caught"),
]


class MainWindow(ctk.CTk):

    def __init__(self, settings, log, tiers, familiars, hotkey, icons):
        super().__init__()
        self.settings, self.log, self.tiers, self.familiars, self.hotkey, self.icons = settings, log, tiers, familiars, hotkey, icons
        self.controller = None
        self._calls: queue.Queue = queue.Queue()
        self._running = False
        self._game_scale = 1.0
        self._refit_job = None
        self._recap_windows: dict[str, tuple] = {}
        self.title(APP_NAME)
        self.configure(fg_color=theme.BACKGROUND)
        try:
            self.iconbitmap(paths.resource("art", "app.ico"))
        except tkinter.TclError:
            pass
        self._build()
        self._shrink_to_screen()
        self._fit_window()
        self.bind("<Configure>", self._resized, add="+")
        self.after(100, self._run_calls)
        log.add_listener(self.log_view.add)

    # =======================
    # FOR THE AUTOPILOT (any thread)
    # =======================

    def call_soon(self, function, *args):
        self._calls.put((function, args))

    def game_host(self) -> int:
        return self.host.winfo_id()

    # =======================
    # LAYOUT
    # =======================

    def _build(self):
        self._background()
        self._header()
        self._body()
        self.update_idletasks()

    def _background(self):
        self._background_picture = Image.open(paths.resource("art", "background.jpg"))
        self._background_label = ctk.CTkLabel(self, text="")
        self._background_label.place(x=0, y=0, relwidth=1, relheight=1)
        self._background_size = None

    def _header(self):
        header = ctk.CTkFrame(self, fg_color=theme.PANEL, corner_radius=14, border_width=2, border_color=theme.GOLD_DARK)
        header.pack(fill="x", padx=14, pady=(12, 8))
        ctk.CTkLabel(header, text="", image=theme.icon("logo", 54)).pack(side="left", padx=(10, 6), pady=6)
        names = ctk.CTkFrame(header, fg_color="transparent")
        names.pack(side="left")
        ctk.CTkLabel(names, text=APP_NAME.upper(), font=theme.font(26, title=True), text_color=theme.GOLD).pack(anchor="w")
        ctk.CTkLabel(names, text=f"v{VERSION}  -  plays the Autos while you're away", font=theme.font(12),
                     text_color=theme.MUTED).pack(anchor="w")
        counters = ctk.CTkFrame(header, fg_color="transparent")
        counters.pack(side="right", padx=10)
        self.counters = {}
        for key, art_name, tip in COUNTERS:
            card = CounterCard(counters, art_name, tip)
            card.pack(side="left", padx=3)
            self.counters[key] = card

    def _body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        left = ctk.CTkFrame(body, fg_color="transparent")
        left.pack(side="left", fill="y")
        # The game, in a gold frame. A plain frame hosts it: the game's window is laid over it
        self.game_frame = ctk.CTkFrame(left, fg_color=theme.GOLD_DARK, corner_radius=6)
        self.game_frame.pack(anchor="nw")
        self.host = tkinter.Frame(self.game_frame, width=BASE_SIZE[0], height=BASE_SIZE[1], bg="#000000",
                                  highlightthickness=0)
        self.host.pack(padx=4, pady=4)
        tkinter.Label(self.host, text="The game appears here once the autopilot starts it", bg="#000000", fg=theme.MUTED,
                      font=(theme.BODY_FAMILY, 12)).place(relx=0.5, rely=0.5, anchor="center")
        self.side = ctk.CTkFrame(body, fg_color="transparent", width=SIDE_WIDTH)
        self.side.pack(side="left", fill="both", expand=True, padx=(12, 0))
        # A strip of icon tabs over the cards: the eight Autos, then the settings
        self.rail = ctk.CTkFrame(self.side, fg_color=theme.PANEL, corner_radius=14, border_width=2, border_color=theme.PANEL_BORDER)
        self.rail.pack(fill="x")
        self.stack = ctk.CTkFrame(self.side, fg_color="transparent", width=SIDE_WIDTH, height=CARD_HEIGHT)
        self.stack.pack(fill="both", expand=True, pady=(8, 0))
        self.stack.grid_propagate(False)
        self.stack.grid_rowconfigure(0, weight=1)
        self.stack.grid_columnconfigure(0, weight=1)
        on_change = lambda section: self._refresh_rail()
        self.cards = {
            "quest": QuestCard(self.stack, self.settings, self.familiars, on_change),
            "raid": RaidCard(self.stack, self.settings, self.familiars, on_change),
            "pvp": PvpCard(self.stack, self.settings, on_change),
            "boss": BossCard(self.stack, self.settings, self.tiers, on_change),
            "invasion": InvasionCard(self.stack, self.settings, on_change),
            "trials": TrialsCard(self.stack, self.settings, self.tiers, on_change),
            "gauntlet": GauntletCard(self.stack, self.settings, self.tiers, on_change),
            "fishing": FishingCard(self.stack, self.settings, on_change),
            "general": GeneralCard(self.stack, self.settings, self.hotkey, self, self.log),
            "advanced": AdvancedCard(self.stack, self.settings),
            "info": InfoCard(self.stack),
            "recaps": RecapsCard(self.stack, self.open_recap_file),
        }
        for card in self.cards.values():
            card.grid(row=0, column=0, sticky="nsew")
        self.rail_buttons = {}
        tips = {"quest": "Auto Quest", "raid": "Auto Raid", "pvp": "Auto PvP", "boss": "Auto World Boss",
                "invasion": "Auto Invasion", "trials": "Auto Trials", "gauntlet": "Auto Gauntlet", "fishing": "Auto Fishing",
                "general": "General settings", "advanced": "Advanced settings", "info": "Info", "recaps": "Recaps"}
        for key, card in self.cards.items():
            if key == "general":
                ctk.CTkFrame(self.rail, width=2, height=34, fg_color=theme.PANEL_BORDER).pack(side="left", padx=4)
            button = ctk.CTkButton(self.rail, text="", image=theme.icon(card.ART, 28), width=38, height=38, corner_radius=10,
                                   fg_color="transparent", hover_color=theme.PANEL_LIGHT, border_width=2,
                                   border_color=theme.PANEL, command=lambda key=key: self.show_card(key))
            button.pack(side="left", padx=2, pady=5)
            Tooltip(button, tips[key])
            self.rail_buttons[key] = button
        lower = ctk.CTkFrame(left, fg_color="transparent")
        lower.pack(fill="both", expand=True, pady=(8, 0))
        self.log_view = LogView(lower, height=104)
        self.log_view.pack(side="left", fill="both", expand=True)
        Tooltip(self.log_view, "What the bot is doing. Turn on \"Detailed log\" in Advanced for every detail.")
        power = ctk.CTkFrame(lower, fg_color=theme.PANEL, corner_radius=14, border_width=2, border_color=theme.PANEL_BORDER)
        power.pack(side="left", fill="y", padx=(8, 0))
        self.power = ctk.CTkButton(power, text="START", image=theme.icon("power_on", 56), compound="top", width=96,
                                   height=90, corner_radius=14, fg_color="transparent", hover_color=theme.PANEL_LIGHT,
                                   font=theme.font(16, title=True), text_color=theme.GREEN, command=self._power_pressed)
        self.power.pack(padx=6, pady=(6, 0))
        self.hotkey_hint = ctk.CTkLabel(power, text="", font=theme.font(11), text_color=theme.MUTED)
        self.hotkey_hint.pack(pady=(0, 6))
        Tooltip(self.power, "Starts or stops the autopilot. When it's stopped, the bot never clicks in the game.")
        self.show_card("quest")
        self._refresh_rail()

    def show_card(self, key: str):
        self.cards[key].tkraise()
        self._selected = key
        self._refresh_rail()

    def _refresh_rail(self):
        for key, button in self.rail_buttons.items():
            enabled = key in ("quest", "raid", "pvp", "boss", "invasion", "trials", "gauntlet", "fishing") \
                and self.settings.get(key, "enabled")
            if key == getattr(self, "_selected", None):
                color = theme.GOLD
            elif enabled:
                color = theme.GREEN
            else:
                color = theme.PANEL
            button.configure(border_color=color, fg_color=theme.PANEL_LIGHT if key == getattr(self, "_selected", None) else "transparent")
        self.hotkey_hint.configure(text=f"Hotkey: {self.settings.get('general', 'hotkey')['label']}")

    # =======================
    # STATE
    # =======================

    def set_controller(self, controller):
        self.controller = controller

    def validate(self) -> list[str]:
        """Everything that keeps the autopilot from starting, shown in red where it is."""
        problems = []
        for card in self.cards.values():
            problems += card.validate()
        return problems

    def set_running(self, running: bool):
        self._running = running
        for card in self.cards.values():
            card.set_running(running)
        if running:
            self.power.configure(text="STOP", image=theme.icon("power_off", 56), text_color=theme.RED)
        else:
            self.power.configure(text="START", image=theme.icon("power_on", 56), text_color=theme.GREEN)

    def set_counters(self, counts: dict):
        for key, value in counts.items():
            if key in self.counters:
                self.counters[key].set(value)

    def refresh_tiers(self, _auto=None):
        for key in ("boss", "trials", "gauntlet"):
            self.cards[key].refresh_tiers()

    def refresh_familiars(self):
        self.cards["quest"].refresh_familiars()
        self.cards["raid"].refresh_familiars()

    def show_recap(self, recap: dict, html_path: str | None, open_window: bool = True):
        from bitbot.ui.recapwindow import RecapWindow
        if html_path:
            self._recap_windows[html_path] = (recap, html_path)
        self.cards["recaps"].refresh()
        if open_window:
            RecapWindow(self, recap, self.icons, html_path)

    def open_recap_file(self, path: str):
        """A recap of this run of the bot opens in its window; older ones in the browser."""
        import os
        if path in self._recap_windows:
            from bitbot.ui.recapwindow import RecapWindow
            recap, html_path = self._recap_windows[path]
            RecapWindow(self, recap, self.icons, html_path)
        elif os.path.exists(path):
            os.startfile(path)

    # =======================
    # PRIVATE METHODS
    # =======================

    def _power_pressed(self):
        if self.controller is not None:
            self.controller.toggle()

    def _run_calls(self):
        try:
            while True:
                function, args = self._calls.get_nowait()
                try:
                    function(*args)
                except Exception as error:
                    self.log.detail(f"Window update failed: {error!r}")
        except queue.Empty:
            pass
        self.after(100, self._run_calls)

    @staticmethod
    def _room() -> tuple[int, int]:
        """The biggest window that fits on the screen, without its title bar."""
        left, top, right, bottom = work_area()
        return right - left, bottom - top - title_bar_height()

    def _shrink_to_screen(self):
        """Draws the panel smaller when the window doesn't fit: all of it has to be on the screen, where the bot reads
        the game. The game keeps its size, so when shrinking everything by what's missing isn't enough, a second try
        makes the rest give up the game's share too. The panel is drawn again: CTk garbles one resized in place."""
        tracker = ctk.ScalingTracker
        smallest = min(1.0, SMALLEST_PANEL / tracker.get_window_scaling(self))
        for fixed in ((0, 0), BASE_SIZE):
            needed = self.winfo_reqwidth(), self.winfo_reqheight()
            share = min((room - keep) / (need - keep) for room, need, keep in zip(self._room(), needed, fixed))
            if share >= 1 or tracker.widget_scaling <= smallest:
                return
            tracker.widget_scaling = max(smallest, tracker.widget_scaling * share)
            for child in self.winfo_children():
                child.destroy()
            self._build()

    def _fit_window(self):
        left, top, _, _ = work_area()
        room_width, room_height = self._room()
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        # Requested sizes are in screen pixels; CTk's geometry and minsize take sizes before display scaling
        width, height = min(self.winfo_reqwidth(), room_width), min(self.winfo_reqheight(), room_height)
        self.geometry(f"{round(width / scaling)}x{round(height / scaling)}"
                      f"+{left + (room_width - width) // 2}+{top + (room_height - height) // 2}")
        self.minsize(round(width / scaling), round(height / scaling))
        self._base_window = (width, height)

    def _resized(self, event):
        if event.widget is not self:
            return
        self._scale_background(event.width, event.height)
        # The game grows with the window, keeping its proportions
        base_width, base_height = self._base_window
        scale = min((event.width - base_width) / BASE_SIZE[0] + 1, (event.height - base_height) / BASE_SIZE[1] + 1)
        scale = max(1.0, min(MAX_GAME_SCALE, round(scale, 2)))
        if abs(scale - self._game_scale) >= 0.01:
            self._game_scale = scale
            self.host.configure(width=round(BASE_SIZE[0] * scale), height=round(BASE_SIZE[1] * scale))
        # The game is a window of its own laid over its frame: it follows every move and resize of this window
        if self.controller is not None:
            if self._refit_job is not None:
                self.after_cancel(self._refit_job)
            self._refit_job = self.after(30, self._refit_game)

    def _refit_game(self):
        self._refit_job = None
        if self.controller is not None:
            self.controller.keep_game_fitted()

    def _scale_background(self, width: int, height: int):
        if self._background_size == (width, height) or width < 10:
            return
        self._background_size = (width, height)
        picture = self._background_picture
        ratio = max(width / picture.width, height / picture.height)
        resized = picture.resize((max(1, round(picture.width * ratio)), max(1, round(picture.height * ratio))))
        scaling = ctk.ScalingTracker.get_widget_scaling(self)
        image = ctk.CTkImage(light_image=resized, dark_image=resized, size=(width / scaling, height / scaling))
        self._background_label.configure(image=image)
        self._background_image = image
