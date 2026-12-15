"""Building blocks of the panel: hover tooltips, a scrollable choice picker (with locked entries), a checklist, counters
and the activity log."""

import queue
import tkinter

import customtkinter as ctk

from bitbot.ui import theme
from bitbot.winsys.dpi import work_area


class Tooltip:
    """Explains a control while the mouse rests on it."""

    DELAY = 350  # in milliseconds

    def __init__(self, widget, text: str, width: int = 300):
        self.widget, self.text, self.width = widget, text, width
        self._popup = None
        self._pending = None
        for target in self._targets(widget):
            target.bind("<Enter>", self._schedule, add="+")
            target.bind("<Leave>", self._hide, add="+")
            target.bind("<ButtonPress>", self._hide, add="+")

    @staticmethod
    def _targets(widget) -> list:
        """Some composite widgets (segmented buttons) don't take bindings: their parts do."""
        try:
            widget.bind("<Motion>", lambda _event: None, add="+")
            return [widget]
        except NotImplementedError:
            return [part for child in widget.winfo_children() for part in Tooltip._targets(child)]

    def set_text(self, text: str):
        self.text = text

    def _schedule(self, _event=None):
        self._cancel()
        self._pending = self.widget.after(self.DELAY, self._show)

    def _cancel(self):
        if self._pending is not None:
            try:
                self.widget.after_cancel(self._pending)
            except tkinter.TclError:
                pass
            self._pending = None

    def _show(self):
        self._pending = None
        if not self.text or self._popup is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except tkinter.TclError:
            return
        popup = tkinter.Toplevel(self.widget)
        popup.wm_overrideredirect(True)
        popup.attributes("-topmost", True)
        frame = tkinter.Frame(popup, bg=theme.GOLD, padx=1, pady=1)
        frame.pack()
        tkinter.Label(frame, text=self.text, bg=theme.PANEL_LIGHT, fg=theme.TEXT, justify="left", wraplength=self.width,
                      font=(theme.BODY_FAMILY, 11), padx=10, pady=6).pack()
        popup.geometry(f"+{x}+{y}")
        self._popup = popup

    def _hide(self, _event=None):
        self._cancel()
        if self._popup is not None:
            try:
                self._popup.destroy()
            except tkinter.TclError:
                pass
            self._popup = None


class ChoicePicker(ctk.CTkFrame):
    """A button showing the current choice; clicked, it opens a scrollable list of choices. Entries can be marked
    Locked (shown dimmed, still selectable: the bot skips them at run time if the game agrees they're locked)."""

    MAX_LIST_HEIGHT = 260

    def __init__(self, master, width: int = 200, command=None, placeholder: str = "Choose..."):
        super().__init__(master, fg_color="transparent")
        self.command = command
        self.placeholder = placeholder
        self._choices: list[tuple] = []
        self._value = None
        self._enabled = True
        self._popup = None
        self.button = ctk.CTkButton(self, width=width, height=32, corner_radius=8, fg_color=theme.FIELD,
                                    hover_color=theme.PANEL_LIGHT, border_width=2, border_color=theme.PANEL_BORDER,
                                    text_color=theme.TEXT, font=theme.font(14), anchor="w", command=self._open)
        self.button.pack(fill="x")
        self._refresh_label()

    def set_options(self, options: list[tuple]):
        """options: (value, label) or (value, label, locked)."""
        self._choices = [(option[0], option[1], bool(option[2]) if len(option) > 2 else False) for option in options]
        self._refresh_label()

    def set(self, value):
        self._value = value
        self._refresh_label()

    def get(self):
        return self._value

    def set_enabled(self, enabled: bool):
        self._enabled = enabled
        self.button.configure(state="normal" if enabled else "disabled",
                              text_color=theme.TEXT if enabled else theme.MUTED)

    def set_error(self, error: bool):
        self.button.configure(border_color=theme.RED if error else theme.PANEL_BORDER)

    def _refresh_label(self):
        option = next((option for option in self._choices if option[0] == self._value), None)
        text = option[1] if option else self.placeholder
        if option and option[2]:
            text += "  (Locked)"
        self.button.configure(text=f"  {text}  ▾")

    def _open(self):
        if not self._enabled or not self._choices:
            return
        if self._popup is not None:
            self._close()
            return
        popup = ctk.CTkToplevel(self)
        popup.wm_overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(fg_color=theme.GOLD)
        width = self.button.winfo_width()
        row_height = 30
        height = min(self.MAX_LIST_HEIGHT, row_height * len(self._choices) + 8)
        scaling = ctk.ScalingTracker.get_widget_scaling(self)
        listing = ctk.CTkScrollableFrame(popup, width=width / scaling - 26, height=height, fg_color=theme.PANEL,
                                         corner_radius=0, scrollbar_button_color=theme.SCROLL_HANDLE,
                                         scrollbar_button_hover_color=theme.SCROLL_HANDLE_HOVER,
                                         scrollbar_fg_color=theme.SCROLL_TRACK)
        listing.pack(padx=1, pady=1, fill="both", expand=True)
        selected_row = None
        for index, (value, label, locked) in enumerate(self._choices):
            text = f"{label}   Locked" if locked else label
            row = ctk.CTkButton(listing, text=text, anchor="w", height=row_height - 4, corner_radius=6,
                                fg_color=theme.PANEL_LIGHT if value == self._value else "transparent",
                                hover_color=theme.PANEL_BORDER, font=theme.font(13),
                                text_color=theme.LOCKED if locked else theme.TEXT,
                                command=lambda value=value: self._choose(value))
            row.pack(fill="x", padx=2, pady=1)
            if value == self._value:
                selected_row = index
        x, y = self.button.winfo_rootx(), self.button.winfo_rooty() + self.button.winfo_height() + 2
        popup.update_idletasks()
        # A long list near the bottom of the screen opens higher, so all of it shows
        _, _, _, bottom = work_area(x, y)
        popup.geometry(f"+{x}+{min(y, bottom - popup.winfo_reqheight())}")
        popup.bind("<Escape>", lambda _event: self._close())
        popup.bind("<FocusOut>", lambda _event: self.after(150, self._close_if_unfocused))
        self._popup = popup
        popup.after(50, popup.focus_force)
        if selected_row is not None and len(self._choices) > 1:
            # Opens on the current choice
            popup.after(80, lambda: listing._parent_canvas.yview_moveto(max(0.0, (selected_row - 3) / len(self._choices))))

    def _close_if_unfocused(self):
        if self._popup is None:
            return
        try:
            focused = self._popup.focus_get()
        except (tkinter.TclError, KeyError):
            focused = None
        if focused is None or not str(focused).startswith(str(self._popup)):
            self._close()

    def _close(self):
        if self._popup is not None:
            try:
                self._popup.destroy()
            except tkinter.TclError:
                pass
            self._popup = None

    def _choose(self, value):
        self._close()
        self._value = value
        self._refresh_label()
        if self.command is not None:
            self.command(value)


class Checklist(ctk.CTkScrollableFrame):
    """A scrollable list of checkboxes (the familiars to persuade), each in its own color."""

    def __init__(self, master, width: int = 220, height: int = 150, command=None):
        super().__init__(master, width=width, height=height, fg_color=theme.FIELD, corner_radius=8, border_width=2,
                         border_color=theme.PANEL_BORDER, scrollbar_button_color=theme.SCROLL_HANDLE,
                         scrollbar_button_hover_color=theme.SCROLL_HANDLE_HOVER, scrollbar_fg_color=theme.SCROLL_TRACK)
        self.command = command
        self._boxes: dict[str, ctk.CTkCheckBox] = {}
        self._enabled = True

    def set_items(self, items: list[tuple[str, str]], checked: list[str]):
        for box in self._boxes.values():
            box.destroy()
        self._boxes = {}
        for name, color in items:
            box = ctk.CTkCheckBox(self, text=name, text_color=color, font=theme.font(13), checkbox_width=18,
                                  checkbox_height=18, border_color=theme.PANEL_BORDER, fg_color=theme.GOLD_DARK,
                                  hover_color=theme.GOLD, command=self._changed)
            box.pack(anchor="w", padx=4, pady=1)
            if name in checked:
                box.select()
            if not self._enabled:
                box.configure(state="disabled")
            self._boxes[name] = box

    def checked(self) -> list[str]:
        return [name for name, box in self._boxes.items() if box.get()]

    def set_enabled(self, enabled: bool):
        self._enabled = enabled
        for box in self._boxes.values():
            box.configure(state="normal" if enabled else "disabled")

    def _changed(self):
        if self.command is not None:
            self.command(self.checked())


def section_label(master, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text.upper(), font=theme.font(13, title=True), text_color=theme.GOLD, anchor="w")


def checkbox(master, text: str, command=None) -> ctk.CTkCheckBox:
    return ctk.CTkCheckBox(master, text=text, font=theme.font(14), text_color=theme.TEXT, checkbox_width=20,
                           checkbox_height=20, border_color=theme.PANEL_BORDER, fg_color=theme.GOLD_DARK,
                           hover_color=theme.GOLD, command=command)


def segmented(master, values: list[str], command=None) -> ctk.CTkSegmentedButton:
    return ctk.CTkSegmentedButton(master, values=values, font=theme.font(13), height=32, corner_radius=8,
                                  fg_color=theme.FIELD, selected_color=theme.GOLD_DARK, selected_hover_color=theme.GOLD,
                                  unselected_color=theme.PANEL_LIGHT, unselected_hover_color=theme.PANEL_BORDER,
                                  text_color=theme.TEXT, text_color_disabled=theme.TEXT, command=command)


class CounterCard(ctk.CTkFrame):
    """An icon and a number: how many runs of an Auto, fish or familiars since the bot was opened."""

    def __init__(self, master, art_name: str, tooltip: str):
        super().__init__(master, fg_color=theme.PANEL, corner_radius=10, border_width=1, border_color=theme.PANEL_BORDER)
        self.picture = ctk.CTkLabel(self, text="", image=theme.icon(art_name, 26))
        self.picture.pack(side="left", padx=(6, 2), pady=4)
        self.number = ctk.CTkLabel(self, text="0", font=theme.font(15, title=True), text_color=theme.TEXT, width=30)
        self.number.pack(side="left", padx=(0, 8))
        for widget in (self, self.picture, self.number):
            Tooltip(widget, tooltip)

    def set(self, value: int):
        self.number.configure(text=f"{value:,}")


class LogView(ctk.CTkTextbox):
    """The activity log. Lines can come from any thread: they're queued and shown by the window's thread."""

    MAX_LINES = 2000

    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color=theme.FIELD, text_color=theme.TEXT, font=ctk.CTkFont(family="Consolas", size=12),
                         corner_radius=10, border_width=2, border_color=theme.PANEL_BORDER, wrap="word",
                         scrollbar_button_color=theme.SCROLL_HANDLE, scrollbar_button_hover_color=theme.SCROLL_HANDLE_HOVER,
                         **kwargs)
        self.configure(state="disabled")
        self._queue: queue.Queue = queue.Queue()
        self.after(150, self._drain)

    def add(self, line: str):
        self._queue.put(line)

    def _drain(self):
        lines = []
        try:
            while True:
                lines.append(self._queue.get_nowait())
        except queue.Empty:
            pass
        if lines:
            at_bottom = self.yview()[1] > 0.98
            self.configure(state="normal")
            self.insert("end", "\n".join(lines) + "\n")
            excess = int(self.index("end-1c").split(".")[0]) - self.MAX_LINES
            if excess > 0:
                self.delete("1.0", f"{excess + 1}.0")
            self.configure(state="disabled")
            if at_bottom:
                self.see("end")
        self.after(150, self._drain)
