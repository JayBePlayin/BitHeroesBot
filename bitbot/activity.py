"""The activity log: what the bot is doing, shown in the panel and, when chosen, saved to a file.

Lines marked as details are only kept with "Detailed log" on (they are for troubleshooting). Listeners are called from
whatever thread writes the line: the panel hands them over to its own thread."""

import os
import threading
from datetime import datetime

from bitbot import paths


class ActivityLog:

    def __init__(self, settings=None, folder: str | None = None):
        self.settings = settings
        self.folder = folder
        self._lock = threading.Lock()
        self._lines: list[str] = []
        self._listeners: list = []
        self._file_path: str | None = None

    def add_listener(self, listener):
        """listener(line) for every line kept."""
        self._listeners.append(listener)

    def write(self, text: str, detail: bool = False):
        if detail and not self._wants("debug_log"):
            return
        line = f"{datetime.now().strftime('%H:%M:%S')}  {text}"
        with self._lock:
            self._lines.append(line)
            if self._wants("save_log"):
                self._append_to_file(line)
        for listener in list(self._listeners):
            try:
                listener(line)
            except Exception:
                pass

    def detail(self, text: str):
        self.write(text, detail=True)

    def lines(self) -> list[str]:
        with self._lock:
            return list(self._lines)

    # =======================
    # PRIVATE METHODS
    # =======================

    def _wants(self, key: str) -> bool:
        return bool(self.settings.get("advanced", key)) if self.settings is not None else False

    def _append_to_file(self, line: str):
        try:
            if self._file_path is None:
                folder = self.folder or paths.logs_dir()
                os.makedirs(folder, exist_ok=True)
                stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                self._file_path = os.path.join(folder, f"activity_{stamp}.txt")
            with open(self._file_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
