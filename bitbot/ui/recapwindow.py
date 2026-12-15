"""The recap window, shown when the autopilot is turned off after at least one run, and again from the Recaps tab."""

import os
from datetime import datetime

import customtkinter as ctk

from bitbot import paths
from bitbot.session.recap import UNKNOWN, results_text, total_text
from bitbot.session.recap_view import AUTO_ART, RESOURCE_ART, item_tiles, session_span, tile_details, tile_picture
from bitbot.ui import theme
from bitbot.ui.widgets import Tooltip
from bitbot.winsys.dpi import title_bar_height, work_area

# Drops shown side by side
ITEMS_PER_LINE = 10
WIDTH, HEIGHT = 820, 720     # logical pixels, less on a small screen


class RecapWindow(ctk.CTkToplevel):

    def __init__(self, master, recap: dict, icons, html_path: str | None = None):
        super().__init__(master)
        self.title("Session recap")
        left, top, right, bottom = work_area(master.winfo_rootx(), master.winfo_rooty())
        scaling = ctk.ScalingTracker.get_window_scaling(self)
        width = min(WIDTH * scaling, right - left)
        height = min(HEIGHT * scaling, bottom - top - title_bar_height())
        self.geometry(f"{round(width / scaling)}x{round(height / scaling)}"
                      f"+{round((left + right - width) / 2)}+{round((top + bottom - title_bar_height() - height) / 2)}")
        self.minsize(560, 420)
        self.configure(fg_color=theme.BACKGROUND)
        self.transient(master)
        self.after(250, lambda: self.iconbitmap(paths.resource("art", "app.ico")))
        self.recap, self.icons, self.html_path = recap, icons, html_path
        self._images = []
        self._row = 0
        self._header()
        self.content = ctk.CTkScrollableFrame(self, fg_color=theme.PANEL, corner_radius=12, border_width=2,
                                              border_color=theme.PANEL_BORDER, scrollbar_button_color=theme.SCROLL_HANDLE,
                                              scrollbar_button_hover_color=theme.SCROLL_HANDLE_HOVER,
                                              scrollbar_fg_color=theme.SCROLL_TRACK)
        self.content.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.content.grid_columnconfigure(1, weight=1)
        self._totals()
        self._per_auto()
        self._cross_check()
        self._restarts()
        self._notes()
        buttons = ctk.CTkFrame(self, fg_color="transparent")
        buttons.pack(pady=(0, 12))
        ctk.CTkButton(buttons, text="Open recaps folder", width=180, height=36, corner_radius=8, fg_color=theme.PANEL_LIGHT,
                      hover_color=theme.PANEL_BORDER, font=theme.font(13), command=lambda: os.startfile(paths.recaps_dir())
                      ).pack(side="left", padx=6)
        if html_path:
            ctk.CTkButton(buttons, text="Open as a web page", width=180, height=36, corner_radius=8,
                          fg_color=theme.PANEL_LIGHT, hover_color=theme.PANEL_BORDER, font=theme.font(13),
                          command=lambda: os.startfile(html_path)).pack(side="left", padx=6)
        ctk.CTkButton(buttons, text="Close", width=140, height=36, corner_radius=8, fg_color=theme.GOLD_DARK,
                      hover_color=theme.GOLD, text_color=theme.BACKGROUND, font=theme.font(14, bold=True),
                      command=self.destroy).pack(side="left", padx=6)
        self.lift()
        self.after(100, self.focus_force)

    # =======================
    # SECTIONS
    # =======================

    def _header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 8))
        ctk.CTkLabel(header, text="", image=theme.icon("recaps", 48)).pack(side="left")
        texts = ctk.CTkFrame(header, fg_color="transparent")
        texts.pack(side="left", padx=12)
        ctk.CTkLabel(texts, text="SESSION RECAP", font=theme.font(26, title=True), text_color=theme.GOLD).pack(anchor="w")
        recap = self.recap
        day = datetime.fromtimestamp(recap["started_at"]).strftime("%Y-%m-%d")
        ctk.CTkLabel(texts, text=f"{day}   {session_span(recap)}   Runs completed: {recap['runs_done']}   "
                                 f"Auto-restarts: {len(recap['restarts'])}", font=theme.font(13), text_color=theme.MUTED
                     ).pack(anchor="w")
        if recap.get("stuck_message"):
            warning = ctk.CTkFrame(self, border_width=2, border_color=theme.ORANGE, fg_color=theme.PANEL, corner_radius=8)
            warning.pack(fill="x", padx=16, pady=(0, 8))
            ctk.CTkLabel(warning, text=recap["stuck_message"], font=theme.font(13), text_color=theme.ORANGE, wraplength=740,
                         justify="left").pack(anchor="w", padx=10, pady=8)

    def _totals(self):
        self._title("Totals")
        totals = self.recap["totals"]
        start, end = self.recap["start_level"], self.recap["end_level"]
        levels = UNKNOWN if start is None or end is None else f"{start} -> {end} ({end - start:+})"
        self._stats(totals, levels=levels)
        self._items(totals)
        self._resources(totals["resources"])

    def _per_auto(self):
        self._title("By Auto")
        for auto in self.recap["per_auto"]:
            runs = f"{auto['runs_done']} run{'s' if auto['runs_done'] != 1 else ''} completed{results_text(auto)}"
            if auto["unfinished"]:
                runs += f", {auto['unfinished']} not finished"
            line = ctk.CTkFrame(self.content, fg_color="transparent")
            line.grid(row=self._next(), column=0, columnspan=2, sticky="w", padx=10, pady=(12, 2))
            ctk.CTkLabel(line, text="", image=theme.icon(AUTO_ART[auto["auto"]], 34)).pack(side="left")
            ctk.CTkLabel(line, text=auto["name"].upper(), font=theme.font(16, title=True), text_color=theme.TEXT).pack(side="left", padx=8)
            ctk.CTkLabel(line, text=runs, font=theme.font(13), text_color=theme.MUTED).pack(side="left", padx=4)
            self._stats(auto, indent=1)
            self._items(auto, indent=1)
            self._resources(auto["resources"], indent=1)

    def _cross_check(self):
        self._title("Cross-check")
        check = self.recap["cross_check"]
        when = lambda stamp: datetime.fromtimestamp(stamp).strftime("%H:%M") if stamp else UNKNOWN
        source = f" ({check['off_source']})" if check.get("off_source") else ""
        self._text(f"The character at ON ({when(check['on_time'])}) and at OFF ({when(check['off_time'])}{source}), "
                   f"against the tracked totals")
        table = ctk.CTkFrame(self.content, fg_color="transparent")
        table.grid(row=self._next(), column=0, columnspan=2, sticky="w", padx=16)
        for column, heading in enumerate(["", "ON", "OFF", "Change", "Tracked", ""]):
            ctk.CTkLabel(table, text=heading, font=theme.font(13), text_color=theme.MUTED).grid(row=0, column=column, sticky="w", padx=8)
        for line, row in enumerate(check["rows"], 1):
            for column, key in enumerate(("name", "on", "off", "change", "tracked", "verdict")):
                color = theme.GREEN if key == "verdict" and row[key] == "matches" else theme.TEXT
                ctk.CTkLabel(table, text=row[key], font=theme.font(13), text_color=color).grid(row=line, column=column,
                                                                                                sticky="w", padx=8)

    def _restarts(self):
        self._title(f"Auto-restarts: {len(self.recap['restarts'])}")
        for number, restart in enumerate(self.recap["restarts"], 1):
            when = datetime.fromtimestamp(restart["time"]).strftime("%H:%M")
            self._text(f"{number}. {when}: stuck on {restart['auto']}, {restart['place']}, last step: {restart['step']}")
            if restart.get("screenshot"):
                self._text(f"    Picture: {restart['screenshot']}", small=True)

    def _notes(self):
        if not self.recap["notes"]:
            return
        self._title("Notes")
        for note in self.recap["notes"]:
            self._text(f"- {note}", small=True)

    # =======================
    # PARTS
    # =======================

    def _stats(self, totals: dict, indent: int = 0, levels: str | None = None):
        self._entry("XP gained", total_text(totals, "xp"), theme.art("xp"), ["XP (experience points)"], indent)
        if levels is not None:
            self._entry("Levels", levels, theme.art("level"), ["Level of the character, at ON -> at OFF"], indent)
        self._entry("Gold gained", total_text(totals, "gold"), theme.art("gold"), ["Gold"], indent)
        self._entry("Gems gained", total_text(totals, "gems"), theme.art("gems"), ["Gems"], indent)

    def _items(self, totals: dict, indent: int = 0):
        tiles = item_tiles(totals, self.icons)
        note = "" if totals["items_complete"] else "(the list may be incomplete)"
        self._value("Items gained", "none" if not tiles else note, indent)
        if not tiles:
            return
        grid = ctk.CTkFrame(self.content, fg_color="transparent")
        grid.grid(row=self._next(), column=0, columnspan=2, sticky="w", padx=(18 + 26 * (indent + 1), 10), pady=(2, 4))
        for number, tile in enumerate(tiles):
            image = theme.picture_icon(tile_picture(tile, self.icons), 40)
            self._images.append(image)
            text = f"{tile['name']}\n{tile['count']}" if tile["name"] else tile["count"]
            label = ctk.CTkLabel(grid, text=text, image=image, compound="top", font=theme.font(12), text_color=theme.TEXT)
            label.grid(row=number // ITEMS_PER_LINE, column=number % ITEMS_PER_LINE, padx=6, pady=3, sticky="n")
            Tooltip(label, "\n".join(tile_details(tile)), width=360)

    def _resources(self, spent, indent: int = 0):
        self._value("Resources used", "none" if not spent else "", indent)
        for name, amount in spent:
            self._entry(name, amount.text(), theme.art(RESOURCE_ART.get(name, "placeholder")), [name, f"Used: {amount.text()}"],
                        indent + 1)

    def _entry(self, name: str, value: str, picture, details: list[str], indent: int = 0):
        row = self._next()
        line = ctk.CTkFrame(self.content, fg_color="transparent")
        line.grid(row=row, column=0, sticky="w", padx=(18 + 26 * indent, 10), pady=1)
        image = theme.picture_icon(picture, 28)
        self._images.append(image)
        icon = ctk.CTkLabel(line, text="", image=image)
        icon.pack(side="left", padx=(0, 8))
        label = ctk.CTkLabel(line, text=name, font=theme.font(14), text_color=theme.TEXT)
        label.pack(side="left")
        ctk.CTkLabel(self.content, text=value, font=theme.font(14), text_color=theme.TEXT).grid(row=row, column=1, sticky="w")
        text = "\n".join(details)
        for widget in (icon, label):
            Tooltip(widget, text, width=360)

    def _title(self, text: str):
        ctk.CTkLabel(self.content, text=text.upper(), font=theme.font(18, title=True), text_color=theme.GOLD).grid(
            row=self._next(), column=0, columnspan=2, sticky="w", padx=10, pady=(16, 4))

    def _value(self, name: str, value: str, indent: int = 0):
        row = self._next()
        ctk.CTkLabel(self.content, text=name, font=theme.font(14, bold=True), text_color=theme.TEXT).grid(
            row=row, column=0, sticky="w", padx=(18 + 26 * indent, 10), pady=(6, 1))
        ctk.CTkLabel(self.content, text=value, font=theme.font(13), text_color=theme.MUTED).grid(row=row, column=1, sticky="w")

    def _text(self, text: str, small: bool = False):
        ctk.CTkLabel(self.content, text=text, font=theme.font(12 if small else 13), text_color=theme.MUTED if small else theme.TEXT,
                     wraplength=740, justify="left").grid(row=self._next(), column=0, columnspan=2, sticky="w", padx=14)

    def _next(self) -> int:
        self._row += 1
        return self._row
