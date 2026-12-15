"""The settings cards: General, Advanced, Info and Recaps."""

import os
import re
import shutil
from datetime import datetime
from tkinter import filedialog

import customtkinter as ctk

from bitbot import APP_NAME, VERSION, paths
from bitbot.winsys.hotkey import LONE_KEYS, MODIFIER_KEYS, VK_BACK, VK_ESCAPE, GlobalHotkey
from bitbot.ui import theme
from bitbot.ui.widgets import ChoicePicker, Tooltip, checkbox, section_label

RETRY_CHOICES = [(1, "1 minute"), (3, "3 minutes"), (5, "5 minutes"), (10, "10 minutes"), (15, "15 minutes"),
                 (30, "30 minutes")]
DISCLAIMER = ("Automating an online game may break its terms of service and can lead to penalties for the account. "
              "Use this bot at your own risk.")


def is_game_path(path: str) -> bool:
    return bool(path) and os.path.basename(path).lower() == "bit heroes.exe" and os.path.isfile(path)


class Card(ctk.CTkFrame):
    TITLE = ""
    ART = ""

    def __init__(self, master):
        super().__init__(master, fg_color=theme.PANEL, corner_radius=14, border_width=2, border_color=theme.PANEL_BORDER)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(header, text="", image=theme.icon(self.ART, 40)).pack(side="left")
        ctk.CTkLabel(header, text=self.TITLE, font=theme.font(20, title=True), text_color=theme.GOLD).pack(side="left", padx=10)
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent", height=230, scrollbar_button_color=theme.SCROLL_HANDLE,
                                           scrollbar_button_hover_color=theme.SCROLL_HANDLE_HOVER,
                                           scrollbar_fg_color=theme.SCROLL_TRACK)
        self.body.pack(fill="both", expand=True, padx=8, pady=(4, 10))

    def set_running(self, running: bool):
        pass

    def validate(self) -> list[str]:
        return []


class GeneralCard(Card):
    TITLE, ART = "General", "settings_general"

    def __init__(self, master, settings, hotkey: GlobalHotkey, window, log):
        self.settings, self.hotkey, self.window, self.log = settings, hotkey, window, log
        super().__init__(master)
        section_label(self.body, "Game").pack(fill="x", padx=6, pady=(8, 3))
        row = ctk.CTkFrame(self.body, fg_color=theme.FIELD, corner_radius=10, border_width=2, border_color=theme.PANEL_BORDER)
        row.pack(fill="x", padx=6)
        self.path_button = ctk.CTkButton(row, text="", image=theme.icon("game_path", 30), width=44, height=40,
                                         fg_color="transparent", hover_color=theme.PANEL_LIGHT, command=self._choose_path)
        self.path_button.pack(side="left", padx=4, pady=4)
        self.path_label = ctk.CTkLabel(row, text="", font=theme.font(12), text_color=theme.TEXT, anchor="w",
                                       wraplength=330, justify="left")
        self.path_label.pack(side="left", fill="x", expand=True, padx=6)
        Tooltip(self.path_button, "Choose Bit Heroes.exe (in Steam's folder): the bot starts the game itself when needed.")
        self.on_top = checkbox(self.body, "Keep the bot's window on top", command=self._on_top_changed)
        self.on_top.pack(anchor="w", padx=8, pady=(14, 4))
        Tooltip(self.on_top, "Keeps the bot's window above other windows, so nothing covers the game while it plays.")
        section_label(self.body, "Start / stop hotkey").pack(fill="x", padx=6, pady=(12, 3))
        row = ctk.CTkFrame(self.body, fg_color="transparent")
        row.pack(fill="x", padx=6)
        self.hotkey_button = ctk.CTkButton(row, text="", width=150, height=34, corner_radius=8, fg_color=theme.FIELD,
                                           hover_color=theme.PANEL_LIGHT, border_width=2, border_color=theme.GOLD_DARK,
                                           font=theme.font(14), text_color=theme.TEXT, command=self._record_hotkey)
        self.hotkey_button.pack(side="left")
        ctk.CTkLabel(row, text="Click, then press the key", font=theme.font(12), text_color=theme.MUTED).pack(side="left", padx=10)
        Tooltip(self.hotkey_button, "Starts and stops the autopilot even while the game has the focus. F-keys, Pause, "
                                    "Insert, Delete, Home, End, Page Up/Down and the numpad work alone; other keys need "
                                    "Ctrl, Alt or Shift. Esc cancels, Backspace removes the hotkey.")
        self._refresh()
        if self.settings.get("general", "always_on_top"):
            self.on_top.select()
        self.window.attributes("-topmost", bool(self.settings.get("general", "always_on_top")))
        self._register_saved()

    def validate(self):
        valid = is_game_path(self.settings.get("general", "game_path"))
        self.path_button.configure(border_width=0 if valid else 2, border_color=theme.RED)
        return [] if valid else ["General: choose the game (Bit Heroes.exe)"]

    def set_running(self, running: bool):
        state = "disabled" if running else "normal"
        self.path_button.configure(state=state)
        self.hotkey_button.configure(state=state)

    def _refresh(self):
        path = self.settings.get("general", "game_path")
        self.path_label.configure(text=path or "No game chosen yet")
        self.hotkey_button.configure(text=self.settings.get("general", "hotkey")["label"])

    def _choose_path(self):
        start = os.path.dirname(self.settings.get("general", "game_path") or "") or None
        path = filedialog.askopenfilename(title="Choose Bit Heroes.exe", initialdir=start,
                                          filetypes=[("Bit Heroes", "Bit Heroes.exe"), ("Programs", "*.exe")])
        if path:
            self.settings.set("general", "game_path", os.path.normpath(path))
            self._refresh()
            self.validate()

    def _on_top_changed(self):
        value = bool(self.on_top.get())
        self.settings.set("general", "always_on_top", value)
        self.window.attributes("-topmost", value)

    def _register_saved(self):
        saved = self.settings.get("general", "hotkey")
        if not self.hotkey.register(saved["modifiers"], saved["key"]):
            self.log.write(f"The hotkey {saved['label']} is already used by another program: choose another one in General")
        self._refresh()

    def _record_hotkey(self):
        # The current hotkey is released while recording, so pressing it doesn't start the autopilot
        self.hotkey.register(0, 0)
        self.hotkey_button.configure(text="Press a key...")
        self.window.bind("<KeyPress>", self._key_pressed)
        self.window.focus_force()

    def _key_pressed(self, event):
        key = event.keycode
        if key in MODIFIER_KEYS:
            return "break"
        self.window.unbind("<KeyPress>")
        modifiers = GlobalHotkey.held_modifiers()
        label = GlobalHotkey.label(modifiers, event.keysym)
        if key == VK_ESCAPE:
            pass
        elif key == VK_BACK:
            self.settings.set("general", "hotkey", {"key": 0, "modifiers": 0, "label": "None"})
            self.log.write("Start / stop hotkey removed")
        elif modifiers == 0 and key not in LONE_KEYS:
            self.log.write("That key needs Ctrl, Alt or Shift, or use a key like F8")
        elif self.hotkey.register(modifiers, key):
            self.settings.set("general", "hotkey", {"key": key, "modifiers": modifiers, "label": label})
            self.log.write(f"Start / stop hotkey: {label}")
        else:
            self.log.write(f"{label} is already used by Windows or another program: choose another hotkey")
        self._register_saved()
        return "break"


class AdvancedCard(Card):
    TITLE, ART = "Advanced", "settings_advanced"

    def __init__(self, master, settings):
        self.settings = settings
        super().__init__(master)
        self.debug = checkbox(self.body, "Detailed log", command=lambda: settings.set("advanced", "debug_log", bool(self.debug.get())))
        self.debug.pack(anchor="w", padx=8, pady=(10, 4))
        Tooltip(self.debug, "Adds every detail of what the bot sees and does to the activity log, for troubleshooting.")
        self.save = checkbox(self.body, "Save the activity log to a file",
                             command=lambda: settings.set("advanced", "save_log", bool(self.save.get())))
        self.save.pack(anchor="w", padx=8, pady=4)
        Tooltip(self.save, "Saves the activity log in %APPDATA%\\BitHeroes-Bot\\logs (private, never next to the bot).")
        section_label(self.body, "Retry Autos that ran out every").pack(fill="x", padx=6, pady=(12, 3))
        self.retry = ChoicePicker(self.body, width=170, command=lambda value: settings.set("advanced", "retry_minutes", value))
        self.retry.set_options(RETRY_CHOICES)
        minutes = settings.get("advanced", "retry_minutes")
        self.retry.set(minutes if minutes in dict(RETRY_CHOICES) else 5)
        self.retry.pack(anchor="w", padx=6)
        Tooltip(self.retry, "When an Auto runs out of energy, tickets, shards or tokens, the others keep going and it is "
                            "tried again after this delay. The autopilot keeps looping until it is stopped.")
        ctk.CTkButton(self.body, text="Open the data folder", width=200, height=32, corner_radius=8, fg_color=theme.PANEL_LIGHT,
                      hover_color=theme.PANEL_BORDER, font=theme.font(13), command=lambda: os.startfile(paths.data_dir())
                      ).pack(anchor="w", padx=6, pady=(18, 4))
        if settings.get("advanced", "debug_log"):
            self.debug.select()
        if settings.get("advanced", "save_log"):
            self.save.select()

    def set_running(self, running: bool):
        for widget in (self.debug, self.save):
            widget.configure(state="disabled" if running else "normal")
        self.retry.set_enabled(not running)


class InfoCard(Card):
    TITLE, ART = "Info", "info"

    def __init__(self, master):
        super().__init__(master)
        top = ctk.CTkFrame(self.body, fg_color="transparent")
        top.pack(fill="x", padx=6, pady=(6, 8))
        ctk.CTkLabel(top, text="", image=theme.icon("logo", 64)).pack(side="left")
        names = ctk.CTkFrame(top, fg_color="transparent")
        names.pack(side="left", padx=12)
        ctk.CTkLabel(names, text=APP_NAME.upper(), font=theme.font(18, title=True), text_color=theme.GOLD).pack(anchor="w")
        ctk.CTkLabel(names, text=f"Version {VERSION}", font=theme.font(13), text_color=theme.MUTED).pack(anchor="w")
        for title, text in (
                ("Disclaimer", DISCLAIMER),
                ("How to use", "Start Steam and sign in: the game logs in through it. Check the game's path in General, "
                               "set up and switch on the Autos you want, then press START (or the hotkey). Keep the "
                               "game visible: the bot reads it from the screen and uses the mouse. When it's stopped, "
                               "it doesn't touch the game."),
                ("Your data", "Settings, session recaps, logs and item pictures stay on this PC, in "
                              "%APPDATA%\\BitHeroes-Bot. The bot sends nothing anywhere.")):
            section_label(self.body, title).pack(fill="x", padx=6, pady=(8, 2))
            ctk.CTkLabel(self.body, text=text, font=theme.font(13), text_color=theme.TEXT, wraplength=390, justify="left",
                         anchor="w").pack(fill="x", padx=8)
        ctk.CTkButton(self.body, text="Third-party licenses", width=200, height=32, corner_radius=8,
                      fg_color=theme.PANEL_LIGHT, hover_color=theme.PANEL_BORDER, font=theme.font(13),
                      command=self._open_notices).pack(anchor="w", padx=6, pady=(14, 4))
        sources = ctk.CTkButton(self.body, text="Library source code", width=200, height=32, corner_radius=8,
                                fg_color=theme.PANEL_LIGHT, hover_color=theme.PANEL_BORDER, font=theme.font(13),
                                command=self._open_sources)
        sources.pack(anchor="w", padx=6, pady=4)
        Tooltip(sources, "The source code of two bundled libraries, whose licenses ask for it to come with the bot.")

    @staticmethod
    def _open_notices():
        for path in (os.path.join(paths.app_dir(), "THIRD_PARTY_LICENSES.txt"), paths.resource("THIRD_PARTY_LICENSES.txt")):
            if os.path.exists(path):
                os.startfile(path)
                return

    @staticmethod
    def _open_sources():
        # A copy: the exe's own files are in a temporary folder, removed when the bot closes
        folder = os.path.join(paths.data_dir(), "library_sources")
        shutil.copytree(paths.library_sources_dir(), folder, dirs_exist_ok=True)
        os.startfile(folder)


class RecapsCard(Card):
    TITLE, ART = "Recaps", "recaps"

    def __init__(self, master, open_recap):
        """open_recap(path): opens a recap file (the window if it is from this run, else the browser)."""
        self.open_recap = open_recap
        super().__init__(master)
        ctk.CTkLabel(self.body, text="A recap is saved each time the autopilot is turned off after a run. Newest first.",
                     font=theme.font(12), text_color=theme.MUTED, wraplength=390, justify="left").pack(anchor="w", padx=8, pady=(4, 6))
        ctk.CTkButton(self.body, text="Open recaps folder", width=200, height=32, corner_radius=8, fg_color=theme.GOLD_DARK,
                      hover_color=theme.GOLD, text_color=theme.BACKGROUND, font=theme.font(13, bold=True),
                      command=lambda: os.startfile(paths.recaps_dir())).pack(anchor="w", padx=6, pady=(0, 8))
        self.listing = ctk.CTkFrame(self.body, fg_color="transparent")
        self.listing.pack(fill="both", expand=True)
        self.refresh()

    def refresh(self):
        for child in self.listing.winfo_children():
            child.destroy()
        files = sorted((name for name in os.listdir(paths.recaps_dir()) if re.fullmatch(r"Recap_[\d_-]+\.html", name)),
                       reverse=True)
        if not files:
            ctk.CTkLabel(self.listing, text="No recap yet.", font=theme.font(13), text_color=theme.MUTED).pack(anchor="w", padx=8)
        for name in files[:200]:
            try:
                when = datetime.strptime(name[6:-5], "%Y-%m-%d_%H-%M-%S").strftime("%a %d %b %Y, %H:%M")
            except ValueError:
                when = name
            path = os.path.join(paths.recaps_dir(), name)
            ctk.CTkButton(self.listing, text=f"  {when}", anchor="w", height=30, corner_radius=8, fg_color=theme.PANEL_LIGHT,
                          hover_color=theme.PANEL_BORDER, font=theme.font(13), text_color=theme.TEXT,
                          command=lambda path=path: self.open_recap(path)).pack(fill="x", padx=6, pady=2)
