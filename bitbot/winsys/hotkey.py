"""A global start/stop hotkey, working even while the game has the focus.

Windows delivers registered hotkeys to the thread that registered them, so a small thread owns the registration and
waits for its messages. The panel polls it from its own thread (tkinter isn't thread-safe)."""

import ctypes
import threading
from ctypes import wintypes

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x4000
VK_BACK, VK_ESCAPE = 0x08, 0x1B
# Ctrl, Alt, Shift and Windows keys: wait for the key pressed with them
MODIFIER_KEYS = {0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C}
# Keys that work alone: F1-F24, Pause, Page Up/Down, End, Home, Insert, Delete, Scroll Lock and the numpad
LONE_KEYS = set(range(0x70, 0x88)) | {0x13, 0x21, 0x22, 0x23, 0x24, 0x2D, 0x2E, 0x91} | set(range(0x60, 0x70))
_KEY_NAMES = {"Prior": "Page Up", "Next": "Page Down", "Scroll_Lock": "Scroll Lock", "Num_Lock": "Num Lock"}

_WM_HOTKEY = 0x0312
_WM_REGISTER = 0x8001  # WM_APP + 1
_HOTKEY_ID = 0xB17


class GlobalHotkey:

    def __init__(self):
        self._thread_id = None
        self._registered = False
        self._pressed = threading.Event()
        self._ready = threading.Event()
        self._answered = threading.Event()
        threading.Thread(target=self._message_loop, name="hotkey", daemon=True).start()
        self._ready.wait(5)

    def register(self, modifiers: int, key: int) -> bool:
        """Replaces the hotkey (key 0 removes it). False when Windows or another program already uses that key."""
        self._answered.clear()
        _user32.PostThreadMessageW(self._thread_id, _WM_REGISTER, modifiers, key)
        self._answered.wait(2)
        return self._registered

    def poll(self, window, action, every_ms: int = 100):
        """Calls action() from the window's thread each time the hotkey is pressed."""
        def check():
            try:
                if self._pressed.is_set():
                    self._pressed.clear()
                    action()
            finally:
                window.after(every_ms, check)
        window.after(every_ms, check)

    @staticmethod
    def held_modifiers() -> int:
        flags = 0
        if _user32.GetKeyState(0x11) & 0x8000:
            flags |= MOD_CONTROL
        if _user32.GetKeyState(0x12) & 0x8000:
            flags |= MOD_ALT
        if _user32.GetKeyState(0x10) & 0x8000:
            flags |= MOD_SHIFT
        return flags

    @staticmethod
    def label(modifiers: int, key_name: str) -> str:
        parts = [name for flag, name in ((MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"), (MOD_SHIFT, "Shift")) if modifiers & flag]
        parts.append(_KEY_NAMES.get(key_name, key_name.replace("_", " ").capitalize() if len(key_name) > 1 else key_name.upper()))
        return "+".join(parts)

    def _message_loop(self):
        self._thread_id = _kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        # Creates this thread's message queue before anything is posted to it
        _user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)
        self._ready.set()
        while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _WM_REGISTER:
                _user32.UnregisterHotKey(None, _HOTKEY_ID)
                modifiers, key = int(message.wParam), int(message.lParam)
                self._registered = key == 0 or bool(_user32.RegisterHotKey(None, _HOTKEY_ID, modifiers | MOD_NOREPEAT, key))
                self._answered.set()
            elif message.message == _WM_HOTKEY:
                self._pressed.set()
